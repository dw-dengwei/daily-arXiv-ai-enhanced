import datetime as dt
import tempfile
import unittest
from pathlib import Path

from heat_tracker.extract_links import (
    clean_url,
    extract_paper_links,
    is_project_page_candidate,
    parse_github_url,
    parse_hf_url,
    parse_project_page_html,
)
from heat_tracker.fetchers import build_github_graphql_query
from heat_tracker.scoring import assign_category_percentiles, compute_heat_score
from heat_tracker.update_heat import (
    build_category_heatmap,
    discover_window_data_files,
    update_history,
)


class TestLinkExtraction(unittest.TestCase):
    def test_clean_url_strips_trailing_punctuation(self):
        self.assertEqual(
            clean_url("https://github.com/HKU-MMLab/VideoPkg."),
            "https://github.com/HKU-MMLab/VideoPkg",
        )
        self.assertEqual(
            clean_url("https://foo.github.io/bar)."),
            "https://foo.github.io/bar",
        )

    def test_parse_github_url_variants(self):
        code = parse_github_url("https://github.com/HKU-MMLab/VideoPkg.git")
        self.assertEqual(code["type"], "code_repo")
        self.assertEqual(code["full_name"], "HKU-MMLab/VideoPkg")

        page = parse_github_url("https://github.com/alice/alice.github.io")
        self.assertEqual(page["type"], "project_page_repo")

        page2 = parse_github_url("https://github.com/steve/ReGIC_page")
        self.assertEqual(page2["type"], "project_page_repo")

        org = parse_github_url("https://github.com/nickle-fang")
        self.assertEqual(org["type"], "org")

        self.assertIsNone(parse_github_url("https://github.com/sponsors/foo"))
        self.assertIsNone(parse_github_url("https://github.com/anonymous/your-repo"))

    def test_parse_hf_url_variants(self):
        self.assertEqual(
            parse_hf_url("https://huggingface.co/datasets/anhe7/AniBench/viewer/default")["type"],
            "dataset",
        )
        self.assertEqual(
            parse_hf_url("https://huggingface.co/datasets/anhe7/AniBench/viewer/default")["id"],
            "anhe7/AniBench",
        )
        self.assertEqual(
            parse_hf_url("https://huggingface.co/spaces/Kristen-Z/StereoViT")["type"],
            "space",
        )
        self.assertEqual(
            parse_hf_url("https://huggingface.co/collections/instilux/luni")["type"],
            "collection",
        )
        self.assertEqual(
            parse_hf_url("https://huggingface.co/GensPI/Vidu-S3")["type"],
            "model",
        )
        self.assertEqual(
            parse_hf_url("https://huggingface.co/papers/2612.07983v1")["id"],
            "2612.07983",
        )
        self.assertEqual(
            parse_hf_url("https://huggingface.co/richardyoung")["type"],
            "org",
        )
        self.assertIsNone(parse_hf_url("https://huggingface.co/datasets/neurips-subm/anonymous"))

    def test_non_project_page_domains_skipped(self):
        self.assertFalse(is_project_page_candidate("https://doi.org/10.5281/zenodo.24792742"))
        self.assertFalse(is_project_page_candidate("https://arxiv.org/abs/2612.00001"))
        self.assertFalse(is_project_page_candidate("https://example.edu/paper.pdf"))
        self.assertTrue(is_project_page_candidate("https://7angel4.github.io/ani-4d/"))
        self.assertTrue(is_project_page_candidate("https://web.stanford.edu/~alice/proj"))

    def test_project_page_html_filters_templates_and_body_deps(self):
        html = """
        <html>
          <body>
            <section class="hero">
              <div class="publication-links">
                <a class="button" href="https://github.com/kyutai-labs/beyondpixels">Code</a>
                <a class="button" href="https://huggingface.co/kyutai/SCWM">Model</a>
                <a class="button" href="https://huggingface.co/spaces/kyutai/SCWM_live_game">Demo</a>
              </div>
            </section>
            <section class="content">
              <p>We evaluate our environment using <a href="https://github.com/ZealanL/RocketSim">RocketSim</a>.</p>
              <p>Page repo at <a href="https://github.com/kyutai-labs/kyutai-labs.github.io">site</a>.</p>
            </section>
            <footer class="footer">
              <p>Template borrowed from <a href="https://github.com/nerfies/nerfies.github.io">Nerfies</a>
              and <a href="https://github.com/eliahuhorwitz/Academic-project-page-template">Academic Template</a>.</p>
            </footer>
          </body>
        </html>
        """
        parsed = parse_project_page_html(html, "https://kyutai-labs.github.io/beyondpixels/")
        code_names = [r["full_name"] for r in parsed["github_code_repos"]]
        page_names = [r["full_name"] for r in parsed["github_page_repos"]]
        hf_ids = [(a["type"], a["id"]) for a in parsed["hf_assets"]]
        ignored_reasons = {x["reason"] for x in parsed["ignored_links"]}

        self.assertEqual(code_names, ["kyutai-labs/beyondpixels"])
        self.assertEqual(page_names, ["kyutai-labs/kyutai-labs.github.io"])
        self.assertIn(("model", "kyutai/SCWM"), hf_ids)
        self.assertIn(("space", "kyutai/SCWM_live_game"), hf_ids)
        self.assertIn("template_blacklist", ignored_reasons)
        self.assertIn("body_secondary_repo", ignored_reasons)

    def test_extract_paper_links_scans_comment_and_venue(self):
        paper = {
            "id": "2612.06456",
            "summary": "A study without links in abstract.",
            "comment": "Accepted at CVPR 2026 Oral. Code: https://github.com/foo/bar ; data: https://huggingface.co/datasets/foo/ds",
        }
        links = extract_paper_links(paper, crawl_pages=False)
        self.assertEqual([r["full_name"] for r in links["code_repos"]], ["foo/bar"])
        self.assertEqual([(a["type"], a["id"]) for a in links["hf_assets"]], [("dataset", "foo/ds")])
        self.assertIn("Oral", links["venue_hints"])
        self.assertIn("CVPR", links["venue_hints"])


