/* All-Time Leading Labs & PIs — Ultra-Minimal 2-Line Cards + Click-to-Open Dossier Modal */

let leadersPayload = null;
let papersMap = {};
let topicCatalog = [];
let topicCatalogMap = {};
let orgUrlMap = {};
let areaShardCache = {}; // area_id -> { orgs, groups, papers, paper_count }
let currentDirection = 'all';
let currentEntity = 'orgs'; // 'orgs' | 'groups'
let topicQuery = '';
let followedAuthors = new Set();
let activeDossier = null; // { item, isOrg, rank }
const PAGE_SIZE = 24;
let visibleLimit = PAGE_SIZE;

const ICON_FLAME = '<svg viewBox="0 0 24 24" fill="currentColor" width="11" height="11"><path d="M13.5 0.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67z"/></svg>';
const ICON_GH = '<svg viewBox="0 0 16 16" fill="currentColor" width="12" height="12"><path fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';
const ICON_EXT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="11" height="11"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';

document.addEventListener('DOMContentLoaded', () => {
  loadFollowedAuthors();
  fetchGitHubStats();
  initToolbarListeners();
  applyInitialUrlParams();
  initModalListeners();
  initBackToTop();
  loadLeadersData();
});

function applyInitialUrlParams() {
  const params = new URLSearchParams(window.location.search);
  const entity = params.get('entity');
  if (entity === 'orgs' || entity === 'groups') {
    currentEntity = entity;
    document.querySelectorAll('#entityToggle .seg-btn').forEach(b => {
      b.classList.toggle('active', b.dataset.entity === currentEntity);
    });
  }
  const dir = params.get('direction') || params.get('area');
  if (dir && dir.trim()) {
    currentDirection = dir.trim();
  }
  const q = params.get('q');
  if (q && q.trim()) {
    topicQuery = q.trim().toLowerCase();
    const input = document.getElementById('labsTopicInput');
    const clearBtn = document.getElementById('labsTopicClear');
    if (input) input.value = q.trim();
    if (clearBtn) clearBtn.style.display = 'inline-flex';
  }
}

function loadFollowedAuthors() {
  try {
    const saved = JSON.parse(localStorage.getItem('preferredAuthors') || '[]');
    followedAuthors = new Set(Array.isArray(saved) ? saved : []);
  } catch (e) {
    followedAuthors = new Set();
  }
}

function toggleFollowAuthor(authorName) {
  const name = String(authorName || '').trim();
  if (!name) return;
  loadFollowedAuthors();
  let added = false;
  if (followedAuthors.has(name)) {
    followedAuthors.delete(name);
  } else {
    followedAuthors.add(name);
    added = true;
  }
  localStorage.setItem('preferredAuthors', JSON.stringify(Array.from(followedAuthors)));
  showToast(added ? `已关注 ${name}（已同步至 Papers）` : `已取消关注 ${name}`);
  renderLabsGrid();
  if (activeDossier && document.getElementById('labDetailModal').classList.contains('active')) {
    renderLabDossierContent(activeDossier.item, activeDossier.isOrg, activeDossier.rank);
  }
}

function showToast(msg) {
  const el = document.getElementById('labsToast');
  if (!el) return;
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => { el.style.display = 'none'; }, 2200);
}

async function fetchGitHubStats() {
  try {
    const response = await fetch('https://api.github.com/repos/dw-dengwei/daily-arXiv-ai-enhanced');
    const data = await response.json();
    document.getElementById('starCount').textContent = data.stargazers_count ?? '?';
    document.getElementById('forkCount').textContent = data.forks_count ?? '?';
  } catch (err) {
    document.getElementById('starCount').textContent = '?';
    document.getElementById('forkCount').textContent = '?';
  }
}

function initToolbarListeners() {
  document.querySelectorAll('#entityToggle .seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      currentEntity = btn.dataset.entity;
      visibleLimit = PAGE_SIZE;
      document.querySelectorAll('#entityToggle .seg-btn').forEach(b => b.classList.toggle('active', b === btn));
      renderLabsGrid();
    });
  });

  const input = document.getElementById('labsTopicInput');
  const clearBtn = document.getElementById('labsTopicClear');
  if (input && clearBtn) {
    input.addEventListener('input', () => {
      topicQuery = input.value.trim().toLowerCase();
      visibleLimit = PAGE_SIZE;
      clearBtn.style.display = topicQuery ? 'inline-flex' : 'none';
      renderLabsGrid();
    });
    clearBtn.addEventListener('click', () => {
      input.value = '';
      topicQuery = '';
      visibleLimit = PAGE_SIZE;
      clearBtn.style.display = 'none';
      renderLabsGrid();
    });
  }

  const loadMoreBtn = document.getElementById('labsLoadMoreBtn');
  if (loadMoreBtn) {
    loadMoreBtn.addEventListener('click', () => {
      visibleLimit += PAGE_SIZE;
      renderLabsGrid();
    });
  }
}

function initModalListeners() {
  const closeLabBtn = document.getElementById('closeLabModal');
  const labModal = document.getElementById('labDetailModal');
  if (closeLabBtn) closeLabBtn.addEventListener('click', closeLabDetailModal);
  if (labModal) {
    labModal.addEventListener('click', (event) => {
      if (event.target === labModal) closeLabDetailModal();
    });
  }

  const closePaperBtn = document.getElementById('closeModal');
  const paperModal = document.getElementById('paperModal');
  if (closePaperBtn) closePaperBtn.addEventListener('click', closeModal);
  if (paperModal) {
    paperModal.addEventListener('click', (event) => {
      if (event.target === paperModal) closeModal();
    });
  }

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (paperModal && paperModal.classList.contains('active')) {
      closeModal();
    } else if (labModal && labModal.classList.contains('active')) {
      closeLabDetailModal();
    }
  });
}

