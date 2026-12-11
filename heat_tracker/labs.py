"""Zero-external-API all-time incremental Leading Labs & Research Groups aggregator.

Identifies long-term representative Labs and PI Research Groups across the FULL
historical arXiv corpus accumulated in `data/*.jsonl` (plus live 14-day Heat
signals from GitHub & Hugging Face), without ever re-parsing already archived dates.

Two-layer incremental design:
1. `heat/labs_archive.json`: Permanent cumulative statistical rollup of all historical
   dates older than the active 14-day heat window (`processed_dates` are frozen once
   and never re-parsed).
2. `heat/leaders.json`: Compact frontend payload overlaying the live 14-day heat
   window onto the permanent archive, including both All-Time Overall rankings and
   pre-computed Per-Area leaderboards across all 12 five-conference Primary Areas.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ORG_LIKE_AUTHOR_RE = re.compile(
    r"\b(team|lab|labs|group|research|consortium|ai|corp|inc|institute|university|"
    r"community|collective|project|foundation|studio|center|centre|collaboration)\b",
    re.IGNORECASE,
)

ORG_LOGIN_SUBSTRINGS = (
    "labs", "research", "group", "mmlab", "robotics", "vision", "team",
    "deepmind", "microsoft", "google", "facebook", "nvidia", "nvlabs",
    "openai", "anthropic", "deepseek", "qwen", "bytedance", "tencent",
    "alibaba", "baidu", "huawei", "apple", "salesforce", "adobe", "amazon",
    "allenai", "huggingface", "kyutai", "shengshu", "meituan", "sensetime",
    "opengvlab", "opencompass", "shanghai", "thudm", "thunlp", "tsinghua",
    "fudan", "stanford", "berkeley", "princeton", "utexas", "kaist",
    "showlab", "zju3dv", "rucaibox", "hustvl", "paddlepaddle", "eyeline",
    "humanaigc", "knowcomp", "oryx", "rednote", "insait", "westlake",
    "hidream", "opendcai", "vchitect", "evolvinglmms", "polyu", "ictnlp",
    "njunlp", "zjunlp", "eitnlp", "neuir", "amap", "snap", "minimax",
    "stepfun", "internlm", "baaiflags", "aigeeks", "mililab", "vlar",
    "oceanflow", "xmed", "ulab", "camma", "irmv", "kurban", "ilearn",
    "jiutian", "tele-ai", "aim-uofa", "ucsc-vlaa", "dagroup", "leaplab",
    "aidc-ai", "hitsz", "gxnu", "iaar", "intme", "embodvis", "dsgt",
)

ORG_TOKEN_RE = re.compile(
    r"(?:^|[-_])(ai|lab|labs|ml|cv|nlp|vl|vlm|llm|org|tech|dev|3dv|cvg|ibm|"
    r"pku|nju|zju|sjtu|ustc|hku|cuhk|hkust|xmu|snu|eth|cmu|mit|ntu|nus|"
    r"sysu|buaa|whu|uiuc|mbzuai|link|arc|fair|bair|mila|inria|epfl)(?:$|[-_])",
    re.IGNORECASE,
)

PERSONAL_BIRTHYEAR_RE = re.compile(r"(?:19[789]\d|200[0-5]|[a-z](?:8\d|9\d|0[0-5]))$", re.IGNORECASE)

GENERIC_HOSTS = {
    "github.io", "gitlab.io", "vercel.app", "netlify.app", "pages.dev",
    "huggingface.co", "hf.co", "sites.google.com", "notion.site", "wixsite.com",
    "wordpress.com", "blogspot.com", "readthedoc.io", "readthedocs.io",
}

HF_RESERVED_NS = {
    "papers", "docs", "blog", "models", "datasets", "spaces",
    "collections", "posts", "settings", "join", "login", "organizations",
}

GH_URL_RE = re.compile(r"https?://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)", re.IGNORECASE)
GHIO_URL_RE = re.compile(r"https?://([A-Za-z0-9._-]+)\.github\.io(?:/[A-Za-z0-9._/-]*)?", re.IGNORECASE)
HF_URL_RE = re.compile(
    r"https?://(?:huggingface\.co|hf\.co)/(?:datasets/|spaces/)?([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)",
    re.IGNORECASE,
)

TOP_VENUE_RE = re.compile(
    r"\b(CVPR|ICCV|ECCV|NeurIPS|NIPS|ICML|ICLR|ACL|EMNLP|NAACL|AAAI|IJCAI|"
    r"SIGGRAPH|CoRL|ICRA|IROS|RSS|Nature|Science|TPAMI|IJCV|JMLR|TACL)\b"
    r"(?:\s*['’]?(20[2-3]\d))?",
    re.IGNORECASE,
)
ORAL_DISTINCTION_RE = re.compile(r"\b(Oral|Spotlight|Highlight|Best Paper)\b", re.IGNORECASE)

VENUE_CANONICAL = {
    "cvpr": "CVPR", "iccv": "ICCV", "eccv": "ECCV", "neurips": "NeurIPS", "nips": "NeurIPS",
    "icml": "ICML", "iclr": "ICLR", "acl": "ACL", "emnlp": "EMNLP", "naacl": "NAACL",
    "aaai": "AAAI", "ijcai": "IJCAI", "siggraph": "SIGGRAPH", "corl": "CoRL",
    "icra": "ICRA", "iros": "IROS", "rss": "RSS", "nature": "Nature", "science": "Science",
    "tpami": "TPAMI", "ijcv": "IJCV", "jmlr": "JMLR", "tacl": "TACL",
}

TOPICS_CONFIG_PATH = Path(__file__).resolve().parent / "topics.json"


def load_topics_config(
    config_path: Path = TOPICS_CONFIG_PATH,
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, str, str, re.Pattern, re.Pattern]], str]:
    """Load externalized orthogonal primary areas from `topics.json`."""
    raw_bytes = config_path.read_bytes()
    cfg = json.loads(raw_bytes.decode("utf-8"))
    topics = cfg.get("topics") or []
    catalog: List[Dict[str, Any]] = []
    compiled: List[Tuple[str, str, str, re.Pattern, re.Pattern]] = []
    for t in topics:
        tid = str(t["id"])
        zh = str(t["zh"])
        en = str(t["en"])
        venues = list(t.get("venues") or [])
        catalog.append({"id": tid, "zh": zh, "en": en, "venues": venues})
        compiled.append(
            (
                tid,
                zh,
                en,
                re.compile(t["title_pattern"], re.IGNORECASE),
                re.compile(t["body_pattern"], re.IGNORECASE),
            )
        )
    digest = hashlib.sha1(raw_bytes).hexdigest()[:12]
    return catalog, compiled, digest


TOPIC_CATALOG, _COMPILED_TOPICS, TOPICS_HASH = load_topics_config()
_VALID_TOPIC_IDS: Set[str] = {t["id"] for t in TOPIC_CATALOG}

# Concise affiliation subtitles for well-known cryptic GitHub/HF org handles
KNOWN_ORG_HINTS: Dict[str, str] = {
    "nvlabs": "NVIDIA Research Labs",
    "nvidia": "NVIDIA Research",
    "cvlabkaist": "KAIST Computer Vision Lab",
    "kaistviclab": "KAIST VIC Lab",
    "microsoft": "Microsoft Research",
    "ibm": "IBM Research",
    "qwen": "Alibaba Qwen Team",
    "qwenlm": "Alibaba Qwen Team",
    "njulink": "Nanjing Univ. LINK Lab",
    "nyuvisionx": "NYU VisionX Lab",
    "salesforceairesearch": "Salesforce AI Research",
    "xmudeeplit": "Xiamen Univ. DeepLIT Lab",
    "googledeepmind": "Google DeepMind",
    "shengshuai": "Shengshu AI (Vidu)",
    "opengvlab": "Shanghai AI Lab · OpenGVLab",
    "hkummlab": "HKU Multimedia Lab",
    "fudancvl": "Fudan Computer Vision Lab",
    "meituanlongcat": "Meituan LongCat Team",
    "opendcai": "PKU OpenDCAI",
    "minimaxai": "MiniMax AI",
    "thudm": "Tsinghua KEG / Zhipu",
    "thunlp": "Tsinghua NLP Lab",
    "tsinghuafiblab": "Tsinghua FIB Lab",
    "leaplabthu": "Tsinghua LeapLab",
    "deepseekai": "DeepSeek AI",
    "allenai": "Allen Institute for AI (Ai2)",
    "facebookresearch": "Meta FAIR",
    "bytedance": "ByteDance Seed / Research",
    "bytedanceseed": "ByteDance Seed",
    "tencent": "Tencent Research",
    "tencentarc": "Tencent ARC Lab",
    "tencenthunyuan": "Tencent Hunyuan",
    "internlm": "Shanghai AI Lab · InternLM",
    "opencompass": "Shanghai AI Lab · OpenCompass",
    "baaiflags": "BAAI FlagOpen",
    "apple": "Apple Machine Learning Research",
    "huggingface": "Hugging Face",
    "kyutailabs": "Kyutai Labs",
    "stepfunai": "StepFun AI",
    "zjunlp": "Zhejiang Univ. NLP Lab",
    "zju3dv": "Zhejiang Univ. 3DV Lab",
    "zjureal": "Zhejiang Univ. REAL Lab",
    "showlab": "NUS Show Lab",
    "rucaibox": "Renmin Univ. AI Box",
    "hustvl": "HUST Vision Lab",
    "pkuicstmipl": "PKU MIPL Lab",
    "dagrouppku": "PKU DA Group",
    "hkustknowcomp": "HKUST KnowComp Lab",
    "aimuofa": "Adelaide AIM Lab",
    "ucscvlaa": "UCSC VLAA Lab",
    "snapresearch": "Snap Research",
    "eyelinelabs": "Netflix Eyeline Labs",
    "humanaigc": "Alibaba HumanAIGC",
    "mbzuaioryx": "MBZUAI Oryx Lab",
    "eitnlp": "EIT NLP Lab",
    "amapml": "Alibaba Amap ML",
    "paddlepaddle": "Baidu PaddlePaddle",
    "ulabuiuc": "UIUC ULab",
    "vlargroup": "HKUST vLAR Group",
    "evolvinglmmslab": "NTU EvolvingLMMs Lab",
    "ictnlp": "CAS ICT NLP Lab",
    "polyuvclab": "PolyU Visual Computing Lab",
    "rednotehilab": "RedNote HiLab",
    "hidreamai": "HiDream AI",
    "cvg": "ETH Zurich CVG Lab",
    "njunlp": "Nanjing Univ. NLP Lab",
    "westlakeagilab": "Westlake AGI Lab",
    "insaitinstitute": "INSAIT Research",
    "snuvgilab": "SNU VGI Lab",
    "mitspark": "MIT SPARK Lab",
    "vchitect": "Shanghai AI Lab · Vchitect",
    "hitsztmg": "HIT-SZ TMG Lab",
    "aidcai": "Alibaba AIDC-AI",
    "ilearnlab": "HIT iLearn Lab",
    "jiutianvl": "JiuTian VL Lab",
    "amapcvlab": "Alibaba Amap CV Lab",
    "planlab": "PLAN Lab",
}

# Unsupervised TF-IDF academic keyphrase extractor (zero preset domain buzzwords)
_PHRASE_STOPWORDS: Set[str] = {
    "a", "an", "the", "and", "or", "but", "of", "in", "on", "at", "to", "for", "from", "with", "by", "as",
    "via", "into", "over", "under", "through", "without", "within", "between", "across", "about", "toward", "towards",
    "is", "are", "was", "were", "be", "been", "being", "do", "does", "did", "can", "could", "should", "may", "might", "will",
    "when", "where", "why", "how", "what", "which", "who", "that", "this", "these", "those", "their", "its", "our", "your",
    "we", "they", "it", "not", "no", "all", "any", "some", "more", "most", "less", "only", "just", "very", "too", "than",
    "help", "helps", "comes", "right", "made", "easy", "use", "uses", "using", "make", "makes", "making", "get", "gets",
    "reason", "reasons", "stop", "stops", "need", "needs", "meet", "meets", "let", "lets", "go", "goes",
    "seeing", "completing", "painting", "evolving", "unlocking", "improving", "enhancing", "rethinking", "revisiting",
    "exploring", "bridging", "combining", "integrating", "leveraging", "enabling", "achieving", "building", "tackling",
    "solving", "learning", "training", "modeling", "modelling", "benchmarking", "evaluating", "understanding", "scaling",
    "based", "driven", "guided", "aware", "aligned", "grounded", "revisited", "styled", "oriented", "assisted", "enhanced",
    "new", "novel", "simple", "effective", "efficient", "fast", "better", "good", "high", "low", "full", "fully", "large",
    "large-scale", "small", "open", "unified", "general", "universal", "adaptive", "dynamic", "robust", "reliable",
    "accurate", "scalable", "consistent", "coherent", "persistent", "proactive", "endless", "playable", "frontier",
    "real", "real-time", "real-world", "single", "single-pass", "multi", "zero", "few", "shot", "one", "two", "three",
    "first", "second", "wrong", "true", "false", "pure", "deep", "wide", "long", "short", "sparse", "dense",
    "paper", "method", "methods", "approach", "framework", "frameworks", "recipe", "lesson", "bitter", "perspective",
    "study", "survey", "review", "analysis", "data", "dataset", "datasets", "benchmark", "benchmarks",
}

_PHRASE_ADJ_ONLY: Set[str] = {
    "agentic", "geometric", "probabilistic", "multimodal", "multi-modal", "relative", "spatial", "spatially",
    "visual", "textual", "executable", "navigable", "interactive", "continuous", "discrete", "autonomous",
    "embodied", "distributional", "hierarchical", "compositional", "differentiable", "generative", "discriminative",
    "contrastive", "adversarial", "trustworthy", "explainable", "interpretable", "lightweight", "compact",
    "open-vocabulary", "cross-modal", "cross-view", "long-horizon", "test-time", "zero-shot", "few-shot",
    "self-supervised", "unsupervised", "supervised", "weakly", "semi", "neural", "symbolic", "hybrid", "quantum",
    "medical", "clinical", "histopathological", "biological", "molecular", "physical", "scientific", "robotic",
    "human", "social", "ethical", "causal", "bayesian", "stochastic", "convex", "non-convex", "linear", "nonlinear",
    "temporal", "global", "local", "fine-grained", "coarse", "mobile", "personal", "digital",
    "graph-based", "graph-grounded", "diffusion-based", "llm-based", "vision-based", "language-based", "jev-style",
}

_PHRASE_HEAD_NOUNS: Set[str] = {
    "model", "models", "network", "networks", "system", "systems", "agent", "agents", "harness", "harnesses",
    "world", "worlds", "state", "states", "memory", "policy", "policies", "learning", "reasoning", "planning",
    "generation", "synthesis", "distillation", "reconstruction", "perception", "understanding", "segmentation",
    "detection", "tracking", "grounding", "editing", "matching", "diffusion", "attention", "compression",
    "quantization", "pruning", "embedding", "embeddings", "retrieval", "alignment", "safety", "privacy",
    "evaluation", "evaluator", "evaluators", "feedback", "prediction", "discovery", "forecasting", "control",
    "manipulation", "navigation", "locomotion", "simulation", "interaction", "trajectory", "trajectories",
    "decision", "decisions", "delegation", "rendering", "splatting", "physics", "vision", "video", "image",
    "language", "speech", "audio", "motion", "geometry", "depth", "pose", "camera", "view", "scene", "action",
    "skill", "skills", "tool-use", "context", "management", "optimization", "inference", "decoding", "scaling",
    "generalization", "adaptation", "transfer", "representation", "representations", "tasks", "task",
}

_PHRASE_GOOD_GERUND_START: Set[str] = {
    "streaming", "reinforcement", "continual", "lifelong", "in-context", "reasoning", "planning", "motion",
}

_PHRASE_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+-]*")


def extract_title_phrases(title: str) -> List[Tuple[str, str]]:
    """Extract clean unsupervised 2-3 word technical noun phrases from a paper title."""
    if not title:
        return []
    parts = title.split(":", 1)
    work_title = parts[1] if (len(parts) == 2 and len(parts[0].split()) <= 2) else title

    clauses = re.split(r"[,;()?!—–/|]+|(?:\s-\s)", work_title)
    phrases: List[Tuple[str, str]] = []
    seen_low: Set[str] = set()
    for clause in clauses:
        raw_toks = _PHRASE_TOKEN_RE.findall(clause)
        toks = [t for t in raw_toks if len(t) >= 2 and not re.fullmatch(r"\d+(?:\.\d+)?", t)]
        lows = [t.lower() for t in toks]
        n = len(toks)
        for length in (3, 2):
            for i in range(n - length + 1):
                sub_raw = toks[i : i + length]
                sub_low = lows[i : i + length]
                first, last = sub_low[0], sub_low[-1]
                if first in _PHRASE_STOPWORDS and first not in _PHRASE_GOOD_GERUND_START:
                    continue
                if first.endswith("ing") and first not in _PHRASE_GOOD_GERUND_START:
                    continue
                if (last in _PHRASE_STOPWORDS and last not in _PHRASE_HEAD_NOUNS) or last in _PHRASE_ADJ_ONLY:
                    continue
                if last.endswith("ed") or last.endswith("ly"):
                    continue
                if length == 3 and sub_low[1] in _PHRASE_STOPWORDS:
                    continue
                if not any(len(w) >= 4 or re.search(r"\d", w) or w.isupper() for w in sub_raw):
                    continue
                key = " ".join(sub_low)
                if key not in seen_low:
                    seen_low.add(key)
                    disp = " ".join(
                        w if (w.isupper() or re.search(r"[A-Z].*[A-Z]|\d|-", w)) else w.capitalize()
                        for w in sub_raw
                    )
                    phrases.append((key, disp))
    return phrases


def build_corpus_phrase_stats(
    papers_by_id: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, List[Tuple[str, str]]], Counter]:
    """Precompute candidate phrases per paper and corpus-wide document frequencies."""
    paper_phrases: Dict[str, List[Tuple[str, str]]] = {}
    df: Counter = Counter()
    for pid, p in papers_by_id.items():
        phs = extract_title_phrases(p.get("title", ""))
        paper_phrases[pid] = phs
        for k, _ in set(phs):
            df[k] += 1
    return paper_phrases, df


def extract_entity_keywords(
    entity_papers: List[Dict[str, Any]],
    paper_phrases: Dict[str, List[Tuple[str, str]]],
    corpus_df: Counter,
    corpus_size: int,
    max_keywords: int = 4,
) -> List[str]:
    """Compute heat-weighted TF-IDF emerging keyphrases for a Lab or PI Group."""
    if not entity_papers or corpus_size <= 0:
        return []
    scores: Dict[str, float] = {}
    disp_map: Dict[str, str] = {}
    for p in entity_papers:
        pid = p.get("id", "")
        hw = math.log1p(max(float(p.get("score") or 0.0), 0.0) + 5.0)
        for k, disp in paper_phrases.get(pid, []):
            df_val = corpus_df.get(k, 1)
            idf = math.log((corpus_size + 1.0) / (df_val + 1.0)) + 1.0
            comm_bonus = 1.3 if df_val >= 2 else 1.0
            toks = k.split()
            len_bonus = 1.15 if len(toks) == 2 else 1.0
            adj_pen = 0.9 if toks[0] in _PHRASE_ADJ_ONLY else 1.0
            scores[k] = scores.get(k, 0.0) + hw * idf * comm_bonus * len_bonus * adj_pen
            disp_map[k] = disp

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    picked: List[str] = []
    used_words: Set[str] = set()
    for k, _ in ranked:
        words = set(k.split())
        if words & used_words:
            continue
        picked.append(disp_map[k])
        used_words.update(words)
        if len(picked) >= max_keywords:
            break
    return picked


def extract_keywords_from_phrase_counts(
    phrase_counts: Dict[str, float],
    corpus_df: Counter,
    corpus_size: int,
    max_keywords: int = 4,
) -> List[str]:
    """Select top deduplicated TF-IDF keyphrases from an archive entity's phrase counter."""
    if not phrase_counts or corpus_size <= 0:
        return []
    scored: List[Tuple[float, str]] = []
    for disp, tf_w in phrase_counts.items():
        k = disp.lower()
        df_val = corpus_df.get(k, 1)
        idf = math.log((corpus_size + 1.0) / (df_val + 1.0)) + 1.0
        comm_bonus = 1.25 if df_val >= 2 else 1.0
        toks = k.split()
        len_bonus = 1.15 if len(toks) == 2 else 1.0
        adj_pen = 0.9 if (toks and toks[0] in _PHRASE_ADJ_ONLY) else 1.0
        scored.append((float(tf_w) * idf * comm_bonus * len_bonus * adj_pen, disp))

    scored.sort(key=lambda x: x[0], reverse=True)
    picked: List[str] = []
    used_words: Set[str] = set()
    for _, disp in scored:
        words = set(disp.lower().split())
        if words & used_words:
            continue
        picked.append(disp)
        used_words.update(words)
        if len(picked) >= max_keywords:
            break
    return picked


