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
from heat_tracker.labs import (
    aggregate_leaders,
    build_leaders_payload,
    build_paper_stub,
    compute_lead_score,
    extract_paper_topics,
    extract_venue_signal,
    resolve_paper_topics,
    split_leaders_shards,
    update_labs_archive,
    update_labs_daily_index,
)
from heat_tracker.scoring import assign_category_percentiles, compute_heat_score
from heat_tracker.update_heat import (
    build_category_heatmap,
    discover_window_data_files,
    load_json_if_exists,
    load_jsonl_papers,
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

    def test_project_page_blocks_third_party_hf_baselines_and_title_github_links(self):
        # Regression test for VideoCoS (MiniMax-H3 in footer), Nanolize (pallets/click in body), and BHA (MAE/SDXL-Turbo)
        videocos_html = """
        <html><body>
          <header class="hero">
            <a class="btn" href="https://github.com/Yui010206/VideoCoS-code">Code</a>
            <a class="btn" href="https://huggingface.co/datasets/Shoubin/VideoCoS-demo">Demo</a>
          </header>
          <footer>
            <p>Built with <a href="https://huggingface.co/MiniMaxAI/MiniMax-H3">MiniMax-H3</a>,
            evaluates on <a href="https://huggingface.co/datasets/nyu-visionx/VSI-Bench">VSI-Bench</a>.</p>
          </footer>
        </body></html>
        """
        vc = parse_project_page_html(
            videocos_html,
            "https://videocos.github.io/",
            paper_title="VideoCoS: When Do Executable World States Help Video Reasoning?",
        )
        self.assertEqual([r["full_name"] for r in vc["github_code_repos"]], ["Yui010206/VideoCoS-code"])
        self.assertEqual([(a["type"], a["id"]) for a in vc["hf_assets"]], [("dataset", "Shoubin/VideoCoS-demo")])

        nanolize_html = """
        <html><body>
          <p><a class="btn gh" href="https://github.com/NVlabs/nanolize">Get the code</a></p>
          <ul>
            <li><a href="https://github.com/pallets/click" title="pallets/click on GitHub"><b>click</b></a></li>
            <li><a href="https://github.com/jab/bidict" title="jab/bidict on GitHub"><b>bidict</b></a></li>
          </ul>
        </body></html>
        """
        nl = parse_project_page_html(nanolize_html, "https://nvlabs.github.io/nanolize/", paper_title="Nanolize Code with Agents")
        self.assertEqual([r["full_name"] for r in nl["github_code_repos"]], ["NVlabs/nanolize"])

        bha_html = """
        <html><body>
          <a class="pb" href="https://huggingface.co/spaces/LidongYang/BHA">Demo</a>
          <ul>
            <li><a href="https://github.com/mlfoundations/open_clip">OpenCLIP</a></li>
            <li><a href="https://github.com/facebookresearch/mae">MAE</a></li>
            <li><a href="https://huggingface.co/stabilityai/sdxl-turbo">SDXL-Turbo</a></li>
          </ul>
        </body></html>
        """
        bha = parse_project_page_html(bha_html, "https://ncclab-sustech.github.io/BHA-project-page/", paper_title="Beyond Hierarchical Alignment")
        self.assertEqual(bha["github_code_repos"], [])
        self.assertEqual([(a["type"], a["id"]) for a in bha["hf_assets"]], [("space", "LidongYang/BHA")])

        # Regression test for HaloTok: styled `.btn` inside body card linking to a third-party benchmark repo
        halotok_html = """
        <html><body>
          <div class="card card-pad">
            <h3>Perception Test</h3>
            <a class="btn dl" href="https://github.com/google-deepmind/perception_test">Original benchmark</a>
            <a class="btn dl" href="https://github.com/facebookresearch/dinov3">DINOv3</a>
          </div>
        </body></html>
        """
        ht = parse_project_page_html(
            halotok_html,
            "https://halotok.insait.ai",
            paper_title="Not All Tokens Are Worth Seeing: The Role of Background Tokens in Video",
        )
        self.assertEqual(ht["github_code_repos"], [])

    def test_verified_hf_paper_org_prevents_unrelated_hf_asset_attribution(self):
        stub = build_paper_stub(
            {
                "id": "2611.35375",
                "date": "2026-12-01",
                "title": "VideoCoS: When Do Executable World States Help Video Reasoning?",
                "authors": ["Shoubin Yu", "Mohit Bansal"],
                "categories": ["cs.CV"],
                "links": {
                    "code_repos": ["https://github.com/Yui010206/VideoCoS-code"],
                    "hf_assets": [
                        {"type": "dataset", "id": "Shoubin/VideoCoS-demo", "url": "https://huggingface.co/datasets/Shoubin/VideoCoS-demo"},
                        {"type": "model", "id": "MiniMaxAI/MiniMax-H3", "url": "https://huggingface.co/MiniMaxAI/MiniMax-H3"},
                    ],
                },
                "heat": {"score": 25.0, "stars": 12, "hf_upvotes": 8, "hf_asset_likes": 1},
            },
            hf_paper={"organization": {"name": "UNC-ChapelHill", "fullname": "University of North Carolina at Chapel Hill"}},
        )
        org_slugs = {o["slug"] for o in stub["orgs"]}
        self.assertIn("uncchapelhill", org_slugs)
        self.assertNotIn("minimaxai", org_slugs)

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

    def test_run_update_upgrades_legacy_registry_and_purges_polluted_links(self):
        import json
        from unittest import mock
        from heat_tracker import update_heat

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            heat_dir = Path(tmp) / "heat"
            data_dir.mkdir()
            heat_dir.mkdir()

            paper = {
                "id": "2611.36444",
                "title": "Beyond Hierarchical Alignment: Distilling Teacher Diversity for Brain Visual Decoding",
                "authors": ["Dongyang Li", "Quanying Liu"],
                "categories": ["cs.CV"],
                "summary": "We introduce BHA.",
                "comment": "Project page: https://ncclab-sustech.github.io/BHA-project-page/",
                "abs": "https://arxiv.org/abs/2611.36444",
                "AI": {"tldr": "BHA summary", "topics": ["neuro_brain"]},
            }
            (data_dir / "2026-12-01_AI_enhanced_Chinese.jsonl").write_text(json.dumps(paper) + "\n", encoding="utf-8")

            # Legacy v1 registry with polluted open_clip / mae project_page links
            legacy_reg = {
                "updated_at": "2026-12-10T00:00:00Z",
                "window_days": 14,
                "scanned_ids": ["2611.36444"],
                "entries": {
                    "2611.36444": {
                        "id": "2611.36444",
                        "date": "2026-12-01",
                        "links": {
                            "code_repos": [
                                {"full_name": "mlfoundations/open_clip", "url": "https://github.com/mlfoundations/open_clip", "source": "project_page"},
                                {"full_name": "facebookresearch/mae", "url": "https://github.com/facebookresearch/mae", "source": "project_page"},
                            ],
                            "page_repos": [],
                            "gh_orgs": [],
                            "hf_assets": [
                                {"type": "space", "id": "LidongYang/BHA", "url": "https://huggingface.co/spaces/LidongYang/BHA", "source": "project_page"},
                                {"type": "model", "id": "stabilityai/sdxl-turbo", "url": "https://huggingface.co/stabilityai/sdxl-turbo", "source": "project_page"},
                            ],
                            "project_pages": ["https://ncclab-sustech.github.io/BHA-project-page/"],
                            "venue_hints": [],
                        },
                        "history": [{"d": "2026-12-10", "score": 65.0, "stars": 14323, "hf": 100}],
                        "last_pp_rescan": "2026-12-10",
                        "last_refreshed": "2026-12-10",
                        "last_gh_metrics": {
                            "mlfoundations/open_clip": {"status": 200, "stars": 14323, "forks": 2000},
                            "facebookresearch/mae": {"status": 200, "stars": 8362, "forks": 1500},
                        },
                        "last_hf_paper": None,
                        "last_hf_assets": {
                            "model:stabilityai/sdxl-turbo": {"status": 200, "likes": 3000},
                        },
                    }
                },
            }
            (heat_dir / "registry.json").write_text(json.dumps(legacy_reg), encoding="utf-8")

            clean_bha_links = {
                "2611.36444": {
                    "code_repos": [],
                    "page_repos": [],
                    "gh_orgs": [],
                    "hf_assets": [
                        {"type": "space", "id": "LidongYang/BHA", "url": "https://huggingface.co/spaces/LidongYang/BHA", "source": "project_page"},
                    ],
                    "project_pages": ["https://ncclab-sustech.github.io/BHA-project-page/"],
                    "venue_hints": [],
                    "needs_pp_rescan": False,
                }
            }
            with mock.patch.object(update_heat, "extract_links_batch", return_value=clean_bha_links), \
                 mock.patch.object(update_heat, "fetch_hf_daily_papers", return_value={}), \
                 mock.patch.object(update_heat, "fetch_hf_assets_batch", return_value={}), \
                 mock.patch.object(update_heat, "fetch_github_repos", return_value=({}, "mock")):
                res = update_heat.run_update(
                    data_dir=data_dir,
                    heat_dir=heat_dir,
                    window_days=14,
                    today_str="2026-12-11",
                    skip_hf_individual=True,
                )

            self.assertEqual(res["status"], "ok")
            new_reg = json.loads((heat_dir / "registry.json").read_text(encoding="utf-8"))
            self.assertEqual(new_reg["extractor_version"], update_heat.LINK_EXTRACTOR_VERSION)
            rec = new_reg["entries"]["2611.36444"]
            self.assertEqual(rec["links"]["code_repos"], [])
            self.assertEqual([a["id"] for a in rec["links"]["hf_assets"]], ["LidongYang/BHA"])
            self.assertEqual(rec["last_gh_metrics"], {})
            self.assertEqual(rec["last_hf_assets"], {})

            latest = json.loads((heat_dir / "latest.json").read_text(encoding="utf-8"))
            bha_out = latest["papers"][0]
            self.assertEqual(bha_out["links"]["code_repos"], [])
            self.assertEqual(bha_out["heat"]["stars"], 0)


class TestLabsAggregation(unittest.TestCase):
    def test_build_paper_stub_distinguishes_org_vs_user_and_dedups(self):
        item = {
            "id": "2612.06322",
            "date": "2026-12-05",
            "title": "Agentic Geometric Perception",
            "authors": ["Alice Smith", "Bob Chen"],
            "categories": ["cs.CV"],
            "links": {
                "code_repos": [
                    "https://github.com/NVlabs/repo1",
                    "https://github.com/NVlabs/repo2",
                    "https://github.com/alice-personal/helper",
                ],
                "hf_assets": [],
                "project_pages": [],
            },
            "heat": {"score": 79.3, "stars": 492, "hf_upvotes": 90, "hf_asset_likes": 0},
        }
        gh_metrics = {
            "nvlabs/repo1": {"owner_type": "Organization", "owner_login": "NVlabs", "owner_name": "NVIDIA Research"},
            "nvlabs/repo2": {"owner_type": "Organization", "owner_login": "NVlabs", "owner_name": "NVIDIA Research"},
            "alice-personal/helper": {"owner_type": "User", "owner_login": "alice-personal"},
        }
        stub = build_paper_stub(item, gh_metrics=gh_metrics)
        self.assertEqual(len(stub["orgs"]), 1)
        self.assertEqual(stub["orgs"][0]["slug"], "nvlabs")
        self.assertEqual(stub["orgs"][0]["source"], "github_org")

    def test_lead_score_rewards_sustained_multi_paper_output(self):
        one_hit = compute_lead_score([{"score": 85.0}])
        sustained = compute_lead_score([{"score": 45.0}, {"score": 42.0}, {"score": 30.0}])
        self.assertGreater(sustained, one_hit)

    def test_incremental_daily_index_reuses_frozen_and_prunes_expired(self):
        existing = {
            "dates": {
                "2026-08-01": {"frozen": True, "papers": [{"id": "old", "score": 50}]},
                "2026-11-10": {"frozen": True, "papers": [{"id": "frozen_ok", "score": 40, "authors": ["A", "PI One"], "categories": ["cs.CV"], "orgs": []}]},
                "2026-11-20": {"frozen": False, "papers": [{"id": "newly_frozen", "score": 35, "authors": ["B", "PI One"], "categories": ["cs.CV"], "orgs": []}]},
            }
        }
        active_items = [
            {
                "id": "2612.06322",
                "date": "2026-12-08",
                "title": "New Hot Paper",
                "authors": ["C", "PI One"],
                "categories": ["cs.CV"],
                "links": {"code_repos": ["https://github.com/NVlabs/p1"]},
                "heat": {"score": 60.0, "stars": 200, "hf_upvotes": 40, "hf_asset_likes": 0},
            }
        ]
        updated, stats = update_labs_daily_index(
            existing_index=existing,
            active_tracked_items=active_items,
            registry_entries={
                "2612.06322": {
                    "last_gh_metrics": {
                        "nvlabs/p1": {"owner_type": "Organization", "owner_login": "NVlabs", "owner_name": "NVlabs"}
                    }
                }
            },
            active_dates={"2026-12-08"},
            today=dt.date(2026, 12, 8),
            labs_window_days=90,
        )
        self.assertNotIn("2026-08-01", updated["dates"])
        self.assertEqual(stats["reused_frozen_dates"], 1)
        self.assertEqual(stats["newly_frozen_dates"], 1)
        self.assertEqual(stats["active_dates_refreshed"], 1)
        self.assertTrue(updated["dates"]["2026-11-20"]["frozen"])
        self.assertFalse(updated["dates"]["2026-12-08"]["frozen"])

        leaders = aggregate_leaders(updated, today_iso="2026-12-08")
        self.assertEqual(leaders["groups"][0]["name"], "PI One")
        self.assertEqual(leaders["groups"][0]["paper_count"], 3)
        self.assertEqual(leaders["orgs"][0]["name"], "NVlabs")
        self.assertEqual(leaders["orgs"][0]["subtitle"], "NVIDIA Research Labs")
        self.assertEqual(len(leaders["topic_catalog"]), 12)

    def test_topic_extraction_and_lab_focus_profile(self):
        # World Models should map into embodied_world (#7), plus eval_benchmarks
        topics = extract_paper_topics(
            "LongWM-Bench: Benchmarking Persistent and Navigable Worlds over Long-Horizon Interaction",
            "交互式世界模型长时程评测基准，评估具身探索与长期记忆能力",
        )
        self.assertIn("embodied_world", topics)
        self.assertIn("eval_benchmarks", topics)

        # Regression checks against false positives
        stereo_topics = extract_paper_topics(
            "StereoViT: Stereo Vision Transformer for Robust Robot Manipulation",
            "基于预训练基座模型的双目视觉机器人操控方法",
        )
        self.assertIn("embodied_world", stereo_topics)
        self.assertIn("vision_3d", stereo_topics)
        self.assertNotIn("foundation_llm", stereo_topics)

        wam_topics = extract_paper_topics(
            "WAMderer: Spatially Grounded World-Action Model for Coherent Traversals",
            "提出图像对齐相机射线令牌的世界动作模型",
        )
        self.assertEqual(wam_topics, ["embodied_world"])
        self.assertNotIn("safety_interp", wam_topics)

        stub_hot = build_paper_stub(
            {
                "id": "p1",
                "date": "2026-12-08",
                "title": "AnyFlow 2.0: Video Diffusion Distillation with Distributional Trajectory",
                "tldr": "文生视频扩散蒸馏框架",
                "authors": ["A", "PI Lab"],
                "categories": ["cs.CV"],
                "links": {"code_repos": ["https://github.com/NVlabs/anyflow"]},
                "heat": {"score": 80.0, "stars": 500, "hf_upvotes": 40, "hf_asset_likes": 0},
            },
            gh_metrics={"nvlabs/anyflow": {"owner_type": "Organization", "owner_login": "NVlabs", "owner_bio": "NVIDIA Research"}},
        )
        stub_cold = build_paper_stub(
            {
                "id": "p2",
                "date": "2026-12-08",
                "title": "Pathology Histopathology Concept Prediction",
                "tldr": "病理图像概念预测",
                "authors": ["B", "PI Lab"],
                "categories": ["cs.CV"],
                "links": {"code_repos": ["https://github.com/NVlabs/histo"]},
                "heat": {"score": 2.0, "stars": 5, "hf_upvotes": 0, "hf_asset_likes": 0},
            },
            gh_metrics={"nvlabs/histo": {"owner_type": "Organization", "owner_login": "NVlabs"}},
        )
        leaders = aggregate_leaders({"dates": {"2026-12-08": {"frozen": False, "papers": [stub_hot, stub_cold]}}}, today_iso="2026-12-08")
        org = leaders["orgs"][0]
        self.assertEqual(org["subtitle"], "NVIDIA Research")
        # Hot paper topics (generative_media / ml_systems) should outrank cold ai4science paper
        self.assertNotEqual(org["topics"][0], "ai4science")
        self.assertTrue(any(t in org["topics"][:2] for t in ("generative_media", "ml_systems")))
        # Unsupervised TF-IDF keywords should surface emerging title phrases without preset buzzwords
        self.assertTrue(any("Diffusion" in kw or "Trajectory" in kw for kw in org["keywords"]))

    def test_llm_topics_preferred_with_regex_fallback_and_source_preserved(self):
        # 1. Valid LLM topics take priority and are marked "llm"
        topics_llm, src_llm = resolve_paper_topics(
            ["embodied_world", "vision_3d"],
            "Can LLMs Solve Everything?",
            "大语言模型综述",
        )
        self.assertEqual(topics_llm, ["embodied_world", "vision_3d"])
        self.assertEqual(src_llm, "llm")

        # 2. Absent / invalid LLM topics fall back to regex and are marked "rule"
        topics_rule, src_rule = resolve_paper_topics(
            ["bogus_tag"],
            "StereoViT: Stereo Vision Transformer for Robust Robot Manipulation",
            "双目视觉机器人操控",
        )
        self.assertEqual(src_rule, "rule")
        self.assertIn("embodied_world", topics_rule)

        # 3. Frozen LLM-tagged papers are NOT overwritten by regex even when topics_hash changes
        stub_llm = build_paper_stub(
            {
                "id": "p_llm",
                "date": "2026-12-08",
                "title": "Abstract Poetic Paper Name",
                "tldr": "一篇关于具身探索的文章",
                "ai_topics": ["embodied_world"],
                "authors": ["A", "PI One"],
                "categories": ["cs.CV"],
                "links": {"code_repos": ["https://github.com/NVlabs/p_llm"]},
                "heat": {"score": 70.0, "stars": 200, "hf_upvotes": 20, "hf_asset_likes": 0},
            }
        )
        stub_rule = build_paper_stub(
            {
                "id": "p_rule",
                "date": "2026-12-08",
                "title": "AnyFlow 2.0: Video Diffusion Distillation",
                "tldr": "视频扩散蒸馏",
                "authors": ["B", "PI Two"],
                "categories": ["cs.CV"],
                "links": {"code_repos": ["https://github.com/NVlabs/p_rule"]},
                "heat": {"score": 60.0, "stars": 150, "hf_upvotes": 15, "hf_asset_likes": 0},
            }
        )
        leaders = aggregate_leaders(
            {"topics_hash": "old_hash", "dates": {"2026-12-08": {"frozen": True, "papers": [stub_llm, stub_rule]}}},
            today_iso="2026-12-08",
        )
        self.assertEqual(leaders["papers"]["p_llm"]["topic_source"], "llm")
        self.assertEqual(leaders["papers"]["p_llm"]["topics"], ["embodied_world"])
        self.assertEqual(leaders["papers"]["p_rule"]["topic_source"], "rule")
        self.assertEqual(leaders["summary"]["llm_classified_papers"], 1)
        self.assertEqual(leaders["summary"]["rule_classified_papers"], 1)

    def test_all_time_archive_incremental_and_per_area_rankings(self):
        import json as _json

        venue, is_v, is_o = extract_venue_signal("Accepted to CVPR 2025 (Oral)")
        self.assertTrue(is_v and is_o)
        self.assertEqual(venue, "CVPR 2025 Oral")

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            data_dir.mkdir()
            # Historical day 1 (2025-05-10) with github.io lab + CVPR Oral
            (data_dir / "2025-05-10_AI_enhanced_Chinese.jsonl").write_text(
                _json.dumps(
                    {
                        "id": "2505.00001",
                        "title": "GeoSplat: 3D Gaussian Splatting Reconstruction",
                        "authors": ["Student A", "Prof ThreeD"],
                        "categories": ["cs.CV"],
                        "comment": "Accepted to CVPR 2025 Oral. Project: https://zju3dv.github.io/geosplat",
                        "summary": "3D reconstruction paper",
                        "AI": {"tldr": "三维重建方法", "topics": ["vision_3d"]},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            # Historical day 2 (2025-09-12) with same lab + world model paper
            (data_dir / "2025-09-12_AI_enhanced_Chinese.jsonl").write_text(
                _json.dumps(
                    {
                        "id": "2509.00002",
                        "title": "WorldNav: Interactive World Models for Robot Navigation",
                        "authors": ["Student B", "Prof ThreeD"],
                        "categories": ["cs.CV"],
                        "comment": "NeurIPS 2025. Code: https://github.com/zju3dv/worldnav",
                        "summary": "World model paper",
                        "AI": {"tldr": "世界模型机器人导航"},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            # First archive run: scans both historical dates ONCE
            archive1, stats1 = update_labs_archive(
                existing_archive={},
                data_dir=data_dir,
                heat_by_date_dir=None,
                active_dates={"2026-12-08"},
                today=dt.date(2026, 12, 8),
                load_jsonl_fn=load_jsonl_papers,
                load_json_fn=load_json_if_exists,
            )
            self.assertEqual(stats1["newly_archived_dates"], 2)
            self.assertEqual(stats1["reused_dates"], 0)
            self.assertEqual(archive1["total_papers"], 2)

            # Second archive run: 0 historical dates re-parsed!
            archive2, stats2 = update_labs_archive(
                existing_archive=archive1,
                data_dir=data_dir,
                heat_by_date_dir=None,
                active_dates={"2026-12-08"},
                today=dt.date(2026, 12, 8),
                load_jsonl_fn=load_jsonl_papers,
                load_json_fn=load_json_if_exists,
            )
            self.assertEqual(stats2["newly_archived_dates"], 0)
            self.assertEqual(stats2["reused_dates"], 2)

            # Overlay active 14d paper and verify All-Time + Per-Area leaderboards + homepage extraction
            active_paper = {
                "id": "2612.00003",
                "date": "2026-12-08",
                "title": "Fast3D: Real-Time 3D Mesh Generation",
                "authors": ["Student C", "Prof ThreeD"],
                "categories": ["cs.CV"],
                "comment": "https://github.com/zju3dv/fast3d",
                "summary": "",
                "tldr": "快速 3D 网格生成",
                "ai_topics": ["vision_3d"],
                "links": {"code_repos": ["https://github.com/zju3dv/fast3d"]},
                "heat": {
                    "score": 55.0,
                    "velocity": 12.5,
                    "stars": 300,
                    "forks": 42,
                    "hf_upvotes": 20,
                    "hf_asset_likes": 5,
                    "hf_daily": True,
                },
            }
            leaders = build_leaders_payload(
                archive=archive2,
                active_window_papers=[active_paper],
                registry_entries={},
                active_dates={"2026-12-08"},
                today_iso="2026-12-08",
            )
            self.assertEqual(leaders["summary"]["indexed_dates"], 3)
            self.assertEqual(leaders["summary"]["indexed_papers"], 3)
            self.assertEqual(leaders["date_range"], ["2025-05-10", "2026-12-08"])
            top_org = leaders["orgs"][0]
            self.assertEqual(top_org["slug"], "zju3dv")
            self.assertEqual(top_org["paper_count"], 3)
            self.assertEqual(top_org["venue_count"], 2)
            self.assertEqual(top_org["oral_count"], 1)
            self.assertEqual(top_org["homepage"], "https://zju3dv.github.io")
            # Extended Trending metrics & fused 0-100 Influence breakdown
            self.assertEqual(top_org["total_forks"], 42)
            self.assertEqual(top_org["hf_daily_count"], 1)
            self.assertEqual(top_org["peak_heat"], 55.0)
            self.assertEqual(top_org["velocity_sum"], 12.5)
            self.assertGreater(top_org["lead_score"], 0.0)
            self.assertLessEqual(top_org["lead_score"], 100.0)
            bd = top_org["score_breakdown"]
            self.assertIn("academic", bd)
            self.assertIn("community", bd)
            self.assertIn("momentum", bd)
            self.assertGreater(bd["academic"], 0.0)
            self.assertGreater(bd["community"], 0.0)
            self.assertGreater(bd["momentum"], 0.0)
            # Per-Area leaderboard for vision_3d has 2 papers, embodied_world has 1 paper
            self.assertEqual(leaders["by_area"]["vision_3d"]["orgs"][0]["paper_count"], 2)
            self.assertEqual(leaders["by_area"]["embodied_world"]["orgs"][0]["paper_count"], 1)

            # Verify lean static sharding splits overview, badges, and per-area files cleanly
            overview, badges, shards = split_leaders_shards(leaders)
            self.assertTrue(overview["sharded"])
            self.assertNotIn("by_area", overview)
            self.assertEqual(overview["area_counts"]["vision_3d"], 2)
            self.assertIn("zju3dv", badges["featured_orgs"])
            self.assertIn("vision_3d", shards)
            self.assertEqual(shards["vision_3d"]["orgs"][0]["slug"], "zju3dv")
            self.assertTrue(all(pid in shards["vision_3d"]["papers"] for pid in shards["vision_3d"]["orgs"][0]["paper_ids"]))


if __name__ == "__main__":
    unittest.main()