function initBackToTop() {
  const btn = document.getElementById('backToTop');
  if (!btn) return;
  const toggle = () => btn.classList.toggle('visible', (window.pageYOffset || document.documentElement.scrollTop || 0) > 300);
  toggle();
  window.addEventListener('scroll', toggle, { passive: true });
  btn.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
}

function registerOrgUrls(list) {
  (list || []).forEach(o => {
    const href = o.homepage || o.url || o.hf_url || '';
    if (o.name && href) orgUrlMap[o.name.toLowerCase()] = href;
    if (o.slug && href) orgUrlMap[o.slug] = href;
  });
}

async function ensureAreaShardLoaded(areaId) {
  if (!areaId || areaId === 'all') return null;
  if (areaShardCache[areaId]) return areaShardCache[areaId];
  if (leadersPayload && leadersPayload.by_area && leadersPayload.by_area[areaId]) {
    areaShardCache[areaId] = leadersPayload.by_area[areaId];
    return areaShardCache[areaId];
  }
  const resp = await DATA_CONFIG.fetchData(`heat/leaders_by_area/${areaId}.json`);
  if (!resp.ok) {
    throw new Error(`Area shard ${areaId} not found (HTTP ${resp.status})`);
  }
  const shard = await resp.json();
  areaShardCache[areaId] = shard;
  if (shard.papers) {
    Object.assign(papersMap, shard.papers);
  }
  registerOrgUrls(shard.orgs);
  return shard;
}

async function loadLeadersData() {
  try {
    const resp = await DATA_CONFIG.fetchData('heat/leaders.json');
    if (!resp.ok) {
      throw new Error(`heat/leaders.json not generated yet (HTTP ${resp.status}).`);
    }
    leadersPayload = await resp.json();
    papersMap = { ...(leadersPayload.papers || {}) };
    topicCatalog = leadersPayload.topic_catalog || [];
    topicCatalogMap = {};
    topicCatalog.forEach(t => { topicCatalogMap[t.id] = t; });

    orgUrlMap = {};
    registerOrgUrls(leadersPayload.orgs);
    if (leadersPayload.by_area) {
      Object.entries(leadersPayload.by_area).forEach(([aid, a]) => {
        areaShardCache[aid] = a;
        registerOrgUrls(a.orgs);
      });
    }

    if (currentDirection !== 'all' && !topicCatalogMap[currentDirection]) {
      currentDirection = 'all';
    }

    updateSummaryLine();
    renderDirectionPills();

    if (currentDirection !== 'all') {
      await ensureAreaShardLoaded(currentDirection);
    }
    renderLabsGrid();
  } catch (err) {
    console.error('Failed to load heat/leaders.json:', err);
    document.getElementById('labsGrid').innerHTML = `
      <div class="loading-container">
        <p style="font-weight:600;color:#b91c1c;">Labs 长期统计数据尚未生成。</p>
        <p style="color:#525660;font-size:13px;margin-top:6px;">${escapeHtml(err.message)}</p>
      </div>
    `;
  }
}

function updateSummaryLine() {
  const s = leadersPayload.summary || {};
  const range = leadersPayload.date_range || [];
  const spanStr = range.length === 2 ? `${range[0].slice(0, 7)} ~ ${range[1].slice(0, 7)}` : `${s.indexed_dates || 0}d`;
  const summaryEl = document.getElementById('labsSummaryLine');
  if (summaryEl) {
    summaryEl.innerHTML = `${escapeHtml(spanStr)} · <strong>${(s.indexed_papers || 0).toLocaleString()}</strong> 篇 · <strong>${(s.total_orgs || 0).toLocaleString()}</strong> 机构 · <strong>${(s.total_groups || 0).toLocaleString()}</strong> PI`;
  }
  const updated = leadersPayload.updated_at ? leadersPayload.updated_at.slice(5, 16).replace('T', ' ') + ' UTC' : '';
  const updEl = document.getElementById('labsUpdatedAt');
  if (updEl && updated) updEl.textContent = `Updated ${updated}`;
}

function getTopicLabel(tid, withEn = false) {
  const item = topicCatalogMap[tid];
  if (!item) return tid;
  return withEn ? `${item.zh} (${item.en})` : item.zh;
}

function getTopicTooltip(tid) {
  const item = topicCatalogMap[tid];
  if (!item) return tid;
  const venues = Array.isArray(item.venues) && item.venues.length ? ` · ${item.venues.join(' / ')}` : '';
  return `${item.zh} · ${item.en}${venues}`;
}

function getInfluenceTier(score) {
  const sc = Number(score || 0);
  if (sc >= 60) return 'tier-elite';
  if (sc >= 42) return 'tier-strong';
  return 'tier-rising';
}

