/* 14-Day Trending Leaderboard */

let latestPayload = null;
let allTrendingPapers = [];
let filteredPapers = [];
let currentCategory = 'all';
const WINDOW_DAYS = 14;
let currentMetric = 'score'; // 'score' | 'velocity'
let searchQuery = '';
let currentModalIndex = 0;

const ICON_FLAME = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M13.5 0.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67z"/></svg>';
const ICON_GH = '<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><path fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';
const ICON_EXT = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';

function initTrendingPage() {
  fetchGitHubStats();
  initToolbarListeners();
  initModalListeners();
  initBackToTop();
  loadTrendingData();
}

if (document.readyState === 'interactive' || document.readyState === 'complete') {
  initTrendingPage();
} else {
  document.addEventListener('DOMContentLoaded', initTrendingPage);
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
  document.querySelectorAll('#metricToggle .seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      currentMetric = btn.dataset.metric;
      document.querySelectorAll('#metricToggle .seg-btn').forEach(b => b.classList.toggle('active', b === btn));
      renderLeaderboard();
    });
  });

  const searchInput = document.getElementById('trendingSearchInput');
  const searchClear = document.getElementById('trendingSearchClear');
  searchInput.addEventListener('input', () => {
    searchQuery = searchInput.value.trim().toLowerCase();
    searchClear.style.display = searchQuery ? 'inline-flex' : 'none';
    renderLeaderboard();
  });
  searchClear.addEventListener('click', () => {
    searchInput.value = '';
    searchQuery = '';
    searchClear.style.display = 'none';
    renderLeaderboard();
  });
}

function initModalListeners() {
  document.getElementById('closeModal').addEventListener('click', closeModal);
  document.getElementById('paperModal').addEventListener('click', (event) => {
    const modal = document.getElementById('paperModal');
    if (event.target === modal) closeModal();
  });
  document.addEventListener('keydown', (event) => {
    const modal = document.getElementById('paperModal');
    if (!modal.classList.contains('active')) return;
    if (event.key === 'Escape') closeModal();
    else if (event.key === 'ArrowLeft') navigateModal(-1);
    else if (event.key === 'ArrowRight') navigateModal(1);
  });
}

function initBackToTop() {
  const btn = document.getElementById('backToTop');
  if (!btn) return;
  const toggle = () => {
    const y = window.pageYOffset || document.documentElement.scrollTop || 0;
    btn.classList.toggle('visible', y > 300);
  };
  toggle();
  window.addEventListener('scroll', toggle, { passive: true });
  btn.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
}

async function loadTrendingData() {
  try {
    const resp = await DATA_CONFIG.fetchData('heat/latest.json');
    if (!resp.ok) {
      throw new Error(`heat/latest.json not found (HTTP ${resp.status}).`);
    }
    latestPayload = await resp.json();
    allTrendingPapers = Array.isArray(latestPayload.papers) ? latestPayload.papers : [];

    updateKpis();
    renderCategoryPills();
    renderLeaderboard();
  } catch (err) {
    console.error('Failed to load heat/latest.json:', err);
    const msg = `
      <div class="loading-container">
        <p style="font-weight:600;color:#b91c1c;">Trending data is not generated yet.</p>
        <p style="color:#525660;font-size:13px;margin-top:6px;">${escapeHtml(err.message)}</p>
      </div>
    `;
    document.getElementById('trendingPaperContainer').innerHTML = msg;
  }
}

function updateKpis() {
  const s = latestPayload.summary || {};
  const total = s.total_papers_in_window || 0;
  const tracked = s.tracked_papers || allTrendingPapers.length;
  const hot = s.hot_papers_count || 0;
  const hfDaily = s.hf_daily_matched || 0;

  const summaryEl = document.getElementById('trendingSummaryLine');
  if (summaryEl) {
    summaryEl.innerHTML = `近 14 天 · <strong>${total.toLocaleString()}</strong> 篇 · <strong>${tracked.toLocaleString()}</strong> 篇有链接 · <strong>${hot.toLocaleString()}</strong> 篇高热 · <strong>${hfDaily.toLocaleString()}</strong> 篇 HF Daily`;
  }

  const updated = latestPayload.updated_at ? latestPayload.updated_at.slice(5, 16).replace('T', ' ') + ' UTC' : '';
  const updEl = document.getElementById('updatedAtLabel');
  if (updEl && updated) updEl.textContent = `Updated ${updated}`;
}