def extract_paper_topics(title: str, tldr: str = "") -> List[str]:
    """Assign up to 3 orthogonal primary areas from `topics.json` (title priority)."""
    title_hits: List[Tuple[int, str]] = []
    body_only: List[Tuple[int, str]] = []
    for tid, _, _, t_re, b_re in _COMPILED_TOPICS:
        t_matches = len(t_re.findall(title)) if title else 0
        b_hit = 1 if (tldr and b_re.search(tldr)) else 0
        if t_matches > 0:
            score = 2 * min(t_matches, 2) + b_hit
            title_hits.append((score, tid))
        elif b_hit > 0:
            body_only.append((1, tid))

    if title_hits:
        title_hits.sort(key=lambda x: x[0], reverse=True)
        return [tid for _, tid in title_hits[:3]]
    body_only.sort(key=lambda x: x[0], reverse=True)
    return [tid for _, tid in body_only[:2]]


def resolve_paper_topics(
    ai_topics: Any,
    title: str,
    tldr: str = "",
) -> Tuple[List[str], str]:
    """Prefer LLM-assigned canonical topics; fall back to regex rules only when absent.

    Returns `(topics, topic_source)` where `topic_source` is `"llm"`, `"rule"`, or `"none"`.
    """
    valid_llm: List[str] = []
    seen: Set[str] = set()
    if isinstance(ai_topics, str):
        raw_items = [p.strip() for p in re.split(r"[,;\n|]+", ai_topics) if p.strip()]
    elif isinstance(ai_topics, (list, tuple)):
        raw_items = [str(x).strip() for x in ai_topics if x is not None and str(x).strip()]
    else:
        raw_items = []

    for item in raw_items:
        tok = item.strip().strip("\"'`[]()").split()[0].strip("\"'`[]():,.").lower()
        if tok in _VALID_TOPIC_IDS and tok not in seen:
            seen.add(tok)
            valid_llm.append(tok)
            if len(valid_llm) >= 3:
                break

    if valid_llm:
        return valid_llm, "llm"

    rule_topics = extract_paper_topics(title, tldr)
    if rule_topics:
        return rule_topics, "rule"
    return [], "none"