async function selectDirection(dirId, scrollTop = false) {
  const nextDir = (dirId === currentDirection && dirId !== 'all') ? 'all' : dirId;
  currentDirection = nextDir;
  visibleLimit = PAGE_SIZE;
  renderDirectionPills();
  if (scrollTop) {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  if (nextDir !== 'all' && !areaShardCache[nextDir]) {
    const grid = document.getElementById('labsGrid');
    const moreWrap = document.getElementById('labsLoadMoreWrap');
    if (moreWrap) moreWrap.style.display = 'none';
    if (grid) {
      grid.innerHTML = `
        <div class="loading-container">
          <div class="loading-spinner"></div>
          <p>按需加载「${escapeHtml(getTopicLabel(nextDir))}」...</p>
        </div>
      `;
    }
    try {
      await ensureAreaShardLoaded(nextDir);
    } catch (err) {
      console.error('Failed to load area shard:', err);
      if (grid) {
        grid.innerHTML = `<div class="loading-container"><p style="color:#b91c1c;">加载赛道数据失败：${escapeHtml(err.message)}</p></div>`;
      }
      return;
    }
    if (currentDirection !== nextDir) return;
  }
  renderLabsGrid();
}

function selectKeywordQuery(keyword) {
  const kw = String(keyword || '').trim();
  const input = document.getElementById('labsTopicInput');
  const clearBtn = document.getElementById('labsTopicClear');
  visibleLimit = PAGE_SIZE;
  if (topicQuery === kw.toLowerCase()) {
    topicQuery = '';
    if (input) input.value = '';
    if (clearBtn) clearBtn.style.display = 'none';
  } else {
    topicQuery = kw.toLowerCase();
    if (input) input.value = kw;
    if (clearBtn) clearBtn.style.display = 'inline-flex';
  }
  renderLabsGrid();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function getAreaPaperCount(aid) {
  if (leadersPayload.area_counts && leadersPayload.area_counts[aid] !== undefined) {
    return Number(leadersPayload.area_counts[aid] || 0);
  }
  if (leadersPayload.by_area && leadersPayload.by_area[aid]) {
    return Number(leadersPayload.by_area[aid].paper_count || 0);
  }
  return 0;
}

function renderDirectionPills() {
  const container = document.getElementById('labsDirections');
  if (!container) return;

  const sortedTopics = topicCatalog
    .filter(t => getAreaPaperCount(t.id) > 0)
    .sort((a, b) => getAreaPaperCount(b.id) - getAreaPaperCount(a.id));

  container.innerHTML = '';
  const allBtn = document.createElement('button');
  allBtn.className = `category-button direction-button ${currentDirection === 'all' ? 'active' : ''}`;
  allBtn.textContent = '全部赛道';
  allBtn.addEventListener('click', () => selectDirection('all'));
  container.appendChild(allBtn);

  sortedTopics.forEach(t => {
    const btn = document.createElement('button');
    btn.className = `category-button direction-button ${currentDirection === t.id ? 'active' : ''}`;
    btn.title = `${getTopicTooltip(t.id)}（${getAreaPaperCount(t.id).toLocaleString()} 篇）`;
    btn.textContent = t.zh;
    btn.addEventListener('click', () => selectDirection(t.id));
    container.appendChild(btn);
  });
}

/* ==================== Entity Retrieval & Unified Influence Ranking ==================== */
function getActiveEntityList() {
  const key = currentEntity === 'orgs' ? 'orgs' : 'groups';
  let list = [];

  if (currentDirection !== 'all') {
    const areaObj = areaShardCache[currentDirection];
    list = areaObj ? [...(areaObj[key] || [])] : [];
  } else if (topicQuery) {
    const seen = new Set();
    const addUnique = (arr) => {
      (arr || []).forEach(item => {
        const id = currentEntity === 'orgs' ? item.slug : item.name.toLowerCase();
        if (!seen.has(id)) {
          seen.add(id);
          list.push(item);
        }
      });
    };
    addUnique(leadersPayload[key]);
    Object.values(areaShardCache).forEach(a => addUnique(a[key]));
  } else {
    list = [...(leadersPayload[key] || [])];
  }

  if (topicQuery) {
    list = list.filter(item => {
      const repTexts = (item.paper_ids || [])
        .map(pid => papersMap[pid])
        .filter(Boolean)
        .map(p => `${p.title || ''} ${p.tldr || ''} ${p.venue || ''}`)
        .join(' ');
      const topicTexts = (item.topics || []).map(tid => getTopicLabel(tid, true)).join(' ');
      const hay = [
        item.name,
        item.handle || '',
        item.subtitle || '',
        (item.keywords || []).join(' '),
        topicTexts,
        (item.top_pis || []).join(' '),
        (item.associated_orgs || []).join(' '),
        (item.coauthors || []).join(' '),
        repTexts
      ].join(' ').toLowerCase();
      return hay.includes(topicQuery);
    });
  }

  return [...list].sort((a, b) => {
    if ((b.lead_score || 0) !== (a.lead_score || 0)) return (b.lead_score || 0) - (a.lead_score || 0);
    if ((b.venue_count || 0) !== (a.venue_count || 0)) return (b.venue_count || 0) - (a.venue_count || 0);
    return (b.paper_count || 0) - (a.paper_count || 0);
  });
}

function getEntitySubtitle(item, isOrg) {
  if (isOrg && item.subtitle && item.subtitle.toLowerCase() !== item.name.toLowerCase()) {
    return item.subtitle;
  }
  if (!isOrg && item.associated_orgs && item.associated_orgs.length) {
    return item.associated_orgs.slice(0, 2).join(' · ');
  }
  return '';
}

function renderLabsGrid() {
  const container = document.getElementById('labsGrid');
  const titleEl = document.getElementById('labsSectionTitle');
  const countEl = document.getElementById('labsResultCount');
  const moreWrap = document.getElementById('labsLoadMoreWrap');
  const moreBtn = document.getElementById('labsLoadMoreBtn');

  const baseTitle = currentEntity === 'orgs' ? 'Representative Labs' : 'Representative PIs';
  const titleParts = [baseTitle];
  if (currentDirection !== 'all') titleParts.push(getTopicLabel(currentDirection));
  if (topicQuery) titleParts.push(`"${topicQuery}"`);
  titleEl.textContent = titleParts.join(' · ');

  const entities = getActiveEntityList();
  countEl.textContent = String(entities.length);

  if (!entities.length) {
    container.innerHTML = '<div class="loading-container"><p>暂无匹配的机构或课题组，可切换赛道或清空搜索词。</p></div>';
    if (moreWrap) moreWrap.style.display = 'none';
    return;
  }

  container.innerHTML = '';
  const shown = entities.slice(0, visibleLimit);
  const isOrg = currentEntity === 'orgs';

  shown.forEach((item, idx) => {
    const card = document.createElement('div');
    card.className = 'lab-card';
    const rankNum = idx + 1;
    const rankStr = String(rankNum).padStart(2, '0');
    const rankClass = idx < 3 ? 'top-3' : '';

    const subText = getEntitySubtitle(item, isOrg);
    const subtitleHtml = subText ? `<span class="lab-subtitle" title="${escapeHtml(subText)}">${escapeHtml(subText)}</span>` : '';

    const scoreNum = Number(item.lead_score || 0);
    const tierClass = getInfluenceTier(scoreNum);
    const bd = item.score_breakdown || {};
    const scoreTooltip = bd.community !== undefined
      ? `综合影响力 ${scoreNum.toFixed(1)} / 100（开源社区 ${bd.community} + 学术 ${bd.academic} + 趋势 ${bd.momentum}）· 点击查看指标与最近动向`
      : `综合影响力 ${scoreNum.toFixed(1)} / 100 · 点击查看指标与最近动向`;

    let quickActionHtml = '';
    if (isOrg) {
      const primaryHref = item.url || item.homepage || item.hf_url || '';
      if (primaryHref) {
        const isGh = primaryHref.includes('github.com');
        quickActionHtml = `<a href="${escapeHtml(primaryHref)}" target="_blank" rel="noopener" class="lab-icon-link" title="${isGh ? '打开 GitHub 主页' : '打开实验室主页'}">${isGh ? ICON_GH : ICON_EXT}</a>`;
      }
    } else {
      const isFollowing = followedAuthors.has(item.name);
      quickActionHtml = `<button class="follow-btn ${isFollowing ? 'following' : ''}" data-follow="${escapeHtml(item.name)}">${isFollowing ? '✓' : '+ Follow'}</button>`;
    }

    const topicIds = (item.topics || []).slice(0, 3);
    const areaHtml = topicIds.map(tid => {
      const isAct = currentDirection === tid;
      return `<button class="lab-area-link ${isAct ? 'active' : ''}" data-direction="${escapeHtml(tid)}" title="${escapeHtml(getTopicTooltip(tid))}">${escapeHtml(getTopicLabel(tid))}</button>`;
    }).join('');

    card.innerHTML = `
      <div class="lab-card-top">
        <div class="lab-identity">
          <span class="lab-rank ${rankClass}">${rankStr}</span>
          <span class="lab-name" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</span>
          ${subtitleHtml}
        </div>
        <div class="lab-top-right">
          ${quickActionHtml}
          <span class="lab-influence-pill ${tierClass}" title="${escapeHtml(scoreTooltip)}">${scoreNum.toFixed(1)}</span>
        </div>
      </div>
      <div class="lab-card-bottom">
        <div class="lab-areas-wrap">${areaHtml || '<span class="lab-subtitle">综合 AI 研究</span>'}</div>
        <span class="lab-card-chevron">详情 ›</span>
      </div>
    `;

    card.addEventListener('click', () => showLabDetailModal(item, isOrg, rankNum));

    card.querySelectorAll('a').forEach(a => {
      a.addEventListener('click', (e) => e.stopPropagation());
    });

    card.querySelectorAll('[data-direction]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        selectDirection(btn.dataset.direction, true);
      });
    });

    card.querySelectorAll('[data-follow]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        toggleFollowAuthor(btn.dataset.follow);
      });
    });

    container.appendChild(card);
  });

  if (moreWrap && moreBtn) {
    if (shown.length < entities.length) {
      moreWrap.style.display = 'flex';
      moreBtn.textContent = `加载更多（已展示 ${shown.length} / ${entities.length}）`;
    } else {
      moreWrap.style.display = 'none';
    }
  }
}

