"""Programmatic link extraction and Project Page crawling (0 LLM tokens).

Extracts and classifies GitHub repositories, Hugging Face assets, and Project Pages
from arXiv paper `summary` and `comment` fields, then crawls Project Pages to recover
nested code repositories and HF links while filtering out template/footer noise.
"""

from __future__ import annotations

import concurrent.futures
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Set, Tuple

LINK_EXTRACTOR_VERSION = 3

URL_RE = re.compile(r"https?://[^\s\)\]\}\>,;\"'<>]+")

NON_PROJECT_PAGE_DOMAINS: Set[str] = {
    "arxiv.org",
    "doi.org",
    "dx.doi.org",
    "zenodo.org",
    "osf.io",
    "figshare.com",
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "twitter.com",
    "x.com",
    "bsky.app",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "reddit.com",
    "openreview.net",
    "aclanthology.org",
    "proceedings.mlr.press",
    "proceedings.neurips.cc",
    "openaccess.thecvf.com",
    "ieeexplore.ieee.org",
    "dl.acm.org",
    "link.springer.com",
    "sciencedirect.com",
    "nature.com",
    "science.org",
    "creativecommons.org",
    "orcid.org",
    "scholar.google.com",
    "semanticscholar.org",
    "colab.research.google.com",
    "drive.google.com",
    "dropbox.com",
    "pypi.org",
    "npmjs.com",
    "wandb.ai",
    "discord.gg",
    "discord.com",
    "slack.com",
    "medium.com",
    "zhihu.com",
    "zhuanlan.zhihu.com",
    "mp.weixin.qq.com",
    "bilibili.com",
}

TEMPLATE_GITHUB_REPOS: Set[str] = {
    "nerfies/nerfies.github.io",
    "eliahuhorwitz/academic-project-page-template",
    "keunhong/keunhong.github.io",
    "academicpages/academicpages.github.io",
    "alshedivat/al-folio",
    "mmistakes/minimal-mistakes",
    "jonbarron/jonbarron_website",
    "jonbarron/website",
    "pages-themes/cayman",
    "pages-themes/minimal",
    "twbs/bootstrap",
    "jgthms/bulma",
    "fortawesome/font-awesome",
    "jpswalsh/academicons",
    "mathjax/mathjax",
    "katex/katex",
    "jquery/jquery",
    "mrdoob/three.js",
    "d3/d3",
    "plotly/plotly.js",
    "google/model-viewer",
    "yashbhalgat/nerf-template",
    "romanz/academic-project-page-template",
    "vinthony/project-page-template",
}

PLACEHOLDER_TOKENS: Set[str] = {
    "anonymous",
    "placeholder",
    "coming-soon",
    "coming_soon",
    "your-repo",
    "your_repo",
    "username",
    "reponame",
    "tbd",
    "todo",
}

GITHUB_RESERVED_FIRST: Set[str] = {
    "features", "enterprise", "topics", "collections", "trending", "events",
    "sponsors", "about", "pricing", "login", "signup", "join", "settings",
    "notifications", "explore", "marketplace", "issues", "pulls", "orgs",
    "users", "search", "security", "site", "contact", "blog", "readme",
    "customer-stories", "solutions", "team", "edu", "education",
}

HF_RESERVED_FIRST: Set[str] = {
    "datasets", "spaces", "papers", "collections", "models", "docs", "blog",
    "organizations", "posts", "tasks", "settings", "join", "login", "pricing",
    "enterprise", "inference-endpoints", "chat", "evaluate", "learn", "course",
    "brand", "terms-of-service", "privacy", "security", "support", "new",
    "new-dataset", "new-space",
}

TEMPLATE_HF_ASSETS: Set[str] = {
    "tfrere/research-article-template-editor",
}

FOOTER_TEMPLATE_HINTS: Tuple[str, ...] = (
    "template", "borrowed", "website source", "source code of this website",
    "this website", "creative commons", "cc-by", "license", "nerfies",
    "page template", "adapted from", "built with", "powered by",
)

THIRD_PARTY_LINK_HINTS: Tuple[str, ...] = (
    "original benchmark", "original repo", "original repository", "original code",
    "original codebase", "original paper", "original model", "original implementation",
    "baseline", "prior work", "previous work", "borrowed from", "adapted from",
)

