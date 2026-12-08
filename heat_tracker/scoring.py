"""Transparent multi-factor heat score model (Hugging Face + GitHub + Velocity + Promotion)."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional


def compute_heat_score(
    *,
    gh_metrics: List[Dict[str, Any]],
    hf_paper: Optional[Dict[str, Any]],
    hf_assets_metrics: List[Dict[str, Any]],
    links: Dict[str, Any],
    history: List[Dict[str, Any]],
    age_days: int = 0,
) -> Dict[str, Any]:
    """Compute transparent heat score in [0, 100] with breakdown and deltas."""
    # 1. GitHub community score (cap 45)
    max_code_stars = 0
    max_code_forks = 0
    raw_stars = 0
    raw_forks = 0
    has_non_empty_code = False

    for r in gh_metrics:
        if r.get("status") != 200:
            continue
        is_page = bool(r.get("is_page_repo"))
        lang = (r.get("language") or "").upper()
        size_kb = int(r.get("size_kb") or 0)
        is_empty = bool(r.get("is_empty")) or size_kb <= 2
        stars = int(r.get("stars") or 0)
        forks = int(r.get("forks") or 0)

        # Pure HTML/CSS repo with modest stars is likely a webpage repo
        if not is_page and lang in ("HTML", "CSS", "SCSS") and stars < 50:
            is_page = True

        weight = 0.2 if is_page else (0.3 if is_empty else 1.0)
        eff_stars = int(round(stars * weight))
        eff_forks = int(round(forks * weight))

        if not is_page and not is_empty:
            has_non_empty_code = True
        if eff_stars >= max_code_stars:
            max_code_stars = eff_stars
            max_code_forks = max(max_code_forks, eff_forks)
        if not is_page and stars >= raw_stars:
            raw_stars = stars
            raw_forks = max(raw_forks, forks)

    hf_p = hf_paper or {}
    hf_gh_stars = int(hf_p.get("github_stars") or 0)
    if max_code_stars == 0 and hf_gh_stars > 0:
        max_code_stars = hf_gh_stars
        raw_stars = max(raw_stars, hf_gh_stars)
        has_non_empty_code = True

    gh_score = min(45.0, 4.6 * math.log1p(max_code_stars) + 1.2 * math.log1p(max_code_forks))

    # 2. Hugging Face community score (cap 45)
    hf_upvotes = int(hf_p.get("upvotes") or 0)
    hf_comments = int(hf_p.get("num_comments") or 0)
    hf_asset_likes = sum(int(m.get("likes") or 0) for m in hf_assets_metrics if m.get("status") == 200)
    hf_asset_downloads = sum(int(m.get("downloads") or 0) for m in hf_assets_metrics if m.get("status") == 200)

    hf_score = min(
        45.0,
        6.2 * math.log1p(hf_upvotes)
        + 2.0 * math.log1p(hf_comments)
        + 3.2 * math.log1p(hf_asset_likes)
        + 0.45 * math.log1p(hf_asset_downloads),
    )

    # 3. Cross-source resonance bonus (0~10)
    hf_signal = hf_upvotes + hf_asset_likes
    resonance = 0.0
    if max_code_stars >= 20 and hf_signal >= 10:
        resonance = min(10.0, 3.0 + 1.4 * math.log1p(min(max_code_stars, hf_signal)))
    elif max_code_stars >= 5 and hf_signal >= 3:
        resonance = 2.5

    community_score = min(65.0, 0.72 * gh_score + 0.72 * hf_score + resonance)

    # 4. Velocity / Momentum score (0~25)
    # Compare current metrics against previous distinct day snapshot if available
    delta_stars = 0
    delta_hf = 0
    delta_score = 0.0
    prev_snapshot = history[-1] if history else None

    if prev_snapshot is not None:
        delta_stars = max(0, raw_stars - int(prev_snapshot.get("stars") or 0))
        delta_hf = max(0, (hf_upvotes + hf_asset_likes) - int(prev_snapshot.get("hf") or 0))
        velocity_score = min(25.0, 3.8 * math.log1p(delta_stars) + 4.2 * math.log1p(delta_hf))
    else:
        # First observation: estimate launch velocity for fresh papers (<= 3 days old)
        eff_age = max(1, min(age_days + 1, 7))
        if age_days <= 3 and (raw_stars > 0 or hf_signal > 0):
            daily_stars_est = raw_stars / eff_age
            daily_hf_est = hf_signal / eff_age
            velocity_score = min(18.0, 3.0 * math.log1p(daily_stars_est) + 3.4 * math.log1p(daily_hf_est))
            delta_stars = int(round(daily_stars_est))
            delta_hf = int(round(daily_hf_est))
        else:
            velocity_score = 0.0

    # 5. Promotion readiness score (0~10, Day 0 signal)
    promo = 0.0
    if has_non_empty_code:
        promo += 4.0
    elif links.get("code_repos"):
        promo += 1.5
    if any(
        a.get("type") in ("model", "dataset", "space", "collection")
        for a in links.get("hf_assets", [])
    ):
        promo += 3.0
    if links.get("project_pages") or hf_p.get("project_page"):
        promo += 2.0
    if links.get("venue_hints"):
        promo += 1.0
    promo = min(10.0, promo)

    total_score = round(min(100.0, community_score + velocity_score + promo), 1)
    if prev_snapshot is not None:
        delta_score = round(total_score - float(prev_snapshot.get("score") or 0.0), 1)

    return {
        "score": total_score,
        "community": round(community_score, 1),
        "velocity": round(velocity_score, 1),
        "promo": round(promo, 1),
        "resonance": round(resonance, 1),
        "gh_score": round(gh_score, 1),
        "hf_score": round(hf_score, 1),
        "stars": raw_stars,
        "forks": raw_forks,
        "hf_upvotes": hf_upvotes,
        "hf_comments": hf_comments,
        "hf_asset_likes": hf_asset_likes,
        "hf_asset_downloads": hf_asset_downloads,
        "delta_stars": delta_stars,
        "delta_hf": delta_hf,
        "delta_score": delta_score,
        "has_code": has_non_empty_code or bool(links.get("code_repos")),
        "hf_daily": bool(hf_p.get("daily")),
    }


def assign_category_percentiles(items: List[Dict[str, Any]]) -> None:
    """Compute intra-category heat percentile (0~100) in-place."""
    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for item in items:
        cats = item.get("categories") or []
        primary = cats[0] if cats else "other"
        by_cat.setdefault(primary, []).append(item)

    for cat_items in by_cat.values():
        scores = sorted(float(x.get("heat", {}).get("score", 0.0)) for x in cat_items)
        n = len(scores)
        for item in cat_items:
            s = float(item.get("heat", {}).get("score", 0.0))
            if n <= 1 or s <= 0:
                pct = 100 if (n == 1 and s > 0) else 0
            else:
                less_or_eq = sum(1 for v in scores if v <= s)
                pct = int(round((less_or_eq / n) * 100))
            item.setdefault("heat", {})["category_percentile"] = pct