/* ==================== Lab / PI Dossier Modal ==================== */
function buildDossierLinksHtml(item, isOrg) {
  const btns = [];
  if (isOrg) {
    if (item.url && item.url.includes('github.com')) {
      btns.push(`<a href="${escapeHtml(item.url)}" target="_blank" rel="noopener" class="lab-link-btn">${ICON_GH}<span>GitHub 主页</span></a>`);
    }
    if (item.homepage && item.homepage !== item.url) {
      btns.push(`<a href="${escapeHtml(item.homepage)}" target="_blank" rel="noopener" class="lab-link-btn"><span>实验室主页</span>${ICON_EXT}</a>`);
    }
    if (item.hf_url) {
      btns.push(`<a href="${escapeHtml(item.hf_url)}" target="_blank" rel="noopener" class="lab-link-btn"><span>Hugging Face</span>${ICON_EXT}</a>`);
    }
    if (!btns.length && item.url) {
      btns.push(`<a href="${escapeHtml(item.url)}" target="_blank" rel="noopener" class="lab-link-btn"><span>主页</span>${ICON_EXT}</a>`);
    }
  } else {
    const scholarUrl = `https://scholar.google.com/scholar?q=${encodeURIComponent('author:"' + item.name + '"')}`;
    const arxivUrl = `https://arxiv.org/search/?searchtype=author&query=${encodeURIComponent(item.name)}`;
    btns.push(`<a href="${scholarUrl}" target="_blank" rel="noopener" class="lab-link-btn"><span>Google Scholar</span>${ICON_EXT}</a>`);
    btns.push(`<a href="${arxivUrl}" target="_blank" rel="noopener" class="lab-link-btn"><span>arXiv 主页</span>${ICON_EXT}</a>`);
    if (item.homepage) {
      btns.push(`<a href="${escapeHtml(item.homepage)}" target="_blank" rel="noopener" class="lab-link-btn"><span>实验室主页</span>${ICON_EXT}</a>`);
    }
    const isFollowing = followedAuthors.has(item.name);
    btns.push(`<button class="follow-btn ${isFollowing ? 'following' : ''}" data-dossier-follow="${escapeHtml(item.name)}">${isFollowing ? '✓ 已关注 PI' : '+ Follow PI'}</button>`);
  }
  return btns.join('');
}