function getWindowDates() {
  const dates = Array.isArray(latestPayload.dates) ? [...latestPayload.dates] : [];
  if (!dates.length) return [];
  const anchor = latestPayload.today || dates[dates.length - 1];
  const cutoff = new Date(anchor + 'T00:00:00Z');
  cutoff.setUTCDate(cutoff.getUTCDate() - WINDOW_DAYS + 1);
  const cutoffIso = cutoff.toISOString().slice(0, 10);
  return dates.filter(d => d >= cutoffIso);
}

function renderCategoryPills() {
  const container = document.getElementById('trendingCategories');
  const counts = {};
  allTrendingPapers.forEach(p => {
    const primary = (p.categories && p.categories[0]) || 'other';
    counts[primary] = (counts[primary] || 0) + 1;
  });
  const sorted = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);

  container.innerHTML = '';
  const allBtn = document.createElement('button');
  allBtn.className = `category-button ${currentCategory === 'all' ? 'active' : ''}`;
  allBtn.innerHTML = `All<span class="category-count">${allTrendingPapers.length}</span>`;
  allBtn.addEventListener('click', () => {
    currentCategory = 'all';
    renderCategoryPills();
    renderLeaderboard();
  });
  container.appendChild(allBtn);

  sorted.forEach(cat => {
    const btn = document.createElement('button');
    btn.className = `category-button ${currentCategory === cat ? 'active' : ''}`;
    btn.innerHTML = `${cat}<span class="category-count">${counts[cat]}</span>`;
    btn.addEventListener('click', () => {
      currentCategory = cat;
      renderCategoryPills();
      renderLeaderboard();
    });
    container.appendChild(btn);
  });
}