def extract_venue_signal(comment: str) -> Tuple[str, bool, bool]:
    """Extract top-venue badge (e.g. 'CVPR 2025 Oral') from arXiv comment."""
    if not comment:
        return "", False, False
    m = TOP_VENUE_RE.search(comment)
    if not m:
        return "", False, False
    venue = VENUE_CANONICAL.get(m.group(1).lower(), m.group(1).upper())
    year = m.group(2) or ""
    om = ORAL_DISTINCTION_RE.search(comment)
    distinction = om.group(1).title() if om else ""
    parts = [venue]
    if year:
        parts.append(year)
    if distinction:
        parts.append(distinction)
    return " ".join(parts), True, bool(distinction)


def normalize_org_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def is_org_like_login(login: str) -> bool:
    low = login.lower()
    if PERSONAL_BIRTHYEAR_RE.search(low):
        return False
    if normalize_org_slug(low) in KNOWN_ORG_HINTS:
        return True
    if any(h in low for h in ORG_LOGIN_SUBSTRINGS):
        return True
    if ORG_TOKEN_RE.search(low):
        return True
    return False


def is_org_like_author(name: str) -> bool:
    s = name.strip()
    if not s or len(s) < 2:
        return True
    if s.lower() in ("et al.", "et al", "anonymous", "authors"):
        return True
    if ORG_LIKE_AUTHOR_RE.search(s):
        return True
    if " " not in s and len(s) >= 3:
        return True
    return False


def extract_institutional_page_org(project_pages: List[str]) -> Optional[Dict[str, str]]:
    """Extract lab/org signal from clearly institutional project page domains."""
    for u in project_pages or []:
        parsed = urllib.parse.urlparse(u)
        host = parsed.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        if not host:
            continue
        if host.endswith(".github.io"):
            sub = host[: -len(".github.io")]
            if sub and is_org_like_login(sub):
                return {
                    "slug": normalize_org_slug(sub),
                    "name": sub,
                    "handle": sub,
                    "source": "project_page",
                    "url": f"https://github.com/{sub}",
                    "homepage": f"https://{host}",
                }
            continue
        if any(host == g or host.endswith("." + g) for g in GENERIC_HOSTS):
            continue
        parts = host.split(".")
        if len(parts) >= 3 and parts[-1] == "edu":
            lab_label = ".".join(parts[: min(3, len(parts))])
            return {
                "slug": normalize_org_slug(lab_label),
                "name": lab_label,
                "handle": lab_label,
                "source": "edu_domain",
                "url": f"https://{host}",
                "homepage": f"https://{host}",
            }
        if "research" in host or "labs" in host or "ai" in parts[0]:
            root = ".".join(parts[-2:]) if len(parts) >= 2 else host
            return {
                "slug": normalize_org_slug(root.split(".")[0]),
                "name": root,
                "handle": root,
                "source": "project_page",
                "url": f"https://{host}",
                "homepage": f"https://{host}",
            }
    return None


def extract_orgs_from_paper(
    *,
    links: Dict[str, Any],
    raw_text: str,
    authors: List[str],
    gh_metrics: Optional[Dict[str, Dict[str, Any]]] = None,
    hf_paper: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], bool, str]:
    """Extract deduplicated candidate Org entities + code flag + primary repo URL from a paper."""
    gh_metrics = gh_metrics or {}
    orgs_by_slug: Dict[str, Dict[str, Any]] = {}
    has_code = False
    primary_code_url = ""

    # Collect GitHub repo pairs from structured links + raw text (summary/comment/code_url)
    gh_pairs: List[Tuple[str, str, str]] = []  # (owner, repo, url)
    seen_repo_keys: Set[str] = set()
    for repo_url in links.get("code_repos") or []:
        path = repo_url.replace("https://github.com/", "").strip("/")
        parts = path.split("/")
        if len(parts) >= 2:
            key = f"{parts[0]}/{parts[1]}".lower()
            if key not in seen_repo_keys:
                seen_repo_keys.add(key)
                gh_pairs.append((parts[0], parts[1], f"https://github.com/{parts[0]}/{parts[1]}"))

    if raw_text:
        for owner, repo in GH_URL_RE.findall(raw_text):
            repo_clean = repo.rstrip(".,;:)]}>").removesuffix(".git")
            if not repo_clean:
                continue
            key = f"{owner}/{repo_clean}".lower()
            if key not in seen_repo_keys:
                seen_repo_keys.add(key)
                gh_pairs.append((owner, repo_clean, f"https://github.com/{owner}/{repo_clean}"))

    if gh_pairs:
        has_code = True
        primary_code_url = gh_pairs[0][2]

    # 1. GitHub owners (verified Organizations, org-like handles, or candidate shared-lab handles)
    for owner_login, repo_name, repo_url in gh_pairs:
        full_key = f"{owner_login}/{repo_name}".lower()
        meta = gh_metrics.get(full_key) or {}
        owner_type = meta.get("owner_type") or ""
        verified_org = owner_type == "Organization"
        verified_user = owner_type == "User"
        if verified_user:
            continue

        login_exact = meta.get("owner_login") or owner_login
        display_name = meta.get("owner_name") or login_exact
        slug = normalize_org_slug(login_exact)
        if not slug:
            continue

        org_like = verified_org or is_org_like_login(login_exact)
        source = "github_org" if verified_org else ("github_org_inferred" if org_like else "github_candidate")
        existing = orgs_by_slug.get(slug)
        if existing is None:
            orgs_by_slug[slug] = {
                "slug": slug,
                "name": display_name,
                "handle": login_exact,
                "source": source,
                "url": f"https://github.com/{login_exact}",
                "homepage": "",
                "hf_url": "",
                "bio": meta.get("owner_bio") or "",
            }
        else:
            if existing["source"] != "github_org" and verified_org:
                existing["source"] = "github_org"
                existing["name"] = display_name
            if meta.get("owner_bio") and not existing["bio"]:
                existing["bio"] = meta["owner_bio"]

    # 2. github.io Lab subdomains (strong signal across historical arXiv papers!)
    ghio_subs: Set[str] = set()
    for u in links.get("project_pages") or []:
        m = GHIO_URL_RE.match(u)
        if m:
            ghio_subs.add(m.group(1))
    if raw_text:
        for sub in GHIO_URL_RE.findall(raw_text):
            ghio_subs.add(sub)
    if ghio_subs:
        has_code = True

    for sub in ghio_subs:
        if not is_org_like_login(sub):
            continue
        slug = normalize_org_slug(sub)
        if not slug:
            continue
        hp = f"https://{sub}.github.io"
        if slug in orgs_by_slug:
            if not orgs_by_slug[slug].get("homepage"):
                orgs_by_slug[slug]["homepage"] = hp
            if orgs_by_slug[slug]["source"] == "github_candidate":
                orgs_by_slug[slug]["source"] = "github_org_inferred"
        else:
            orgs_by_slug[slug] = {
                "slug": slug,
                "name": sub,
                "handle": sub,
                "source": "project_page",
                "url": f"https://github.com/{sub}",
                "homepage": hp,
                "hf_url": "",
                "bio": "",
            }

    # 3. Hugging Face Organizations (from HF paper org, HF assets, or HF URLs in text)
    if isinstance(hf_paper, dict) and isinstance(hf_paper.get("organization"), dict):
        org_info = hf_paper["organization"]
        hf_name = str(org_info.get("name") or "").strip()
        hf_full = str(org_info.get("fullname") or hf_name).strip()
        slug = normalize_org_slug(hf_name)
        if slug and hf_name.lower() not in HF_RESERVED_NS:
            has_code = True
            if slug in orgs_by_slug:
                orgs_by_slug[slug]["hf_url"] = f"https://huggingface.co/{hf_name}"
                if orgs_by_slug[slug]["source"] == "github_candidate":
                    orgs_by_slug[slug]["source"] = "hf_org"
            else:
                orgs_by_slug[slug] = {
                    "slug": slug,
                    "name": hf_full,
                    "handle": hf_name,
                    "source": "hf_org",
                    "url": f"https://huggingface.co/{hf_name}",
                    "homepage": "",
                    "hf_url": f"https://huggingface.co/{hf_name}",
                    "bio": "",
                }

    has_verified_org = any(o["source"] in ("github_org", "hf_org") for o in orgs_by_slug.values())

    hf_namespaces: Set[str] = set()
    for asset in links.get("hf_assets") or []:
        aid = str(asset.get("id") or "")
        if "/" in aid:
            hf_namespaces.add(aid.split("/")[0])
            has_code = True
    if raw_text:
        for ns, _ in HF_URL_RE.findall(raw_text):
            hf_namespaces.add(ns)
            has_code = True

    for ns in hf_namespaces:
        if ns.lower() in HF_RESERVED_NS:
            continue
        if is_org_like_login(ns):
            slug = normalize_org_slug(ns)
            if not slug:
                continue
            if slug in orgs_by_slug:
                if not orgs_by_slug[slug].get("hf_url"):
                    orgs_by_slug[slug]["hf_url"] = f"https://huggingface.co/{ns}"
            elif not has_verified_org:
                # Only infer a new HF org when no authoritative GitHub/HF Paper org is already verified
                orgs_by_slug[slug] = {
                    "slug": slug,
                    "name": ns,
                    "handle": ns,
                    "source": "hf_org_inferred",
                    "url": f"https://huggingface.co/{ns}",
                    "homepage": "",
                    "hf_url": f"https://huggingface.co/{ns}",
                    "bio": "",
                }

    # 4. Institutional Project Page domain (only if no non-candidate org found yet)
    has_strong_org = any(o["source"] != "github_candidate" for o in orgs_by_slug.values())
    if not has_strong_org:
        pp_org = extract_institutional_page_org(links.get("project_pages") or [])
        if pp_org and pp_org["slug"]:
            has_code = True
            orgs_by_slug.setdefault(pp_org["slug"], {**pp_org, "hf_url": "", "bio": ""})

    # 5. Organization-like team byline in authors (e.g., "Qwen Team", "DeepSeek-AI")
    if authors and is_org_like_author(authors[-1]) and len(authors[-1]) <= 40:
        team_name = authors[-1].strip()
        slug = normalize_org_slug(team_name)
        if slug and team_name.lower() not in ("et al.", "et al", "anonymous") and slug not in orgs_by_slug:
            orgs_by_slug[slug] = {
                "slug": slug,
                "name": team_name,
                "handle": team_name,
                "source": "team_byline",
                "url": "",
                "homepage": "",
                "hf_url": "",
                "bio": "",
            }

    return list(orgs_by_slug.values()), has_code, primary_code_url