function showLabDetailModal(item, isOrg, rankNum) {
  activeDossier = { item, isOrg, rank: rankNum };
  const modal = document.getElementById('labDetailModal');
  const body = document.getElementById('labModalBody');
  if (body) body.scrollTop = 0;

  renderLabDossierContent(item, isOrg, rankNum);
  modal.classList.add('active');
  document.body.style.overflow = 'hidden';
}

function renderLabDossierContent(item, isOrg, rankNum) {
  const titleEl = document.getElementById('labModalTitle');
  const subtitleEl = document.getElementById('labModalSubtitle');
  const bodyEl = document.getElementById('labModalBody');
  const footerLinksEl = document.getElementById('labModalFooterLinks');

  const rankPrefix = rankNum ? `#${String(rankNum).padStart(2, '0')} ` : '';
  titleEl.textContent = `${rankPrefix}${item.name}`;

  const subParts = [];
  const sub = getEntitySubtitle(item, isOrg);
  if (sub) subParts.push(sub);
  if (currentDirection !== 'all') subParts.push(`${getTopicLabel(currentDirection)} 赛道视角`);
  subtitleEl.textContent = subParts.join(' · ');

  const linksHtml = buildDossierLinksHtml(item, isOrg);
  if (footerLinksEl) footerLinksEl.innerHTML = linksHtml;

  const scoreNum = Number(item.lead_score || 0);
  const tierClass = getInfluenceTier(scoreNum);
  const bd = item.score_breakdown || { academic: 0, community: 0, momentum: 0 };
  const cmPct = Math.min(100, Math.round((Number(bd.community || 0) / 50) * 100));
  const acPct = Math.min(100, Math.round((Number(bd.academic || 0) / 30) * 100));
  const mmPct = Math.min(100, Math.round((Number(bd.momentum || 0) / 20) * 100));

  const spanStr = (item.first_seen && item.last_seen)
    ? `${item.first_seen} ~ ${item.last_seen} · ${item.active_months || 1} 月活跃`
    : `${item.active_months || 1} 月活跃`;

  const paperValStr = (currentDirection !== 'all' && item.total_all_papers && item.total_all_papers > item.paper_count)
    ? `${item.paper_count} / ${item.total_all_papers}`
    : String(item.paper_count || 0);
  const venueSubStr = item.oral_count > 0 ? `顶会 (${item.oral_count} Oral)` : '顶会论文';
  const ghStr = `${formatCompactNum(item.total_stars || 0)} ★${item.total_forks > 0 ? ` · ${formatCompactNum(item.total_forks)} Fork` : ''}`;
  const hfStr = `${formatCompactNum(item.total_hf || 0)}${item.hf_daily_count > 0 ? ` · ${item.hf_daily_count} Daily` : ''}`;
  const hotStr = `${item.hot_count || 0} 篇${item.peak_heat > 0 ? ` · 峰值 ${Number(item.peak_heat).toFixed(1)}` : ''}`;

  // Areas & TF-IDF keywords
  const areaChips = (item.topics || []).map(tid =>
    `<button class="lab-area-link ${currentDirection === tid ? 'active' : ''}" data-dossier-direction="${escapeHtml(tid)}" title="${escapeHtml(getTopicTooltip(tid))}">${escapeHtml(getTopicLabel(tid, true))}</button>`
  ).join('');
  const kwChips = (item.keywords || []).map(kw =>
    `<button class="lab-kw-chip" data-dossier-keyword="${escapeHtml(kw)}" title="按此细分词筛选">#${escapeHtml(kw)}</button>`
  ).join('');

  // People / Orgs section
  let peopleSectionHtml = '';
  if (isOrg && item.top_pis && item.top_pis.length) {
    const piChips = item.top_pis.map(pi => {
      const fol = followedAuthors.has(pi);
      return `<button class="lab-person-chip ${fol ? 'followed' : ''}" data-dossier-follow="${escapeHtml(pi)}" title="点击关注/取消关注 ${escapeHtml(pi)}">${fol ? '✓ ' : '+ '}${escapeHtml(pi)}</button>`;
    }).join('');
    peopleSectionHtml = `
      <div class="lab-dossier-section">
        <div class="lab-dossier-section-head">
          <span class="lab-dossier-section-title">核心 PI / 通讯作者</span>
          <span class="lab-dossier-section-hint">点击即可同步关注至 Papers</span>
        </div>
        <div class="lab-dossier-chips">${piChips}</div>
      </div>
    `;
  } else if (!isOrg && ((item.associated_orgs && item.associated_orgs.length) || (item.coauthors && item.coauthors.length))) {
    const chips = [];
    (item.associated_orgs || []).forEach(orgName => {
      const href = orgUrlMap[orgName.toLowerCase()];
      if (href) {
        chips.push(`<a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="lab-link-btn">${ICON_EXT}<span>${escapeHtml(orgName)}</span></a>`);
      } else {
        chips.push(`<button class="lab-kw-chip" data-dossier-keyword="${escapeHtml(orgName)}">${escapeHtml(orgName)}</button>`);
      }
    });
    (item.coauthors || []).forEach(co => {
      const fol = followedAuthors.has(co);
      chips.push(`<button class="lab-person-chip ${fol ? 'followed' : ''}" data-dossier-follow="${escapeHtml(co)}">${fol ? '✓ ' : '+ '}${escapeHtml(co)}</button>`);
    });
    peopleSectionHtml = `
      <div class="lab-dossier-section">
        <div class="lab-dossier-section-head">
          <span class="lab-dossier-section-title">关联机构与高频合作者</span>
          <span class="lab-dossier-section-hint">点击作者直接关注</span>
        </div>
        <div class="lab-dossier-chips">${chips.join('')}</div>
      </div>
    `;
  }

  // Recent Activity Papers (strictly newest-first)
  const repPapers = (item.paper_ids || [])
    .map(pid => papersMap[pid])
    .filter(Boolean)
    .sort((a, b) => {
      const da = String(a.date || '');
      const db = String(b.date || '');
      if (db !== da) return db.localeCompare(da);
      return Number(b.score || 0) - Number(a.score || 0);
    });
  const papersListHtml = repPapers.length
    ? repPapers.map(p => {
        const sc = Number(p.score || 0);
        let leadTag = '';
        if (p.venue) {
          leadTag = `<span class="lab-paper-venue ${p.has_oral ? 'is-oral' : ''}">${escapeHtml(p.venue)}</span>`;
        } else if (sc >= 10) {
          const tier = sc >= 50 ? 'heat-blazing' : sc >= 25 ? 'heat-hot' : 'heat-warm';
          leadTag = `<span class="lab-paper-heat heat-badge ${tier}">${sc.toFixed(1)}</span>`;
        }
        const primaryTid = (p.topics && p.topics[0]) || '';
        const isRule = p.topic_source === 'rule';
        const topicMiniHtml = primaryTid
          ? `<span class="lab-paper-topic-mini ${isRule ? 'is-rule' : ''}" title="${isRule ? '规则兜底分类（该论文暂未含 LLM 分类标签）' : escapeHtml(getTopicTooltip(primaryTid))}">${escapeHtml(getTopicLabel(primaryTid))}${isRule ? '<span class="topic-rule-mark">*</span>' : ''}</span>`
          : '';
        const tldrText = (p.tldr || '').trim();
        return `
          <div class="lab-paper-item" data-dossier-paper="${escapeHtml(p.id)}">
            <div class="lab-paper-head">
              <span class="lab-paper-date">${escapeHtml(p.date || '')}</span>
              ${leadTag}
              <span class="lab-paper-title">${escapeHtml(p.title)}</span>
              ${topicMiniHtml}
            </div>
            ${tldrText ? `<div class="lab-paper-tldr">${escapeHtml(tldrText)}</div>` : ''}
          </div>
        `;
      }).join('')
    : '<p style="font-size:12.5px;color:var(--text-tertiary);">暂无近期论文动态。</p>';

  bodyEl.innerHTML = `
    <div class="lab-dossier">
      ${linksHtml ? `<div class="lab-dossier-actions">${linksHtml}</div>` : ''}

      <div class="lab-dossier-panel">
        <div class="lab-dossier-score-head">
          <div class="lab-dossier-score-main">
            <span class="lab-dossier-score-num ${tierClass}">${scoreNum.toFixed(1)}</span>
            <span class="lab-dossier-score-denom">/ 100</span>
            <span class="lab-dossier-score-label">综合影响力指数</span>
          </div>
          <span class="lab-dossier-span">${escapeHtml(spanStr)}</span>
        </div>

        <div class="lab-breakdown-grid">
          <div class="lab-breakdown-item">
            <div class="lab-breakdown-head">
              <span class="lab-breakdown-name">开源与社区 Open Source</span>
              <span class="lab-breakdown-val">${Number(bd.community || 0).toFixed(1)} / 50</span>
            </div>
            <div class="lab-breakdown-bar"><div class="lab-breakdown-fill community" style="width:${cmPct}%"></div></div>
          </div>
          <div class="lab-breakdown-item">
            <div class="lab-breakdown-head">
              <span class="lab-breakdown-name">学术深度 Academic</span>
              <span class="lab-breakdown-val">${Number(bd.academic || 0).toFixed(1)} / 30</span>
            </div>
            <div class="lab-breakdown-bar"><div class="lab-breakdown-fill academic" style="width:${acPct}%"></div></div>
          </div>
          <div class="lab-breakdown-item">
            <div class="lab-breakdown-head">
              <span class="lab-breakdown-name">Trending 趋势动量</span>
              <span class="lab-breakdown-val">${Number(bd.momentum || 0).toFixed(1)} / 20</span>
            </div>
            <div class="lab-breakdown-bar"><div class="lab-breakdown-fill momentum" style="width:${mmPct}%"></div></div>
          </div>
        </div>

        <div class="lab-metrics-grid">
          <div class="lab-metric-tile">
            <span class="lab-metric-val">${escapeHtml(paperValStr)}</span>
            <span class="lab-metric-lbl">${currentDirection !== 'all' ? '本赛道 / 总论文' : '累计论文数'}</span>
          </div>
          <div class="lab-metric-tile">
            <span class="lab-metric-val accent-venue">${item.venue_count || 0}</span>
            <span class="lab-metric-lbl">${escapeHtml(venueSubStr)}</span>
          </div>
          <div class="lab-metric-tile">
            <span class="lab-metric-val accent-code">${item.code_count || 0}</span>
            <span class="lab-metric-lbl">开源项目数</span>
          </div>
          <div class="lab-metric-tile">
            <span class="lab-metric-val">${escapeHtml(ghStr)}</span>
            <span class="lab-metric-lbl">GitHub 指标</span>
          </div>
          <div class="lab-metric-tile">
            <span class="lab-metric-val">${escapeHtml(hfStr)}</span>
            <span class="lab-metric-lbl">HF 互动 / Daily</span>
          </div>
          <div class="lab-metric-tile">
            <span class="lab-metric-val accent-heat">${escapeHtml(hotStr)}</span>
            <span class="lab-metric-lbl">近期高热 / 峰值</span>
          </div>
          <div class="lab-metric-tile">
            <span class="lab-metric-val">${item.recent_90d || 0}</span>
            <span class="lab-metric-lbl">近 90 天论文</span>
          </div>
          <div class="lab-metric-tile">
            <span class="lab-metric-val">${item.active_months || 1} 月</span>
            <span class="lab-metric-lbl">持续活跃月份</span>
          </div>
        </div>
      </div>

      ${(areaChips || kwChips) ? `
        <div class="lab-dossier-section">
          <div class="lab-dossier-section-head">
            <span class="lab-dossier-section-title">主攻方向与细分主题</span>
            <span class="lab-dossier-section-hint">点击切换对应赛道或关键词筛选</span>
          </div>
          <div class="lab-dossier-chips">${areaChips}${kwChips}</div>
        </div>
      ` : ''}

      ${peopleSectionHtml}

      <div class="lab-dossier-section">
        <div class="lab-dossier-section-head">
          <span class="lab-dossier-section-title">最近动向（最新 ${repPapers.length} 篇）</span>
          <span class="lab-dossier-section-hint">按时间由新到旧 · 点击查看详情与 PDF · 虚线*为规则兜底分类</span>
        </div>
        <div class="lab-papers-list">${papersListHtml}</div>
      </div>
    </div>
  `;

  // Wire interactive controls inside modal + footer
  const modalRoot = document.getElementById('labDetailModal');
  modalRoot.querySelectorAll('[data-dossier-follow]').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleFollowAuthor(btn.dataset.dossierFollow);
    });
  });

  bodyEl.querySelectorAll('[data-dossier-direction]').forEach(btn => {
    btn.addEventListener('click', () => {
      const dir = btn.dataset.dossierDirection;
      closeLabDetailModal();
      selectDirection(dir, true);
    });
  });

  bodyEl.querySelectorAll('[data-dossier-keyword]').forEach(btn => {
    btn.addEventListener('click', () => {
      const kw = btn.dataset.dossierKeyword;
      closeLabDetailModal();
      selectKeywordQuery(kw);
    });
  });

  bodyEl.querySelectorAll('[data-dossier-paper]').forEach(row => {
    row.addEventListener('click', () => {
      const p = papersMap[row.dataset.dossierPaper];
      if (p) showPaperModal(p);
    });
  });
}