class TestScoringAndPipeline(unittest.TestCase):
    def test_heat_score_separation_and_resonance(self):
        links = {
            "code_repos": [{"full_name": "org/repo", "url": "https://github.com/org/repo"}],
            "hf_assets": [{"type": "model", "id": "org/model", "url": "https://huggingface.co/org/model"}],
            "project_pages": ["https://org.github.io/repo/"],
            "venue_hints": ["NeurIPS"],
        }
        promo_only = compute_heat_score(
            gh_metrics=[{"status": 200, "stars": 0, "forks": 0, "size_kb": 100, "language": "Python"}],
            hf_paper=None,
            hf_assets_metrics=[],
            links=links,
            history=[],
            age_days=0,
        )
        mid_hot = compute_heat_score(
            gh_metrics=[{"status": 200, "stars": 100, "forks": 10, "size_kb": 1000, "language": "Python"}],
            hf_paper={"upvotes": 100, "num_comments": 2, "daily": True},
            hf_assets_metrics=[],
            links={"code_repos": links["code_repos"], "hf_assets": [], "project_pages": [], "venue_hints": []},
            history=[{"d": "2026-12-07", "score": 40.0, "stars": 100, "hf": 100}],
            age_days=4,
        )
        mega_hot = compute_heat_score(
            gh_metrics=[{"status": 200, "stars": 800, "forks": 120, "size_kb": 4000, "language": "Python"}],
            hf_paper={"upvotes": 150, "num_comments": 5, "daily": True},
            hf_assets_metrics=[{"status": 200, "likes": 220, "downloads": 5000}],
            links=links,
            history=[{"d": "2026-12-07", "score": 60.0, "stars": 500, "hf": 250}],
            age_days=4,
        )
        self.assertEqual(promo_only["promo"], 10.0)
        self.assertLess(promo_only["score"], mid_hot["score"])
        self.assertLess(mid_hot["score"], mega_hot["score"])
        self.assertGreater(mid_hot["resonance"], 0.0)
        self.assertGreater(mega_hot["velocity"], 0.0)
        self.assertEqual(mega_hot["delta_stars"], 300)

    def test_update_history_is_idempotent_same_day(self):
        h1 = update_history([], "2026-12-08", {"score": 30.0, "stars": 20, "hf_upvotes": 10, "hf_asset_likes": 0, "delta_score": 0, "delta_stars": 0, "delta_hf": 0})
        h2 = update_history(h1, "2026-12-08", {"score": 42.5, "stars": 55, "hf_upvotes": 25, "hf_asset_likes": 5, "delta_score": 12.5, "delta_stars": 35, "delta_hf": 20})
        self.assertEqual(len(h2), 1)
        self.assertEqual(h2[0]["score"], 42.5)
        self.assertEqual(h2[0]["hf"], 30)

    def test_category_percentiles_and_heatmap(self):
        items = [
            {"id": "1", "date": "2026-12-08", "title": "A", "categories": ["cs.CV"], "heat": {"score": 10.0, "stars": 2, "hf_upvotes": 1, "hf_asset_likes": 0}},
            {"id": "2", "date": "2026-12-08", "title": "B", "categories": ["cs.CV"], "heat": {"score": 60.0, "stars": 200, "hf_upvotes": 80, "hf_asset_likes": 10}},
            {"id": "3", "date": "2026-12-07", "title": "C", "categories": ["cs.IT"], "heat": {"score": 15.0, "stars": 5, "hf_upvotes": 0, "hf_asset_likes": 0}},
        ]
        assign_category_percentiles(items)
        self.assertEqual(items[1]["heat"]["category_percentile"], 100)
        self.assertEqual(items[0]["heat"]["category_percentile"], 50)
        hm = build_category_heatmap(items, ["2026-12-07", "2026-12-08"])
        self.assertEqual(hm["categories"][0], "cs.CV")
        self.assertEqual(hm["cells"]["cs.CV"]["2026-12-08"]["max_heat"], 60.0)
        self.assertEqual(hm["cells"]["cs.CV"]["2026-12-08"]["hot_count"], 1)

    def test_graphql_query_and_window_discovery(self):
        q = build_github_graphql_query([("HKU-MMLab", "VideoPkg"), ("shengshu-ai", "Vidu-S3")])
        self.assertIn('r0: repository(owner: "HKU-MMLab", name: "VideoPkg")', q)
        self.assertIn('r1: repository(owner: "shengshu-ai", name: "Vidu-S3")', q)

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "2026-11-01_AI_enhanced_Chinese.jsonl").write_text("{}\n")
            (d / "2026-12-05.jsonl").write_text("{}\n")
            (d / "2026-12-05_AI_enhanced_Chinese.jsonl").write_text("{}\n")
            (d / "2026-12-08_AI_enhanced_English.jsonl").write_text("{}\n")
            found = discover_window_data_files(d, dt.date(2026, 12, 8), window_days=14)
            self.assertEqual([x[0] for x in found], ["2026-12-05", "2026-12-08"])
            self.assertEqual(found[0][1].name, "2026-12-05_AI_enhanced_Chinese.jsonl")


if __name__ == "__main__":
    unittest.main()
