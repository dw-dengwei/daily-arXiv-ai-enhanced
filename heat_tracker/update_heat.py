#!/usr/bin/env python3
"""Rolling 14-day arXiv paper heat updater (decoupled from daily AI summarization).

Usage:
    python3 -m heat_tracker.update_heat --data-dir data --heat-dir heat --window-days 14
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .extract_links import (
    LINK_EXTRACTOR_VERSION,
    crawl_project_page,
    extract_links_batch,
    is_project_page_candidate,
    parse_github_url,
)
from .fetchers import (
    fetch_github_repos,
    fetch_hf_assets_batch,
    fetch_hf_daily_papers,
    fetch_hf_papers_batch,
)
from .labs import build_leaders_payload, split_leaders_shards, update_labs_archive
from .scoring import assign_category_percentiles, compute_heat_score

DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:_AI_enhanced_([A-Za-z]+))?\.jsonl$")


def discover_window_data_files(
    data_dir: Path,
    today: dt.date,
    window_days: int,
    preferred_lang: str = "Chinese",
) -> List[Tuple[str, Path]]:
    """Find best JSONL file for each available date within [today - window_days + 1, today]."""
    if not data_dir.exists():
        return []

    cutoff = today - dt.timedelta(days=max(1, window_days) - 1)
    by_date: Dict[str, List[Tuple[int, Path]]] = {}

    for entry in data_dir.iterdir():
        if not entry.is_file():
            continue
        m = DATE_FILE_RE.match(entry.name)
        if not m:
            continue
        date_str, lang = m.group(1), m.group(2)
        try:
            d = dt.date.fromisoformat(date_str)
        except ValueError:
            continue
        if d < cutoff or d > today:
            continue
        # Priority: preferred AI language > other AI language > raw jsonl
        if lang == preferred_lang:
            prio = 3
        elif lang:
            prio = 2
        else:
            prio = 1
        by_date.setdefault(date_str, []).append((prio, entry))

    chosen: List[Tuple[str, Path]] = []
    for date_str in sorted(by_date.keys()):
        best_path = max(by_date[date_str], key=lambda x: x[0])[1]
        chosen.append((date_str, best_path))
    return chosen


def load_jsonl_papers(path: Path, date_str: str) -> List[Dict[str, Any]]:
    papers: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            pid = obj.get("id")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            obj["_date"] = date_str
            papers.append(obj)
    return papers


def load_json_if_exists(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def load_json_gz_if_exists(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json_gz(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def merge_links(existing: Dict[str, Any], new_links: Dict[str, Any]) -> Dict[str, Any]:
    """Merge newly discovered links into existing archived link set without losing entries."""
    merged = {
        "code_repos": list(existing.get("code_repos") or []),
        "page_repos": list(existing.get("page_repos") or []),
        "gh_orgs": list(existing.get("gh_orgs") or []),
        "hf_assets": list(existing.get("hf_assets") or []),
        "project_pages": list(existing.get("project_pages") or []),
        "venue_hints": sorted(set(existing.get("venue_hints") or []) | set(new_links.get("venue_hints") or [])),
    }

    seen_code = {r["full_name"].lower() for r in merged["code_repos"]}
    for r in new_links.get("code_repos") or []:
        if r["full_name"].lower() not in seen_code:
            seen_code.add(r["full_name"].lower())
            merged["code_repos"].append(r)

    seen_page = {r["full_name"].lower() for r in merged["page_repos"]}
    for r in new_links.get("page_repos") or []:
        if r["full_name"].lower() not in seen_page:
            seen_page.add(r["full_name"].lower())
            merged["page_repos"].append(r)

    seen_org = {o["owner"].lower() for o in merged["gh_orgs"]}
    for o in new_links.get("gh_orgs") or []:
        if o["owner"].lower() not in seen_org:
            seen_org.add(o["owner"].lower())
            merged["gh_orgs"].append(o)

    seen_hf = {f"{a['type']}:{a['id'].lower()}" for a in merged["hf_assets"]}
    for a in new_links.get("hf_assets") or []:
        key = f"{a['type']}:{a['id'].lower()}"
        if key not in seen_hf:
            seen_hf.add(key)
            merged["hf_assets"].append(a)

    for pp in new_links.get("project_pages") or []:
        if pp not in merged["project_pages"]:
            merged["project_pages"].append(pp)
    merged["project_pages"] = merged["project_pages"][:3]

    has_non_paper_hf = any(
        a.get("type") in ("model", "dataset", "space", "collection") for a in merged["hf_assets"]
    )
    merged["needs_pp_rescan"] = bool(merged["project_pages"] and not merged["code_repos"] and not has_non_paper_hf)
    return merged


def has_trackable_links(links: Dict[str, Any]) -> bool:
    return bool(
        links.get("code_repos")
        or links.get("page_repos")
        or links.get("hf_assets")
        or links.get("project_pages")
    )


def update_history(
    history: List[Dict[str, Any]],
    snap_date: str,
    heat: Dict[str, Any],
    max_points: int = 16,
) -> List[Dict[str, Any]]:
    """Append or update today's snapshot in-place (one point per date)."""
    hf_total = int(heat.get("hf_upvotes", 0)) + int(heat.get("hf_asset_likes", 0))
    point = {
        "d": snap_date,
        "score": float(heat.get("score", 0.0)),
        "stars": int(heat.get("stars", 0)),
        "hf": hf_total,
        "d_score": float(heat.get("delta_score", 0.0)),
        "d_stars": int(heat.get("delta_stars", 0)),
        "d_hf": int(heat.get("delta_hf", 0)),
    }
    cleaned = [h for h in history if h.get("d") != snap_date]
    cleaned.append(point)
    cleaned.sort(key=lambda x: x["d"])
    return cleaned[-max_points:]


