"""Concurrent Hugging Face & GitHub (GraphQL batch + REST fallback) fetchers."""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .extract_links import USER_AGENT

VALID_GH_PART_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")


def _http_request_json(
    url: str,
    *,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    body: Optional[bytes] = None,
    timeout: int = 12,
) -> Tuple[int, Any, Dict[str, str]]:
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            status = getattr(resp, "status", 200)
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            raw = resp.read(6 * 1024 * 1024)
            return status, json.loads(raw.decode("utf-8", errors="replace")), resp_headers
    except urllib.error.HTTPError as e:
        resp_headers = {k.lower(): v for k, v in e.headers.items()} if e.headers else {}
        return e.code, None, resp_headers
    except Exception:
        return -1, None, {}


def _hf_headers() -> Dict[str, str]:
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


def fetch_hf_daily_papers(dates: List[str], max_workers: int = 6) -> Dict[str, Dict[str, Any]]:
    """Reverse-discover Hugging Face Daily Papers across given YYYY-MM-DD dates."""
    headers = _hf_headers()
    found: Dict[str, Dict[str, Any]] = {}

    def _fetch_one(dt: str) -> Tuple[str, List[Dict[str, Any]]]:
        status, data, _ = _http_request_json(
            f"https://huggingface.co/api/daily_papers?date={dt}",
            headers=headers,
            timeout=12,
        )
        if status == 200 and isinstance(data, list):
            return dt, data
        return dt, []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        for dt, entries in executor.map(_fetch_one, dates):
            for entry in entries:
                paper = entry.get("paper") or {}
                pid = paper.get("id")
                if not pid:
                    continue
                upvotes = int(paper.get("upvotes") or 0)
                num_comments = int(entry.get("numComments") or 0)
                org_obj = entry.get("organization") or paper.get("organization") or {}
                hf_org = None
                if isinstance(org_obj, dict) and org_obj.get("name"):
                    hf_org = {
                        "name": str(org_obj.get("name")),
                        "fullname": str(org_obj.get("fullname") or org_obj.get("name")),
                    }
                prev = found.get(pid)
                if prev is None or upvotes >= prev["upvotes"]:
                    found[pid] = {
                        "daily": True,
                        "daily_date": dt,
                        "upvotes": upvotes,
                        "num_comments": num_comments,
                        "github_repo": paper.get("githubRepo") or entry.get("githubRepo"),
                        "github_stars": int(paper.get("githubStars") or entry.get("githubStars") or 0),
                        "project_page": paper.get("projectPage") or entry.get("projectPage"),
                        "organization": hf_org,
                    }
    return found


def fetch_hf_papers_batch(arxiv_ids: Iterable[str], max_workers: int = 6) -> Dict[str, Dict[str, Any]]:
    """Concurrently fetch individual HF paper pages (stops gracefully on HTTP 429)."""
    headers = _hf_headers()
    unique_ids = list(dict.fromkeys(arxiv_ids))
    results: Dict[str, Dict[str, Any]] = {}
    rate_limited = False

    def _fetch_one(pid: str) -> Tuple[str, int, Optional[Dict[str, Any]]]:
        status, data, _ = _http_request_json(
            f"https://huggingface.co/api/papers/{pid}",
            headers=headers,
            timeout=8,
        )
        if status == 200 and isinstance(data, dict):
            disc = data.get("discussion")
            comments = len(disc) if isinstance(disc, list) else int(data.get("numComments") or 0)
            org_obj = data.get("organization") or {}
            hf_org = None
            if isinstance(org_obj, dict) and org_obj.get("name"):
                hf_org = {
                    "name": str(org_obj.get("name")),
                    "fullname": str(org_obj.get("fullname") or org_obj.get("name")),
                }
            return pid, status, {
                "daily": False,
                "upvotes": int(data.get("upvotes") or 0),
                "num_comments": comments,
                "github_repo": data.get("githubRepo"),
                "github_stars": int(data.get("githubStars") or 0),
                "project_page": data.get("projectPage"),
                "organization": hf_org,
            }
        return pid, status, None

    chunk_size = max(1, max_workers * 2)
    for start in range(0, len(unique_ids), chunk_size):
        if rate_limited:
            break
        chunk = unique_ids[start : start + chunk_size]
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            for pid, status, detail in executor.map(_fetch_one, chunk):
                if status == 429:
                    rate_limited = True
                elif detail is not None:
                    results[pid] = detail
    return results