CODE_TEXT_HINTS: Tuple[str, ...] = (
    "code", "github", "repo", "repository", "implementation", "source", "official",
)

HF_TEXT_HINTS: Tuple[str, ...] = (
    "hugging face", "huggingface", "model", "models", "dataset", "datasets",
    "weights", "checkpoint", "checkpoints", "demo", "space", "collection", "hf",
    "data", "weights",
)

GENERIC_IDENTITY_TOKENS: Set[str] = {
    "github", "gitlab", "huggingface", "arxiv", "project", "page", "pages", "site",
    "website", "homepage", "paper", "papers", "code", "repo", "demo", "data",
    "dataset", "datasets", "model", "models", "space", "spaces", "benchmark",
    "bench", "eval", "evaluation", "video", "image", "images", "audio", "text",
    "world", "state", "states", "agent", "agents", "multi", "modal", "multimodal",
    "vision", "visual", "language", "llm", "llms", "vlm", "vlms", "neural", "deep",
    "learning", "training", "generation", "reasoning", "planning", "robot", "robotics",
    "open", "fast", "real", "time", "scalable", "efficient", "unified", "toward",
    "towards", "via", "for", "with", "from", "and", "the", "that", "this", "when",
    "how", "why", "can", "into", "over", "under", "using", "based", "large", "scale",
    "high", "low", "new", "web", "app", "org", "com", "net", "edu", "html", "index",
    "research", "lab", "labs", "group", "team", "official", "release", "releases",
    "main", "master", "blob", "tree", "src", "docs", "doc",
}

PAGE_REPO_NAME_HINTS: Tuple[str, ...] = (
    ".github.io", "-page", "_page", "-website", "_website", "-homepage",
    "_homepage", "project-page", "project_page", "projectpage",
)

VENUE_HIGHLIGHT_RE = re.compile(
    r"\b(oral|spotlight|highlight|best paper|outstanding paper|award|"
    r"cvpr|iccv|eccv|neurips|iclr|icml|acl|emnlp|aaai|siggraph|nature|science)\b",
    re.IGNORECASE,
)

USER_AGENT = (
    "Mozilla/5.0 (compatible; DailyArxivHeatTracker/1.0; "
    "+https://github.com/dw-dengwei/daily-arXiv-ai-enhanced)"
)


def clean_url(raw: str) -> str:
    url = raw.strip()
    while url and url[-1] in ".,;:!?)]}'\"\\>":
        if url[-1] == ")" and url.count("(") >= url.count(")"):
            break
        url = url[:-1]
    return url


def is_placeholder_identifier(ident: str) -> bool:
    parts = [p.lower() for p in re.split(r"[/\-_.]", ident) if p]
    if not parts:
        return True
    if any(tok in PLACEHOLDER_TOKENS for tok in ident.lower().split("/")):
        return True
    if ident.lower() in ("neurips-subm/anonymous", "anonymous/anonymous"):
        return True
    return False


def parse_github_url(url: str) -> Optional[Dict[str, str]]:
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host != "github.com":
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if not parts:
        return None
    owner = parts[0]
    if owner.lower() in GITHUB_RESERVED_FIRST:
        return None
    if len(parts) == 1:
        if not re.match(r"^[A-Za-z0-9_.\-]+$", owner):
            return None
        return {"type": "org", "owner": owner, "url": f"https://github.com/{owner}"}
    repo = parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not re.match(r"^[A-Za-z0-9_.\-]+$", owner) or not re.match(r"^[A-Za-z0-9_.\-]+$", repo):
        return None
    full_name = f"{owner}/{repo}"
    if is_placeholder_identifier(full_name):
        return None
    is_page_like = any(h in repo.lower() for h in PAGE_REPO_NAME_HINTS)
    return {
        "type": "project_page_repo" if is_page_like else "code_repo",
        "owner": owner,
        "repo": repo,
        "full_name": full_name,
        "url": f"https://github.com/{full_name}",
    }