def build_category_heatmap(
    tracked_items: List[Dict[str, Any]],
    window_dates: List[str],
) -> Dict[str, Any]:
    """Aggregate Category x Publication-Date heat metrics for the trend heatmap."""
    cat_set: Set[str] = set()
    cells: Dict[str, Dict[str, Dict[str, Any]]] = {}

    for item in tracked_items:
        cats = item.get("categories") or []
        if not cats:
            continue
        primary = cats[0]
        d = item.get("date", "")
        if d not in window_dates:
            continue
        cat_set.add(primary)
        heat = item.get("heat") or {}
        score = float(heat.get("score") or 0.0)
        stars = int(heat.get("stars") or 0)
        hf_sig = int(heat.get("hf_upvotes") or 0) + int(heat.get("hf_asset_likes") or 0)

        cell = cells.setdefault(primary, {}).setdefault(
            d,
            {
                "tracked_count": 0,
                "hot_count": 0,
                "sum_heat": 0.0,
                "max_heat": 0.0,
                "total_stars": 0,
                "total_hf": 0,
                "top_paper_id": "",
                "top_paper_title": "",
            },
        )
        cell["tracked_count"] += 1
        cell["sum_heat"] += score
        if score >= 25.0:
            cell["hot_count"] += 1
        if score >= cell["max_heat"]:
            cell["max_heat"] = round(score, 1)
            cell["top_paper_id"] = item["id"]
            cell["top_paper_title"] = item.get("title", "")[:90]
        cell["total_stars"] += stars
        cell["total_hf"] += hf_sig

    for cat_map in cells.values():
        for cell in cat_map.values():
            cnt = max(1, cell["tracked_count"])
            cell["avg_heat"] = round(cell["sum_heat"] / cnt, 1)
            cell["sum_heat"] = round(cell["sum_heat"], 1)

    sorted_cats = sorted(
        cat_set,
        key=lambda c: sum(v["sum_heat"] for v in cells.get(c, {}).values()),
        reverse=True,
    )
    return {
        "dates": window_dates,
        "categories": sorted_cats,
        "cells": cells,
    }