def build_paper_stub(
    item: Dict[str, Any],
    gh_metrics: Optional[Dict[str, Dict[str, Any]]] = None,
    hf_paper: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Create a compact paper record with extracted Org entities, topics, and venue signals."""
    links = item.get("links") or {}
    heat = item.get("heat") or {}
    authors = item.get("authors") or []
    if isinstance(authors, str):
        authors = [a.strip() for a in authors.split(",") if a.strip()]

    raw_text = " ".join(
        filter(None, [item.get("code_url") or "", item.get("comment") or "", item.get("summary") or ""])
    )
    all_orgs, has_code, primary_code = extract_orgs_from_paper(
        links=links,
        raw_text=raw_text,
        authors=authors,
        gh_metrics=gh_metrics,
        hf_paper=hf_paper,
    )
    if item.get("orgs"):
        by_slug = {o["slug"]: o for o in all_orgs if o.get("slug")}
        for prev_o in item["orgs"]:
            s = prev_o.get("slug")
            if not s:
                continue
            if s not in by_slug:
                by_slug[s] = dict(prev_o)
            else:
                if prev_o.get("bio") and not by_slug[s].get("bio"):
                    by_slug[s]["bio"] = prev_o["bio"]
                if prev_o.get("source") == "github_org":
                    by_slug[s]["source"] = "github_org"
        all_orgs = list(by_slug.values())
    strong_orgs = [o for o in all_orgs if o.get("source") != "github_candidate"]

    compact_authors = (authors[:6] + authors[-4:]) if len(authors) > 10 else authors
    tldr_raw = str(item.get("tldr") or "").strip()
    tldr_compact = (tldr_raw[:240].rstrip() + "...") if len(tldr_raw) > 240 else tldr_raw
    topics, topic_source = resolve_paper_topics(item.get("ai_topics"), item.get("title", ""), tldr_raw)
    venue_label, has_venue, has_oral = extract_venue_signal(item.get("comment") or "")
    if not has_venue and links.get("venue_hints"):
        venue_label = str(links["venue_hints"][0])
        has_venue = True

    compact_links: Dict[str, Any] = {}
    if links.get("code_repos"):
        compact_links["code_repos"] = list(links["code_repos"])[:2]
    elif primary_code:
        compact_links["code_repos"] = [primary_code]
    if links.get("hf_paper"):
        compact_links["hf_paper"] = links["hf_paper"]
    if links.get("hf_assets"):
        compact_links["hf_assets"] = list(links["hf_assets"])[:2]
    if links.get("project_pages"):
        compact_links["project_pages"] = list(links["project_pages"])[:1]

    return {
        "id": item["id"],
        "date": item.get("date", ""),
        "title": item.get("title", ""),
        "authors": compact_authors,
        "categories": item.get("categories") or [],
        "topics": topics,
        "topic_source": topic_source,
        "venue": venue_label,
        "has_venue": has_venue,
        "has_oral": has_oral,
        "has_code": has_code or bool(compact_links),
        "abs": item.get("abs") or f"https://arxiv.org/abs/{item['id']}",
        "tldr": tldr_compact,
        "score": round(float(heat.get("score") or 0.0), 1),
        "velocity": round(float(heat.get("velocity") or 0.0), 1),
        "stars": int(heat.get("stars") or item.get("code_stars") or 0),
        "forks": int(heat.get("forks") or 0),
        "hf_upvotes": int(heat.get("hf_upvotes") or 0),
        "hf_asset_likes": int(heat.get("hf_asset_likes") or 0),
        "hf_daily": bool(heat.get("hf_daily")),
        "links": compact_links,
        "orgs": strong_orgs,
        "_all_orgs": all_orgs,
    }


def compute_lead_score(papers: List[Dict[str, Any]]) -> float:
    """Short-window heat leadership score (kept for backward compatibility & tests)."""
    if not papers:
        return 0.0
    sorted_scores = sorted((float(p.get("score") or 0.0) for p in papers), reverse=True)
    weighted_sum = 0.0
    for idx, sc in enumerate(sorted_scores):
        weight = 1.0 if idx < 8 else (0.5 if idx < 16 else 0.25)
        weighted_sum += sc * weight

    n = len(sorted_scores)
    hot_cnt = sum(1 for s in sorted_scores if s >= 25.0)
    if n == 1:
        multiplier = 0.72
    else:
        multiplier = 1.0 + 0.18 * math.log1p(hot_cnt) + 0.08 * math.log1p(n - 1)
    return round(weighted_sum * multiplier, 1)


def compute_influence_breakdown(
    *,
    papers: int,
    active_months: int,
    venue_papers: int = 0,
    oral_papers: int = 0,
    code_papers: int = 0,
    stars: int = 0,
    forks: int = 0,
    hf: int = 0,
    hf_daily_papers: int = 0,
    hot_papers: int = 0,
    heat_sum: float = 0.0,
    peak_heat: float = 0.0,
    velocity_sum: float = 0.0,
    recent_90d: int = 0,
    specialization_ratio: Optional[float] = None,
) -> Dict[str, float]:
    """Fused 0-100 Influence Index: Open-Source/HF Community (50) + Academic Depth (30) + Trending Momentum (20)."""
    if papers <= 0:
        return {"total": 0.0, "academic": 0.0, "community": 0.0, "momentum": 0.0}

    community = min(
        50.0,
        14.0 * (math.log1p(code_papers) / math.log1p(40))
        + 18.0 * (math.log1p(stars) / math.log1p(6000))
        + 5.0 * (math.log1p(forks) / math.log1p(500))
        + 9.0 * (math.log1p(hf) / math.log1p(300))
        + 4.0 * (math.log1p(hf_daily_papers) / math.log1p(5)),
    )

    academic = min(
        30.0,
        10.0 * (math.log1p(papers) / math.log1p(80))
        + 6.0 * (min(active_months, 18) / 18.0)
        + 10.0 * (math.log1p(venue_papers) / math.log1p(15))
        + 4.0 * (math.log1p(oral_papers) / math.log1p(4)),
    )

    momentum = min(
        20.0,
        6.0 * (math.log1p(hot_papers) / math.log1p(8))
        + 5.0 * (min(peak_heat, 90.0) / 90.0)
        + 3.0 * (math.log1p(heat_sum) / math.log1p(300))
        + 2.0 * (math.log1p(velocity_sum) / math.log1p(30))
        + 4.0 * (math.log1p(recent_90d) / math.log1p(10)),
    )

    raw_total = academic + community + momentum
    if specialization_ratio is not None:
        # Reward genuine domain specialists inside per-Area leaderboards while staying on 0-100 scale
        spec_mult = 0.85 + 0.30 * max(0.0, min(1.0, specialization_ratio))
        total = min(100.0, raw_total * spec_mult)
    else:
        total = min(100.0, raw_total)

    return {
        "total": round(total, 1),
        "academic": round(academic, 1),
        "community": round(community, 1),
        "momentum": round(momentum, 1),
    }


def compute_authority_score(
    *,
    papers: int,
    active_months: int,
    venue_papers: int = 0,
    oral_papers: int = 0,
    code_papers: int = 0,
    stars: int = 0,
    forks: int = 0,
    hf: int = 0,
    hf_daily_papers: int = 0,
    hot_papers: int = 0,
    heat_sum: float = 0.0,
    peak_heat: float = 0.0,
    velocity_sum: float = 0.0,
    recent_90d: int = 0,
    specialization_ratio: Optional[float] = None,
) -> float:
    """Return fused 0-100 Influence Index (wrapper around `compute_influence_breakdown`)."""
    return compute_influence_breakdown(
        papers=papers,
        active_months=active_months,
        venue_papers=venue_papers,
        oral_papers=oral_papers,
        code_papers=code_papers,
        stars=stars,
        forks=forks,
        hf=hf,
        hf_daily_papers=hf_daily_papers,
        hot_papers=hot_papers,
        heat_sum=heat_sum,
        peak_heat=peak_heat,
        velocity_sum=velocity_sum,
        recent_90d=recent_90d,
        specialization_ratio=specialization_ratio,
    )["total"]


# ==================== Permanent All-Time Incremental Rollup ====================

def _paper_rep_rank(p: Dict[str, Any]) -> Tuple[str, float]:
    """Rank papers for Recent Activity (最近动向): newest date first, breaking ties by heat/venue/stars."""
    score = (
        float(p.get("score") or 0.0) * 1.0
        + (30.0 if p.get("has_oral") else 0.0)
        + (18.0 if p.get("has_venue") else 0.0)
        + math.log1p(int(p.get("stars") or 0)) * 4.0
        + (6.0 if p.get("has_code") else 0.0)
        + (2.0 if p.get("topic_source") == "llm" else 0.0)
    )
    return (str(p.get("date") or ""), score)


def _compact_rep_paper(stub: Dict[str, Any]) -> Dict[str, Any]:
    """Strip internal/redundant fields from a paper stub before storing in archive/leaders."""
    tldr = stub.get("tldr") or ""
    if len(tldr) > 180:
        tldr = tldr[:180].rstrip() + "..."
    out: Dict[str, Any] = {
        "id": stub["id"],
        "date": stub.get("date", ""),
        "title": stub.get("title", ""),
        "authors": (stub.get("authors") or [])[:5],
        "categories": (stub.get("categories") or [])[:2],
        "topics": stub.get("topics") or [],
        "topic_source": stub.get("topic_source") or "none",
        "tldr": tldr,
    }
    if stub.get("venue"):
        out["venue"] = stub["venue"]
    if stub.get("has_venue"):
        out["has_venue"] = True
    if stub.get("has_oral"):
        out["has_oral"] = True
    if stub.get("has_code"):
        out["has_code"] = True
    sc = round(float(stub.get("score") or 0.0), 1)
    if sc > 0:
        out["score"] = sc
    if int(stub.get("stars") or 0) > 0:
        out["stars"] = int(stub["stars"])
    if int(stub.get("hf_upvotes") or 0) > 0:
        out["hf_upvotes"] = int(stub["hf_upvotes"])
    if int(stub.get("hf_asset_likes") or 0) > 0:
        out["hf_asset_likes"] = int(stub["hf_asset_likes"])
    if stub.get("hf_daily"):
        out["hf_daily"] = True
    if stub.get("links"):
        out["links"] = stub["links"]
    return out


def _merge_rep_papers(existing: List[Dict[str, Any]], new_paper: Dict[str, Any], limit: int = 10) -> List[Dict[str, Any]]:
    """Insert or update a recent paper, keeping the newest overall + newest per-area activity."""
    by_id = {p["id"]: p for p in existing}
    prev = by_id.get(new_paper["id"])
    if prev is None or _paper_rep_rank(new_paper) >= _paper_rep_rank(prev):
        by_id[new_paper["id"]] = new_paper

    if len(by_id) <= limit:
        return sorted(by_id.values(), key=_paper_rep_rank, reverse=True)

    ranked = sorted(by_id.values(), key=_paper_rep_rank, reverse=True)
    kept: Dict[str, Dict[str, Any]] = {}
    # Always keep the 5 newest papers overall
    for p in ranked[:5]:
        kept[p["id"]] = p
    # Ensure at least the newest paper per represented area when room allows
    seen_areas: Set[str] = set()
    for p in ranked:
        for tid in p.get("topics") or []:
            if tid not in seen_areas and len(kept) < limit:
                kept[p["id"]] = p
                seen_areas.add(tid)
    # Fill remaining slots by recency
    for p in ranked:
        if len(kept) >= limit:
            break
        kept[p["id"]] = p
    return sorted(kept.values(), key=_paper_rep_rank, reverse=True)


def _new_org_bucket(o: Dict[str, Any], date_iso: str) -> Dict[str, Any]:
    return {
        "slug": o["slug"],
        "name": o.get("name") or o["slug"],
        "handle": o.get("handle") or o.get("name") or o["slug"],
        "source": o.get("source") or "github_org_inferred",
        "url": o.get("url") or "",
        "homepage": o.get("homepage") or "",
        "hf_url": o.get("hf_url") or "",
        "bio": o.get("bio") or "",
        "first_seen": date_iso,
        "last_seen": date_iso,
        "papers": 0,
        "code_papers": 0,
        "venue_papers": 0,
        "oral_papers": 0,
        "hot_papers": 0,
        "heat_sum": 0.0,
        "peak_heat": 0.0,
        "velocity_sum": 0.0,
        "stars": 0,
        "forks": 0,
        "hf": 0,
        "hf_daily_papers": 0,
        "month_counts": {},
        "cat_counts": {},
        "area_stats": {},
        "pi_counts": {},
        "first_authors": [],
        "phrase_counts": {},
        "rep_papers": [],
    }


def _new_pi_bucket(pi_name: str, date_iso: str) -> Dict[str, Any]:
    return {
        "name": pi_name,
        "first_seen": date_iso,
        "last_seen": date_iso,
        "homepage": "",
        "papers": 0,
        "code_papers": 0,
        "venue_papers": 0,
        "oral_papers": 0,
        "hot_papers": 0,
        "heat_sum": 0.0,
        "peak_heat": 0.0,
        "velocity_sum": 0.0,
        "stars": 0,
        "forks": 0,
        "hf": 0,
        "hf_daily_papers": 0,
        "month_counts": {},
        "cat_counts": {},
        "area_stats": {},
        "org_counts": {},
        "coauthor_counts": {},
        "phrase_counts": {},
        "rep_papers": [],
    }


def _fold_paper_into_buckets(
    stub: Dict[str, Any],
    orgs_map: Dict[str, Dict[str, Any]],
    pis_map: Dict[str, Dict[str, Any]],
    phrase_df: Dict[str, int],
) -> None:
    """Fold a single paper stub into Org and PI cumulative buckets."""
    d = stub.get("date") or ""
    ym = d[:7]
    sc = float(stub.get("score") or 0.0)
    vel = float(stub.get("velocity") or 0.0)
    stars = int(stub.get("stars") or 0)
    forks = int(stub.get("forks") or 0)
    hf = int(stub.get("hf_upvotes") or 0) + int(stub.get("hf_asset_likes") or 0)
    is_hf_daily = bool(stub.get("hf_daily"))
    has_code = bool(stub.get("has_code"))
    has_venue = bool(stub.get("has_venue"))
    has_oral = bool(stub.get("has_oral"))
    is_hot = sc >= 25.0
    cats = stub.get("categories") or []
    primary_cat = cats[0] if cats else ""
    topics = stub.get("topics") or []
    authors = stub.get("authors") or []
    first_author = authors[0].strip().lower() if authors else ""
    pi_name = authors[-1].strip() if (authors and not is_org_like_author(authors[-1])) else ""

    rep = _compact_rep_paper(stub)
    phs = extract_title_phrases(stub.get("title") or "")
    for k, _ in set(phs):
        phrase_df[k] = phrase_df.get(k, 0) + 1
    hw = math.log1p(max(sc, 0.0) + 5.0)

    def _bump_common(b: Dict[str, Any]) -> None:
        if d:
            if not b.get("first_seen") or d < b["first_seen"]:
                b["first_seen"] = d
            if not b.get("last_seen") or d > b["last_seen"]:
                b["last_seen"] = d
        b["papers"] += 1
        if has_code:
            b["code_papers"] += 1
        if has_venue:
            b["venue_papers"] += 1
        if has_oral:
            b["oral_papers"] += 1
        if is_hot:
            b["hot_papers"] += 1
        b["heat_sum"] = round(float(b.get("heat_sum") or 0.0) + sc, 1)
        b["peak_heat"] = round(max(float(b.get("peak_heat") or 0.0), sc), 1)
        b["velocity_sum"] = round(float(b.get("velocity_sum") or 0.0) + vel, 1)
        b["stars"] = int(b.get("stars") or 0) + stars
        b["forks"] = int(b.get("forks") or 0) + forks
        b["hf"] = int(b.get("hf") or 0) + hf
        if is_hf_daily:
            b["hf_daily_papers"] = int(b.get("hf_daily_papers") or 0) + 1
        if ym:
            b["month_counts"][ym] = b["month_counts"].get(ym, 0) + 1
        if primary_cat:
            b["cat_counts"][primary_cat] = b["cat_counts"].get(primary_cat, 0) + 1
        for rank, tid in enumerate(topics):
            ast = b["area_stats"].setdefault(
                tid,
                {"p": 0, "v": 0, "o": 0, "c": 0, "h": 0, "hs": 0.0, "pk": 0.0, "vs": 0.0, "st": 0, "fk": 0, "hf": 0, "hd": 0, "m": []},
            )
            ast["p"] += 1
            if has_venue:
                ast["v"] += 1
            if has_oral:
                ast["o"] += 1
            if has_code:
                ast["c"] += 1
            if is_hot:
                ast["h"] += 1
            ast["hs"] = round(float(ast.get("hs") or 0.0) + sc, 1)
            ast["pk"] = round(max(float(ast.get("pk") or 0.0), sc), 1)
            ast["vs"] = round(float(ast.get("vs") or 0.0) + vel, 1)
            ast["st"] = int(ast.get("st") or 0) + stars
            ast["fk"] = int(ast.get("fk") or 0) + forks
            ast["hf"] = int(ast.get("hf") or 0) + hf
            if is_hf_daily:
                ast["hd"] = int(ast.get("hd") or 0) + 1
            if ym and ym not in ast["m"]:
                ast["m"].append(ym)
        for _, disp in phs[:4]:
            b["phrase_counts"][disp] = round(float(b["phrase_counts"].get(disp, 0.0)) + hw, 2)
        b["rep_papers"] = _merge_rep_papers(b["rep_papers"], rep, limit=10)

    # 1. Fold into candidate Orgs (deduplicated per paper)
    paper_org_names: List[str] = []
    paper_org_homepages: List[str] = []
    seen_slugs: Set[str] = set()
    for o in stub.get("_all_orgs") or stub.get("orgs") or []:
        slug = o.get("slug")
        if not slug or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        b = orgs_map.get(slug)
        if b is None:
            b = _new_org_bucket(o, d)
            orgs_map[slug] = b
        else:
            # Upgrade source priority: github_org > hf_org > github_org_inferred > project_page > github_candidate
            prio = {"github_org": 5, "hf_org": 4, "github_org_inferred": 3, "hf_org_inferred": 3, "project_page": 2, "edu_domain": 2, "team_byline": 2, "github_candidate": 1}
            if prio.get(o.get("source", ""), 0) > prio.get(b.get("source", ""), 0):
                b["source"] = o["source"]
                if o.get("name"):
                    b["name"] = o["name"]
                if o.get("url"):
                    b["url"] = o["url"]
            if o.get("homepage") and not b.get("homepage"):
                b["homepage"] = o["homepage"]
            if o.get("hf_url") and not b.get("hf_url"):
                b["hf_url"] = o["hf_url"]
            if o.get("bio") and not b.get("bio"):
                b["bio"] = o["bio"]
        _bump_common(b)
        if pi_name:
            b["pi_counts"][pi_name] = b["pi_counts"].get(pi_name, 0) + 1
        if first_author and first_author not in b["first_authors"] and len(b["first_authors"]) < 10:
            b["first_authors"].append(first_author)
        if o.get("source") != "github_candidate":
            paper_org_names.append(b["name"])
            if b.get("homepage"):
                paper_org_homepages.append(b["homepage"])

    # 2. Fold into PI Research Group (last author)
    if pi_name:
        pk = pi_name.lower()
        pb = pis_map.get(pk)
        if pb is None:
            pb = _new_pi_bucket(pi_name, d)
            pis_map[pk] = pb
        _bump_common(pb)
        for oname in set(paper_org_names):
            pb["org_counts"][oname] = pb["org_counts"].get(oname, 0) + 1
        if paper_org_homepages and not pb.get("homepage"):
            pb["homepage"] = paper_org_homepages[0]
        for co in authors[:-1]:
            co_clean = co.strip()
            if co_clean and co_clean.lower() != pk:
                pb["coauthor_counts"][co_clean] = pb["coauthor_counts"].get(co_clean, 0) + 1


def _trim_dict_top_k(d: Dict[str, Any], k: int) -> Dict[str, Any]:
    if len(d) <= k:
        return d
    return dict(sorted(d.items(), key=lambda kv: kv[1], reverse=True)[:k])


def _compact_archive(archive: Dict[str, Any], today: dt.date) -> None:
    """Keep permanent archive lean forever by trimming tail maps and capping rep papers."""
    cutoff_90d = (today - dt.timedelta(days=90)).isoformat()

    def _trim_reps(b: Dict[str, Any], is_major: bool) -> None:
        reps = b.get("rep_papers") or []
        cap = 6 if is_major else 2
        trimmed = reps[:cap]
        if not is_major:
            # Drop verbose tldr/authors on small tail entities (re-enriched if they grow into top ranks)
            trimmed = [
                {k: v for k, v in p.items() if k not in ("tldr", "authors")}
                for p in trimmed
            ]
        b["rep_papers"] = trimmed

    # Compact Orgs: keep all 2+ paper orgs forever, or 1-paper orgs within 90d (or top venue)
    kept_orgs: Dict[str, Dict[str, Any]] = {}
    for slug, b in (archive.get("orgs") or {}).items():
        if b["papers"] >= 2 or b.get("last_seen", "") >= cutoff_90d or b.get("venue_papers", 0) > 0:
            is_major = b["papers"] >= 5 or b.get("venue_papers", 0) >= 2
            b["pi_counts"] = _trim_dict_top_k(b.get("pi_counts") or {}, 8 if is_major else 3)
            b["phrase_counts"] = _trim_dict_top_k(b.get("phrase_counts") or {}, 12 if is_major else 4)
            b["cat_counts"] = _trim_dict_top_k(b.get("cat_counts") or {}, 4)
            _trim_reps(b, is_major)
            kept_orgs[slug] = b
    archive["orgs"] = kept_orgs

    # Compact PIs: keep all 2+ paper PIs forever, or 1-paper PIs within 90d
    kept_pis: Dict[str, Dict[str, Any]] = {}
    for pk, b in (archive.get("pis") or {}).items():
        if b["papers"] >= 2 or b.get("last_seen", "") >= cutoff_90d:
            is_major = b["papers"] >= 8 or b.get("venue_papers", 0) >= 3
            b["org_counts"] = _trim_dict_top_k(b.get("org_counts") or {}, 5 if is_major else 2)
            b["coauthor_counts"] = _trim_dict_top_k(b.get("coauthor_counts") or {}, 8 if is_major else 3)
            b["phrase_counts"] = _trim_dict_top_k(b.get("phrase_counts") or {}, 12 if is_major else 4)
            b["cat_counts"] = _trim_dict_top_k(b.get("cat_counts") or {}, 4)
            _trim_reps(b, is_major)
            kept_pis[pk] = b
    archive["pis"] = kept_pis

    # Trim phrase_df to phrases appearing >= 3 times (keeps DF map ultra-compact)
    archive["phrase_df"] = {k: v for k, v in (archive.get("phrase_df") or {}).items() if v >= 3}


def discover_all_data_files(data_dir: Path, preferred_lang: str = "Chinese") -> List[Tuple[str, Path]]:
    """Discover the single best JSONL file per date across the entire historical `data/` directory."""
    if not data_dir.exists():
        return []
    date_re = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:_AI_enhanced_([A-Za-z]+))?\.jsonl$")
    by_date: Dict[str, List[Tuple[int, Path]]] = {}
    for entry in data_dir.iterdir():
        if not entry.is_file():
            continue
        m = date_re.match(entry.name)
        if not m:
            continue
        d, lang = m.group(1), m.group(2)
        prio = 3 if lang == preferred_lang else (2 if lang else 1)
        by_date.setdefault(d, []).append((prio, entry))
    return [(d, max(cands, key=lambda x: x[0])[1]) for d, cands in sorted(by_date.items())]


def update_labs_archive(
    *,
    existing_archive: Dict[str, Any],
    data_dir: Path,
    heat_by_date_dir: Optional[Path],
    active_dates: Set[str],
    today: dt.date,
    load_jsonl_fn: Any,
    load_json_fn: Any,
    preferred_lang: str = "Chinese",
) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """Permanently roll up every historical date older than `active_dates` exactly ONCE.

    - Already-processed dates are skipped with 0 disk I/O.
    - If `topics.json` changed (`topics_hash` mismatch) and `data_dir` exists, cleanly rebuilds
      the archive once so all historical counts reflect the updated taxonomy.
    """
    needs_reset = (
        not existing_archive
        or existing_archive.get("schema_version") != 4
        or existing_archive.get("topics_hash") != TOPICS_HASH
    )
    if needs_reset:
        archive: Dict[str, Any] = {
            "schema_version": 4,
            "topics_hash": TOPICS_HASH,
            "updated_at": "",
            "processed_dates": [],
            "total_papers": 0,
            "llm_papers": 0,
            "rule_papers": 0,
            "venue_papers": 0,
            "code_papers": 0,
            "area_totals": {},
            "phrase_df": {},
            "orgs": {},
            "pis": {},
        }
    else:
        archive = existing_archive

    processed_set: Set[str] = set(archive.get("processed_dates") or [])
    all_files = discover_all_data_files(data_dir, preferred_lang=preferred_lang)
    newly_archived_dates = 0
    newly_archived_papers = 0

    orgs_map = archive["orgs"]
    pis_map = archive["pis"]
    phrase_df = archive["phrase_df"]
    area_totals = archive["area_totals"]

    for d, jpath in all_files:
        if d > today.isoformat() or d in active_dates or d in processed_set:
            continue
        # Load final frozen heat signals for this historical date if available
        heat_map: Dict[str, Any] = {}
        if heat_by_date_dir:
            hfile = heat_by_date_dir / f"{d}.json"
            if hfile.exists():
                heat_map = (load_json_fn(hfile, {}) or {}).get("papers") or {}

        raw_papers = load_jsonl_fn(jpath, d)
        seen_day_ids: Set[str] = set()
        for p in raw_papers:
            pid = p.get("id")
            if not pid or pid in seen_day_ids:
                continue
            seen_day_ids.add(pid)
            ai = p.get("AI") or {}
            hobj = heat_map.get(pid) or {}
            item = {
                "id": pid,
                "date": d,
                "title": p.get("title") or "",
                "authors": p.get("authors") or [],
                "categories": p.get("categories") or [],
                "comment": p.get("comment") or "",
                "summary": p.get("summary") or "",
                "code_url": p.get("code_url") or "",
                "code_stars": p.get("code_stars") or 0,
                "abs": p.get("abs") or f"https://arxiv.org/abs/{pid}",
                "tldr": ai.get("tldr") or p.get("summary") or "",
                "ai_topics": ai.get("topics") or [],
                "links": hobj.get("links") or {},
                "heat": hobj,
            }
            stub = build_paper_stub(item)
            _fold_paper_into_buckets(stub, orgs_map, pis_map, phrase_df)
            archive["total_papers"] += 1
            if stub["topic_source"] == "llm":
                archive["llm_papers"] += 1
            elif stub["topic_source"] == "rule":
                archive["rule_papers"] += 1
            if stub["has_venue"]:
                archive["venue_papers"] += 1
            if stub["has_code"]:
                archive["code_papers"] += 1
            for tid in stub["topics"]:
                area_totals[tid] = area_totals.get(tid, 0) + 1
            newly_archived_papers += 1

        processed_set.add(d)
        newly_archived_dates += 1

    archive["processed_dates"] = sorted(processed_set)
    archive["updated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if newly_archived_dates > 0:
        _compact_archive(archive, today)

    stats = {
        "reused_dates": len(processed_set) - newly_archived_dates,
        "newly_archived_dates": newly_archived_dates,
        "newly_archived_papers": newly_archived_papers,
        "total_archived_dates": len(processed_set),
    }
    return archive, stats


def _clone_bucket(b: Dict[str, Any]) -> Dict[str, Any]:
    """Lightweight deep-enough copy of an entity bucket for overlaying active 14d papers."""
    out = dict(b)
    out["month_counts"] = dict(b.get("month_counts") or {})
    out["cat_counts"] = dict(b.get("cat_counts") or {})
    out["phrase_counts"] = dict(b.get("phrase_counts") or {})
    out["rep_papers"] = list(b.get("rep_papers") or [])
    out["area_stats"] = {
        k: {**v, "m": list(v.get("m") or [])}
        for k, v in (b.get("area_stats") or {}).items()
    }
    if "pi_counts" in b:
        out["pi_counts"] = dict(b.get("pi_counts") or {})
        out["first_authors"] = list(b.get("first_authors") or [])
    if "org_counts" in b:
        out["org_counts"] = dict(b.get("org_counts") or {})
        out["coauthor_counts"] = dict(b.get("coauthor_counts") or {})
    return out


def _is_qualified_org(b: Dict[str, Any]) -> bool:
    """Filter out personal GitHub user accounts while keeping verified & shared-lab orgs."""
    src = b.get("source") or ""
    if src != "github_candidate":
        return True
    handle = (b.get("handle") or b.get("name") or "").lower()
    if PERSONAL_BIRTHYEAR_RE.search(handle):
        return False
    # Shared lab heuristic: >= 4 papers AND >= 3 distinct first authors
    if b.get("papers", 0) >= 4 and len(b.get("first_authors") or []) >= 3:
        return True
    return False


def _recent_90d_count(month_counts: Dict[str, int], recent_months: Set[str]) -> int:
    return sum(cnt for ym, cnt in month_counts.items() if ym in recent_months)


def _format_org_row(
    b: Dict[str, Any],
    *,
    corpus_df: Counter,
    corpus_size: int,
    recent_months: Set[str],
    area_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    total_p = int(b.get("papers") or 0)
    if total_p <= 0:
        return None
    mc = b.get("month_counts") or {}
    recent_90d = _recent_90d_count(mc, recent_months)

    if area_id is None:
        papers_cnt = total_p
        months_cnt = len(mc)
        venues_cnt = int(b.get("venue_papers") or 0)
        orals_cnt = int(b.get("oral_papers") or 0)
        code_cnt = int(b.get("code_papers") or 0)
        hot_cnt = int(b.get("hot_papers") or 0)
        heat_sum = float(b.get("heat_sum") or 0.0)
        peak_heat = float(b.get("peak_heat") or 0.0)
        velocity_sum = float(b.get("velocity_sum") or 0.0)
        stars_cnt = int(b.get("stars") or 0)
        forks_cnt = int(b.get("forks") or 0)
        hf_cnt = int(b.get("hf") or 0)
        hf_daily_cnt = int(b.get("hf_daily_papers") or 0)
        spec_ratio = None
        rep_list = list(b.get("rep_papers") or [])
    else:
        ast = (b.get("area_stats") or {}).get(area_id)
        if not ast or int(ast.get("p") or 0) <= 0:
            return None
        papers_cnt = int(ast["p"])
        months_cnt = len(ast.get("m") or [])
        venues_cnt = int(ast.get("v") or 0)
        orals_cnt = int(ast.get("o") or 0)
        code_cnt = int(ast.get("c") or 0)
        hot_cnt = int(ast.get("h") or 0)
        heat_sum = float(ast.get("hs") or 0.0)
        peak_heat = float(ast.get("pk") or 0.0)
        velocity_sum = float(ast.get("vs") or 0.0)
        stars_cnt = int(ast.get("st") or 0)
        forks_cnt = int(ast.get("fk") or 0)
        hf_cnt = int(ast.get("hf") or 0)
        hf_daily_cnt = int(ast.get("hd") or 0)
        spec_ratio = papers_cnt / max(1, total_p)
        area_reps = [p for p in (b.get("rep_papers") or []) if area_id in (p.get("topics") or [])]
        rep_list = area_reps if area_reps else list(b.get("rep_papers") or [])

    rep_list = sorted(rep_list, key=_paper_rep_rank, reverse=True)

    if peak_heat <= 0.0 and rep_list:
        peak_heat = max((float(p.get("score") or 0.0) for p in rep_list), default=0.0)
    if hf_daily_cnt == 0 and rep_list:
        hf_daily_cnt = sum(1 for p in rep_list if p.get("hf_daily"))
    peak_heat = round(peak_heat, 1)
    velocity_sum = round(velocity_sum, 1)

    breakdown = compute_influence_breakdown(
        papers=papers_cnt,
        active_months=months_cnt,
        venue_papers=venues_cnt,
        oral_papers=orals_cnt,
        code_papers=code_cnt,
        stars=stars_cnt,
        forks=forks_cnt,
        hf=hf_cnt,
        hf_daily_papers=hf_daily_cnt,
        hot_papers=hot_cnt,
        heat_sum=heat_sum,
        peak_heat=peak_heat,
        velocity_sum=velocity_sum,
        recent_90d=recent_90d,
        specialization_ratio=spec_ratio,
    )

    area_weights = {
        tid: ast["p"] * 1.0 + ast.get("v", 0) * 1.5 + math.log1p(float(ast.get("hs") or 0.0))
        for tid, ast in (b.get("area_stats") or {}).items()
    }
    top_topics = [t for t, _ in sorted(area_weights.items(), key=lambda kv: kv[1], reverse=True)[:3]]
    top_cats = [c for c, _ in sorted((b.get("cat_counts") or {}).items(), key=lambda kv: kv[1], reverse=True)[:3]]
    top_pis = [pi for pi, _ in sorted((b.get("pi_counts") or {}).items(), key=lambda kv: kv[1], reverse=True)[:4]]
    top_kws = extract_keywords_from_phrase_counts(b.get("phrase_counts") or {}, corpus_df, corpus_size, max_keywords=4)

    source = b.get("source") or "github_org_inferred"
    if source == "github_candidate":
        source = "shared_lab"
    subtitle = b.get("bio") or KNOWN_ORG_HINTS.get(b["slug"], "")

    return {
        "slug": b["slug"],
        "name": b["name"],
        "handle": b["handle"],
        "subtitle": subtitle,
        "source": source,
        "url": b.get("url") or "",
        "homepage": b.get("homepage") or "",
        "hf_url": b.get("hf_url") or "",
        "first_seen": (b.get("first_seen") or "")[:7],
        "last_seen": (b.get("last_seen") or "")[:7],
        "lead_score": breakdown["total"],
        "score_breakdown": {
            "academic": breakdown["academic"],
            "community": breakdown["community"],
            "momentum": breakdown["momentum"],
        },
        "paper_count": papers_cnt,
        "total_all_papers": total_p,
        "active_months": months_cnt,
        "recent_90d": recent_90d,
        "venue_count": venues_cnt,
        "oral_count": orals_cnt,
        "code_count": code_cnt,
        "hot_count": hot_cnt,
        "peak_heat": peak_heat,
        "velocity_sum": velocity_sum,
        "avg_heat": round(heat_sum / max(1, papers_cnt), 1),
        "total_stars": stars_cnt,
        "total_forks": forks_cnt,
        "total_hf": hf_cnt,
        "hf_daily_count": hf_daily_cnt,
        "categories": top_cats,
        "topics": top_topics,
        "keywords": top_kws,
        "top_pis": top_pis,
        "paper_ids": [p["id"] for p in rep_list[:5]],
    }


def _format_pi_row(
    b: Dict[str, Any],
    *,
    corpus_df: Counter,
    corpus_size: int,
    recent_months: Set[str],
    area_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    total_p = int(b.get("papers") or 0)
    if total_p <= 0:
        return None
    mc = b.get("month_counts") or {}
    recent_90d = _recent_90d_count(mc, recent_months)

    if area_id is None:
        papers_cnt = total_p
        months_cnt = len(mc)
        venues_cnt = int(b.get("venue_papers") or 0)
        orals_cnt = int(b.get("oral_papers") or 0)
        code_cnt = int(b.get("code_papers") or 0)
        hot_cnt = int(b.get("hot_papers") or 0)
        heat_sum = float(b.get("heat_sum") or 0.0)
        peak_heat = float(b.get("peak_heat") or 0.0)
        velocity_sum = float(b.get("velocity_sum") or 0.0)
        stars_cnt = int(b.get("stars") or 0)
        forks_cnt = int(b.get("forks") or 0)
        hf_cnt = int(b.get("hf") or 0)
        hf_daily_cnt = int(b.get("hf_daily_papers") or 0)
        spec_ratio = None
        rep_list = list(b.get("rep_papers") or [])
    else:
        ast = (b.get("area_stats") or {}).get(area_id)
        if not ast or int(ast.get("p") or 0) <= 0:
            return None
        papers_cnt = int(ast["p"])
        months_cnt = len(ast.get("m") or [])
        venues_cnt = int(ast.get("v") or 0)
        orals_cnt = int(ast.get("o") or 0)
        code_cnt = int(ast.get("c") or 0)
        hot_cnt = int(ast.get("h") or 0)
        heat_sum = float(ast.get("hs") or 0.0)
        peak_heat = float(ast.get("pk") or 0.0)
        velocity_sum = float(ast.get("vs") or 0.0)
        stars_cnt = int(ast.get("st") or 0)
        forks_cnt = int(ast.get("fk") or 0)
        hf_cnt = int(ast.get("hf") or 0)
        hf_daily_cnt = int(ast.get("hd") or 0)
        spec_ratio = papers_cnt / max(1, total_p)
        area_reps = [p for p in (b.get("rep_papers") or []) if area_id in (p.get("topics") or [])]
        rep_list = area_reps if area_reps else list(b.get("rep_papers") or [])

    rep_list = sorted(rep_list, key=_paper_rep_rank, reverse=True)

    if peak_heat <= 0.0 and rep_list:
        peak_heat = max((float(p.get("score") or 0.0) for p in rep_list), default=0.0)
    if hf_daily_cnt == 0 and rep_list:
        hf_daily_cnt = sum(1 for p in rep_list if p.get("hf_daily"))
    peak_heat = round(peak_heat, 1)
    velocity_sum = round(velocity_sum, 1)

    breakdown = compute_influence_breakdown(
        papers=papers_cnt,
        active_months=months_cnt,
        venue_papers=venues_cnt,
        oral_papers=orals_cnt,
        code_papers=code_cnt,
        stars=stars_cnt,
        forks=forks_cnt,
        hf=hf_cnt,
        hf_daily_papers=hf_daily_cnt,
        hot_papers=hot_cnt,
        heat_sum=heat_sum,
        peak_heat=peak_heat,
        velocity_sum=velocity_sum,
        recent_90d=recent_90d,
        specialization_ratio=spec_ratio,
    )

    area_weights = {
        tid: ast["p"] * 1.0 + ast.get("v", 0) * 1.5 + math.log1p(float(ast.get("hs") or 0.0))
        for tid, ast in (b.get("area_stats") or {}).items()
    }
    top_topics = [t for t, _ in sorted(area_weights.items(), key=lambda kv: kv[1], reverse=True)[:3]]
    top_cats = [c for c, _ in sorted((b.get("cat_counts") or {}).items(), key=lambda kv: kv[1], reverse=True)[:3]]
    top_orgs = [o for o, _ in sorted((b.get("org_counts") or {}).items(), key=lambda kv: kv[1], reverse=True)[:3]]
    top_coauthors = [
        co for co, cnt in sorted((b.get("coauthor_counts") or {}).items(), key=lambda kv: kv[1], reverse=True)
        if cnt >= 2 or papers_cnt == 1
    ][:4]
    top_kws = extract_keywords_from_phrase_counts(b.get("phrase_counts") or {}, corpus_df, corpus_size, max_keywords=4)

    return {
        "name": b["name"],
        "homepage": b.get("homepage") or "",
        "first_seen": (b.get("first_seen") or "")[:7],
        "last_seen": (b.get("last_seen") or "")[:7],
        "lead_score": breakdown["total"],
        "score_breakdown": {
            "academic": breakdown["academic"],
            "community": breakdown["community"],
            "momentum": breakdown["momentum"],
        },
        "paper_count": papers_cnt,
        "total_all_papers": total_p,
        "active_months": months_cnt,
        "recent_90d": recent_90d,
        "venue_count": venues_cnt,
        "oral_count": orals_cnt,
        "code_count": code_cnt,
        "hot_count": hot_cnt,
        "peak_heat": peak_heat,
        "velocity_sum": velocity_sum,
        "avg_heat": round(heat_sum / max(1, papers_cnt), 1),
        "total_stars": stars_cnt,
        "total_forks": forks_cnt,
        "total_hf": hf_cnt,
        "hf_daily_count": hf_daily_cnt,
        "categories": top_cats,
        "topics": top_topics,
        "keywords": top_kws,
        "associated_orgs": top_orgs,
        "coauthors": top_coauthors,
        "paper_ids": [p["id"] for p in rep_list[:5]],
    }


def build_leaders_payload(
    *,
    archive: Dict[str, Any],
    active_window_papers: List[Dict[str, Any]],
    registry_entries: Dict[str, Dict[str, Any]],
    active_dates: Set[str],
    today_iso: str,
    active_window_days: int = 14,
    max_orgs: int = 100,
    max_groups: int = 100,
    max_area_entities: int = 30,
) -> Dict[str, Any]:
    """Overlay live 14-day window papers onto permanent archive and emit `heat/leaders.json`."""
    today = dt.date.fromisoformat(today_iso)
    recent_months = {
        (today - dt.timedelta(days=offset)).isoformat()[:7]
        for offset in (0, 28, 56, 84)
    }

    # Shallow-clone archive maps so we don't mutate permanent state with un-frozen active dates
    orgs_map = {k: _clone_bucket(v) for k, v in (archive.get("orgs") or {}).items()}
    pis_map = {k: _clone_bucket(v) for k, v in (archive.get("pis") or {}).items()}
    phrase_df: Dict[str, int] = dict(archive.get("phrase_df") or {})
    area_totals: Dict[str, int] = dict(archive.get("area_totals") or {})

    total_papers = int(archive.get("total_papers") or 0)
    llm_papers = int(archive.get("llm_papers") or 0)
    rule_papers = int(archive.get("rule_papers") or 0)
    venue_papers = int(archive.get("venue_papers") or 0)
    code_papers = int(archive.get("code_papers") or 0)

    seen_active_ids: Set[str] = set()
    for item in active_window_papers:
        pid = item.get("id")
        if not pid or pid in seen_active_ids:
            continue
        seen_active_ids.add(pid)
        reg = registry_entries.get(pid) or {}
        stub = build_paper_stub(
            item,
            gh_metrics=reg.get("last_gh_metrics") or {},
            hf_paper=reg.get("last_hf_paper"),
        )
        _fold_paper_into_buckets(stub, orgs_map, pis_map, phrase_df)
        total_papers += 1
        if stub["topic_source"] == "llm":
            llm_papers += 1
        elif stub["topic_source"] == "rule":
            rule_papers += 1
        if stub["has_venue"]:
            venue_papers += 1
        if stub["has_code"]:
            code_papers += 1
        for tid in stub["topics"]:
            area_totals[tid] = area_totals.get(tid, 0) + 1

    corpus_df = Counter(phrase_df)
    corpus_size = max(1, total_papers)
    all_dates = sorted(set(archive.get("processed_dates") or []) | set(active_dates))
    long_history = len(all_dates) >= 30

    # Qualify real Orgs and build Overall Org Leaderboard
    qualified_orgs = [b for b in orgs_map.values() if _is_qualified_org(b)]
    org_rows: List[Dict[str, Any]] = []
    for b in qualified_orgs:
        if long_history and b["papers"] < 2:
            continue
        row = _format_org_row(b, corpus_df=corpus_df, corpus_size=corpus_size, recent_months=recent_months)
        if row:
            org_rows.append(row)
    org_rows.sort(
        key=lambda x: (x["lead_score"], x["venue_count"], x["paper_count"], x["total_stars"]),
        reverse=True,
    )

    # Build Overall PI Leaderboard
    pi_min_papers = 3 if long_history else 1
    group_rows: List[Dict[str, Any]] = []
    for b in pis_map.values():
        if b["papers"] < pi_min_papers:
            continue
        if long_history and (b["code_papers"] == 0 and b["venue_papers"] == 0 and b["hot_papers"] == 0 and b["papers"] < 6):
            continue
        row = _format_pi_row(b, corpus_df=corpus_df, corpus_size=corpus_size, recent_months=recent_months)
        if row:
            group_rows.append(row)
    group_rows.sort(
        key=lambda x: (x["lead_score"], x["venue_count"], x["code_count"], x["paper_count"]),
        reverse=True,
    )

    top_orgs = org_rows[:max_orgs]
    top_groups = group_rows[:max_groups]

    # Build Pre-Computed Per-Area Leaderboards across ALL historical papers!
    by_area: Dict[str, Dict[str, Any]] = {}
    for area in TOPIC_CATALOG:
        aid = area["id"]
        a_orgs: List[Dict[str, Any]] = []
        for b in qualified_orgs:
            ast = (b.get("area_stats") or {}).get(aid)
            if not ast or (long_history and ast["p"] < 2):
                continue
            row = _format_org_row(
                b, corpus_df=corpus_df, corpus_size=corpus_size, recent_months=recent_months, area_id=aid
            )
            if row:
                a_orgs.append(row)
        a_orgs.sort(
            key=lambda x: (x["lead_score"], x["paper_count"], x["venue_count"], x["total_stars"]),
            reverse=True,
        )

        a_groups: List[Dict[str, Any]] = []
        for b in pis_map.values():
            ast = (b.get("area_stats") or {}).get(aid)
            if not ast or (long_history and ast["p"] < 2):
                continue
            row = _format_pi_row(
                b, corpus_df=corpus_df, corpus_size=corpus_size, recent_months=recent_months, area_id=aid
            )
            if row:
                a_groups.append(row)
        a_groups.sort(
            key=lambda x: (x["lead_score"], x["paper_count"], x["venue_count"], x["code_count"]),
            reverse=True,
        )

        by_area[aid] = {
            "paper_count": int(area_totals.get(aid, 0)),
            "orgs": a_orgs[:max_area_entities],
            "groups": a_groups[:max_area_entities],
        }

    # Collect ONLY the representative papers referenced by Overall + Per-Area leaderboards
    needed_ids: Set[str] = set()
    for row in top_orgs + top_groups:
        needed_ids.update(row["paper_ids"])
    for a_data in by_area.values():
        for row in a_data["orgs"] + a_data["groups"]:
            needed_ids.update(row["paper_ids"])

    selected_papers: Dict[str, Dict[str, Any]] = {}
    for b in list(orgs_map.values()) + list(pis_map.values()):
        for p in b.get("rep_papers") or []:
            pid = p["id"]
            if pid in needed_ids:
                prev = selected_papers.get(pid)
                if prev is None or _paper_rep_rank(p) >= _paper_rep_rank(prev):
                    selected_papers[pid] = p

    # Fast lookup badges for index.html cards
    featured_org_badges = {
        o["slug"]: {
            "name": o["name"],
            "url": o["url"] or o["homepage"],
            "lead_score": o["lead_score"],
            "paper_count": o["paper_count"],
        }
        for o in top_orgs[:80]
    }
    featured_pi_badges = {
        g["name"].lower(): {
            "name": g["name"],
            "lead_score": g["lead_score"],
            "paper_count": g["paper_count"],
        }
        for g in top_groups[:80]
    }

    return {
        "schema_version": 2,
        "mode": "all_time",
        "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "today": today_iso,
        "active_heat_days": active_window_days,
        "date_range": [all_dates[0], all_dates[-1]] if all_dates else [],
        "summary": {
            "indexed_dates": len(all_dates),
            "indexed_papers": total_papers,
            "total_orgs": len(org_rows),
            "total_groups": len(group_rows),
            "venue_papers": venue_papers,
            "code_papers": code_papers,
            "multi_paper_orgs": sum(1 for o in org_rows if o["paper_count"] >= 2),
            "multi_paper_groups": sum(1 for g in group_rows if g["paper_count"] >= 2),
            "llm_classified_papers": llm_papers,
            "rule_classified_papers": rule_papers,
        },
        "topic_catalog": TOPIC_CATALOG,
        "featured_orgs": featured_org_badges,
        "featured_pis": featured_pi_badges,
        "orgs": top_orgs,
        "groups": top_groups,
        "by_area": by_area,
        "papers": selected_papers,
    }


def split_leaders_shards(
    leaders_payload: Dict[str, Any],
    *,
    overview_limit: int = 80,
    max_rep_papers_per_entity: int = 5,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Split full leaders payload into lean static files for fast browser loading:

    1. `overview` (`heat/leaders.json`): Global Top 80 Orgs/PIs + only their rep papers (~280 KB).
    2. `badges` (`heat/leaders_badges.json`): Featured org/PI badges for `index.html` (~14 KB).
    3. `area_shards` (`heat/leaders_by_area/{area_id}.json`): Lazy per-area Top 30 shards (~75 KB each).
    """
    all_papers = leaders_payload.get("papers") or {}
    by_area = leaders_payload.get("by_area") or {}

    def _trim_entity(row: Dict[str, Any]) -> Dict[str, Any]:
        c = dict(row)
        c["paper_ids"] = list(row.get("paper_ids") or [])[:max_rep_papers_per_entity]
        return c

    overview_orgs = [_trim_entity(o) for o in (leaders_payload.get("orgs") or [])[:overview_limit]]
    overview_groups = [_trim_entity(g) for g in (leaders_payload.get("groups") or [])[:overview_limit]]

    overview_pids: Set[str] = set()
    for row in overview_orgs + overview_groups:
        overview_pids.update(row["paper_ids"])
    overview_papers = {pid: all_papers[pid] for pid in overview_pids if pid in all_papers}

    area_counts = {aid: int((adata or {}).get("paper_count") or 0) for aid, adata in by_area.items()}

    overview = {
        "schema_version": 3,
        "sharded": True,
        "mode": leaders_payload.get("mode", "all_time"),
        "updated_at": leaders_payload.get("updated_at"),
        "today": leaders_payload.get("today"),
        "active_heat_days": leaders_payload.get("active_heat_days", 14),
        "date_range": leaders_payload.get("date_range") or [],
        "summary": leaders_payload.get("summary") or {},
        "topic_catalog": leaders_payload.get("topic_catalog") or [],
        "area_counts": area_counts,
        "featured_orgs": leaders_payload.get("featured_orgs") or {},
        "featured_pis": leaders_payload.get("featured_pis") or {},
        "orgs": overview_orgs,
        "groups": overview_groups,
        "papers": overview_papers,
    }

    badges = {
        "updated_at": leaders_payload.get("updated_at"),
        "featured_orgs": leaders_payload.get("featured_orgs") or {},
        "featured_pis": leaders_payload.get("featured_pis") or {},
    }

    area_shards: Dict[str, Dict[str, Any]] = {}
    for aid, adata in by_area.items():
        a_orgs = [_trim_entity(o) for o in (adata.get("orgs") or [])]
        a_groups = [_trim_entity(g) for g in (adata.get("groups") or [])]
        a_pids: Set[str] = set()
        for row in a_orgs + a_groups:
            a_pids.update(row["paper_ids"])
        a_papers = {pid: all_papers[pid] for pid in a_pids if pid in all_papers}
        area_shards[aid] = {
            "area_id": aid,
            "updated_at": leaders_payload.get("updated_at"),
            "paper_count": int(adata.get("paper_count") or 0),
            "orgs": a_orgs,
            "groups": a_groups,
            "papers": a_papers,
        }

    return overview, badges, area_shards


# ==================== Legacy Helpers (Backward Compatibility for Unit Tests) ====================

def update_labs_daily_index(
    *,
    existing_index: Dict[str, Any],
    active_tracked_items: List[Dict[str, Any]],
    registry_entries: Dict[str, Dict[str, Any]],
    active_dates: Set[str],
    today: dt.date,
    labs_window_days: int = 90,
    heat_by_date_dir: Optional[Path] = None,
    data_dir: Optional[Path] = None,
    load_jsonl_fn: Any = None,
    load_json_fn: Any = None,
) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """Legacy windowed daily-index updater kept for compatibility."""
    cutoff_iso = (today - dt.timedelta(days=max(1, labs_window_days) - 1)).isoformat()
    dates_map: Dict[str, Dict[str, Any]] = {}
    reused_frozen = 0
    newly_frozen = 0
    for d, bucket in (existing_index.get("dates") or {}).items():
        if d < cutoff_iso or d > today.isoformat():
            continue
        if d not in active_dates:
            was_frozen = bool(bucket.get("frozen"))
            dates_map[d] = {"frozen": True, "papers": bucket.get("papers") or []}
            if was_frozen:
                reused_frozen += 1
            else:
                newly_frozen += 1
    by_active_date: Dict[str, List[Dict[str, Any]]] = {d: [] for d in active_dates}
    for item in active_tracked_items:
        d = item.get("date", "")
        if d not in active_dates:
            continue
        reg = registry_entries.get(item["id"]) or {}
        by_active_date[d].append(
            build_paper_stub(item, gh_metrics=reg.get("last_gh_metrics") or {}, hf_paper=reg.get("last_hf_paper"))
        )
    for d, stubs in by_active_date.items():
        dates_map[d] = {"frozen": False, "papers": stubs}
    updated_index = {
        "schema_version": 1,
        "topics_hash": TOPICS_HASH,
        "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_days": labs_window_days,
        "dates": dict(sorted(dates_map.items())),
    }
    return updated_index, {
        "reused_frozen_dates": reused_frozen,
        "newly_frozen_dates": newly_frozen,
        "active_dates_refreshed": len(by_active_date),
        "backfilled_dates": 0,
    }


def aggregate_leaders(
    labs_daily_index: Dict[str, Any],
    *,
    today_iso: str,
    active_window_days: int = 14,
    max_orgs: int = 120,
    max_groups: int = 120,
    max_indexed_papers: int = 600,
) -> Dict[str, Any]:
    """Legacy wrapper mapping a daily-index dict into `build_leaders_payload`."""
    dates_map = labs_daily_index.get("dates") or {}
    all_dates = sorted(dates_map.keys())
    topics_stale = labs_daily_index.get("topics_hash") != TOPICS_HASH
    active_items: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for d in all_dates:
        for p in (dates_map[d].get("papers") or []):
            pid = p.get("id")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            p_copy = dict(p)
            p_copy.setdefault("date", d)
            if p_copy.get("topic_source") == "llm" and p_copy.get("topics"):
                p_copy["ai_topics"] = p_copy["topics"]
            elif topics_stale:
                p_copy.pop("topics", None)
            if "heat" not in p_copy:
                p_copy["heat"] = {
                    "score": p_copy.get("score", 0.0),
                    "stars": p_copy.get("stars", 0),
                    "hf_upvotes": p_copy.get("hf_upvotes", 0),
                    "hf_asset_likes": p_copy.get("hf_asset_likes", 0),
                }
            active_items.append(p_copy)

    # Fold directly via empty archive + active items so legacy tests work seamlessly
    empty_archive = {
        "schema_version": 2,
        "topics_hash": TOPICS_HASH,
        "processed_dates": [],
        "total_papers": 0,
        "llm_papers": 0,
        "rule_papers": 0,
        "venue_papers": 0,
        "code_papers": 0,
        "area_totals": {},
        "phrase_df": {},
        "orgs": {},
        "pis": {},
    }
    return build_leaders_payload(
        archive=empty_archive,
        active_window_papers=active_items,
        registry_entries={},
        active_dates=set(all_dates),
        today_iso=today_iso,
        active_window_days=active_window_days,
        max_orgs=max_orgs,
        max_groups=max_groups,
    )