def parse_hf_url(url: str) -> Optional[Dict[str, str]]:
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in ("huggingface.co", "hf.co"):
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if not parts:
        return None
    first = parts[0].lower()
    if first == "papers" and len(parts) >= 2:
        pid = parts[1]
        if not re.match(r"^\d{4}\.\d{4,5}(v\d+)?$", pid):
            return None
        pid_clean = re.sub(r"v\d+$", "", pid)
        return {"type": "paper", "id": pid_clean, "url": f"https://huggingface.co/papers/{pid_clean}"}
    if first == "datasets" and len(parts) >= 3:
        ds_id = f"{parts[1]}/{parts[2]}"
        if is_placeholder_identifier(ds_id):
            return None
        return {"type": "dataset", "id": ds_id, "url": f"https://huggingface.co/datasets/{ds_id}"}
    if first == "datasets" and len(parts) == 2:
        ds_id = parts[1]
        if is_placeholder_identifier(ds_id):
            return None
        return {"type": "dataset", "id": ds_id, "url": f"https://huggingface.co/datasets/{ds_id}"}
    if first == "spaces" and len(parts) >= 3:
        sp_id = f"{parts[1]}/{parts[2]}"
        if is_placeholder_identifier(sp_id):
            return None
        return {"type": "space", "id": sp_id, "url": f"https://huggingface.co/spaces/{sp_id}"}
    if first == "collections" and len(parts) >= 3:
        col_id = f"{parts[1]}/{parts[2]}"
        if is_placeholder_identifier(col_id):
            return None
        return {"type": "collection", "id": col_id, "url": f"https://huggingface.co/collections/{col_id}"}
    if first in HF_RESERVED_FIRST:
        return None
    if len(parts) >= 2:
        model_id = f"{parts[0]}/{parts[1]}"
        if is_placeholder_identifier(model_id):
            return None
        return {"type": "model", "id": model_id, "url": f"https://huggingface.co/{model_id}"}
    if len(parts) == 1:
        org_id = parts[0]
        if is_placeholder_identifier(org_id):
            return None
        return {"type": "org", "id": org_id, "url": f"https://huggingface.co/{org_id}"}
    return None


def is_project_page_candidate(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if not host or host in ("github.com", "huggingface.co", "hf.co"):
        return False
    for dom in NON_PROJECT_PAGE_DOMAINS:
        if host == dom or host.endswith("." + dom):
            return False
    lower_path = parsed.path.lower()
    if any(
        lower_path.endswith(ext)
        for ext in (".pdf", ".zip", ".tar.gz", ".tgz", ".mp4", ".mov", ".png", ".jpg", ".jpeg", ".gif", ".bib")
    ):
        return False
    return True


class ProjectPageParser(HTMLParser):
    """Lightweight HTML parser extracting links with structural zone context."""

    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links: List[Dict[str, Any]] = []
        self._stack: List[Tuple[str, bool, bool, bool]] = []
        self._footer_depth = 0
        self._hero_depth = 0
        self._links_zone_depth = 0
        self._cur_a: Optional[Dict[str, Any]] = None
        self._link_idx = 0

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        cls_id = f"{attr_map.get('class', '')} {attr_map.get('id', '')}".lower()

        is_footer = tag in ("footer", "aside") or any(
            k in cls_id
            for k in (
                "footer",
                "acknowledg",
                "bibtex",
                "citation",
                "credit",
                "template-credit",
                "sidenote",
                "footnote",
                "reference",
                "related-work",
                "related_work",
                "baseline",
            )
        )
        is_hero_zone = tag == "header" or any(
            k in cls_id
            for k in (
                "publication-links",
                "link-block",
                "hero",
                "project-links",
                "paper-links",
                "title-links",
                "author-links",
            )
        )
        is_links_zone = is_hero_zone or any(
            k in cls_id
            for k in (
                "buttons",
                "btn",
                "badge",
                "cta",
            )
        )
        if is_footer:
            self._footer_depth += 1
        if is_hero_zone:
            self._hero_depth += 1
        if is_links_zone:
            self._links_zone_depth += 1
        self._stack.append((tag, is_footer, is_hero_zone, is_links_zone))

        if tag == "a":
            href = (attr_map.get("href") or "").strip()
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                abs_url = urllib.parse.urljoin(self.base_url, href)
                self._link_idx += 1
                a_cls = attr_map.get("class", "").lower()
                a_cls_tokens = set(re.split(r"[\s]+", a_cls))
                in_btn = (
                    any(k in a_cls for k in ("button", "btn", "badge", "pill", "cta"))
                    or "pb" in a_cls_tokens
                )
                self._cur_a = {
                    "url": clean_url(abs_url),
                    "text_parts": [],
                    "title": attr_map.get("title", ""),
                    "aria": attr_map.get("aria-label", ""),
                    "icon_hints": [],
                    "in_footer": self._footer_depth > 0,
                    "in_hero_zone": self._hero_depth > 0,
                    "in_links_zone": self._links_zone_depth > 0 or in_btn,
                    "order": self._link_idx,
                }
        elif self._cur_a is not None:
            if tag in ("i", "span", "svg"):
                c = attr_map.get("class", "")
                if c:
                    self._cur_a["icon_hints"].append(c)
            elif tag == "img":
                alt = attr_map.get("alt", "")
                src = attr_map.get("src", "")
                if alt or src:
                    self._cur_a["icon_hints"].append(f"{alt} {src}")

    def handle_data(self, data: str) -> None:
        if self._cur_a is not None:
            txt = data.strip()
            if txt:
                self._cur_a["text_parts"].append(txt)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "a" and self._cur_a is not None:
            a = self._cur_a
            a["text"] = " ".join(a["text_parts"]).strip()
            del a["text_parts"]
            self.links.append(a)
            self._cur_a = None
        for i in range(len(self._stack) - 1, -1, -1):
            st_tag = self._stack[i][0]
            if st_tag == tag:
                for _, f_flag, h_flag, lz_flag in self._stack[i:]:
                    if f_flag:
                        self._footer_depth = max(0, self._footer_depth - 1)
                    if h_flag:
                        self._hero_depth = max(0, self._hero_depth - 1)
                    if lz_flag:
                        self._links_zone_depth = max(0, self._links_zone_depth - 1)
                del self._stack[i:]
                break


def _http_fetch_html(url: str, timeout: int = 8, max_bytes: int = 512 * 1024) -> Tuple[int, str, str, bytes]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
    )
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            status = getattr(resp, "status", 200)
            final_url = resp.geturl()
            ctype = resp.headers.get("Content-Type", "")
            data = resp.read(max_bytes)
            return status, final_url, ctype, data
    except urllib.error.HTTPError as e:
        return e.code, url, "", b""
    except Exception as e:
        return -1, url, str(e), b""