def run_update(
    *,
    data_dir: Path,
    heat_dir: Path,
    window_days: int = 14,
    labs_window_days: int = 90,
    today_str: Optional[str] = None,
    preferred_lang: str = "Chinese",
    max_latest_papers: int = 250,
    max_unauth_gh_rest: int = 50,
    skip_hf_individual: bool = False,
) -> Dict[str, Any]:
    t0 = time.time()
    today = dt.date.fromisoformat(today_str) if today_str else dt.datetime.now(dt.timezone.utc).date()
    today_iso = today.isoformat()
    cutoff_iso = (today - dt.timedelta(days=max(1, window_days) - 1)).isoformat()

    print(f"[heat] Starting rolling update: today={today_iso}, window={window_days}d (cutoff={cutoff_iso})")

    # 1. Load local arXiv papers within the 14-day window
    date_files = discover_window_data_files(data_dir, today, window_days, preferred_lang)
    if not date_files:
        print(f"[heat] No JSONL data files found in {data_dir} within {window_days} days.", file=sys.stderr)
        return {"status": "no_data", "tracked": 0}

    window_dates = [d for d, _ in date_files]
    papers_by_id: Dict[str, Dict[str, Any]] = {}
    for date_str, fpath in date_files:
        for p in load_jsonl_papers(fpath, date_str):
            papers_by_id.setdefault(p["id"], p)
    print(f"[heat] Loaded {len(papers_by_id)} unique papers across {len(date_files)} date files ({window_dates[0]}..{window_dates[-1]}).")

    # 2. Load existing registry & prune expired entries
    registry_path = heat_dir / "registry.json"
    registry_raw = load_json_if_exists(registry_path, {"entries": {}, "scanned_ids": []})
    entries: Dict[str, Dict[str, Any]] = {
        pid: rec
        for pid, rec in (registry_raw.get("entries") or {}).items()
        if rec.get("date", "") >= cutoff_iso and pid in papers_by_id
    }
    scanned_ids: Set[str] = set(registry_raw.get("scanned_ids") or []) & set(papers_by_id.keys())

    # 3. Extract links for newly seen papers (0 LLM tokens, concurrent Project Page crawl)
    unscanned_papers = [p for pid, p in papers_by_id.items() if pid not in scanned_ids]
    if unscanned_papers:
        t_ext = time.time()
        extracted_map = extract_links_batch(unscanned_papers, max_workers=16, crawl_pages=True, timeout=8)
        newly_tracked = 0
        for p in unscanned_papers:
            pid = p["id"]
            scanned_ids.add(pid)
            links = extracted_map.get(pid) or {}
            if has_trackable_links(links):
                entries[pid] = {
                    "id": pid,
                    "date": p["_date"],
                    "links": links,
                    "history": [],
                    "last_pp_rescan": today_iso,
                    "last_refreshed": "",
                    "last_gh_metrics": {},
                    "last_hf_paper": None,
                    "last_hf_assets": {},
                }
                newly_tracked += 1
        print(
            f"[heat] Link extraction for {len(unscanned_papers)} new papers finished in "
            f"{time.time() - t_ext:.2f}s -> {newly_tracked} newly tracked."
        )

    # 3b. When link-extractor rules improve, cleanly re-crawl existing active entries that have project pages
    prev_extractor_ver = int(registry_raw.get("extractor_version") or 1)
    if prev_extractor_ver < LINK_EXTRACTOR_VERSION:
        pp_upgrade_papers = [
            papers_by_id[pid]
            for pid, rec in entries.items()
            if pid in papers_by_id and ((rec.get("links") or {}).get("project_pages") or [])
        ]
        if pp_upgrade_papers:
            t_upg = time.time()
            upgraded_map = extract_links_batch(pp_upgrade_papers, max_workers=16, crawl_pages=True, timeout=8)
            cleaned_cnt = 0
            for p in pp_upgrade_papers:
                pid = p["id"]
                rec = entries[pid]
                old_links = rec.get("links") or {}
                old_gh_keys = {r["full_name"].lower() for r in (old_links.get("code_repos") or [])}
                old_hf_keys = {f"{a['type']}:{a['id'].lower()}" for a in (old_links.get("hf_assets") or [])}

                # Keep authoritative non-project-page links (summary/comment/hf_daily/hf_paper_api)
                preserved: Dict[str, Any] = {
                    "code_repos": [r for r in (old_links.get("code_repos") or []) if r.get("source") != "project_page"],
                    "page_repos": [r for r in (old_links.get("page_repos") or []) if r.get("source") != "project_page"],
                    "gh_orgs": [o for o in (old_links.get("gh_orgs") or []) if o.get("source") != "project_page"],
                    "hf_assets": [a for a in (old_links.get("hf_assets") or []) if a.get("source") != "project_page"],
                    "project_pages": list(old_links.get("project_pages") or []),
                    "venue_hints": list(old_links.get("venue_hints") or []),
                }
                fresh_links = upgraded_map.get(pid) or {}
                merged = merge_links(preserved, fresh_links)
                rec["links"] = merged

                new_gh_keys = {
                    r["full_name"].lower()
                    for r in (merged.get("code_repos") or []) + (merged.get("page_repos") or [])
                }
                new_hf_keys = {f"{a['type']}:{a['id'].lower()}" for a in (merged.get("hf_assets") or [])}
                rec["last_gh_metrics"] = {
                    k: v for k, v in (rec.get("last_gh_metrics") or {}).items() if k in new_gh_keys
                }
                rec["last_hf_assets"] = {
                    k: v for k, v in (rec.get("last_hf_assets") or {}).items() if k in new_hf_keys
                }
                if (old_gh_keys - new_gh_keys) or (old_hf_keys - new_hf_keys):
                    # Reset stale polluted history so bogus baseline stars/likes don't linger
                    rec["history"] = []
                    rec["last_refreshed"] = ""
                    cleaned_cnt += 1
            print(
                f"[heat] Link extractor upgraded v{prev_extractor_ver}->v{LINK_EXTRACTOR_VERSION}: "
                f"re-crawled {len(pp_upgrade_papers)} project pages in {time.time() - t_upg:.2f}s "
                f"({cleaned_cnt} entries cleaned of third-party links)."
            )

    # 4. Rescan pending Project Pages ("Code Coming Soon") for papers <= 7 days old once/day
    rescan_targets: List[Tuple[str, str, str]] = []
    for pid, rec in entries.items():
        links = rec.get("links") or {}
        if not links.get("needs_pp_rescan"):
            continue
        age = (today - dt.date.fromisoformat(rec["date"])).days
        if age <= 7 and rec.get("last_pp_rescan") != today_iso:
            ptitle = (papers_by_id.get(pid) or {}).get("title") or ""
            for pp_url in (links.get("project_pages") or [])[:1]:
                rescan_targets.append((pid, pp_url, ptitle))

    if rescan_targets:
        t_rs = time.time()
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = {ex.submit(crawl_project_page, u, 8, pt): pid for pid, u, pt in rescan_targets}
            rescanned_hits = 0
            for fut in concurrent.futures.as_completed(futs):
                pid = futs[fut]
                rec = entries[pid]
                rec["last_pp_rescan"] = today_iso
                try:
                    res = fut.result()
                except Exception:
                    continue
                if res.get("github_code_repos") or res.get("hf_assets"):
                    rec["links"] = merge_links(
                        rec["links"],
                        {
                            "code_repos": res.get("github_code_repos") or [],
                            "page_repos": res.get("github_page_repos") or [],
                            "gh_orgs": res.get("github_orgs") or [],
                            "hf_assets": res.get("hf_assets") or [],
                        },
                    )
                    rescanned_hits += 1
        print(f"[heat] Rescanned {len(rescan_targets)} pending project pages in {time.time() - t_rs:.2f}s ({rescanned_hits} newly released!).")

    # 5. Reverse-discover Hugging Face Daily Papers across full 14-day calendar range
    t_hf_dp = time.time()
    all_cal_dates = [
        (today - dt.timedelta(days=offset)).isoformat()
        for offset in range(window_days)
    ]
    hf_daily = fetch_hf_daily_papers(all_cal_dates, max_workers=6)
    hf_rescued = 0
    for pid, hf_info in hf_daily.items():
        if pid not in papers_by_id:
            continue
        p = papers_by_id[pid]
        sup_links: Dict[str, Any] = {
            "code_repos": [],
            "page_repos": [],
            "hf_assets": [{"type": "paper", "id": pid, "url": f"https://huggingface.co/papers/{pid}", "source": "hf_daily"}],
            "project_pages": [],
        }
        if hf_info.get("github_repo"):
            gh = parse_github_url(hf_info["github_repo"])
            if gh and gh["type"] != "org":
                bucket = "page_repos" if gh["type"] == "project_page_repo" else "code_repos"
                sup_links[bucket].append({"full_name": gh["full_name"], "url": gh["url"], "source": "hf_daily"})
        if hf_info.get("project_page") and is_project_page_candidate(hf_info["project_page"]):
            sup_links["project_pages"].append(hf_info["project_page"])

        if pid not in entries:
            entries[pid] = {
                "id": pid,
                "date": p["_date"],
                "links": merge_links({}, sup_links),
                "history": [],
                "last_pp_rescan": today_iso,
                "last_refreshed": "",
                "last_gh_metrics": {},
                "last_hf_paper": hf_info,
                "last_hf_assets": {},
            }
            hf_rescued += 1
        else:
            entries[pid]["links"] = merge_links(entries[pid]["links"], sup_links)
            entries[pid]["last_hf_paper"] = hf_info
    print(
        f"[heat] HF Daily Papers ({len(all_cal_dates)} days) fetched in {time.time() - t_hf_dp:.2f}s: "
        f"{len(hf_daily)} total, {hf_rescued} link-less local papers rescued!"
    )

    # 6. Determine which entries need live refresh (cold-paper throttling after Day 7)
    active_refresh_ids: List[str] = []
    for pid, rec in entries.items():
        age = (today - dt.date.fromisoformat(rec["date"])).days
        prev_hist = rec.get("history") or []
        prev_score = float(prev_hist[-1].get("score", 0.0)) if prev_hist else 0.0
        last_ref = rec.get("last_refreshed") or ""
        days_since_ref = (today - dt.date.fromisoformat(last_ref)).days if last_ref else 99

        if age <= 7 or prev_score >= 12.0 or pid in hf_daily or days_since_ref >= 3:
            active_refresh_ids.append(pid)

    print(f"[heat] Total tracked in window: {len(entries)} | Active refresh this run: {len(active_refresh_ids)}")

    # 7. Fetch HF Hub asset metrics FIRST (high signal, ~100-180 unique assets, avoids 429)
    t_hf_as = time.time()
    all_assets: List[Dict[str, str]] = []
    for pid in active_refresh_ids:
        all_assets.extend((entries[pid].get("links") or {}).get("hf_assets") or [])
    hf_assets_metrics_map = fetch_hf_assets_batch(all_assets, max_workers=5)
    print(f"[heat] HF assets fetched ({len(hf_assets_metrics_map)} unique) in {time.time() - t_hf_as:.2f}s.")

    # 8. Fetch individual HF paper pages ONLY for fresh papers (age <= 3d) not yet on Daily Papers
    t_hf_ind = time.time()
    hf_individual_ids = [
        pid
        for pid in active_refresh_ids
        if pid not in hf_daily and (today - dt.date.fromisoformat(entries[pid]["date"])).days <= 3
    ]
    hf_individual: Dict[str, Dict[str, Any]] = {}
    if hf_individual_ids and not skip_hf_individual:
        hf_individual = fetch_hf_papers_batch(hf_individual_ids, max_workers=6)
        for pid, detail in hf_individual.items():
            rec = entries[pid]
            rec["last_hf_paper"] = detail
            if detail.get("github_repo"):
                gh = parse_github_url(detail["github_repo"])
                if gh and gh["type"] != "org":
                    bucket = "page_repos" if gh["type"] == "project_page_repo" else "code_repos"
                    rec["links"] = merge_links(
                        rec["links"],
                        {bucket: [{"full_name": gh["full_name"], "url": gh["url"], "source": "hf_paper_api"}]},
                    )
    print(f"[heat] HF fresh paper check ({len(hf_individual_ids)} ids) in {time.time() - t_hf_ind:.2f}s -> {len(hf_individual)} found.")

    # 9. Fetch GitHub repo metrics (GraphQL batch with token, or prioritized REST locally)
    t_gh = time.time()
    # Prioritize repos of HF-daily / high-signal / newest papers first (helps if unauth REST cap applies)
    prioritized_ids = sorted(
        active_refresh_ids,
        key=lambda pid: (
            1 if pid in hf_daily else 0,
            int((entries[pid].get("last_hf_paper") or {}).get("upvotes") or 0),
            entries[pid].get("date", ""),
        ),
        reverse=True,
    )
    repos_to_fetch: List[str] = []
    for pid in prioritized_ids:
        links = entries[pid].get("links") or {}
        for r in links.get("code_repos") or []:
            repos_to_fetch.append(r["full_name"])
        for r in links.get("page_repos") or []:
            repos_to_fetch.append(r["full_name"])

    gh_metrics_map, gh_mode = fetch_github_repos(repos_to_fetch, max_unauth_rest=max_unauth_gh_rest)
    print(
        f"[heat] GitHub metrics ({len(gh_metrics_map)}/{len(set(r.lower() for r in repos_to_fetch))} repos, mode={gh_mode}) "
        f"fetched in {time.time() - t_gh:.2f}s."
    )

    # 10. Compute scores, update daily snapshot history, and assemble outputs
    tracked_items: List[Dict[str, Any]] = []
    by_date_map: Dict[str, Dict[str, Any]] = {d: {} for d in window_dates}

    for pid, rec in entries.items():
        paper = papers_by_id[pid]
        links = rec.get("links") or {}
        age_days = max(0, (today - dt.date.fromisoformat(rec["date"])).days)

        # Update cached metrics if refreshed this run
        if pid in active_refresh_ids:
            rec["last_refreshed"] = today_iso
            cached_gh = rec.get("last_gh_metrics") or {}
            for r in links.get("code_repos") or []:
                k = r["full_name"].lower()
                if k in gh_metrics_map and gh_metrics_map[k].get("status") == 200:
                    cached_gh[k] = {**gh_metrics_map[k], "is_page_repo": False}
            for r in links.get("page_repos") or []:
                k = r["full_name"].lower()
                if k in gh_metrics_map and gh_metrics_map[k].get("status") == 200:
                    cached_gh[k] = {**gh_metrics_map[k], "is_page_repo": True}
            rec["last_gh_metrics"] = cached_gh

            cached_hf_assets = rec.get("last_hf_assets") or {}
            for a in links.get("hf_assets") or []:
                k = f"{a['type']}:{a['id'].lower()}"
                if k in hf_assets_metrics_map and hf_assets_metrics_map[k].get("status") == 200:
                    cached_hf_assets[k] = hf_assets_metrics_map[k]
            rec["last_hf_assets"] = cached_hf_assets

        valid_gh_keys = {
            r["full_name"].lower()
            for r in (links.get("code_repos") or []) + (links.get("page_repos") or [])
        }
        valid_hf_keys = {f"{a['type']}:{a['id'].lower()}" for a in (links.get("hf_assets") or [])}
        gh_list = [v for k, v in (rec.get("last_gh_metrics") or {}).items() if k in valid_gh_keys]
        hf_paper = hf_daily.get(pid) or rec.get("last_hf_paper")
        hf_asset_list = [v for k, v in (rec.get("last_hf_assets") or {}).items() if k in valid_hf_keys]

        # Exclude today's previous run when computing day-over-day delta
        prev_history = [h for h in (rec.get("history") or []) if h.get("d") != today_iso]
        heat = compute_heat_score(
            gh_metrics=gh_list,
            hf_paper=hf_paper,
            hf_assets_metrics=hf_asset_list,
            links=links,
            history=prev_history,
            age_days=age_days,
        )
        rec["history"] = update_history(prev_history, today_iso, heat, max_points=window_days + 2)

        ai_fields = paper.get("AI") or {}
        compact_links = {
            "code_repos": [r["url"] for r in (links.get("code_repos") or [])],
            "page_repos": [r["url"] for r in (links.get("page_repos") or [])],
            "hf_paper": f"https://huggingface.co/papers/{pid}" if hf_paper else "",
            "hf_assets": [
                {"type": a["type"], "id": a["id"], "url": a["url"]}
                for a in (links.get("hf_assets") or [])
                if a.get("type") in ("model", "dataset", "space", "collection")
            ],
            "project_pages": links.get("project_pages") or [],
            "venue_hints": links.get("venue_hints") or [],
        }

        tracked_items.append(
            {
                "id": pid,
                "date": rec["date"],
                "title": paper.get("title", ""),
                "authors": paper.get("authors", []),
                "categories": paper.get("categories", []),
                "abs": paper.get("abs") or f"https://arxiv.org/abs/{pid}",
                "tldr": ai_fields.get("tldr") or paper.get("summary", ""),
                "ai_topics": ai_fields.get("topics") or [],
                "motivation": ai_fields.get("motivation", ""),
                "method": ai_fields.get("method", ""),
                "result": ai_fields.get("result", ""),
                "conclusion": ai_fields.get("conclusion", ""),
                "links": compact_links,
                "heat": heat,
                "history": rec["history"],
            }
        )

    # Compute intra-category percentiles
    assign_category_percentiles(tracked_items)

    # Sort descending by heat score, then stars, then HF upvotes
    tracked_items.sort(
        key=lambda x: (
            x["heat"]["score"],
            x["heat"]["velocity"],
            x["heat"]["stars"],
            x["heat"]["hf_upvotes"],
        ),
        reverse=True,
    )

    # Build per-date lightweight lookup maps
    for item in tracked_items:
        d = item["date"]
        by_date_map.setdefault(d, {})[item["id"]] = {
            **item["heat"],
            "links": item["links"],
            "history": item["history"][-7:],
        }

    # Build Category x Date heatmap
    category_heatmap = build_category_heatmap(tracked_items, window_dates)

    # Collect all distinct snapshot dates present in history
    snapshot_dates = sorted(
        {h["d"] for item in tracked_items for h in (item.get("history") or [])}
    )

    updated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    latest_payload = {
        "updated_at": updated_at,
        "today": today_iso,
        "window_days": window_days,
        "dates": window_dates,
        "snapshot_dates": snapshot_dates,
        "summary": {
            "total_papers_in_window": len(papers_by_id),
            "tracked_papers": len(tracked_items),
            "hot_papers_count": sum(1 for x in tracked_items if x["heat"]["score"] >= 25.0),
            "hf_daily_matched": sum(1 for x in tracked_items if x["heat"].get("hf_daily")),
            "github_fetch_mode": gh_mode,
        },
        "category_heatmap": category_heatmap,
        "papers": tracked_items[:max_latest_papers],
    }

    # Persist heat outputs
    save_json(
        registry_path,
        {
            "extractor_version": LINK_EXTRACTOR_VERSION,
            "updated_at": updated_at,
            "window_days": window_days,
            "scanned_ids": sorted(scanned_ids),
            "entries": entries,
        },
    )
    save_json(heat_dir / "latest.json", latest_payload)
    for d, date_entries in by_date_map.items():
        save_json(heat_dir / "by-date" / f"{d}.json", {
            "date": d,
            "updated_at": updated_at,
            "papers": date_entries,
        })

    # 11. Incrementally update All-Time Leading Labs & Research Groups (0 extra API calls; each historical date frozen once)
    t_labs = time.time()
    labs_archive_path = heat_dir / "labs_archive.json.gz"
    existing_labs_archive = load_json_gz_if_exists(labs_archive_path, {})
    updated_labs_archive, labs_cache_stats = update_labs_archive(
        existing_archive=existing_labs_archive,
        data_dir=data_dir,
        heat_by_date_dir=heat_dir / "by-date",
        active_dates=set(window_dates),
        today=today,
        load_jsonl_fn=load_jsonl_papers,
        load_json_fn=load_json_if_exists,
        preferred_lang=preferred_lang,
    )

    # Overlay ALL papers in the active 14d window (enriching tracked papers with live heat/links)
    tracked_by_id = {x["id"]: x for x in tracked_items}
    active_window_papers: List[Dict[str, Any]] = []
    for pid, paper in papers_by_id.items():
        if pid in tracked_by_id:
            t_item = dict(tracked_by_id[pid])
            t_item["comment"] = paper.get("comment") or ""
            t_item["summary"] = paper.get("summary") or ""
            t_item["code_url"] = paper.get("code_url") or ""
            t_item["code_stars"] = paper.get("code_stars") or 0
            active_window_papers.append(t_item)
        else:
            ai_f = paper.get("AI") or {}
            active_window_papers.append(
                {
                    "id": pid,
                    "date": paper.get("_date") or "",
                    "title": paper.get("title") or "",
                    "authors": paper.get("authors") or [],
                    "categories": paper.get("categories") or [],
                    "comment": paper.get("comment") or "",
                    "summary": paper.get("summary") or "",
                    "code_url": paper.get("code_url") or "",
                    "code_stars": paper.get("code_stars") or 0,
                    "abs": paper.get("abs") or f"https://arxiv.org/abs/{pid}",
                    "tldr": ai_f.get("tldr") or paper.get("summary") or "",
                    "ai_topics": ai_f.get("topics") or [],
                    "links": {},
                    "heat": {},
                }
            )

    leaders_payload = build_leaders_payload(
        archive=updated_labs_archive,
        active_window_papers=active_window_papers,
        registry_entries=entries,
        active_dates=set(window_dates),
        today_iso=today_iso,
        active_window_days=window_days,
    )
    overview_leaders, badges_payload, area_shards = split_leaders_shards(leaders_payload)
    save_json_gz(labs_archive_path, updated_labs_archive)
    save_json(heat_dir / "leaders.json", overview_leaders)
    save_json(heat_dir / "leaders_badges.json", badges_payload)
    for aid, shard in area_shards.items():
        save_json(heat_dir / "leaders_by_area" / f"{aid}.json", shard)
    print(
        f"[labs] All-time archive updated in {time.time() - t_labs:.2f}s "
        f"(reused_dates={labs_cache_stats['reused_dates']}, "
        f"newly_archived={labs_cache_stats['newly_archived_dates']}, "
        f"active_14d={len(window_dates)}, "
        f"total_papers={leaders_payload['summary']['indexed_papers']}) -> "
        f"orgs={leaders_payload['summary']['total_orgs']}, groups={leaders_payload['summary']['total_groups']}"
    )

    elapsed = round(time.time() - t0, 2)
    print(
        f"[heat] Completed in {elapsed}s! Tracked={len(tracked_items)}, "
        f"Hot(>=25)={latest_payload['summary']['hot_papers_count']}, "
        f"Top1={tracked_items[0]['id'] if tracked_items else '-'} "
        f"({tracked_items[0]['heat']['score'] if tracked_items else 0})"
    )
    return {
        "status": "ok",
        "elapsed_s": elapsed,
        **latest_payload["summary"],
        "labs_orgs": leaders_payload["summary"]["total_orgs"],
        "labs_groups": leaders_payload["summary"]["total_groups"],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update rolling arXiv paper heat & Labs data (HF + GitHub)")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Directory containing daily JSONL files")
    parser.add_argument("--heat-dir", type=Path, default=Path("heat"), help="Output directory for heat JSON files")
    parser.add_argument("--window-days", type=int, default=14, help="Rolling active heat window in days (default: 14)")
    parser.add_argument("--labs-window-days", type=int, default=90, help="Rolling Labs aggregation window in days (default: 90)")
    parser.add_argument("--today", type=str, default=None, help="Override UTC date YYYY-MM-DD (for testing)")
    parser.add_argument("--language", type=str, default=os.environ.get("LANGUAGE", "Chinese"), help="Preferred AI summary language")
    parser.add_argument("--max-unauth-gh-rest", type=int, default=50, help="Max GitHub REST calls when no token is set")
    parser.add_argument("--skip-hf-individual", action="store_true", help="Skip per-paper HF API lookup (faster offline/local preview)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_update(
        data_dir=args.data_dir,
        heat_dir=args.heat_dir,
        window_days=args.window_days,
        labs_window_days=args.labs_window_days,
        today_str=args.today,
        preferred_lang=args.language,
        max_unauth_gh_rest=args.max_unauth_gh_rest,
        skip_hf_individual=args.skip_hf_individual,
    )


if __name__ == "__main__":
    main()