/* ==================== Ranked Trending Leaderboard ==================== */
function renderLeaderboard() {
  const container = document.getElementById('trendingPaperContainer');
  const windowDates = getWindowDates();
  const cutoffIso = windowDates.length ? windowDates[0] : '';

  let list = allTrendingPapers.filter(p => !cutoffIso || p.date >= cutoffIso);
  if (currentCategory !== 'all') {
    list = list.filter(p => (p.categories || []).includes(currentCategory));
  }
  if (searchQuery) {
    list = list.filter(p => {
      const hay = [
        p.title,
        Array.isArray(p.authors) ? p.authors.join(' ') : (p.authors || ''),
        (p.categories || []).join(' '),
        p.tldr || '',
        (p.links?.code_repos || []).join(' ')
      ].join(' ').toLowerCase();
      return hay.includes(searchQuery);
    });
  }

  list = [...list].sort((a, b) => {
    if (currentMetric === 'velocity') {
      const dv = (b.heat?.velocity || 0) - (a.heat?.velocity || 0);
      if (dv !== 0) return dv;
    }
    const ds = (b.heat?.score || 0) - (a.heat?.score || 0);
    if (ds !== 0) return ds;
    return (b.heat?.stars || 0) - (a.heat?.stars || 0);
  });

  filteredPapers = list;
  document.getElementById('leaderboardCount').textContent = String(list.length);

  if (!list.length) {
    container.innerHTML = '<div class="loading-container"><p>No matching trending papers in this filter.</p></div>';
    return;
  }

  container.innerHTML = '';
  list.forEach((paper, idx) => {
    const h = paper.heat || {};
    const links = paper.links || {};
    const score = Number(h.score || 0);
    const tierClass = getHeatTierClass(score);
    const rankStr = String(idx + 1).padStart(2, '0');
    const rankClass = idx === 0 ? 'rank-1' : idx === 1 ? 'rank-2' : idx === 2 ? 'rank-3' : '';
    const authorsStr = formatAuthorsShort(paper.authors);
    const cats = paper.categories || [];
    const catTag = cats.length
      ? `<span class="category-tag">${escapeHtml(cats[0])}</span>` + (cats.length > 1 ? `<span class="category-tag">+${cats.length - 1}</span>` : '')
      : '';

    const chips = [];
    const codeUrl = (links.code_repos && links.code_repos[0]) || '';
    if (h.stars > 0 || codeUrl) {
      const starTxt = h.stars > 0 ? formatCompactNum(h.stars) : 'Code';
      const dHtml = h.delta_stars > 0 ? `<span class="heat-delta">+${formatCompactNum(h.delta_stars)}</span>` : '';
      chips.push(codeUrl
        ? `<a href="${codeUrl}" target="_blank" rel="noopener" class="heat-chip heat-chip-gh" onclick="event.stopPropagation()">${ICON_GH}<span>${starTxt}</span>${dHtml}</a>`
        : `<span class="heat-chip heat-chip-gh">${ICON_GH}<span>${starTxt}</span>${dHtml}</span>`);
    }

    const hfTot = (h.hf_upvotes || 0) + (h.hf_asset_likes || 0);
    const hfUrl = links.hf_paper || (links.hf_assets && links.hf_assets[0] && links.hf_assets[0].url) || '';
    if (hfTot > 0 || hfUrl) {
      const hfTxt = hfTot > 0 ? `HF ${formatCompactNum(hfTot)}` : 'HF';
      const dHtml = h.delta_hf > 0 ? `<span class="heat-delta">+${formatCompactNum(h.delta_hf)}</span>` : '';
      chips.push(hfUrl
        ? `<a href="${hfUrl}" target="_blank" rel="noopener" class="heat-chip heat-chip-hf" onclick="event.stopPropagation()"><span>${hfTxt}</span>${dHtml}</a>`
        : `<span class="heat-chip heat-chip-hf"><span>${hfTxt}</span>${dHtml}</span>`);
    }

    if (links.project_pages && links.project_pages.length > 0) {
      chips.push(`<a href="${links.project_pages[0]}" target="_blank" rel="noopener" class="heat-chip heat-chip-page" onclick="event.stopPropagation()">${ICON_EXT}<span>Page</span></a>`);
    }

    if (links.venue_hints && links.venue_hints.length > 0) {
      chips.push(`<span class="heat-chip heat-chip-venue">${escapeHtml(links.venue_hints[0])}</span>`);
    }

    const sparkHtml = buildMiniSparkbar(paper.history || []);
    const badgeTitle = `Heat ${score.toFixed(1)} = Community ${h.community || 0} + Velocity ${h.velocity || 0} + Openness ${h.promo || 0}`;

    const card = document.createElement('div');
    card.className = 'paper-card';
    card.innerHTML = `
      <div class="card-meta-bar">
        <div class="card-meta-left">
          <span class="card-rank ${rankClass}">#${rankStr}</span>
          ${catTag}
          <span class="card-date-inline">${paper.date}</span>
        </div>
        <span class="heat-badge ${tierClass}" title="${badgeTitle}">${ICON_FLAME}<span>${score.toFixed(1)}</span></span>
      </div>
      <h3 class="paper-card-title">${escapeHtml(paper.title)}</h3>
      <p class="paper-card-authors">${escapeHtml(authorsStr)}</p>
      <p class="paper-card-summary">${escapeHtml(paper.tldr || '')}</p>
      <div class="paper-card-footer">
        <div class="card-signals">${chips.join('')}${sparkHtml}</div>
        <span class="paper-card-link">Read &rarr;</span>
      </div>
    `;

    card.addEventListener('click', () => {
      currentModalIndex = idx;
      showPaperModal(paper, idx + 1);
    });
    container.appendChild(card);
  });
}