def _extract_identity_tokens(*texts: str) -> Set[str]:
    """Extract distinctive alphanumeric tokens (>= 3 chars) identifying a paper/project."""
    tokens: Set[str] = set()
    for txt in texts:
        if not txt:
            continue
        for tok in re.findall(r"[A-Za-z0-9]{3,}", txt.lower()):
            if tok.isdigit() or tok in GENERIC_IDENTITY_TOKENS:
                continue
            tokens.add(tok)
    return tokens


def _identifier_matches_identity(
    ident: str,
    *,
    pp_gh_owner: Optional[str],
    identity_tokens: Set[str],
) -> bool:
    """Return True if a GitHub `owner/repo` or HF `ns/name` plausibly belongs to this paper."""
    low = ident.lower()
    parts = low.split("/", 1)
    owner = parts[0] if parts else ""
    name = parts[1] if len(parts) > 1 else ""
    if pp_gh_owner and owner == pp_gh_owner:
        return True
    if not identity_tokens:
        return False
    name_tokens = _extract_identity_tokens(name, owner)
    if name_tokens & identity_tokens:
        return True
    # Substring match for compact acronyms / compound names (e.g. "videocos" in "videocos-code")
    compact_name = re.sub(r"[^a-z0-9]", "", name)
    for tok in identity_tokens:
        if len(tok) >= 4 and tok in compact_name:
            return True
    return False