def fetch_hf_assets_batch(assets: Iterable[Dict[str, str]], max_workers: int = 5) -> Dict[str, Dict[str, Any]]:
    """Concurrently fetch HF Model / Dataset / Space / Collection metrics with 429 retry."""
    headers = _hf_headers()
    dedup: Dict[str, Dict[str, str]] = {}
    for a in assets:
        atype = a.get("type", "")
        aid = a.get("id", "")
        if atype in ("model", "dataset", "space", "collection") and aid:
            dedup.setdefault(f"{atype}:{aid.lower()}", {"type": atype, "id": aid})

    results: Dict[str, Dict[str, Any]] = {}
    items = list(dedup.items())
    rate_limited = False

    def _fetch_one(item: Tuple[str, Dict[str, str]]) -> Tuple[str, Dict[str, Any]]:
        key, a = item
        atype, aid = a["type"], a["id"]
        if atype == "model":
            url = f"https://huggingface.co/api/models/{aid}"
        elif atype == "dataset":
            url = f"https://huggingface.co/api/datasets/{aid}"
        elif atype == "space":
            url = f"https://huggingface.co/api/spaces/{aid}"
        else:
            url = f"https://huggingface.co/api/collections/{aid}"

        status, data, _ = _http_request_json(url, headers=headers, timeout=8)
        if status == 429:
            time.sleep(1.0)
            status, data, _ = _http_request_json(url, headers=headers, timeout=8)
        if status == 200 and isinstance(data, dict):
            if atype == "collection":
                return key, {
                    "status": 200,
                    "likes": int(data.get("upvotes") or 0),
                    "downloads": 0,
                    "items_count": len(data.get("items") or []),
                }
            return key, {
                "status": 200,
                "likes": int(data.get("likes") or 0),
                "downloads": int(data.get("downloads") or data.get("downloadsAllTime") or 0),
            }
        return key, {"status": status, "likes": 0, "downloads": 0}

    chunk_size = max(1, max_workers * 2)
    for start in range(0, len(items), chunk_size):
        if rate_limited:
            break
        chunk = items[start : start + chunk_size]
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            for key, metric in executor.map(_fetch_one, chunk):
                results[key] = metric
                if metric.get("status") == 429:
                    rate_limited = True
    return results


def build_github_graphql_query(repos: List[Tuple[str, str]]) -> str:
    """Build a single batched GraphQL query for up to ~50 repositories (includes owner org metadata)."""
    lines = ["query {"]
    for idx, (owner, name) in enumerate(repos):
        lines.append(
            f'  r{idx}: repository(owner: "{owner}", name: "{name}") {{ '
            "stargazerCount forkCount pushedAt isArchived isEmpty diskUsage "
            "primaryLanguage { name } "
            "owner { __typename login ... on Organization { name description } } }"
        )
    lines.append("}")
    return "\n".join(lines)


