let currentDate = '';
let availableDates = [];
let currentView = 'grid'; // 'grid' 或 'list'
let currentCategory = 'all';
let urlCategoryParam = null; // 从URL参数中获取的category
let urlJsonParam = null; // 从URL参数中获取的json（API模式）
let urlAuthorParam = null; // 从URL参数中获取的author
let urlKeywordsParam = null; // 从URL参数中获取的keywords
let urlSortParam = null; // 从URL参数中获取的sort（heat/rising/smart/default）
let urlMinHeatParam = null; // 从URL参数中获取的min_heat
let urlTopKParam = null; // 从URL参数中获取的top_k
let urlDaysParam = null; // 从URL参数中获取的days（近N天热榜API）
let currentSortMode = localStorage.getItem('preferredSortMode') || 'smart';
let heatByDateCache = {}; // date -> { paperId: heatObj }
let leadersLookup = { featured_orgs: {}, featured_pis: {} }; // featured labs/PIs for subtle card badges
let paperData = {};
let flatpickrInstance = null;
let isRangeMode = false;
let activeKeywords = []; // 存储激活的关键词
let userKeywords = []; // 存储用户的关键词
let activeAuthors = []; // 存储激活的作者
let userAuthors = []; // 存储用户的作者
let currentPaperIndex = 0; // 当前查看的论文索引
let currentFilteredPapers = []; // 当前过滤后的论文列表
let textSearchQuery = ''; // 实时文本搜索查询
let previousActiveKeywords = null; // 文本搜索激活时，暂存之前的关键词激活集合
let previousActiveAuthors = null; // 文本搜索激活时，暂存之前的作者激活集合

// 加载用户的关键词设置
function loadUserKeywords() {
  const savedKeywords = localStorage.getItem('preferredKeywords');
  if (savedKeywords) {
    try {
      userKeywords = JSON.parse(savedKeywords);
      // 默认激活所有关键词
      activeKeywords = [...userKeywords];
    } catch (error) {
      console.error('解析关键词失败:', error);
      userKeywords = [];
      activeKeywords = [];
    }
  } else {
    userKeywords = [];
    activeKeywords = [];
  }
  
  // renderKeywordTags();
  renderFilterTags();
}

// 加载用户的作者设置
function loadUserAuthors() {
  const savedAuthors = localStorage.getItem('preferredAuthors');
  if (savedAuthors) {
    try {
      userAuthors = JSON.parse(savedAuthors);
      // 默认激活所有作者
      activeAuthors = [...userAuthors];
    } catch (error) {
      console.error('解析作者失败:', error);
      userAuthors = [];
      activeAuthors = [];
    }
  } else {
    userAuthors = [];
    activeAuthors = [];
  }
  
  renderFilterTags();
}

// 渲染过滤标签（作者和关键词）
function renderFilterTags() {
  const filterTagsElement = document.getElementById('filterTags');
  const filterContainer = document.querySelector('.filter-label-container');
  
  // 如果没有作者和关键词，仅隐藏标签区域，保留容器（以显示搜索按钮）
  if ((!userAuthors || userAuthors.length === 0) && (!userKeywords || userKeywords.length === 0)) {
    filterContainer.style.display = 'flex';
    if (filterTagsElement) {
      filterTagsElement.style.display = 'none';
      filterTagsElement.innerHTML = '';
    }
    return;
  }
  
  filterContainer.style.display = 'flex';
  if (filterTagsElement) {
    filterTagsElement.style.display = 'flex';
  }
  filterTagsElement.innerHTML = '';
  
  // 先添加作者标签
  if (userAuthors && userAuthors.length > 0) {
    userAuthors.forEach(author => {
      const tagElement = document.createElement('span');
      tagElement.className = `category-button author-button ${activeAuthors.includes(author) ? 'active' : ''}`;
      tagElement.textContent = author;
      tagElement.dataset.author = author;
      tagElement.title = "匹配作者姓名";
      
      tagElement.addEventListener('click', () => {
        toggleAuthorFilter(author);
      });
      
      filterTagsElement.appendChild(tagElement);
      
      // 添加出现动画后移除动画类
      if (!activeAuthors.includes(author)) {
        tagElement.classList.add('tag-appear');
        setTimeout(() => {
          tagElement.classList.remove('tag-appear');
        }, 300);
      }
    });
  }
  
  // 再添加关键词标签
  if (userKeywords && userKeywords.length > 0) {
    userKeywords.forEach(keyword => {
      const tagElement = document.createElement('span');
      tagElement.className = `category-button keyword-button ${activeKeywords.includes(keyword) ? 'active' : ''}`;
      tagElement.textContent = keyword;
      tagElement.dataset.keyword = keyword;
      tagElement.title = "匹配标题和摘要中的关键词";
      
      tagElement.addEventListener('click', () => {
        toggleKeywordFilter(keyword);
      });
      
      filterTagsElement.appendChild(tagElement);
      
      // 添加出现动画后移除动画类
      if (!activeKeywords.includes(keyword)) {
        tagElement.classList.add('tag-appear');
        setTimeout(() => {
          tagElement.classList.remove('tag-appear');
        }, 300);
      }
    });
  }
}

// 切换关键词过滤
function toggleKeywordFilter(keyword) {
  const index = activeKeywords.indexOf(keyword);
  
  if (index === -1) {
    // 激活该关键词
    activeKeywords.push(keyword);
  } else {
    // 取消激活该关键词
    activeKeywords.splice(index, 1);
  }
  
  // 更新关键词标签UI
  const keywordTags = document.querySelectorAll('[data-keyword]');
  keywordTags.forEach(tag => {
    if (tag.dataset.keyword === keyword) {
      // 先移除上一次可能的高亮动画
      tag.classList.remove('tag-highlight');
      
      // 添加/移除激活状态
      tag.classList.toggle('active', activeKeywords.includes(keyword));
      
      // 添加高亮动画
      setTimeout(() => {
        tag.classList.add('tag-highlight');
      }, 10);
      
      // 移除高亮动画
      setTimeout(() => {
        tag.classList.remove('tag-highlight');
      }, 1000);
    }
  });
  
  // 重新渲染论文列表
  renderPapers();
}


// 切换作者过滤
function toggleAuthorFilter(author) {
  const index = activeAuthors.indexOf(author);
  
  if (index === -1) {
    // 激活该作者
    activeAuthors.push(author);
  } else {
    // 取消激活该作者
    activeAuthors.splice(index, 1);
  }
  
  // 更新作者标签UI
  const authorTags = document.querySelectorAll('[data-author]');
  authorTags.forEach(tag => {
    if (tag.dataset.author === author) {
      // 先移除上一次可能的高亮动画
      tag.classList.remove('tag-highlight');
      
      // 添加/移除激活状态
      tag.classList.toggle('active', activeAuthors.includes(author));
      
      // 添加高亮动画
      setTimeout(() => {
        tag.classList.add('tag-highlight');
      }, 10);
      
      // 移除高亮动画
      setTimeout(() => {
        tag.classList.remove('tag-highlight');
      }, 1000);
    }
  });
  
  // 重新渲染论文列表
  renderPapers();
}

// 从URL参数中获取category
function getUrlCategory() {
  const params = new URLSearchParams(window.location.search);
  const category = params.get('category');
  return category ? decodeURIComponent(category) : null;
}

// 从URL参数中获取json（API模式）
function getJsonParam() {
  const params = new URLSearchParams(window.location.search);
  const json = params.get('json');
  return json ? decodeURIComponent(json) : null;
}

// 从URL参数中获取author
function getUrlAuthor() {
  const params = new URLSearchParams(window.location.search);
  const author = params.get('author');
  return author ? decodeURIComponent(author).split(',').map(k => k.trim()).filter(k => k) : null;
}

// 从URL参数中获取keywords
function getUrlKeywords() {
  const params = new URLSearchParams(window.location.search);
  const keywords = params.get('keywords');
  return keywords ? decodeURIComponent(keywords).split(',').map(k => k.trim()).filter(k => k) : null;
}

function getUrlSort() {
  const params = new URLSearchParams(window.location.search);
  const s = params.get('sort');
  return s ? decodeURIComponent(s).trim().toLowerCase() : null;
}

function getUrlNumberParam(name) {
  const params = new URLSearchParams(window.location.search);
  const v = params.get(name);
  if (v === null || v === '') return null;
  const num = Number(v);
  return Number.isFinite(num) ? num : null;
}

function syncSortControlsUI() {
  document.querySelectorAll('.sort-pill').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.sort === currentSortMode);
  });
}

// 检查是否以JSON模式运行
function isJsonMode() {
  return (
    getUrlCategory() !== null ||
    getJsonParam() !== null ||
    getUrlAuthor() !== null ||
    getUrlKeywords() !== null ||
    getUrlSort() !== null ||
    getUrlNumberParam('min_heat') !== null ||
    getUrlNumberParam('top_k') !== null ||
    getUrlNumberParam('days') !== null
  );
}

// 输出JSON格式的论文数据
function outputJsonData(papers, category, extraMeta = {}) {
  const jsonData = {
    category: category,
    author: urlAuthorParam || null,
    keywords: urlKeywordsParam || null,
    sort: urlSortParam || null,
    min_heat: urlMinHeatParam,
    top_k: urlTopKParam,
    days: urlDaysParam,
    ...extraMeta,
    count: papers.length,
    papers: papers.map(p => ({
      id: p.id,
      title: p.title,
      authors: p.authors,
      categories: p.category,
      summary: p.summary,
      date: p.date,
      url: p.url,
      reason: p.matchReason || null,
      heat: p.heat ? {
        score: p.heat.score,
        community: p.heat.community,
        velocity: p.heat.velocity,
        promo: p.heat.promo,
        stars: p.heat.stars,
        forks: p.heat.forks,
        hf_upvotes: p.heat.hf_upvotes,
        hf_asset_likes: p.heat.hf_asset_likes,
        delta_stars: p.heat.delta_stars,
        delta_hf: p.heat.delta_hf,
        category_percentile: p.heat.category_percentile || 0
      } : { score: 0 },
      links: p.heatLinks || null
    }))
  };

  // 清空页面内容
  document.body.innerHTML = '';
  document.head.innerHTML = '';

  // 设置JSON内容
  document.body.textContent = JSON.stringify(jsonData, null, 2);
}