def parse_project_page_html(
    html_text: str,
    final_url: str,
    source_url: Optional[str] = None,
    paper_title: str = "",
) -> Dict[str, Any]:
    """Pure HTML parsing & classification logic (unit-testable without network)."""
    source_url = source_url or final_url
    result: Dict[str, Any] = {
        "source_url": source_url,
        "final_url": final_url,
        "github_code_repos": [],
        "github_page_repos": [],
        "github_orgs": [],
        "hf_assets": [],
        "ignored_links": [],
    }
    parser = ProjectPageParser(final_url)
    parser.feed(html_text)

    pp_parsed = urllib.parse.urlparse(final_url)
    pp_host = pp_parsed.netloc.lower()
    pp_gh_owner = pp_host.split(".github.io")[0] if pp_host.endswith(".github.io") else None
    pp_subpath = [p for p in pp_parsed.path.split("/") if p]
    pp_subrepo = pp_subpath[0].lower() if (pp_gh_owner and pp_subpath) else None
    pp_host_root = pp_host.split(".")[0] if pp_host else ""
    # Lead phrase before ":" in title is almost always the method/system acronym (e.g. "VideoCoS", "Nanolize")
    title_lead = paper_title.split(":", 1)[0] if ":" in paper_title else paper_title[:48]
    identity_tokens = _extract_identity_tokens(
        pp_host_root,
        " ".join(pp_subpath[:2]),
        title_lead,
    )

    primary_code: List[Dict[str, Any]] = []
    secondary_code: List[Dict[str, Any]] = []
    primary_hf: List[Dict[str, Any]] = []
    secondary_hf: List[Dict[str, Any]] = []
    seen_gh: Set[str] = set()
    seen_hf: Set[str] = set()

    for a in parser.links:
        link_url = a["url"]
        a_text = (a.get("text") or "").strip()
        a_aria = (a.get("aria") or "").strip()
        icon_str = " ".join(a.get("icon_hints") or []).lower()
        # Use visible text + aria + icon hints (NOT `title="foo/bar on GitHub"`) for CTA detection
        visible_label = f"{a_text} {a_aria} {icon_str}".lower()
        full_label = f"{visible_label} {a.get('title', '')}".lower()
        in_footer = a["in_footer"]

        gh = parse_github_url(link_url)
        if gh:
            key = gh.get("full_name", gh["owner"]).lower()
            if gh["type"] != "org" and key in TEMPLATE_GITHUB_REPOS:
                result["ignored_links"].append({"url": gh["url"], "reason": "template_blacklist"})
                continue
            if in_footer and any(h in full_label for h in FOOTER_TEMPLATE_HINTS):
                result["ignored_links"].append({"url": gh["url"], "reason": "footer_template_hint"})
                continue
            if any(h in full_label for h in THIRD_PARTY_LINK_HINTS):
                result["ignored_links"].append({"url": gh["url"], "reason": "third_party_hint"})
                continue
            if in_footer and not (len(a_text) <= 40 and any(h in visible_label for h in CODE_TEXT_HINTS)):
                result["ignored_links"].append({"url": gh["url"], "reason": "in_footer_non_code"})
                continue
            if key in seen_gh:
                continue
            seen_gh.add(key)

            if gh["type"] == "org":
                if not in_footer and (a["in_hero_zone"] or (pp_gh_owner and gh["owner"].lower() == pp_gh_owner)):
                    result["github_orgs"].append({"url": gh["url"], "owner": gh["owner"]})
                continue

            is_same_as_gh_io_root = bool(pp_gh_owner and gh["repo"].lower() == f"{pp_gh_owner}.github.io")
            is_page_repo = (gh["type"] == "project_page_repo") or is_same_as_gh_io_root
            if pp_gh_owner and pp_subrepo and gh["owner"].lower() == pp_gh_owner and gh["repo"].lower() == pp_subrepo:
                if any(h in gh["repo"].lower() for h in ("-page", "_page", "website", "homepage")):
                    is_page_repo = True

            has_code_label = (
                (len(a_text) <= 40 and any(h in visible_label for h in CODE_TEXT_HINTS))
                or "fa-github" in icon_str
            )
            matches_id = _identifier_matches_identity(
                gh["full_name"], pp_gh_owner=pp_gh_owner, identity_tokens=identity_tokens
            )
            is_primary = bool(
                not in_footer
                and (has_code_label or a["in_hero_zone"] or (a["in_links_zone"] and matches_id))
            )

            entry = {
                "full_name": gh["full_name"],
                "url": gh["url"],
                "source": "project_page",
                "primary": is_primary,
            }
            if is_page_repo:
                result["github_page_repos"].append(entry)
            elif is_primary:
                primary_code.append(entry)
            else:
                secondary_code.append(entry)
            continue

        hf = parse_hf_url(link_url)
        if hf:
            key = f"{hf['type']}:{hf['id'].lower()}"
            if hf["id"].lower() in TEMPLATE_HF_ASSETS:
                result["ignored_links"].append({"url": hf["url"], "reason": "template_blacklist"})
                continue
            if in_footer:
                result["ignored_links"].append({"url": hf["url"], "reason": "in_footer_hf"})
                continue
            if any(h in full_label for h in FOOTER_TEMPLATE_HINTS):
                result["ignored_links"].append({"url": hf["url"], "reason": "footer_hint"})
                continue
            if any(h in full_label for h in THIRD_PARTY_LINK_HINTS):
                result["ignored_links"].append({"url": hf["url"], "reason": "third_party_hint"})
                continue
            if key in seen_hf:
                continue
            seen_hf.add(key)

            hf_ns = hf["id"].split("/")[0].lower() if "/" in hf["id"] else ""
            has_hf_label = (
                (len(a_text) <= 40 and any(h in visible_label for h in HF_TEXT_HINTS))
                or "huggingface" in icon_str
            )
            matches_hf_id = _identifier_matches_identity(
                hf["id"], pp_gh_owner=pp_gh_owner, identity_tokens=identity_tokens
            )
            is_primary_hf = bool(
                a["in_hero_zone"]
                or has_hf_label
                or (a["in_links_zone"] and matches_hf_id)
                or (pp_gh_owner and hf_ns == pp_gh_owner)
            )
            hf_entry = {
                "type": hf["type"],
                "id": hf["id"],
                "url": hf["url"],
                "source": "project_page",
                "primary": is_primary_hf,
            }
            if is_primary_hf:
                primary_hf.append(hf_entry)
            else:
                secondary_hf.append(hf_entry)

    # Prefer button-zone / CTA-labeled repos; never fall back to unrelated third-party body citations
    if primary_code:
        result["github_code_repos"] = primary_code[:4]
        for dropped in secondary_code:
            result["ignored_links"].append({"url": dropped["url"], "reason": "body_secondary_repo"})
    else:
        matched_sec = [
            r for r in secondary_code
            if _identifier_matches_identity(r["full_name"], pp_gh_owner=pp_gh_owner, identity_tokens=identity_tokens)
        ]
        result["github_code_repos"] = matched_sec[:2]
        for dropped in secondary_code:
            if dropped not in matched_sec[:2]:
                result["ignored_links"].append({"url": dropped["url"], "reason": "body_secondary_repo"})

    # Apply the same button-zone / ownership guard to Hugging Face assets (blocks third-party baselines/benchmarks)
    if primary_hf:
        result["hf_assets"] = [
            {k: v for k, v in h.items() if k != "primary"}
            for h in primary_hf[:4]
        ]
        for dropped in secondary_hf:
            result["ignored_links"].append({"url": dropped["url"], "reason": "body_secondary_hf"})
    else:
        matched_hf = [
            h for h in secondary_hf
            if h["type"] == "paper"
            or _identifier_matches_identity(h["id"], pp_gh_owner=pp_gh_owner, identity_tokens=identity_tokens)
        ]
        result["hf_assets"] = [
            {k: v for k, v in h.items() if k != "primary"}
            for h in matched_hf[:3]
        ]
        for dropped in secondary_hf:
            if dropped not in matched_hf[:3]:
                result["ignored_links"].append({"url": dropped["url"], "reason": "body_secondary_hf"})

    return result