function buildMiniSparkbar(history) {
  if (!history || !history.length) return '';
  const recent = history.slice(-7);
  const maxS = Math.max(20, ...recent.map(h => Number(h.score || 0)));
  const cols = recent.map(h => {
    const pct = Math.max(18, Math.round((Number(h.score || 0) / maxS) * 100));
    const color = Number(h.score || 0) >= 50 ? '#b91c1c' : Number(h.score || 0) >= 25 ? '#ea580c' : '#525660';
    return `<span class="spark-col" style="height:${pct}%;background:${color};" title="${h.d}: Heat ${h.score}"></span>`;
  }).join('');
  return `<span class="card-sparkbar" title="Recent heat trend">${cols}</span>`;
}

/* ==================== Paper Modal ==================== */
function navigateModal(step) {
  if (!filteredPapers.length) return;
  currentModalIndex = (currentModalIndex + step + filteredPapers.length) % filteredPapers.length;
  showPaperModal(filteredPapers[currentModalIndex], currentModalIndex + 1);
}

function showPaperModal(paper, rankNum) {
  const modal = document.getElementById('paperModal');
  const modalTitle = document.getElementById('modalTitle');
  const modalBody = document.getElementById('modalBody');
  modalBody.scrollTop = 0;

  modalTitle.innerHTML = rankNum
    ? `<span class="paper-index-badge">#${String(rankNum).padStart(2, '0')}</span>${escapeHtml(paper.title)}`
    : escapeHtml(paper.title);

  const h = paper.heat || {};
  const links = paper.links || {};
  const tierClass = getHeatTierClass(h.score || 0);
  const topPct = h.category_percentile ? Math.max(1, 101 - h.category_percentile) : null;
  const primaryCat = (paper.categories && paper.categories[0]) || '';

  const linkBtns = [];
  (links.code_repos || []).forEach((u) => {
    const shortName = u.replace(/^https?:\/\/github\.com\//i, '');
    linkBtns.push(`<a href="${u}" target="_blank" rel="noopener" class="archived-link-btn">${ICON_GH}<span>${escapeHtml(shortName)}</span></a>`);
  });
  if (links.hf_paper) {
    linkBtns.push(`<a href="${links.hf_paper}" target="_blank" rel="noopener" class="archived-link-btn archived-link-hf"><span>HF Paper · ${h.hf_upvotes || 0}↑</span></a>`);
  }
  (links.hf_assets || []).forEach(a => {
    linkBtns.push(`<a href="${a.url}" target="_blank" rel="noopener" class="archived-link-btn archived-link-hf"><span>HF ${escapeHtml(a.type)}: ${escapeHtml(a.id)}</span></a>`);
  });
  (links.project_pages || []).forEach((u, i) => {
    linkBtns.push(`<a href="${u}" target="_blank" rel="noopener" class="archived-link-btn">${ICON_EXT}<span>Project Page${i > 0 ? ' #' + (i + 1) : ''}</span></a>`);
  });

  const authorsFull = Array.isArray(paper.authors) ? paper.authors.join(', ') : (paper.authors || '');
  const paperUrl = paper.abs || `https://arxiv.org/abs/${paper.id}`;

  modalBody.innerHTML = `
    <div class="paper-details">
      <div class="modal-meta-list">
        <div><strong>Authors:</strong> ${escapeHtml(authorsFull)}</div>
        <div><strong>Categories:</strong> ${escapeHtml((paper.categories || []).join(', '))} · <strong>Date:</strong> ${paper.date} · <strong>ID:</strong> <code>${escapeHtml(paper.id)}</code></div>
      </div>

      <div class="modal-heat-panel">
        <div class="modal-heat-header">
          <div class="modal-heat-title">
            <span class="heat-badge ${tierClass}">${ICON_FLAME}<span>Heat ${Number(h.score || 0).toFixed(1)} / 100</span></span>
            ${topPct ? `<span class="modal-heat-rank">Top ${topPct}% in ${escapeHtml(primaryCat)}</span>` : ''}
            ${h.hf_daily ? '<span class="heat-chip heat-chip-hf">HF Daily</span>' : ''}
          </div>
          <div class="modal-heat-raw">
            <span>GH ${formatCompactNum(h.stars || 0)} stars · ${formatCompactNum(h.forks || 0)} forks</span>
            <span>HF ${formatCompactNum(h.hf_upvotes || 0)} upvotes · ${formatCompactNum(h.hf_asset_likes || 0)} likes</span>
          </div>
        </div>
        <div class="modal-heat-bars">
          <div class="heat-meter">
            <span class="heat-meter-label"><span>Community</span><strong>${Number(h.community || 0).toFixed(1)} / 65</strong></span>
            <div class="heat-meter-track"><div class="heat-meter-fill fill-community" style="width:${Math.min(100, ((h.community || 0) / 65) * 100).toFixed(1)}%"></div></div>
          </div>
          <div class="heat-meter">
            <span class="heat-meter-label"><span>Velocity</span><strong>${Number(h.velocity || 0).toFixed(1)} / 25</strong></span>
            <div class="heat-meter-track"><div class="heat-meter-fill fill-velocity" style="width:${Math.min(100, ((h.velocity || 0) / 25) * 100).toFixed(1)}%"></div></div>
          </div>
          <div class="heat-meter">
            <span class="heat-meter-label"><span>Openness</span><strong>${Number(h.promo || 0).toFixed(1)} / 10</strong></span>
            <div class="heat-meter-track"><div class="heat-meter-fill fill-promo" style="width:${Math.min(100, ((h.promo || 0) / 10) * 100).toFixed(1)}%"></div></div>
          </div>
        </div>
        ${linkBtns.length ? `<div class="modal-archived-links">${linkBtns.join('')}</div>` : ''}
      </div>

      <h3>TL;DR</h3>
      <p>${escapeHtml(paper.tldr || '')}</p>

      <div class="paper-sections">
        ${paper.motivation ? `<div class="paper-section"><h4>Motivation</h4><p>${escapeHtml(paper.motivation)}</p></div>` : ''}
        ${paper.method ? `<div class="paper-section"><h4>Method</h4><p>${escapeHtml(paper.method)}</p></div>` : ''}
        ${paper.result ? `<div class="paper-section"><h4>Result</h4><p>${escapeHtml(paper.result)}</p></div>` : ''}
        ${paper.conclusion ? `<div class="paper-section"><h4>Conclusion</h4><p>${escapeHtml(paper.conclusion)}</p></div>` : ''}
      </div>

      <div class="pdf-preview-section">
        <div class="pdf-header"><h3>PDF Preview</h3></div>
        <div class="pdf-container">
          <iframe src="${paperUrl.replace('abs', 'pdf')}" width="100%" height="680px" frameborder="0"></iframe>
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

  document.getElementById('paperPosition').textContent = filteredPapers.length
    ? `${currentModalIndex + 1} / ${filteredPapers.length}`
    : '-';

  modal.classList.add('active');
  document.body.style.overflow = 'hidden';
}

function closeModal() {
  document.getElementById('paperModal').classList.remove('active');
  document.body.style.overflow = '';
}

function getHeatTierClass(score) {
  if (score >= 50) return 'heat-blazing';
  if (score >= 25) return 'heat-hot';
  if (score >= 10) return 'heat-warm';
  if (score > 0) return 'heat-mild';
  return 'heat-none';
}

function formatCompactNum(n) {
  const num = Number(n || 0);
  if (num >= 1000) return (num / 1000).toFixed(1).replace(/\.0$/, '') + 'k';
  return String(num);
}

function formatAuthorsShort(authors) {
  const arr = Array.isArray(authors) ? authors : String(authors || '').split(',').map(s => s.trim()).filter(Boolean);
  if (arr.length <= 4) return arr.join(', ');
  return `${arr[0]}, ${arr[1]}, ..., ${arr[arr.length - 2]}, ${arr[arr.length - 1]}`;
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