async function fetchHeatForDate(date) {
  if (heatByDateCache[date]) {
    return heatByDateCache[date];
  }
  try {
    const resp = await DATA_CONFIG.fetchData(`heat/by-date/${date}.json`);
    if (!resp.ok) {
      heatByDateCache[date] = {};
      return {};
    }
    const json = await resp.json();
    const map = (json && json.papers) ? json.papers : {};
    heatByDateCache[date] = map;
    return map;
  } catch (err) {
    heatByDateCache[date] = {};
    return {};
  }
}

function normalizeHeatObject(rawHeat, fallbackStars = 0) {
  if (!rawHeat) {
    return {
      tracked: false,
      score: 0,
      community: 0,
      velocity: 0,
      promo: 0,
      resonance: 0,
      stars: fallbackStars || 0,
      forks: 0,
      hf_upvotes: 0,
      hf_comments: 0,
      hf_asset_likes: 0,
      delta_stars: 0,
      delta_hf: 0,
      delta_score: 0,
      category_percentile: 0,
      hf_daily: false,
      history: []
    };
  }
  return {
    tracked: true,
    score: Number(rawHeat.score || 0),
    community: Number(rawHeat.community || 0),
    velocity: Number(rawHeat.velocity || 0),
    promo: Number(rawHeat.promo || 0),
    resonance: Number(rawHeat.resonance || 0),
    stars: Number(rawHeat.stars || fallbackStars || 0),
    forks: Number(rawHeat.forks || 0),
    hf_upvotes: Number(rawHeat.hf_upvotes || 0),
    hf_comments: Number(rawHeat.hf_comments || 0),
    hf_asset_likes: Number(rawHeat.hf_asset_likes || 0),
    delta_stars: Number(rawHeat.delta_stars || 0),
    delta_hf: Number(rawHeat.delta_hf || 0),
    delta_score: Number(rawHeat.delta_score || 0),
    category_percentile: Number(rawHeat.category_percentile || 0),
    hf_daily: Boolean(rawHeat.hf_daily),
    history: Array.isArray(rawHeat.history) ? rawHeat.history : []
  };
}

function getHeatTierClass(score, tracked) {
  if (!tracked || score <= 0) return 'heat-none';
  if (score >= 50) return 'heat-blazing';
  if (score >= 25) return 'heat-hot';
  if (score >= 10) return 'heat-warm';
  return 'heat-mild';
}

function formatCompactNum(n) {
  const num = Number(n || 0);
  if (num >= 1000) return (num / 1000).toFixed(1).replace(/\.0$/, '') + 'k';
  return String(num);
}

function sortPapersByMode(papers, mode) {
  const list = [...papers];
  if (mode === 'heat') {
    list.sort((a, b) => {
      const sa = a.heat ? a.heat.score : 0;
      const sb = b.heat ? b.heat.score : 0;
      if (sb !== sa) return sb - sa;
      const sta = a.heat ? a.heat.stars : 0;
      const stb = b.heat ? b.heat.stars : 0;
      if (stb !== sta) return stb - sta;
      return (b.heat ? b.heat.hf_upvotes : 0) - (a.heat ? a.heat.hf_upvotes : 0);
    });
  } else if (mode === 'rising') {
    list.sort((a, b) => {
      const va = a.heat ? a.heat.velocity : 0;
      const vb = b.heat ? b.heat.velocity : 0;
      if (vb !== va) return vb - va;
      const da = a.heat ? (a.heat.delta_stars + a.heat.delta_hf) : 0;
      const db = b.heat ? (b.heat.delta_stars + b.heat.delta_hf) : 0;
      if (db !== da) return db - da;
      return (b.heat ? b.heat.score : 0) - (a.heat ? a.heat.score : 0);
    });
  } else if (mode === 'smart') {
    list.sort((a, b) => {
      if (a.isMatched && !b.isMatched) return -1;
      if (!a.isMatched && b.isMatched) return 1;
      const sa = a.heat ? a.heat.score : 0;
      const sb = b.heat ? b.heat.score : 0;
      if (sb !== sa) return sb - sa;
      return (b.heat ? b.heat.velocity : 0) - (a.heat ? a.heat.velocity : 0);
    });
  } else {
    list.sort((a, b) => {
      if (a.isMatched && !b.isMatched) return -1;
      if (!a.isMatched && b.isMatched) return 1;
      return 0;
    });
  }
  return list;
}

function applyJsonApiPipeline(rawPapers, targetCategory) {
  let papers = [...rawPapers];
  if (urlKeywordsParam || urlAuthorParam) {
    papers = matchPapersByKeywordsOrAuthor(papers, urlKeywordsParam, urlAuthorParam).filter(p => p.isMatched);
  }
  if (urlMinHeatParam !== null) {
    papers = papers.filter(p => (p.heat ? p.heat.score : 0) >= urlMinHeatParam);
  }
  if (urlSortParam) {
    papers = sortPapersByMode(papers, urlSortParam);
  }
  if (urlTopKParam !== null && urlTopKParam > 0) {
    papers = papers.slice(0, urlTopKParam);
  }
  outputJsonData(papers, targetCategory);
}

async function handleMultiDayHeatJsonApi(days) {
  const targetCategory = urlCategoryParam || urlJsonParam || 'all';
  try {
    const resp = await DATA_CONFIG.fetchData('heat/latest.json');
    if (!resp.ok) {
      // Gracefully fall back to latest single-day dataset if heat/latest.json is not yet generated
      await fetchAvailableDates();
      if (availableDates.length > 0) {
        await loadPapersByDate(availableDates[0]);
      } else {
        outputJsonData([], targetCategory, { error: 'No paper data available' });
      }
      return;
    }
    const latest = await resp.json();
    const dates = latest.dates || [];
    const anchor = latest.today || (dates.length ? dates[dates.length - 1] : new Date().toISOString().slice(0, 10));
    const cutoffDate = new Date(anchor + 'T00:00:00Z');
    cutoffDate.setUTCDate(cutoffDate.getUTCDate() - Math.max(1, days) + 1);
    const cutoffIso = cutoffDate.toISOString().slice(0, 10);

    let papers = (latest.papers || [])
      .filter(p => p.date >= cutoffIso)
      .filter(p => targetCategory === 'all' || (p.categories && p.categories.includes(targetCategory)))
      .map(p => ({
        id: p.id,
        title: p.title,
        authors: Array.isArray(p.authors) ? p.authors.join(', ') : (p.authors || ''),
        category: p.categories || [],
        summary: p.tldr || '',
        date: p.date,
        url: p.abs || `https://arxiv.org/abs/${p.id}`,
        heat: normalizeHeatObject(p.heat),
        heatLinks: p.links || null,
        isMatched: false,
        matchReason: null
      }));

    if (urlKeywordsParam || urlAuthorParam) {
      papers = matchPapersByKeywordsOrAuthor(papers, urlKeywordsParam, urlAuthorParam).filter(p => p.isMatched);
    }
    if (urlMinHeatParam !== null) {
      papers = papers.filter(p => (p.heat ? p.heat.score : 0) >= urlMinHeatParam);
    }
    papers = sortPapersByMode(papers, urlSortParam || 'heat');
    if (urlTopKParam !== null && urlTopKParam > 0) {
      papers = papers.slice(0, urlTopKParam);
    }
    outputJsonData(papers, targetCategory, { updated_at: latest.updated_at || null });
  } catch (err) {
    outputJsonData([], targetCategory, { error: err.message });
  }
}

const ICON_FLAME = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M13.5 0.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67z"/></svg>';
const ICON_GH = '<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><path fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';
const ICON_EXT = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';

function buildCardHeatBadge(paper) {
  const h = paper.heat || normalizeHeatObject(null);
  const tierClass = getHeatTierClass(h.score, h.tracked);
  const scoreTitle = h.tracked
    ? `Heat ${h.score.toFixed(1)} = Community ${h.community} + Velocity ${h.velocity} + Promo ${h.promo}` +
      (h.category_percentile ? ` | Top ${Math.max(1, 101 - h.category_percentile)}% in category` : '')
    : 'No tracked GitHub / Hugging Face / Project Page links yet';

  if (h.tracked && h.score > 0) {
    return `<span class="heat-badge ${tierClass}" title="${scoreTitle}">${ICON_FLAME}<span>${h.score.toFixed(1)}</span></span>`;
  }
  return `<span class="heat-badge heat-none" title="${scoreTitle}">0.0</span>`;
}

async function loadLeadersLookup() {
  if (isJsonMode()) return;
  try {
    // Prefer ultra-lightweight ~14KB badge index; fall back to leaders.json if older data branch
    let resp = await DATA_CONFIG.fetchData('heat/leaders_badges.json');
    if (!resp.ok) {
      resp = await DATA_CONFIG.fetchData('heat/leaders.json');
    }
    if (!resp.ok) return;
    const data = await resp.json();
    leadersLookup = {
      featured_orgs: (data && data.featured_orgs) ? data.featured_orgs : {},
      featured_pis: (data && data.featured_pis) ? data.featured_pis : {}
    };
    if (paperData && Object.keys(paperData).length > 0 && !isJsonMode()) {
      renderPapers();
    }
  } catch (err) {
    // Silent fallback when leaders data is not yet generated
  }
}