def fetch_github_repos_graphql(
    full_names: List[str],
    token: str,
    batch_size: int = 50,
) -> Dict[str, Dict[str, Any]]:
    """Batch-fetch GitHub repository stats via GraphQL API (50 repos / request)."""
    results: Dict[str, Dict[str, Any]] = {}
    valid_pairs: List[Tuple[str, str, str]] = []  # (key_lower, owner, repo)
    seen: Set[str] = set()
    for fn in full_names:
        parts = fn.split("/")
        if len(parts) != 2:
            continue
        owner, repo = parts
        key = fn.lower()
        if key in seen:
            continue
        if not VALID_GH_PART_RE.match(owner) or not VALID_GH_PART_RE.match(repo):
            continue
        seen.add(key)
        valid_pairs.append((key, owner, repo))

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    for start in range(0, len(valid_pairs), batch_size):
        chunk = valid_pairs[start : start + batch_size]
        query = build_github_graphql_query([(o, r) for _, o, r in chunk])
        payload = json.dumps({"query": query}).encode("utf-8")
        status, data, _ = _http_request_json(
            "https://api.github.com/graphql",
            method="POST",
            headers=headers,
            body=payload,
            timeout=15,
        )
        if status != 200 or not isinstance(data, dict) or not isinstance(data.get("data"), dict):
            # Mark chunk for fallback or error
            for key, _, _ in chunk:
                results[key] = {"status": status, "stars": 0, "forks": 0, "is_empty": True}
            continue

        gql_data = data["data"]
        for idx, (key, _, _) in enumerate(chunk):
            node = gql_data.get(f"r{idx}")
            if not isinstance(node, dict):
                results[key] = {"status": 404, "stars": 0, "forks": 0, "is_empty": True}
                continue
            primary_lang = (node.get("primaryLanguage") or {}).get("name")
            disk_kb = int(node.get("diskUsage") or 0)
            owner_node = node.get("owner") or {}
            results[key] = {
                "status": 200,
                "stars": int(node.get("stargazerCount") or 0),
                "forks": int(node.get("forkCount") or 0),
                "pushed_at": (node.get("pushedAt") or "")[:10],
                "archived": bool(node.get("isArchived")),
                "is_empty": bool(node.get("isEmpty")) or disk_kb <= 2,
                "size_kb": disk_kb,
                "language": primary_lang,
                "owner_login": owner_node.get("login") or "",
                "owner_type": owner_node.get("__typename") or "",
                "owner_name": owner_node.get("name") or "",
                "owner_bio": (owner_node.get("description") or "").strip()[:140],
            }
    return results


def fetch_github_repos_rest(
    full_names: List[str],
    token: Optional[str] = None,
    max_requests: Optional[int] = None,
    max_workers: int = 8,
) -> Dict[str, Dict[str, Any]]:
    """Fallback REST API fetcher (respects unauthenticated rate limits gracefully)."""
    unique: List[str] = []
    seen: Set[str] = set()
    for fn in full_names:
        key = fn.lower()
        if key not in seen and "/" in fn:
            seen.add(key)
            unique.append(fn)

    if max_requests is not None:
        unique = unique[:max_requests]

    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    results: Dict[str, Dict[str, Any]] = {}
    rate_limited = False

    def _fetch_one(fn: str) -> Tuple[str, Dict[str, Any], int]:
        key = fn.lower()
        status, data, resp_h = _http_request_json(
            f"https://api.github.com/repos/{fn}",
            headers=headers,
            timeout=8,
        )
        rem = int(resp_h.get("x-ratelimit-remaining", "999") or "999")
        if status == 200 and isinstance(data, dict):
            size_kb = int(data.get("size") or 0)
            owner_obj = data.get("owner") or {}
            return key, {
                "status": 200,
                "stars": int(data.get("stargazers_count") or 0),
                "forks": int(data.get("forks_count") or 0),
                "pushed_at": (data.get("pushed_at") or "")[:10],
                "archived": bool(data.get("archived")),
                "is_empty": size_kb <= 2,
                "size_kb": size_kb,
                "language": data.get("language"),
                "owner_login": owner_obj.get("login") or "",
                "owner_type": owner_obj.get("type") or "",
                "owner_name": "",
            }, rem
        return key, {"status": status, "stars": 0, "forks": 0, "is_empty": True}, rem

    # Without token, limit concurrency to avoid bursting secondary rate limits
    workers = max_workers if token else min(4, max_workers)
    for start in range(0, len(unique), workers * 2):
        if rate_limited:
            break
        batch = unique[start : start + workers * 2]
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            for key, metric, rem in executor.map(_fetch_one, batch):
                results[key] = metric
                if rem <= 2 or metric["status"] == 403:
                    rate_limited = True
    return results


def fetch_github_repos(
    full_names: List[str],
    *,
    token: Optional[str] = None,
    max_unauth_rest: int = 50,
) -> Tuple[Dict[str, Dict[str, Any]], str]:
    """Fetch GitHub repo stats using GraphQL batch if token exists, else REST fallback."""
    tok = token or os.environ.get("TOKEN_GITHUB") or os.environ.get("GITHUB_TOKEN")
    if tok:
        return fetch_github_repos_graphql(full_names, tok), "graphql_batch"
    return fetch_github_repos_rest(full_names, token=None, max_requests=max_unauth_rest), "rest_unauth"