function closeLabDetailModal() {
  const modal = document.getElementById('labDetailModal');
  if (modal) modal.classList.remove('active');
  activeDossier = null;
  const paperModal = document.getElementById('paperModal');
  if (!paperModal || !paperModal.classList.contains('active')) {
    document.body.style.overflow = '';
  }
}

/* ==================== Paper Details Modal ==================== */
function showPaperModal(paper) {
  const modal = document.getElementById('paperModal');
  const modalTitle = document.getElementById('modalTitle');
  const modalBody = document.getElementById('modalBody');
  modalBody.scrollTop = 0;

  modalTitle.textContent = paper.title || paper.id;
  const links = paper.links || {};
  const sc = Number(paper.score || 0);
  const tier = sc >= 50 ? 'heat-blazing' : sc >= 25 ? 'heat-hot' : sc >= 10 ? 'heat-warm' : 'heat-mild';
  const paperUrl = paper.abs || `https://arxiv.org/abs/${paper.id}`;

  const linkBtns = [];
  (links.code_repos || []).forEach(u => {
    const shortName = u.replace(/^https?:\/\/github\.com\//i, '');
    linkBtns.push(`<a href="${u}" target="_blank" rel="noopener" class="archived-link-btn">${ICON_GH}<span>${escapeHtml(shortName)}</span></a>`);
  });
  if (links.hf_paper) {
    linkBtns.push(`<a href="${links.hf_paper}" target="_blank" rel="noopener" class="archived-link-btn archived-link-hf"><span>HF Paper · ${paper.hf_upvotes || 0}↑</span></a>`);
  }
  (links.hf_assets || []).forEach(a => {
    linkBtns.push(`<a href="${a.url}" target="_blank" rel="noopener" class="archived-link-btn archived-link-hf"><span>HF ${escapeHtml(a.type)}: ${escapeHtml(a.id)}</span></a>`);
  });
  (links.project_pages || []).forEach((u, i) => {
    linkBtns.push(`<a href="${u}" target="_blank" rel="noopener" class="archived-link-btn">${ICON_EXT}<span>Project Page${i > 0 ? ' #' + (i + 1) : ''}</span></a>`);
  });

  const modalAreas = (paper.topics || []).map(tid => escapeHtml(getTopicLabel(tid))).join(' · ');
  const modalAreaRow = modalAreas
    ? `<div><strong>Areas:</strong> ${modalAreas}${paper.topic_source === 'rule' ? ' <span class="modal-topic-source-rule" title="该论文生成时未含 LLM 分类标签，当前由规则兜底归类">规则兜底</span>' : ''}</div>`
    : '';
  const venueRow = paper.venue
    ? `<div><strong>Venue:</strong> <span class="lab-paper-venue ${paper.has_oral ? 'is-oral' : ''}">${escapeHtml(paper.venue)}</span></div>`
    : '';

  const heatPanelHtml = (sc > 0 || linkBtns.length > 0)
    ? `
      <div class="modal-heat-panel">
        <div class="modal-heat-header">
          <div class="modal-heat-title">
            ${sc > 0 ? `<span class="heat-badge ${tier}">${ICON_FLAME}<span>Heat ${sc.toFixed(1)} / 100</span></span>` : ''}
            ${paper.hf_daily ? '<span class="heat-chip heat-chip-hf">HF Daily</span>' : ''}
          </div>
          ${(paper.stars || paper.hf_upvotes) ? `
            <div class="modal-heat-raw">
              <span>GH ${formatCompactNum(paper.stars || 0)} ★</span>
              <span>HF ${formatCompactNum((paper.hf_upvotes || 0) + (paper.hf_asset_likes || 0))}</span>
            </div>
          ` : ''}
        </div>
        ${linkBtns.length ? `<div class="modal-archived-links">${linkBtns.join('')}</div>` : ''}
      </div>
    `
    : '';

  modalBody.innerHTML = `
    <div class="paper-details">
      <div class="modal-meta-list">
        ${(paper.authors && paper.authors.length) ? `<div><strong>Authors:</strong> ${escapeHtml(paper.authors.join(', '))}</div>` : ''}
        <div><strong>Categories:</strong> ${escapeHtml((paper.categories || []).join(', '))} · <strong>Date:</strong> ${paper.date} · <strong>ID:</strong> <code>${escapeHtml(paper.id)}</code></div>
        ${venueRow}
        ${modalAreaRow}
      </div>

      ${heatPanelHtml}

      ${paper.tldr ? `<h3>TL;DR</h3><p>${escapeHtml(paper.tldr)}</p>` : ''}

      <div class="pdf-preview-section">
        <div class="pdf-header"><h3>PDF Preview</h3></div>
        <div class="pdf-container">
          <iframe src="${paperUrl.replace('abs', 'pdf')}" width="100%" height="640px" frameborder="0"></iframe>
        </div>
      </div>
    </div>
  `;

  document.getElementById('paperLink').href = paperUrl;
  document.getElementById('pdfLink').href = paperUrl.replace('abs', 'pdf');
  document.getElementById('htmlLink').href = paperUrl.replace('abs', 'html');

  const githubLink = document.getElementById('githubLink');
  const firstRepo = (links.code_repos && links.code_repos[0]) || '';
  if (firstRepo) {
    githubLink.href = firstRepo;
    githubLink.style.display = 'flex';
  } else {
    githubLink.style.display = 'none';
  }

  const prompt = `请你阅读这篇文章${paperUrl.replace('abs', 'pdf')},总结一下这篇文章解决的问题、相关工作、研究方法、做了什么实验及其结果、结论，最后整体总结一下这篇文章的内容`;
  document.getElementById('kimiChatLink').href = `https://www.kimi.com/_prefill_chat?prefill_prompt=${encodeURIComponent(prompt)}&send_immediately=true&force_search=true`;

  modal.classList.add('active');
  document.body.style.overflow = 'hidden';
}

function closeModal() {
  document.getElementById('paperModal').classList.remove('active');
  const labModal = document.getElementById('labDetailModal');
  if (!labModal || !labModal.classList.contains('active')) {
    document.body.style.overflow = '';
  }
}

function formatCompactNum(n) {
  const num = Number(n || 0);
  if (num >= 1000) return (num / 1000).toFixed(1).replace(/\.0$/, '') + 'k';
  return String(num);
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