function escapeChipText(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function getPaperLeadingBadge(paper) {
  const featuredOrgs = leadersLookup && leadersLookup.featured_orgs ? leadersLookup.featured_orgs : null;
  const featuredPis = leadersLookup && leadersLookup.featured_pis ? leadersLookup.featured_pis : null;
  if (!featuredOrgs && !featuredPis) return '';

  const links = paper.heatLinks || {};
  const candidateOwners = [];

  const codeRepos = Array.isArray(links.code_repos) ? links.code_repos : [];
  codeRepos.forEach(u => {
    const m = String(u || '').match(/github\.com\/([A-Za-z0-9._-]+)/i);
    if (m && m[1]) candidateOwners.push(m[1]);
  });
  if (paper.code_url) {
    const m = String(paper.code_url).match(/github\.com\/([A-Za-z0-9._-]+)/i);
    if (m && m[1]) candidateOwners.push(m[1]);
  }
  const hfAssets = Array.isArray(links.hf_assets) ? links.hf_assets : [];
  hfAssets.forEach(a => {
    const id = String((a && a.id) || '');
    if (id.includes('/')) candidateOwners.push(id.split('/')[0]);
  });

  if (featuredOrgs) {
    for (const owner of candidateOwners) {
      const slug = owner.toLowerCase().replace(/[^a-z0-9]+/g, '');
      if (slug && featuredOrgs[slug]) {
        const org = featuredOrgs[slug];
        const label = escapeChipText(org.name || owner);
        const title = `Leading Lab · ${org.paper_count || 1} tracked papers · Lead ${org.lead_score || ''}`;
        return `<a href="labs.html?entity=orgs&q=${encodeURIComponent(org.name || owner)}" class="heat-chip heat-chip-lab" title="${escapeChipText(title)}" onclick="event.stopPropagation()">Lab · ${label}</a>`;
      }
    }
  }

  if (featuredPis && paper.authors) {
    const parts = String(paper.authors).split(',').map(s => s.trim()).filter(Boolean);
    if (parts.length > 0) {
      const piKey = parts[parts.length - 1].toLowerCase();
      if (featuredPis[piKey]) {
        const pi = featuredPis[piKey];
        const label = escapeChipText(pi.name || parts[parts.length - 1]);
        const title = `Leading Group (PI) · ${pi.paper_count || 1} tracked papers · Lead ${pi.lead_score || ''}`;
        return `<a href="labs.html?entity=groups&q=${encodeURIComponent(pi.name || parts[parts.length - 1])}" class="heat-chip heat-chip-lab" title="${escapeChipText(title)}" onclick="event.stopPropagation()">Group · ${label}</a>`;
      }
    }
  }

  return '';
}

function buildCardSignalsHtml(paper) {
  const h = paper.heat || normalizeHeatObject(null);
  const links = paper.heatLinks || {};
  const chips = [];

  const codeUrl = (links.code_repos && links.code_repos[0]) || paper.code_url || '';
  if (h.stars > 0 || codeUrl) {
    const starText = h.stars > 0 ? formatCompactNum(h.stars) : 'Code';
    const deltaHtml = h.delta_stars > 0 ? `<span class="heat-delta">+${formatCompactNum(h.delta_stars)}</span>` : '';
    if (codeUrl) {
      chips.push(`<a href="${codeUrl}" target="_blank" rel="noopener" class="heat-chip heat-chip-gh" title="GitHub Repository" onclick="event.stopPropagation()">${ICON_GH}<span>${starText}</span>${deltaHtml}</a>`);
    } else {
      chips.push(`<span class="heat-chip heat-chip-gh" title="GitHub Stars">${ICON_GH}<span>${starText}</span>${deltaHtml}</span>`);
    }
  }

  const hfTotal = h.hf_upvotes + h.hf_asset_likes;
  const hfUrl = links.hf_paper || (links.hf_assets && links.hf_assets[0] && links.hf_assets[0].url) || '';
  if (hfTotal > 0 || hfUrl) {
    const hfText = hfTotal > 0 ? `HF ${formatCompactNum(hfTotal)}` : 'HF';
    const hfDeltaHtml = h.delta_hf > 0 ? `<span class="heat-delta">+${formatCompactNum(h.delta_hf)}</span>` : '';
    if (hfUrl) {
      chips.push(`<a href="${hfUrl}" target="_blank" rel="noopener" class="heat-chip heat-chip-hf" title="Hugging Face" onclick="event.stopPropagation()"><span>${hfText}</span>${hfDeltaHtml}</a>`);
    } else {
      chips.push(`<span class="heat-chip heat-chip-hf" title="Hugging Face Signals"><span>${hfText}</span>${hfDeltaHtml}</span>`);
    }
  }

  if (links.project_pages && links.project_pages.length > 0) {
    chips.push(`<a href="${links.project_pages[0]}" target="_blank" rel="noopener" class="heat-chip heat-chip-page" title="Project Page" onclick="event.stopPropagation()">${ICON_EXT}<span>Page</span></a>`);
  }

  if (links.venue_hints && links.venue_hints.length > 0) {
    chips.push(`<span class="heat-chip heat-chip-venue" title="Venue">${links.venue_hints[0]}</span>`);
  }

  const labBadge = getPaperLeadingBadge(paper);
  if (labBadge) {
    chips.push(labBadge);
  }

  return chips.join('');
}

function buildModalHeatPanel(paper) {
  const h = paper.heat;
  if (!h || !h.tracked) return '';
  const links = paper.heatLinks || {};
  const tierClass = getHeatTierClass(h.score, true);
  const topPct = h.category_percentile ? Math.max(1, 101 - h.category_percentile) : null;

  const linkBtns = [];
  (links.code_repos || []).forEach((u, i) => {
    const shortName = u.replace(/^https?:\/\/github\.com\//i, '');
    linkBtns.push(`<a href="${u}" target="_blank" rel="noopener" class="archived-link-btn">${ICON_GH}<span>${shortName}</span></a>`);
  });
  if (links.hf_paper) {
    linkBtns.push(`<a href="${links.hf_paper}" target="_blank" rel="noopener" class="archived-link-btn archived-link-hf"><span>HF Paper · ${h.hf_upvotes}↑</span></a>`);
  }
  (links.hf_assets || []).forEach(a => {
    linkBtns.push(`<a href="${a.url}" target="_blank" rel="noopener" class="archived-link-btn archived-link-hf"><span>HF ${a.type}: ${a.id}</span></a>`);
  });
  (links.project_pages || []).forEach((u, i) => {
    linkBtns.push(`<a href="${u}" target="_blank" rel="noopener" class="archived-link-btn">${ICON_EXT}<span>Project Page${i > 0 ? ' #' + (i + 1) : ''}</span></a>`);
  });

  return `
    <div class="modal-heat-panel">
      <div class="modal-heat-header">
        <div class="modal-heat-title">
          <span class="heat-badge ${tierClass}">${ICON_FLAME}<span>Heat ${h.score.toFixed(1)} / 100</span></span>
          ${topPct ? `<span class="modal-heat-rank">Top ${topPct}% in ${Array.isArray(paper.category) ? paper.category[0] : paper.category}</span>` : ''}
          ${h.hf_daily ? '<span class="heat-chip heat-chip-hf">HF Daily</span>' : ''}
        </div>
        <div class="modal-heat-raw">
          <span>GH ${formatCompactNum(h.stars)} stars · ${formatCompactNum(h.forks)} forks</span>
          <span>HF ${formatCompactNum(h.hf_upvotes)} upvotes · ${formatCompactNum(h.hf_asset_likes)} likes</span>
        </div>
      </div>
      <div class="modal-heat-bars">
        <div class="heat-meter">
          <span class="heat-meter-label"><span>Community</span><strong>${h.community.toFixed(1)} / 65</strong></span>
          <div class="heat-meter-track"><div class="heat-meter-fill fill-community" style="width:${Math.min(100, (h.community / 65) * 100).toFixed(1)}%"></div></div>
        </div>
        <div class="heat-meter">
          <span class="heat-meter-label"><span>Velocity</span><strong>${h.velocity.toFixed(1)} / 25</strong></span>
          <div class="heat-meter-track"><div class="heat-meter-fill fill-velocity" style="width:${Math.min(100, (h.velocity / 25) * 100).toFixed(1)}%"></div></div>
        </div>
        <div class="heat-meter">
          <span class="heat-meter-label"><span>Openness</span><strong>${h.promo.toFixed(1)} / 10</strong></span>
          <div class="heat-meter-track"><div class="heat-meter-fill fill-promo" style="width:${Math.min(100, (h.promo / 10) * 100).toFixed(1)}%"></div></div>
        </div>
      </div>
      ${linkBtns.length > 0 ? `<div class="modal-archived-links">${linkBtns.join('')}</div>` : ''}
    </div>
  `;
}

// 根据category获取论文（复用现有逻辑）
function getPapersByCategory(paperData, category) {
  let papers = [];
  if (category === 'all') {
    const { sortedCategories } = getAllCategories(paperData);
    sortedCategories.forEach(cat => {
      if (paperData[cat]) {
        papers = papers.concat(paperData[cat]);
      }
    });
  } else if (paperData[category]) {
    papers = paperData[category];
  }
  return papers;
}

// 根据keywords匹配论文（复用现有逻辑：关键词之间是"或"关系）
function matchPapersByKeywords(papers, keywords) {
  if (!keywords || keywords.length === 0) return papers.map(p => ({ ...p, isMatched: false, matchReason: null }));

  return papers.map(paper => {
    const matches = keywords.some(keyword => {
      const searchText = `${paper.title} ${paper.summary}`.toLowerCase();
      return searchText.includes(keyword.toLowerCase());
    });

    if (matches) {
      const matchedKeywords = keywords.filter(keyword => {
        const searchText = `${paper.title} ${paper.summary}`.toLowerCase();
        return searchText.includes(keyword.toLowerCase());
      });
      return {
        ...paper,
        isMatched: true,
        matchReason: matchedKeywords.length > 0 ? `关键词: ${matchedKeywords.join(', ')}` : null
      };
    }
    return { ...paper, isMatched: false, matchReason: null };
  });
}

// 根据author匹配论文（复用现有逻辑）
function matchPapersByAuthor(papers, query_authors) {
  if (!query_authors) return papers.map(p => ({ ...p, isMatched: false, matchReason: null }));

  return papers.map(paper => {
    const matches = query_authors.some(author => {
      const searchText = `${paper.authors}`.toLowerCase();
      return searchText.includes(author.toLowerCase());
    });

    if (matches) {
      const matchedAuthors = query_authors.filter(author => {
        const searchText = `${paper.authors}`.toLowerCase();
        return searchText.includes(author.toLowerCase());
      });
      return {
        ...paper,
        isMatched: true,
        matchReason: matchedAuthors.length > 0 ? `作者: ${matchedAuthors.join(', ')}` : null
      };
    }
    return { ...paper, isMatched: false, matchReason: null };
  });
}

// 组合keywords和author匹配（复用现有逻辑：关键词和作者是"或"关系）
function matchPapersByKeywordsOrAuthor(papers, keywords, author) {
  // 先获取关键词匹配结果
  const keywordResults = matchPapersByKeywords(papers, keywords);

  // 再获取作者匹配结果
  const authorResults = matchPapersByAuthor(papers, author);

  // 合并：关键词或作者匹配都算
  return papers.map((paper, index) => {
    const keywordMatch = keywordResults[index];
    const authorMatch = authorResults[index];

    const isMatched = keywordMatch.isMatched || authorMatch.isMatched;
    const matchReasons = [];
    if (keywordMatch.isMatched && keywordMatch.matchReason) {
      matchReasons.push(keywordMatch.matchReason);
    }
    if (authorMatch.isMatched && authorMatch.matchReason) {
      matchReasons.push(authorMatch.matchReason);
    }

    return {
      ...paper,
      isMatched: isMatched,
      matchReason: matchReasons.length > 0 ? matchReasons.join(' | ') : null
    };
  });
}

function initAppPage() {
  // 先解析URL中的API/筛选参数，JSON模式下跳过不必要的UI与GitHub统计请求
  urlCategoryParam = getUrlCategory();
  urlJsonParam = getJsonParam();
  urlAuthorParam = getUrlAuthor();
  urlKeywordsParam = getUrlKeywords();
  urlSortParam = getUrlSort();
  urlMinHeatParam = getUrlNumberParam('min_heat');
  urlTopKParam = getUrlNumberParam('top_k');
  urlDaysParam = getUrlNumberParam('days');

  const jsonMode = isJsonMode();

  if (!jsonMode) {
    initEventListeners();
    fetchGitHubStats();
    loadUserKeywords();
    loadUserAuthors();
    syncSortControlsUI();
    loadLeadersLookup();
  }

  // 如果URL指定了days参数（SKILL多日热榜拉取模式），直接走 heat/latest.json
  if (urlDaysParam !== null && urlDaysParam > 0) {
    handleMultiDayHeatJsonApi(urlDaysParam);
    return;
  }

  fetchAvailableDates().then(() => {
    if (availableDates.length > 0) {
      loadPapersByDate(availableDates[0]);
    } else if (jsonMode) {
      outputJsonData([], urlCategoryParam || urlJsonParam || 'all', { error: 'No available dates found' });
    }
  });
}

if (document.readyState === 'interactive' || document.readyState === 'complete') {
  initAppPage();
} else {
  document.addEventListener('DOMContentLoaded', initAppPage);
}

async function fetchGitHubStats() {
  const starEl = document.getElementById('starCount');
  const forkEl = document.getElementById('forkCount');
  if (!starEl && !forkEl) return;
  try {
    const response = await fetch('https://api.github.com/repos/dw-dengwei/daily-arXiv-ai-enhanced');
    const data = await response.json();
    if (starEl) starEl.textContent = data.stargazers_count ?? '?';
    if (forkEl) forkEl.textContent = data.forks_count ?? '?';
  } catch (error) {
    console.error('获取GitHub统计数据失败:', error);
    if (starEl) starEl.textContent = '?';
    if (forkEl) forkEl.textContent = '?';
  }
}

function initEventListeners() {
  // 日期选择器相关的事件监听
  const calendarButton = document.getElementById('calendarButton');
  calendarButton.addEventListener('click', (e) => {
    e.stopPropagation();
    toggleDatePicker();
  });
  
  const datePickerModal = document.querySelector('.date-picker-modal');
  datePickerModal.addEventListener('click', (event) => {
    if (event.target === datePickerModal) {
      toggleDatePicker();
    }
  });
  
  const datePickerContent = document.querySelector('.date-picker-content');
  datePickerContent.addEventListener('click', (e) => {
    e.stopPropagation();
  });

  document.getElementById('dateRangeMode').addEventListener('change', toggleRangeMode);
  
  // 其他原有的事件监听器
  document.getElementById('closeModal').addEventListener('click', closeModal);
  
  document.querySelector('.paper-modal').addEventListener('click', (event) => {
    const modal = document.querySelector('.paper-modal');
    const pdfContainer = modal.querySelector('.pdf-container');
    
    // 如果点击的是模态框背景
    if (event.target === modal) {
      // 检查PDF是否处于放大状态
      if (pdfContainer && pdfContainer.classList.contains('expanded')) {
        // 如果PDF是放大的，先将其恢复正常大小
        const expandButton = modal.querySelector('.pdf-expand-btn');
        if (expandButton) {
          togglePdfSize(expandButton);
        }
        // 阻止事件继续传播，防止关闭整个模态框
        event.stopPropagation();
      } else {
        // 如果PDF不是放大状态，则关闭整个模态框
        closeModal();
      }
    }
  });
  
  // 添加键盘事件监听 - Esc 键关闭模态框，左右箭头键切换论文，R 键显示随机论文
  document.addEventListener('keydown', (event) => {
    // 检查是否有输入框或文本区域处于焦点状态
    const activeElement = document.activeElement;
    const isInputFocused = activeElement && (
      activeElement.tagName === 'INPUT' || 
      activeElement.tagName === 'TEXTAREA' || 
      activeElement.isContentEditable
    );
    
    if (event.key === 'Escape') {
      const paperModal = document.getElementById('paperModal');
      const datePickerModal = document.getElementById('datePickerModal');
      
      // 关闭论文模态框
      if (paperModal.classList.contains('active')) {
        closeModal();
      }
      // 关闭日期选择器模态框
      else if (datePickerModal.classList.contains('active')) {
        toggleDatePicker();
      }
    }
    // 左右箭头键导航论文（仅在论文模态框打开时）
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      const paperModal = document.getElementById('paperModal');
      if (paperModal.classList.contains('active')) {
        event.preventDefault(); // 防止页面滚动
        
        if (event.key === 'ArrowLeft') {
          navigateToPreviousPaper();
        } else if (event.key === 'ArrowRight') {
          navigateToNextPaper();
        }
      }
    }
    // space 键显示随机论文（在没有输入框焦点且日期选择器未打开时）
    else if (event.key === ' ' || event.key === 'Spacebar') {
      const paperModal = document.getElementById('paperModal');
      const datePickerModal = document.getElementById('datePickerModal');
      
      // 只有在没有输入框焦点且日期选择器没有打开时才触发
      // 现在允许在论文模态框打开时也能使用R键切换到随机论文
      if (!isInputFocused && !datePickerModal.classList.contains('active')) {
        event.preventDefault(); // 防止页面刷新
        event.stopPropagation(); // 阻止事件冒泡
        showRandomPaper();
      }
    }
  });
  
  // 添加鼠标滚轮横向滚动支持
  const categoryScroll = document.querySelector('.category-scroll');
  const keywordScroll = document.querySelector('.keyword-scroll');
  const authorScroll = document.querySelector('.author-scroll');
  
  // 为类别滚动添加鼠标滚轮事件
  if (categoryScroll) {
    categoryScroll.addEventListener('wheel', function(e) {
      if (e.deltaY !== 0) {
        e.preventDefault();
        this.scrollLeft += e.deltaY;
      }
    });
  }
  
  // 为关键词滚动添加鼠标滚轮事件
  if (keywordScroll) {
    keywordScroll.addEventListener('wheel', function(e) {
      if (e.deltaY !== 0) {
        e.preventDefault();
        this.scrollLeft += e.deltaY;
      }
    });
  }
  
  // 为作者滚动添加鼠标滚轮事件
  if (authorScroll) {
    authorScroll.addEventListener('wheel', function(e) {
      if (e.deltaY !== 0) {
        e.preventDefault();
        this.scrollLeft += e.deltaY;
      }
    });
  }

  // 其他事件监听器...
  const categoryButtons = document.querySelectorAll('.category-button');
  categoryButtons.forEach(button => {
    button.addEventListener('click', () => {
      const category = button.dataset.category;
      filterByCategory(category);
    });
  });

  // 排序切换按钮
  const sortButtons = document.querySelectorAll('.sort-pill');
  sortButtons.forEach(btn => {
    btn.addEventListener('click', () => {
      const mode = btn.dataset.sort;
      if (mode && mode !== currentSortMode) {
        currentSortMode = mode;
        localStorage.setItem('preferredSortMode', mode);
        syncSortControlsUI();
        renderPapers();
      }
    });
  });

  // 回到顶部按钮：滚动显示/隐藏 + 点击回到顶部
  const backToTopButton = document.getElementById('backToTop');
  if (backToTopButton) {
    const updateBackToTopVisibility = () => {
      const scrollTop = window.pageYOffset || document.documentElement.scrollTop || document.body.scrollTop || 0;
      if (scrollTop > 300) {
        backToTopButton.classList.add('visible');
      } else {
        backToTopButton.classList.remove('visible');
      }
    };

    // 初始判断一次（防止刷新在中部时不显示）
    updateBackToTopVisibility();
    window.addEventListener('scroll', updateBackToTopVisibility, { passive: true });

    backToTopButton.addEventListener('click', () => {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  // 文本搜索：放大镜切换显示输入框
  const searchToggle = document.getElementById('textSearchToggle');
  const searchWrapper = document.querySelector('#textSearchContainer .search-input-wrapper');
  const searchInput = document.getElementById('textSearchInput');
  const searchClear = document.getElementById('textSearchClear');

  if (searchToggle && searchWrapper && searchInput && searchClear) {
    searchToggle.addEventListener('click', (e) => {
      e.stopPropagation();
      searchWrapper.style.display = 'flex';
      searchInput.focus();
    });

    // 输入时更新查询并重新渲染
    const handleInput = () => {
      const value = searchInput.value.trim();
      textSearchQuery = value;
      // 有非空文本时：通过切换函数真正停用关键词/作者过滤，并记录之前状态
      if (textSearchQuery.length > 0) {
        if (previousActiveKeywords === null) {
          previousActiveKeywords = [...activeKeywords];
        }
        if (previousActiveAuthors === null) {
          previousActiveAuthors = [...activeAuthors];
        }
        // 逐个停用当前激活的关键词/作者
        // 注意：在遍历前复制数组，避免在切换过程中修改原数组导致遍历问题
        const keywordsToDisable = [...activeKeywords];
        const authorsToDisable = [...activeAuthors];
        keywordsToDisable.forEach(k => toggleKeywordFilter(k));
        authorsToDisable.forEach(a => toggleAuthorFilter(a));
      } else {
        // 文本删除为空，恢复之前记录的关键词/作者激活状态
        if (previousActiveKeywords && previousActiveKeywords.length > 0) {
          previousActiveKeywords.forEach(k => {
            // 若当前未激活则切换回激活
            if (!activeKeywords.includes(k)) toggleKeywordFilter(k);
          });
        }
        if (previousActiveAuthors && previousActiveAuthors.length > 0) {
          previousActiveAuthors.forEach(a => {
            if (!activeAuthors.includes(a)) toggleAuthorFilter(a);
          });
        }
        previousActiveKeywords = null;
        previousActiveAuthors = null;
        // 文本为空时自动隐藏输入框
        searchWrapper.style.display = 'none';
      }

      // 控制清除按钮显示
      searchClear.style.display = textSearchQuery.length > 0 ? 'inline-flex' : 'none';

      renderPapers();
    };

    searchInput.addEventListener('input', handleInput);

    // 清除按钮：清空文本，恢复其他过滤
    searchClear.addEventListener('click', (e) => {
      e.stopPropagation();
      searchInput.value = '';
      textSearchQuery = '';
      searchClear.style.display = 'none';
      // 恢复之前的过滤状态（如有）
      if (previousActiveKeywords && previousActiveKeywords.length > 0) {
        previousActiveKeywords.forEach(k => {
          if (!activeKeywords.includes(k)) toggleKeywordFilter(k);
        });
      }
      if (previousActiveAuthors && previousActiveAuthors.length > 0) {
        previousActiveAuthors.forEach(a => {
          if (!activeAuthors.includes(a)) toggleAuthorFilter(a);
        });
      }
      previousActiveKeywords = null;
      previousActiveAuthors = null;
      renderPapers();
      // 清空后隐藏输入框
      searchWrapper.style.display = 'none';
    });

    // 失焦时：若文本为空则隐藏输入框（保持有文本时不隐藏）
    searchInput.addEventListener('blur', () => {
      const value = searchInput.value.trim();
      if (value.length === 0) {
        searchWrapper.style.display = 'none';
      }
    });

    // 点击其他地方不隐藏输入框（需求4），因此不添加blur隐藏逻辑
  }
}

// Function to detect preferred language based on browser settings
function getPreferredLanguage() {
  const browserLang = navigator.language || navigator.userLanguage;
  // Check if browser is set to Chinese variants
  if (browserLang.startsWith('zh')) {
    return 'Chinese';
  }
  // Default to Chinese for all other languages
  return 'Chinese';
}

// Function to select the best available language for a date
function selectLanguageForDate(date, preferredLanguage = null) {
  const availableLanguages = window.dateLanguageMap?.get(date) || [];
  
  if (availableLanguages.length === 0) {
    return 'Chinese'; // fallback
  }
  
  // Use provided preference or detect from browser
  const preferred = preferredLanguage || getPreferredLanguage();
  
  // If preferred language is available, use it
  if (availableLanguages.includes(preferred)) {
    return preferred;
  }
  
  // Fallback: prefer Chinese if available, otherwise use the first available
  return availableLanguages.includes('Chinese') ? 'Chinese' : availableLanguages[0];
}

async function fetchAvailableDates() {
  try {
    // 从 data 分支（或本地预览目录）获取文件列表
    const response = await DATA_CONFIG.fetchData('assets/file-list.txt');
    if (!response.ok) {
      console.error('Error fetching file list:', response.status);
      return [];
    }
    const text = await response.text();
    const files = text.trim().split('\n');

    const dateRegex = /(\d{4}-\d{2}-\d{2})_AI_enhanced_(English|Chinese)\.jsonl/;
    const dateLanguageMap = new Map(); // Store date -> available languages
    const dates = [];
    
    files.forEach(file => {
      const match = file.match(dateRegex);
      if (match && match[1] && match[2]) {
        const date = match[1];
        const language = match[2];
        
        if (!dateLanguageMap.has(date)) {
          dateLanguageMap.set(date, []);
          dates.push(date);
        }
        dateLanguageMap.get(date).push(language);
      }
    });
    
    // Store the language mapping globally for later use
    window.dateLanguageMap = dateLanguageMap;
    availableDates = [...new Set(dates)];
    availableDates.sort((a, b) => new Date(b) - new Date(a));

    initDatePicker(); // Assuming this function uses availableDates

    return availableDates;
  } catch (error) {
    console.error('获取可用日期失败:', error);
  }
}

function initDatePicker() {
  if (isJsonMode() || typeof flatpickr === 'undefined') {
    return;
  }
  const datepickerInput = document.getElementById('datepicker');
  if (!datepickerInput) {
    return;
  }
  
  if (flatpickrInstance) {
    flatpickrInstance.destroy();
  }
  
  // 创建可用日期的映射，用于禁用无效日期
  const enabledDatesMap = {};
  availableDates.forEach(date => {
    enabledDatesMap[date] = true;
  });
  
  // 配置 Flatpickr
  flatpickrInstance = flatpickr(datepickerInput, {
    inline: true,
    dateFormat: "Y-m-d",
    defaultDate: availableDates[0],
    enable: [
      function(date) {
        // 只启用有效日期
        const dateStr = date.getFullYear() + "-" +
                        String(date.getMonth() + 1).padStart(2, '0') + "-" +
                        String(date.getDate()).padStart(2, '0');
        // 在 availableDates[0] 之后的日期全部返回 false，否则返回 true
        return dateStr <= availableDates[0];
      }
    ],
    onChange: function(selectedDates, dateStr) {
      if (isRangeMode && selectedDates.length === 2) {
        // 处理日期范围选择
        const startDate = formatDateForAPI(selectedDates[0]);
        const endDate = formatDateForAPI(selectedDates[1]);
        loadPapersByDateRange(startDate, endDate);
        toggleDatePicker();
      } else if (!isRangeMode && selectedDates.length === 1) {
        // 处理单个日期选择
        const selectedDate = formatDateForAPI(selectedDates[0]);
        // if (availableDates.includes(selectedDate)) {
          loadPapersByDate(selectedDate);
          toggleDatePicker();
        // }
      }
    }
  });
  
  // 隐藏日期输入框
  const inputElement = document.querySelector('.flatpickr-input');
  if (inputElement) {
    inputElement.style.display = 'none';
  }
}

function formatDateForAPI(date) {
  return date.getFullYear() + "-" + 
         String(date.getMonth() + 1).padStart(2, '0') + "-" + 
         String(date.getDate()).padStart(2, '0');
}

function toggleRangeMode() {
  isRangeMode = document.getElementById('dateRangeMode').checked;
  
  if (flatpickrInstance) {
    flatpickrInstance.set('mode', isRangeMode ? 'range' : 'single');
  }
}

async function loadPapersByDate(date) {
  currentDate = date;
  const jsonMode = isJsonMode();
  const currentDateEl = document.getElementById('currentDate');
  if (currentDateEl && !jsonMode) {
    currentDateEl.textContent = formatDate(date);
  }
  
  // 更新日期选择器中的选中日期
  if (flatpickrInstance && !jsonMode) {
    flatpickrInstance.setDate(date, false);
  }
  
  // 不再重置激活的关键词和作者
  // 而是保持当前选择状态
  
  const container = document.getElementById('paperContainer');
  if (container && !jsonMode) {
    container.innerHTML = `
      <div class="loading-container">
        <div class="loading-spinner"></div>
        <p>Loading paper...</p>
      </div>
    `;
  }
  
  try {
    const selectedLanguage = selectLanguageForDate(date);
    // 并行拉取论文 JSONL 与该日热度数据（热度文件不存在时静默降级）
    const [response, heatMap] = await Promise.all([
      DATA_CONFIG.fetchData(`data/${date}_AI_enhanced_${selectedLanguage}.jsonl`),
      fetchHeatForDate(date)
    ]);
    // 如果文件不存在（例如返回 404），在论文展示区域提示没有论文
    if (!response.ok) {
      if (jsonMode) {
        outputJsonData([], urlCategoryParam || urlJsonParam || 'all', { error: `HTTP ${response.status}` });
        return;
      }
      if (response.status === 404) {
        if (container) {
          container.innerHTML = `
            <div class="loading-container">
              <p>No papers found for this date.</p>
            </div>
          `;
        }
        paperData = {};
        renderCategoryFilter({ sortedCategories: [], categoryCounts: {} });
        return;
      }
      throw new Error(`HTTP ${response.status}`);
    }
    const text = await response.text();
    // 空文件也提示没有论文
    if (!text || text.trim() === '') {
      if (jsonMode) {
        outputJsonData([], urlCategoryParam || urlJsonParam || 'all');
        return;
      }
      if (container) {
        container.innerHTML = `
          <div class="loading-container">
            <p>No papers found for this date.</p>
          </div>
        `;
      }
      paperData = {};
      renderCategoryFilter({ sortedCategories: [], categoryCounts: {} });
      return;
    }
    
    paperData = parseJsonlData(text, date, heatMap);

    // 如果URL中有API参数，直接返回JSON
    if (jsonMode) {
      const targetCategory = urlCategoryParam || urlJsonParam || 'all';
      const papers = getPapersByCategory(paperData, targetCategory);
      applyJsonApiPipeline(papers, targetCategory);
      return;
    }

    const categories = getAllCategories(paperData);

    renderCategoryFilter(categories);

    renderPapers();
  } catch (error) {
    console.error('加载论文数据失败:', error);
    if (jsonMode) {
      outputJsonData([], urlCategoryParam || urlJsonParam || 'all', { error: error.message });
      return;
    }
    if (container) {
      container.innerHTML = `
        <div class="loading-container">
          <p>Loading data fails. Please retry.</p>
          <p>Error messages: ${error.message}</p>
        </div>
      `;
    }
  }
}

function parseJsonlData(jsonlText, date, heatMap = {}) {
  const result = {};
  
  const lines = jsonlText.trim().split('\n');
  
  lines.forEach(line => {
    try {
      const paper = JSON.parse(line);
      
      if (!paper.categories) {
        return;
      }
      
      let allCategories = Array.isArray(paper.categories) ? paper.categories : [paper.categories];
      
      const primaryCategory = allCategories[0];
      
      if (!result[primaryCategory]) {
        result[primaryCategory] = [];
      }
      
      const summary = paper.AI && paper.AI.tldr ? paper.AI.tldr : paper.summary;
      const rawHeat = heatMap && paper.id ? heatMap[paper.id] : null;
      const heatObj = normalizeHeatObject(rawHeat, paper.code_stars || 0);
      const heatLinks = rawHeat && rawHeat.links ? rawHeat.links : null;
      const resolvedCodeUrl = paper.code_url || (heatLinks && heatLinks.code_repos && heatLinks.code_repos[0]) || '';
      
      result[primaryCategory].push({
        title: paper.title,
        url: paper.abs || paper.pdf || `https://arxiv.org/abs/${paper.id}`,
        authors: Array.isArray(paper.authors) ? paper.authors.join(', ') : paper.authors,
        category: allCategories,
        summary: summary,
        details: paper.summary || '',
        date: date,
        id: paper.id,
        motivation: paper.AI && paper.AI.motivation ? paper.AI.motivation : '',
        method: paper.AI && paper.AI.method ? paper.AI.method : '',
        result: paper.AI && paper.AI.result ? paper.AI.result : '',
        conclusion: paper.AI && paper.AI.conclusion ? paper.AI.conclusion : '',
        code_url: resolvedCodeUrl,
        code_stars: heatObj.stars || paper.code_stars || 0,
        code_last_update: paper.code_last_update || '',
        heat: heatObj,
        heatLinks: heatLinks
      });
    } catch (error) {
      console.error('解析JSON行失败:', error, line);
    }
  });
  
  return result;
}

// 获取所有类别并按偏好排序
function getAllCategories(data) {
  const categories = Object.keys(data);
  const catePaperCount = {};
  
  categories.forEach(category => {
    catePaperCount[category] = data[category] ? data[category].length : 0;
  });
  
  return {
    sortedCategories: categories.sort((a, b) => {
      return a.localeCompare(b);
    }),
    categoryCounts: catePaperCount
  };
}

function renderCategoryFilter(categories) {
  const container = document.querySelector('.category-scroll');
  const { sortedCategories, categoryCounts } = categories;
  
  let totalPapers = 0;
  Object.values(categoryCounts).forEach(count => {
    totalPapers += count;
  });
  
  container.innerHTML = `
    <button class="category-button ${currentCategory === 'all' ? 'active' : ''}" data-category="all">All<span class="category-count">${totalPapers}</span></button>
  `;
  
  sortedCategories.forEach(category => {
    const count = categoryCounts[category];
    const button = document.createElement('button');
    button.className = `category-button ${category === currentCategory ? 'active' : ''}`;
    button.innerHTML = `${category}<span class="category-count">${count}</span>`;
    button.dataset.category = category;
    button.addEventListener('click', () => {
      filterByCategory(category);
    });
    
    container.appendChild(button);
  });
  
  document.querySelector('.category-button[data-category="all"]').addEventListener('click', () => {
    filterByCategory('all');
  });
}

function filterByCategory(category) {
  currentCategory = category;

  // 如果不是JSON模式，才更新URL参数
  if (!isJsonMode()) {
    const url = new URL(window.location);
    if (category === 'all') {
      url.searchParams.delete('category');
    } else {
      url.searchParams.set('category', category);
    }
    // 使用replaceState更新URL，不刷新页面
    window.history.replaceState({}, '', url);
  }

  document.querySelectorAll('.category-button').forEach(button => {
    button.classList.toggle('active', button.dataset.category === category);
  });

  // 保持当前激活的过滤标签
  renderFilterTags();

  // 重置页面滚动条到顶部
  window.scrollTo({
    top: 0,
    behavior: 'smooth'
  });
  
  renderPapers();
}

// 帮助函数：高亮文本中的匹配内容
function highlightMatches(text, terms, className = 'highlight-match') {
  if (!terms || terms.length === 0 || !text) {
    return text;
  }
  
  let result = text;
  
  // 按照长度排序关键词，从长到短，避免短词先替换导致长词匹配失败
  const sortedTerms = [...terms].sort((a, b) => b.length - a.length);
  
  // 为每个词创建一个正则表达式，使用 'gi' 标志进行全局、不区分大小写的匹配
  sortedTerms.forEach(term => {
    const regex = new RegExp(`(${term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
    result = result.replace(regex, `<span class="${className}">$1</span>`);
  });
  
  return result;
}

// 帮助函数：格式化作者列表（用于论文卡片显示）
// 规则：≤4个作者全部显示，>4个作者显示前2+后2，中间用省略号
function formatAuthorsForCard(authorsString, authorTerms = []) {
  if (!authorsString) {
    return '';
  }
  
  // 将作者字符串解析为数组（处理逗号分隔的情况）
  const authorsArray = authorsString.split(',').map(author => author.trim()).filter(author => author.length > 0);
  
  if (authorsArray.length === 0) {
    return '';
  }
  
  // 如果不超过4个作者，全部显示
  if (authorsArray.length <= 4) {
    return authorsArray.map(author => {
      // 对每个作者应用高亮
      const highlightedAuthor = authorTerms.length > 0 
        ? highlightMatches(author, authorTerms, 'author-highlight')
        : author;
      return `<span class="author-item">${highlightedAuthor}</span>`;
    }).join(', ');
  }
  
  // 超过4个作者：显示前2个、省略号、后2个
  const firstTwo = authorsArray.slice(0, 2);
  const lastTwo = authorsArray.slice(-2);
  
  const result = [];
  
  // 前2个作者
  firstTwo.forEach(author => {
    const highlightedAuthor = authorTerms.length > 0 
      ? highlightMatches(author, authorTerms, 'author-highlight')
      : author;
    result.push(`<span class="author-item">${highlightedAuthor}</span>`);
  });
  
  // 省略号
  result.push('<span class="author-ellipsis">...</span>');
  
  // 后2个作者
  lastTwo.forEach(author => {
    const highlightedAuthor = authorTerms.length > 0 
      ? highlightMatches(author, authorTerms, 'author-highlight')
      : author;
    result.push(`<span class="author-item">${highlightedAuthor}</span>`);
  });
  
  return result.join(', ');
}

function renderPapers() {
  const container = document.getElementById('paperContainer');
  container.innerHTML = '';
  container.className = `paper-container ${currentView === 'list' ? 'list-view' : ''}`;
  
  let papers = [];
  if (currentCategory === 'all') {
    const { sortedCategories } = getAllCategories(paperData);
    sortedCategories.forEach(category => {
      if (paperData[category]) {
        papers = papers.concat(paperData[category]);
      }
    });
  } else if (paperData[currentCategory]) {
    papers = paperData[currentCategory];
  }
  
  // 创建匹配论文的集合
  let filteredPapers = [...papers];

  // 重置所有论文的匹配状态，避免上次渲染的残留
  filteredPapers.forEach(p => {
    p.isMatched = false;
    p.matchReason = undefined;
  });

  // 文本搜索优先：标记匹配状态
  if (textSearchQuery && textSearchQuery.trim().length > 0) {
    const q = textSearchQuery.toLowerCase();
    filteredPapers.forEach(p => {
      const hay = [
        p.title,
        p.authors,
        Array.isArray(p.category) ? p.category.join(', ') : p.category,
        p.summary,
        p.details || '',
        p.motivation || '',
        p.method || '',
        p.result || '',
        p.conclusion || ''
      ].join(' ').toLowerCase();
      const matched = hay.includes(q);
      p.isMatched = matched;
      p.matchReason = matched ? [`文本: ${textSearchQuery}`] : undefined;
    });
  } else if (activeKeywords.length > 0 || activeAuthors.length > 0) {
    // 关键词和作者匹配标记
    filteredPapers.forEach(paper => {
      const matchesKeyword = activeKeywords.length > 0 ?
        activeKeywords.some(keyword => {
          const searchText = `${paper.title} ${paper.summary}`.toLowerCase();
          return searchText.includes(keyword.toLowerCase());
        }) : false;
        
      const matchesAuthor = activeAuthors.length > 0 ?
        activeAuthors.some(author => {
          return paper.authors.toLowerCase().includes(author.toLowerCase());
        }) : false;
        
      paper.isMatched = matchesKeyword || matchesAuthor;
      if (paper.isMatched) {
        paper.matchReason = [];
        if (matchesKeyword) {
          const matchedKeywords = activeKeywords.filter(keyword => 
            `${paper.title} ${paper.summary}`.toLowerCase().includes(keyword.toLowerCase())
          );
          if (matchedKeywords.length > 0) {
            paper.matchReason.push(`关键词: ${matchedKeywords.join(', ')}`);
          }
        }
        if (matchesAuthor) {
          const matchedAuthors = activeAuthors.filter(author => 
            paper.authors.toLowerCase().includes(author.toLowerCase())
          );
          if (matchedAuthors.length > 0) {
            paper.matchReason.push(`作者: ${matchedAuthors.join(', ')}`);
          }
        }
      }
    });
  }

  // 根据当前排序模式统一排序（文本搜索激活时保持匹配置顶）
  const effectiveSort = (textSearchQuery && textSearchQuery.trim().length > 0 && currentSortMode === 'heat')
    ? 'smart'
    : currentSortMode;
  filteredPapers = sortPapersByMode(filteredPapers, effectiveSort);
  
  // 存储当前过滤后的论文列表，用于箭头键导航
  currentFilteredPapers = [...filteredPapers];
  
  if (filteredPapers.length === 0) {
    container.innerHTML = `
      <div class="loading-container">
        <p>No paper found.</p>
      </div>
    `;
    return;
  }
  
  filteredPapers.forEach((paper, index) => {
    const paperCard = document.createElement('div');
    // 添加匹配高亮类
    paperCard.className = `paper-card ${paper.isMatched ? 'matched-paper' : ''}`;
    paperCard.dataset.id = paper.id || paper.url;
    
    if (paper.isMatched) {
      // 添加匹配原因提示
      paperCard.title = `匹配: ${paper.matchReason.join(' | ')}`;
    }
    
    const catList = Array.isArray(paper.category) ? paper.category : [paper.category];
    const primaryCatTag = `<span class="category-tag">${catList[0]}</span>` +
      (catList.length > 1 ? `<span class="category-tag" title="${catList.join(', ')}">+${catList.length - 1}</span>` : '');
    
    // 组合需要高亮的词：关键词 + 文本搜索
    const titleSummaryTerms = [];
    if (activeKeywords.length > 0) {
      titleSummaryTerms.push(...activeKeywords);
    }
    if (textSearchQuery && textSearchQuery.trim().length > 0) {
      titleSummaryTerms.push(textSearchQuery.trim());
    }

    // 高亮标题和摘要（关键词与文本搜索）
    const highlightedTitle = titleSummaryTerms.length > 0 
      ? highlightMatches(paper.title, titleSummaryTerms, 'keyword-highlight') 
      : paper.title;
    const highlightedSummary = titleSummaryTerms.length > 0 
      ? highlightMatches(paper.summary, titleSummaryTerms, 'keyword-highlight') 
      : paper.summary;

    // 高亮作者（作者过滤 + 文本搜索）
    const authorTerms = [];
    if (activeAuthors.length > 0) authorTerms.push(...activeAuthors);
    if (textSearchQuery && textSearchQuery.trim().length > 0) authorTerms.push(textSearchQuery.trim());
    
    // 格式化作者列表（应用截断规则和高亮）
    const formattedAuthors = formatAuthorsForCard(paper.authors, authorTerms);
    const heatBadgeHtml = buildCardHeatBadge(paper);
    const signalsHtml = buildCardSignalsHtml(paper);
    const rankStr = String(index + 1).padStart(2, '0');
    const rankClass = index === 0 ? 'rank-1' : index === 1 ? 'rank-2' : index === 2 ? 'rank-3' : '';

    paperCard.innerHTML = `
      <div class="card-meta-bar">
        <div class="card-meta-left">
          <span class="card-rank ${rankClass}">#${rankStr}</span>
          ${primaryCatTag}
          <span class="card-date-inline">${paper.date}</span>
          ${paper.isMatched ? '<span class="match-pill" title="Matched filter">Matched</span>' : ''}
        </div>
        ${heatBadgeHtml}
      </div>
      <h3 class="paper-card-title">${highlightedTitle}</h3>
      <p class="paper-card-authors">${formattedAuthors}</p>
      <p class="paper-card-summary">${highlightedSummary}</p>
      <div class="paper-card-footer">
        <div class="card-signals">${signalsHtml}</div>
        <span class="paper-card-link">Read &rarr;</span>
      </div>
    `;
    
    paperCard.addEventListener('click', () => {
      currentPaperIndex = index; // 记录当前点击的论文索引
      showPaperDetails(paper, index + 1);
    });
    
    container.appendChild(paperCard);
  });
}

function showPaperDetails(paper, paperIndex) {
  const modal = document.getElementById('paperModal');
  const modalTitle = document.getElementById('modalTitle');
  const modalBody = document.getElementById('modalBody');
  const paperLink = document.getElementById('paperLink');
  const pdfLink = document.getElementById('pdfLink');
  const htmlLink = document.getElementById('htmlLink');
  
  // 重置模态框的滚动位置
  modalBody.scrollTop = 0;
  
  // 组合高亮词：关键词 + 文本搜索
  const modalTitleTerms = [];
  if (activeKeywords.length > 0) modalTitleTerms.push(...activeKeywords);
  if (textSearchQuery && textSearchQuery.trim().length > 0) modalTitleTerms.push(textSearchQuery.trim());
  // 高亮标题
  const highlightedTitle = modalTitleTerms.length > 0 
    ? highlightMatches(paper.title, modalTitleTerms, 'keyword-highlight') 
    : paper.title;
  
  // 在标题前添加索引号
  modalTitle.innerHTML = paperIndex ? `<span class="paper-index-badge">${paperIndex}</span> ${highlightedTitle}` : highlightedTitle;
  
  const abstractText = paper.details || '';
  
  const categoryDisplay = paper.allCategories ? 
    paper.allCategories.join(', ') : 
    paper.category;
  
  // 高亮作者（作者过滤 + 文本搜索）
  const modalAuthorTerms = [];
  if (activeAuthors.length > 0) modalAuthorTerms.push(...activeAuthors);
  if (textSearchQuery && textSearchQuery.trim().length > 0) modalAuthorTerms.push(textSearchQuery.trim());
  const highlightedAuthors = modalAuthorTerms.length > 0 
    ? highlightMatches(paper.authors, modalAuthorTerms, 'author-highlight') 
    : paper.authors;
  
  // 高亮摘要（关键词 + 文本搜索）
  const highlightedSummary = modalTitleTerms.length > 0 
    ? highlightMatches(paper.summary, modalTitleTerms, 'keyword-highlight') 
    : paper.summary;
  
  // 高亮详情（Abstract/details）
  const highlightedAbstract = modalTitleTerms.length > 0 
    ? highlightMatches(abstractText, modalTitleTerms, 'keyword-highlight') 
    : abstractText;
  
  // 高亮其他部分（如果存在且是摘要的一部分）
  const highlightedMotivation = paper.motivation && modalTitleTerms.length > 0 
    ? highlightMatches(paper.motivation, modalTitleTerms, 'keyword-highlight') 
    : paper.motivation;
  
  const highlightedMethod = paper.method && modalTitleTerms.length > 0 
    ? highlightMatches(paper.method, modalTitleTerms, 'keyword-highlight') 
    : paper.method;
  
  const highlightedResult = paper.result && modalTitleTerms.length > 0 
    ? highlightMatches(paper.result, modalTitleTerms, 'keyword-highlight') 
    : paper.result;
  
  const highlightedConclusion = paper.conclusion && modalTitleTerms.length > 0 
    ? highlightMatches(paper.conclusion, modalTitleTerms, 'keyword-highlight') 
    : paper.conclusion;
  
  // 判断是否需要显示高亮说明
  const showHighlightLegend = activeKeywords.length > 0 || activeAuthors.length > 0;
  
  // 添加匹配标记
  const matchedPaperClass = paper.isMatched ? 'matched-paper-details' : '';
  
  const modalHeatHtml = buildModalHeatPanel(paper);

  const modalContent = `
    <div class="paper-details ${matchedPaperClass}">
      <div class="modal-meta-list">
        <div><strong>Authors:</strong> ${highlightedAuthors}</div>
        <div><strong>Categories:</strong> ${Array.isArray(categoryDisplay) ? categoryDisplay.join(', ') : categoryDisplay} · <strong>Date:</strong> ${paper.date} · <strong>ID:</strong> <code>${paper.id}</code></div>
      </div>
      
      ${modalHeatHtml}
      
      <h3>TL;DR</h3>
      <p>${highlightedSummary}</p>
      
      <div class="paper-sections">
        ${paper.motivation ? `<div class="paper-section"><h4>Motivation</h4><p>${highlightedMotivation}</p></div>` : ''}
        ${paper.method ? `<div class="paper-section"><h4>Method</h4><p>${highlightedMethod}</p></div>` : ''}
        ${paper.result ? `<div class="paper-section"><h4>Result</h4><p>${highlightedResult}</p></div>` : ''}
        ${paper.conclusion ? `<div class="paper-section"><h4>Conclusion</h4><p>${highlightedConclusion}</p></div>` : ''}
      </div>
      
      ${highlightedAbstract ? `<h3>Abstract</h3><p class="original-abstract">${highlightedAbstract}</p>` : ''}
      
      <div class="pdf-preview-section">
        <div class="pdf-header">
          <h3>PDF Preview</h3>
          <button class="pdf-expand-btn" onclick="togglePdfSize(this)">
            <svg class="expand-icon" viewBox="0 0 24 24" width="24" height="24">
              <path d="M7 14H5v5h5v-2H7v-3zm-2-4h2V7h3V5H5v5zm12 7h-3v2h5v-5h-2v3zM14 5v2h3v3h2V5h-5z"/>
            </svg>
            <svg class="collapse-icon" viewBox="0 0 24 24" width="24" height="24" style="display: none;">
              <path d="M5 16h3v3h2v-5H5v2zm3-8H5v2h5V5H8v3zm6 11h2v-3h3v-2h-5v5zm2-11V5h-2v5h5V8h-3z"/>
            </svg>
          </button>
        </div>
        <div class="pdf-container">
          <iframe src="${paper.url.replace('abs', 'pdf')}" width="100%" height="800px" frameborder="0"></iframe>
        </div>
      </div>
    </div>
  `;
  
  // Update modal content
  document.getElementById('modalBody').innerHTML = modalContent;
  document.getElementById('paperLink').href = paper.url;
  document.getElementById('pdfLink').href = paper.url.replace('abs', 'pdf');
  document.getElementById('htmlLink').href = paper.url.replace('abs', 'html');
  
  // --- GitHub Button Logic ---
  const githubLink = document.getElementById('githubLink');
  
  if (paper.code_url) {
    githubLink.href = paper.code_url;
    githubLink.style.display = 'flex'; 
    githubLink.title = "View Code on GitHub";
  } else {
    githubLink.style.display = 'none';
  }
  // ---------------------------

  // 提示词来自：https://papers.cool/
  prompt = `请你阅读这篇文章${paper.url.replace('abs', 'pdf')},总结一下这篇文章解决的问题、相关工作、研究方法、做了什么实验及其结果、结论，最后整体总结一下这篇文章的内容`
  document.getElementById('kimiChatLink').href = `https://www.kimi.com/_prefill_chat?prefill_prompt=${prompt}&system_prompt=你是一个学术助手，后面的对话将围绕着以下论文内容进行，已经通过链接给出了论文的PDF和论文已有的FAQ。用户将继续向你咨询论文的相关问题，请你作出专业的回答，不要出现第一人称，当涉及到分点回答时，鼓励你以markdown格式输出。&send_immediately=true&force_search=true`;
  
  // 更新论文位置信息
  const paperPosition = document.getElementById('paperPosition');
  if (paperPosition && currentFilteredPapers.length > 0) {
    paperPosition.textContent = `${currentPaperIndex + 1} / ${currentFilteredPapers.length}`;
  }
  
  modal.classList.add('active');
  document.body.style.overflow = 'hidden';
}

function closeModal() {
  const modal = document.getElementById('paperModal');
  const modalBody = document.getElementById('modalBody');
  
  // 重置模态框的滚动位置
  modalBody.scrollTop = 0;
  
  modal.classList.remove('active');
  document.body.style.overflow = '';
}

// 导航到上一篇论文
function navigateToPreviousPaper() {
  if (currentFilteredPapers.length === 0) return;
  
  currentPaperIndex = currentPaperIndex > 0 ? currentPaperIndex - 1 : currentFilteredPapers.length - 1;
  const paper = currentFilteredPapers[currentPaperIndex];
  showPaperDetails(paper, currentPaperIndex + 1);
}

// 导航到下一篇论文
function navigateToNextPaper() {
  if (currentFilteredPapers.length === 0) return;
  
  currentPaperIndex = currentPaperIndex < currentFilteredPapers.length - 1 ? currentPaperIndex + 1 : 0;
  const paper = currentFilteredPapers[currentPaperIndex];
  showPaperDetails(paper, currentPaperIndex + 1);
}

// 显示随机论文
function showRandomPaper() {
  // 检查是否有可用的论文
  if (currentFilteredPapers.length === 0) {
    console.log('No papers available to show random paper');
    return;
  }
  
  // 生成随机索引
  const randomIndex = Math.floor(Math.random() * currentFilteredPapers.length);
  const randomPaper = currentFilteredPapers[randomIndex];
  
  // 更新当前论文索引
  currentPaperIndex = randomIndex;
  
  // 显示随机论文
  showPaperDetails(randomPaper, currentPaperIndex + 1);
  
  // 显示随机论文指示器
  showRandomPaperIndicator();
  
  console.log(`Showing random paper: ${randomIndex + 1}/${currentFilteredPapers.length}`);
}

// 显示随机论文指示器
function showRandomPaperIndicator() {
  // 移除已存在的指示器
  const existingIndicator = document.querySelector('.random-paper-indicator');
  if (existingIndicator) {
    existingIndicator.remove();
  }
  
  // 创建新的指示器
  const indicator = document.createElement('div');
  indicator.className = 'random-paper-indicator';
  indicator.textContent = 'Random Paper';
  
  // 添加到页面
  document.body.appendChild(indicator);
  
  // 3秒后自动移除
  setTimeout(() => {
    if (indicator && indicator.parentNode) {
      indicator.remove();
    }
  }, 3000);
}

function toggleDatePicker() {
  const datePicker = document.getElementById('datePickerModal');
  datePicker.classList.toggle('active');
  
  if (datePicker.classList.contains('active')) {
    document.body.style.overflow = 'hidden';
    
    // 重新初始化日期选择器以确保它反映最新的可用日期
    if (flatpickrInstance) {
      flatpickrInstance.setDate(currentDate, false);
    }
  } else {
    document.body.style.overflow = '';
  }
}

function toggleView() {
  currentView = currentView === 'grid' ? 'list' : 'grid';
  document.getElementById('paperContainer').classList.toggle('list-view', currentView === 'list');
}

function formatDate(dateString) {
  const date = new Date(dateString);
  return date.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'numeric',
    day: 'numeric'
  });
}

async function loadPapersByDateRange(startDate, endDate) {
  // 兼容用户反向点击日期（先点结束日再点开始日）的场景
  const normalizedStartDate = startDate <= endDate ? startDate : endDate;
  const normalizedEndDate = startDate <= endDate ? endDate : startDate;

  // 获取日期范围内的所有有效日期
  const validDatesInRange = availableDates.filter(date => {
    return date >= normalizedStartDate && date <= normalizedEndDate;
  });
  
  if (validDatesInRange.length === 0) {
    alert('No available papers in the selected date range.');
    return;
  }
  
  currentDate = `${normalizedStartDate} to ${normalizedEndDate}`;
  document.getElementById('currentDate').textContent = `${formatDate(normalizedStartDate)} - ${formatDate(normalizedEndDate)}`;
  
  // 不再重置激活的关键词和作者
  // 而是保持当前选择状态
  
  const container = document.getElementById('paperContainer');
  container.innerHTML = `
    <div class="loading-container">
      <div class="loading-spinner"></div>
      <p>Loading papers from ${formatDate(normalizedStartDate)} to ${formatDate(normalizedEndDate)}...</p>
    </div>
  `;
  
  try {
    // 加载所有日期的论文数据
    const allPaperData = {};
    
    for (const date of validDatesInRange) {
      const selectedLanguage = selectLanguageForDate(date);
      // 并行获取论文与该日热度数据
      const [response, heatMap] = await Promise.all([
        DATA_CONFIG.fetchData(`data/${date}_AI_enhanced_${selectedLanguage}.jsonl`),
        fetchHeatForDate(date)
      ]);
      if (!response.ok) continue;
      const text = await response.text();
      const dataPapers = parseJsonlData(text, date, heatMap);
      
      // 合并数据
      Object.keys(dataPapers).forEach(category => {
        if (!allPaperData[category]) {
          allPaperData[category] = [];
        }
        allPaperData[category] = allPaperData[category].concat(dataPapers[category]);
      });
    }
    
    paperData = allPaperData;

    const categories = getAllCategories(paperData);

    renderCategoryFilter(categories);

    // 如果URL中有API参数，直接返回JSON
    if (isJsonMode()) {
      const targetCategory = urlCategoryParam || urlJsonParam || 'all';
      const papers = getPapersByCategory(paperData, targetCategory);
      applyJsonApiPipeline(papers, targetCategory);
      return;
    }

    renderPapers();
  } catch (error) {
    console.error('加载论文数据失败:', error);
    container.innerHTML = `
      <div class="loading-container">
        <p>Loading data fails. Please retry.</p>
        <p>Error messages: ${error.message}</p>
      </div>
    `;
  }
}

// 清除所有激活的关键词
function clearAllKeywords() {
  activeKeywords = [];
  // renderKeywordTags();
  // 重新渲染论文列表，移除关键词匹配的高亮和优先排序
  renderPapers();
}

// 清除所有作者过滤
function clearAllAuthors() {
  activeAuthors = [];
  renderFilterTags();
  // 重新渲染论文列表，移除作者匹配的高亮和优先排序
  renderPapers();
}

// 切换PDF预览器大小
function togglePdfSize(button) {
  const pdfContainer = button.closest('.pdf-preview-section').querySelector('.pdf-container');
  const iframe = pdfContainer.querySelector('iframe');
  const expandIcon = button.querySelector('.expand-icon');
  const collapseIcon = button.querySelector('.collapse-icon');
  
  if (pdfContainer.classList.contains('expanded')) {
    // 恢复正常大小
    pdfContainer.classList.remove('expanded');
    iframe.style.height = '800px';
    expandIcon.style.display = 'block';
    collapseIcon.style.display = 'none';
    
    // 移除遮罩层
    const overlay = document.querySelector('.pdf-overlay');
    if (overlay) {
      overlay.remove();
    }
  } else {
    // 放大显示
    pdfContainer.classList.add('expanded');
    iframe.style.height = '90vh';
    expandIcon.style.display = 'none';
    collapseIcon.style.display = 'block';
    
    // 添加遮罩层
    const overlay = document.createElement('div');
    overlay.className = 'pdf-overlay';
    document.body.appendChild(overlay);
    
    // 点击遮罩层时收起PDF
    overlay.addEventListener('click', () => {
      togglePdfSize(button);
    });
  }
}