def crawl_project_page(url: str, timeout: int = 8, paper_title: str = "") -> Dict[str, Any]:
    t0 = time.time()
    status, final_url, ctype, raw = _http_fetch_html(url, timeout=timeout)
    elapsed = round(time.time() - t0, 2)
    base = {
        "source_url": url,
        "final_url": final_url,
        "status": status,
        "elapsed_s": elapsed,
        "github_code_repos": [],
        "github_page_repos": [],
        "github_orgs": [],
        "hf_assets": [],
        "ignored_links": [],
        "error": None,
    }
    if status != 200:
        base["error"] = f"HTTP {status}"
        return base
    if ctype and "html" not in ctype.lower() and "text/plain" not in ctype.lower():
        base["error"] = f"Non-HTML: {ctype}"
        return base
    try:
        parsed = parse_project_page_html(
            raw.decode("utf-8", errors="replace"),
            final_url,
            source_url=url,
            paper_title=paper_title,
        )
        base.update(parsed)
    except Exception as e:
        base["error"] = f"Parse error: {e}"
    return base


def extract_paper_links(
    paper: Dict[str, Any],
    crawl_pages: bool = True,
    timeout: int = 8,
) -> Dict[str, Any]:
    """Extract and archive all relevant links for a single arXiv paper."""
    summary_urls = [clean_url(u) for u in URL_RE.findall(paper.get("summary") or "")]
    comment_urls = [clean_url(u) for u in URL_RE.findall(paper.get("comment") or "")]

    raw_urls: List[Tuple[str, str]] = []
    seen_raw: Set[str] = set()
    for src, urls in (("summary", summary_urls), ("comment", comment_urls)):
        for u in urls:
            if u not in seen_raw:
                seen_raw.add(u)
                raw_urls.append((src, u))

    code_repos: Dict[str, Dict[str, Any]] = {}
    page_repos: Dict[str, Dict[str, Any]] = {}
    gh_orgs: Dict[str, Dict[str, Any]] = {}
    hf_assets: Dict[str, Dict[str, Any]] = {}
    project_pages: List[str] = []

    for src, u in raw_urls:
        gh = parse_github_url(u)
        if gh:
            if gh["type"] == "org":
                gh_orgs.setdefault(gh["owner"].lower(), {"owner": gh["owner"], "url": gh["url"], "source": src})
            elif gh["full_name"].lower() in TEMPLATE_GITHUB_REPOS:
                continue
            elif gh["type"] == "project_page_repo":
                page_repos.setdefault(
                    gh["full_name"].lower(),
                    {"full_name": gh["full_name"], "url": gh["url"], "source": src},
                )
            else:
                code_repos.setdefault(
                    gh["full_name"].lower(),
                    {"full_name": gh["full_name"], "url": gh["url"], "source": src},
                )
            continue

        hf = parse_hf_url(u)
        if hf:
            hf_assets.setdefault(
                f"{hf['type']}:{hf['id'].lower()}",
                {"type": hf["type"], "id": hf["id"], "url": hf["url"], "source": src},
            )
            continue

        if is_project_page_candidate(u) and u not in project_pages:
            project_pages.append(u)

    if crawl_pages and project_pages:
        paper_title = paper.get("title") or ""
        for pp_url in project_pages[:2]:
            res = crawl_project_page(pp_url, timeout=timeout, paper_title=paper_title)
            for r in res["github_code_repos"]:
                code_repos.setdefault(
                    r["full_name"].lower(),
                    {"full_name": r["full_name"], "url": r["url"], "source": "project_page"},
                )
            for r in res["github_page_repos"]:
                page_repos.setdefault(
                    r["full_name"].lower(),
                    {"full_name": r["full_name"], "url": r["url"], "source": "project_page"},
                )
            for o in res["github_orgs"]:
                gh_orgs.setdefault(
                    o["owner"].lower(),
                    {"owner": o["owner"], "url": o["url"], "source": "project_page"},
                )
            for h in res["hf_assets"]:
                hf_assets.setdefault(
                    f"{h['type']}:{h['id'].lower()}",
                    {"type": h["type"], "id": h["id"], "url": h["url"], "source": "project_page"},
                )

    comment_text = paper.get("comment") or ""
    venue_hints = sorted({m.group(0) for m in VENUE_HIGHLIGHT_RE.finditer(comment_text)})

    has_non_paper_hf = any(a["type"] in ("model", "dataset", "space", "collection") for a in hf_assets.values())
    needs_pp_rescan = bool(project_pages and not code_repos and not has_non_paper_hf)

    return {
        "code_repos": list(code_repos.values()),
        "page_repos": list(page_repos.values()),
        "gh_orgs": list(gh_orgs.values()),
        "hf_assets": list(hf_assets.values()),
        "project_pages": project_pages[:3],
        "venue_hints": venue_hints,
        "needs_pp_rescan": needs_pp_rescan,
    }


def extract_links_batch(
    papers: List[Dict[str, Any]],
    max_workers: int = 16,
    crawl_pages: bool = True,
    timeout: int = 8,
) -> Dict[str, Dict[str, Any]]:
    """Concurrently extract links for a list of papers."""
    out: Dict[str, Dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        fut_to_id = {
            executor.submit(extract_paper_links, p, crawl_pages, timeout): p["id"]
            for p in papers
            if p.get("id")
        }
        for fut in concurrent.futures.as_completed(fut_to_id):
            pid = fut_to_id[fut]
            try:
                out[pid] = fut.result()
            except Exception:
                out[pid] = {
                    "code_repos": [],
                    "page_repos": [],
                    "gh_orgs": [],
                    "hf_assets": [],
                    "project_pages": [],
                    "venue_hints": [],
                    "needs_pp_rescan": False,
                }
    return out
