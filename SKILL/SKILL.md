---
name: daily-arxiv-ai-enhanced
version: 0.2
description: 通过URL请求，从daily-arxiv-ai-enhanced项目中获取论文及14天热度json数据
---

# arXiv论文数据API

## 触发条件
用户想要获取daily-arXiv-ai-enhanced项目中的最新论文或近14天热门论文数据

## 功能说明
通过URL参数获取JSON格式的arXiv论文数据，支持按类别、关键词、作者筛选，以及**免关键词按热度/飙升度拉取**。

## 基础仓库 URL
https://dw-dengwei.github.io/daily-arXiv-ai-enhanced/

## URL参数

| 参数 | 说明 | 示例 |
|------|------|------|
| `category` | arXiv类别（不传或 `all` 表示全部） | `cs.CV`, `cs.AI`, `all` |
| `author` | 作者姓名（逗号分隔） | `Smith` |
| `keywords` | 关键词（逗号分隔） | `vision,learning` |
| `sort` | 排序方式：`heat`（热度优先）、`rising`（飙升优先）、`smart`（匹配优先+热度兜底）、`default` | `heat` |
| `days` | 拉取近 N 天（1~14）热度榜（直接读 `heat/latest.json`，无需指定关键词） | `7`, `14` |
| `min_heat` | 最低热度分阈值（0~100） | `25` |
| `top_k` | 最多返回前 K 篇 | `20` |

## 样例

1. **按关键词/作者筛选当日论文**：
```bash
bash scripts/fetch.sh "https://dw-dengwei.github.io/daily-arXiv-ai-enhanced/?category=cs.CV&author=Smith&keywords=deep&sort=heat"
```

2. **免关键词拉取近 7 天全站最热 Top 20 论文**：
```bash
bash scripts/fetch.sh "https://dw-dengwei.github.io/daily-arXiv-ai-enhanced/?days=7&sort=heat&top_k=20"
```

3. **拉取近 14 天 `cs.CV` 飙升最快的论文（热度 >= 25）**：
```bash
bash scripts/fetch.sh "https://dw-dengwei.github.io/daily-arXiv-ai-enhanced/?days=14&category=cs.CV&sort=rising&min_heat=25&top_k=15"
```

这里使用到了`fetch.sh`脚本来发送请求并处理响应数据，该脚本基于NodeJS和puppeteer环境，如果没有安装则会自动安装。你不能直接wget或curl这个url，因为它需要执行JavaScript来生成最终的JSON响应。

## 筛选逻辑

```
category AND (optional: keywords OR author) AND (optional: heat >= min_heat)
```

- `category`: 硬筛选，只返回指定类别（不传则返回全部分类）
- `keywords` / `author`: 可选；传入时两者为“或”关系，未传入时不做关键词硬过滤（可直接拉取热门榜）
- `days`: 传入后基于 `heat/latest.json` 返回近 N 天追踪窗口内的热门论文

## JSON响应结构

```json
{
  "category": "all",
  "author": null,
  "keywords": null,
  "sort": "heat",
  "min_heat": 25,
  "top_k": 20,
  "days": 7,
  "updated_at": "2026-12-08T16:30:00Z",
  "count": 20,
  "papers": [
    {
      "id": "2612.05429",
      "title": "标题",
      "authors": "作者1, 作者2",
      "categories": ["cs.CV"],
      "summary": "tldr",
      "date": "2026-12-05",
      "url": "https://arxiv.org/abs/2612.05429",
      "reason": null,
      "heat": {
        "score": 74.0,
        "community": 65.0,
        "velocity": 0.0,
        "promo": 9.0,
        "stars": 759,
        "forks": 108,
        "hf_upvotes": 149,
        "hf_asset_likes": 222,
        "delta_stars": 0,
        "delta_hf": 0,
        "category_percentile": 100
      },
      "links": {
        "code_repos": ["https://github.com/shengshu-ai/Vidu-S3"],
        "hf_paper": "https://huggingface.co/papers/2612.05429",
        "hf_assets": [{"type": "model", "id": "GensPI/Vidu-S3", "url": "https://huggingface.co/GensPI/Vidu-S3"}],
        "project_pages": []
      }
    }
  ]
}
```
