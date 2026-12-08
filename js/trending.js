/* 14-Day Trending Radar & Interactive Heatmaps */

let latestPayload = null;
let allTrendingPapers = [];
let filteredPapers = [];
let currentCategory = 'all';
let currentWindowDays = 14;
let currentMetric = 'score'; // 'score' | 'velocity'
let searchQuery = '';
let selectedCellFilter = null; // { category, date } or null
let currentModalIndex = 0;

const HEAT_PALETTE = ['#fef3c7', '#fde68a', '#fdba74', '#fb923c', '#ea580c', '#b91c1c'];
const RISING_PALETTE = ['#ecfdf5', '#a7f3d0', '#6ee7b7', '#34d399', '#059669', '#065f46'];

const ICON_FLAME = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M13.5 0.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67z"/></svg>';
const ICON_GH = '<svg viewBox="0 0 16 16" fill="currentColor"><path fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';
const ICON_EXT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';

document.addEventListener('DOMContentLoaded', () => {
  fetchGitHubStats();
  initToolbarListeners();
  initModalListeners();
  initBackToTop();
  loadTrendingData();
});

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
  document.querySelectorAll('#windowToggle .seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      currentWindowDays = Number(btn.dataset.days);
      document.querySelectorAll('#windowToggle .seg-btn').forEach(b => b.classList.toggle('active', b === btn));
      selectedCellFilter = null;
      syncCellFilterChip();
      renderAll();
    });
  });

  document.querySelectorAll('#metricToggle .seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      currentMetric = btn.dataset.metric;
      document.querySelectorAll('#metricToggle .seg-btn').forEach(b => b.classList.toggle('active', b === btn));
      renderAll();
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

  document.getElementById('clearCellFilter').addEventListener('click', () => {
    selectedCellFilter = null;
    syncCellFilterChip();
    renderAll();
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
    renderAll();
  } catch (err) {
    console.error('Failed to load heat/latest.json:', err);
    const msg = `
      <div class="loading-container">
        <p style="font-weight:600;color:#b91c1c;">Trending data is not generated yet.</p>
        <p style="color:#525660;font-size:13px;margin-top:6px;">${escapeHtml(err.message)}</p>
      </div>
    `;
    document.getElementById('categoryHeatmap').innerHTML = msg;
    document.getElementById('paperHeatmap').innerHTML = msg;
    document.getElementById('trendingPaperContainer').innerHTML = msg;
  }
}

function updateKpis() {
  const s = latestPayload.summary || {};
  const total = s.total_papers_in_window || 0;
  const tracked = s.tracked_papers || allTrendingPapers.length;
  const hot = s.hot_papers_count || 0;
  const hfDaily = s.hf_daily_matched || 0;
  const ratio = total > 0 ? ((tracked / total) * 100).toFixed(1) : '0.0';

  document.getElementById('kpiTotal').textContent = total.toLocaleString();
  document.getElementById('kpiTracked').textContent = tracked.toLocaleString();
  document.getElementById('kpiTrackedRatio').textContent = `${ratio}%`;
  document.getElementById('kpiHot').textContent = hot.toLocaleString();
  document.getElementById('kpiHfDaily').textContent = hfDaily.toLocaleString();

  const updated = latestPayload.updated_at ? latestPayload.updated_at.replace('T', ' ').replace('Z', ' UTC') : '-';
  document.getElementById('updatedAtLabel').textContent = `Updated ${updated}`;
}

function getWindowDates() {
  const dates = Array.isArray(latestPayload.dates) ? [...latestPayload.dates] : [];
  if (!dates.length) return [];
  const anchor = latestPayload.today || dates[dates.length - 1];
  const cutoff = new Date(anchor + 'T00:00:00Z');
  cutoff.setUTCDate(cutoff.getUTCDate() - currentWindowDays + 1);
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
    selectedCellFilter = null;
    syncCellFilterChip();
    renderCategoryPills();
    renderAll();
  });
  container.appendChild(allBtn);

  sorted.forEach(cat => {
    const btn = document.createElement('button');
    btn.className = `category-button ${currentCategory === cat ? 'active' : ''}`;
    btn.innerHTML = `${cat}<span class="category-count">${counts[cat]}</span>`;
    btn.addEventListener('click', () => {
      currentCategory = cat;
      selectedCellFilter = null;
      syncCellFilterChip();
      renderCategoryPills();
      renderAll();
    });
    container.appendChild(btn);
  });
}

function syncCellFilterChip() {
  const chip = document.getElementById('cellFilterChip');
  const text = document.getElementById('cellFilterText');
  if (selectedCellFilter) {
    chip.style.display = 'inline-flex';
    text.textContent = `${selectedCellFilter.category} · ${selectedCellFilter.date}`;
  } else {
    chip.style.display = 'none';
  }
}

function renderAll() {
  renderLegend('catLegend', currentMetric === 'velocity' ? RISING_PALETTE : HEAT_PALETTE, 'Low', 'High');
  renderLegend('paperLegend', currentMetric === 'velocity' ? RISING_PALETTE : HEAT_PALETTE, 'Low', 'High');
  renderCategoryHeatmap();
  renderPaperHeatmap();
  renderLeaderboard();
}

function renderLegend(elementId, palette, leftText, rightText) {
  const el = document.getElementById(elementId);
  if (!el) return;
  el.innerHTML = `<span>${leftText}</span>` + palette.map(c => `<span class="legend-swatch" style="background:${c}"></span>`).join('') + `<span>${rightText}</span>`;
}

function getHeatColor(value, maxVal, palette) {
  if (!value || value <= 0) return '#f3f2ee';
  const ratio = Math.min(1, value / Math.max(1, maxVal));
  const idx = Math.min(palette.length - 1, Math.floor(ratio * (palette.length - 1)) + (ratio > 0.02 ? 1 : 0));
  return palette[idx];
}

function showTooltip(event, html) {
  const tt = document.getElementById('heatmapTooltip');
  tt.innerHTML = html;
  tt.style.display = 'block';
  const pad = 14;
  let x = event.clientX + pad;
  let y = event.clientY + pad;
  const rect = tt.getBoundingClientRect();
  if (x + rect.width > window.innerWidth - 10) x = event.clientX - rect.width - pad;
  if (y + rect.height > window.innerHeight - 10) y = event.clientY - rect.height - pad;
  tt.style.left = `${Math.max(8, x)}px`;
  tt.style.top = `${Math.max(8, y)}px`;
}

function hideTooltip() {
  document.getElementById('heatmapTooltip').style.display = 'none';
}

/* ==================== Heatmap 1: Category × Date ==================== */
function renderCategoryHeatmap() {
  const container = document.getElementById('categoryHeatmap');
  container.innerHTML = '';

  const hm = latestPayload.category_heatmap || {};
  const dates = getWindowDates();
  let categories = Array.isArray(hm.categories) ? hm.categories : [];
  if (currentCategory !== 'all') {
    categories = categories.filter(c => c === currentCategory);
  }
  const cells = hm.cells || {};

  if (!dates.length || !categories.length) {
    container.innerHTML = '<div class="loading-container"><p>No category trend data in this window.</p></div>';
    return;
  }

  let maxVal = 1;
  categories.forEach(cat => {
    dates.forEach(d => {
      const c = (cells[cat] && cells[cat][d]) || null;
      if (!c) return;
      const v = currentMetric === 'velocity' ? (c.total_stars + c.total_hf) : c.max_heat;
      if (v > maxVal) maxVal = v;
    });
  });

  const palette = currentMetric === 'velocity' ? RISING_PALETTE : HEAT_PALETTE;
  const margin = { top: 28, right: 20, bottom: 10, left: 72 };
  const availW = Math.max(520, container.clientWidth - margin.left - margin.right);
  const cellW = Math.max(58, Math.min(110, Math.floor(availW / dates.length)));
  const cellH = 34;
  const width = margin.left + dates.length * cellW + margin.right;
  const height = margin.top + categories.length * cellH + margin.bottom;

  const svg = d3.select(container).append('svg').attr('width', width).attr('height', height);
  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  g.selectAll('.hm-col-label')
    .data(dates)
    .enter()
    .append('text')
    .attr('class', 'hm-col-label')
    .attr('x', (d, i) => i * cellW + cellW / 2)
    .attr('y', -10)
    .attr('text-anchor', 'middle')
    .text(d => d.slice(5));

  g.selectAll('.hm-row-label')
    .data(categories)
    .enter()
    .append('text')
    .attr('class', 'hm-row-label mono-row')
    .attr('x', -12)
    .attr('y', (d, i) => i * cellH + cellH / 2 + 4)
    .attr('text-anchor', 'end')
    .text(d => d)
    .on('click', (e, cat) => {
      currentCategory = currentCategory === cat ? 'all' : cat;
      selectedCellFilter = null;
      syncCellFilterChip();
      renderCategoryPills();
      renderAll();
    });

  const flatData = [];
  categories.forEach((cat, rIdx) => {
    dates.forEach((d, cIdx) => {
      flatData.push({ cat, date: d, rIdx, cIdx, info: (cells[cat] && cells[cat][d]) || null });
    });
  });

  g.selectAll('.hm-cell')
    .data(flatData)
    .enter()
    .append('rect')
    .attr('class', d => {
      const sel = selectedCellFilter && selectedCellFilter.category === d.cat && selectedCellFilter.date === d.date;
      return `hm-cell ${sel ? 'hm-cell-selected' : ''}`;
    })
    .attr('x', d => d.cIdx * cellW + 2.5)
    .attr('y', d => d.rIdx * cellH + 2.5)
    .attr('width', cellW - 5)
    .attr('height', cellH - 5)
    .attr('rx', 5)
    .attr('fill', d => {
      if (!d.info) return '#f3f2ee';
      const val = currentMetric === 'velocity' ? (d.info.total_stars + d.info.total_hf) : d.info.max_heat;
      return getHeatColor(val, maxVal, palette);
    })
    .attr('stroke', '#e7e5e0')
    .attr('stroke-width', 0.8)
    .on('mousemove', (event, d) => {
      if (!d.info) {
        showTooltip(event, `<div class="tt-title">${d.cat} · ${d.date}</div><div class="tt-meta">No tracked papers on this date</div>`);
        return;
      }
      showTooltip(
        event,
        `<div class="tt-title">${d.cat} · ${d.date}</div>
         <div class="tt-meta">Peak Heat: <span class="tt-highlight">${d.info.max_heat}</span> · Avg: ${d.info.avg_heat}</div>
         <div class="tt-meta">Hot (≥25): ${d.info.hot_count} / Tracked: ${d.info.tracked_count}</div>
         <div class="tt-meta">GH ${formatCompactNum(d.info.total_stars)} stars · HF ${formatCompactNum(d.info.total_hf)}</div>
         ${d.info.top_paper_title ? `<div class="tt-meta" style="margin-top:4px;color:#e4e4e7;">Top: ${escapeHtml(d.info.top_paper_title)}</div>` : ''}`
      );
    })
    .on('mouseleave', hideTooltip)
    .on('click', (event, d) => {
      if (!d.info) return;
      if (selectedCellFilter && selectedCellFilter.category === d.cat && selectedCellFilter.date === d.date) {
        selectedCellFilter = null;
      } else {
        selectedCellFilter = { category: d.cat, date: d.date };
      }
      syncCellFilterChip();
      renderAll();
    });

  g.selectAll('.hm-cell-text')
    .data(flatData.filter(d => d.info))
    .enter()
    .append('text')
    .attr('class', 'hm-cell-text')
    .attr('x', d => d.cIdx * cellW + cellW / 2)
    .attr('y', d => d.rIdx * cellH + cellH / 2 + 4)
    .attr('text-anchor', 'middle')
    .attr('fill', d => {
      const val = currentMetric === 'velocity' ? (d.info.total_stars + d.info.total_hf) : d.info.max_heat;
      return val / maxVal >= 0.55 ? '#ffffff' : '#3f434d';
    })
    .text(d => {
      if (currentMetric === 'velocity') {
        const tot = d.info.total_stars + d.info.total_hf;
        return tot > 0 ? formatCompactNum(tot) : '·';
      }
      return d.info.max_heat > 0 ? `${Math.round(d.info.max_heat)}` : '·';
    });
}

/* ==================== Heatmap 2: Top Papers × Date Matrix ==================== */
function renderPaperHeatmap() {
  const container = document.getElementById('paperHeatmap');
  container.innerHTML = '';

  const windowDates = getWindowDates();
  const cutoffIso = windowDates.length ? windowDates[0] : '';
  let papers = allTrendingPapers.filter(p => !cutoffIso || p.date >= cutoffIso);
  if (currentCategory !== 'all') {
    papers = papers.filter(p => (p.categories || []).includes(currentCategory));
  }

  papers = [...papers].sort((a, b) => {
    if (currentMetric === 'velocity') {
      const dv = (b.heat?.velocity || 0) - (a.heat?.velocity || 0);
      if (dv !== 0) return dv;
    }
    return (b.heat?.score || 0) - (a.heat?.score || 0);
  }).slice(0, 20);

  const xDateSet = new Set(windowDates);
  papers.forEach(p => {
    if (p.date) xDateSet.add(p.date);
    (p.history || []).forEach(h => { if (h.d) xDateSet.add(h.d); });
  });
  const xDates = Array.from(xDateSet).sort();

  if (!papers.length || !xDates.length) {
    container.innerHTML = '<div class="loading-container"><p>No tracked papers in this selection.</p></div>';
    return;
  }

  const palette = currentMetric === 'velocity' ? RISING_PALETTE : HEAT_PALETTE;
  const maxVal = currentMetric === 'velocity'
    ? Math.max(10, ...papers.map(p => Number(p.heat?.velocity || 0)))
    : Math.max(40, ...papers.map(p => Number(p.heat?.score || 0)));

  const margin = { top: 28, right: 112, bottom: 10, left: 270 };
  const availW = Math.max(420, container.clientWidth - margin.left - margin.right);
  const cellW = Math.max(48, Math.min(92, Math.floor(availW / xDates.length)));
  const cellH = 28;
  const width = margin.left + xDates.length * cellW + margin.right;
  const height = margin.top + papers.length * cellH + margin.bottom;

  const svg = d3.select(container).append('svg').attr('width', width).attr('height', height);
  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  g.selectAll('.hm-col-label')
    .data(xDates)
    .enter()
    .append('text')
    .attr('class', 'hm-col-label')
    .attr('x', (d, i) => i * cellW + cellW / 2)
    .attr('y', -10)
    .attr('text-anchor', 'middle')
    .text(d => d.slice(5));

  g.append('text')
    .attr('class', 'hm-col-label')
    .attr('x', xDates.length * cellW + 14)
    .attr('y', -10)
    .text('HEAT / GH');

  g.selectAll('.hm-row-label')
    .data(papers)
    .enter()
    .append('text')
    .attr('class', 'hm-row-label')
    .attr('x', -12)
    .attr('y', (p, i) => i * cellH + cellH / 2 + 4)
    .attr('text-anchor', 'end')
    .text((p, i) => {
      const t = p.title || p.id;
      const short = t.length > 34 ? t.slice(0, 33) + '…' : t;
      return `${String(i + 1).padStart(2, '0')}  ${short}`;
    })
    .on('click', (e, p) => openModalForPaper(p));

  g.selectAll('.hm-now-label')
    .data(papers)
    .enter()
    .append('text')
    .attr('x', xDates.length * cellW + 14)
    .attr('y', (p, i) => i * cellH + cellH / 2 + 4)
    .attr('font-family', 'JetBrains Mono, monospace')
    .attr('font-size', '11px')
    .attr('font-weight', '600')
    .attr('fill', p => (p.heat?.score || 0) >= 50 ? '#b91c1c' : '#525660')
    .text(p => `${Number(p.heat?.score || 0).toFixed(1)} · ${formatCompactNum(p.heat?.stars || 0)}★`);

  const cellData = [];
  papers.forEach((p, rIdx) => {
    const histMap = {};
    (p.history || []).forEach(h => { histMap[h.d] = h; });
    const latestSnap = (p.history && p.history.length) ? p.history[p.history.length - 1] : null;

    xDates.forEach((d, cIdx) => {
      const snap = histMap[d] || null;
      const isPubDate = d === p.date;
      const beforePub = p.date && d < p.date;
      let val = 0;
      let mode = 'empty';
      if (snap) {
        val = currentMetric === 'velocity'
          ? (snap.d_stars > 0 || snap.d_hf > 0 ? Math.min(25, 3.8 * Math.log1p(snap.d_stars) + 4.2 * Math.log1p(snap.d_hf)) : Number(p.heat?.velocity || 0))
          : Number(snap.score || 0);
        mode = 'snapshot';
      } else if (!beforePub && latestSnap && d <= latestSnap.d) {
        val = currentMetric === 'velocity' ? 0 : Math.max(2, Number(p.heat?.promo || 2));
        mode = isPubDate ? 'published' : 'active';
      }
      cellData.push({ paper: p, date: d, rIdx, cIdx, val, snap, mode, isPubDate, beforePub });
    });
  });

  g.selectAll('.hm-cell')
    .data(cellData)
    .enter()
    .append('rect')
    .attr('class', 'hm-cell')
    .attr('x', d => d.cIdx * cellW + 2)
    .attr('y', d => d.rIdx * cellH + 2)
    .attr('width', cellW - 4)
    .attr('height', cellH - 4)
    .attr('rx', 4)
    .attr('fill', d => {
      if (d.beforePub || d.mode === 'empty') return '#f5f4f0';
      if (d.mode === 'published' || d.mode === 'active') return '#fef9ee';
      return getHeatColor(d.val, maxVal, palette);
    })
    .attr('stroke', d => d.isPubDate ? '#18181b' : '#e7e5e0')
    .attr('stroke-width', d => d.isPubDate ? 1.2 : 0.7)
    .attr('stroke-dasharray', d => (d.mode === 'active' || d.mode === 'published') ? '3,2' : null)
    .on('mousemove', (event, d) => {
      const p = d.paper;
      const h = p.heat || {};
      let body = '';
      if (d.snap) {
        body = `<div class="tt-meta">Snapshot (${d.date}): <span class="tt-highlight">Heat ${Number(d.snap.score).toFixed(1)}</span></div>
                <div class="tt-meta">GH ${formatCompactNum(d.snap.stars)} (+${d.snap.d_stars || 0}) · HF ${formatCompactNum(d.snap.hf)} (+${d.snap.d_hf || 0})</div>`;
      } else if (d.isPubDate) {
        body = `<div class="tt-meta">Published on arXiv (${d.date})</div>
                <div class="tt-meta">Now: <span class="tt-highlight">Heat ${Number(h.score || 0).toFixed(1)}</span> · GH ${formatCompactNum(h.stars)} · HF ${formatCompactNum((h.hf_upvotes || 0) + (h.hf_asset_likes || 0))}</div>`;
      } else if (d.beforePub) {
        body = `<div class="tt-meta">Before publication (${d.date})</div>`;
      } else {
        body = `<div class="tt-meta">Tracking window (${d.date})</div>`;
      }
      showTooltip(event, `<div class="tt-title">${escapeHtml(p.title)}</div>${body}`);
    })
    .on('mouseleave', hideTooltip)
    .on('click', (event, d) => openModalForPaper(d.paper));

  g.selectAll('.hm-cell-text')
    .data(cellData.filter(d => d.snap || d.isPubDate))
    .enter()
    .append('text')
    .attr('class', 'hm-cell-text')
    .attr('x', d => d.cIdx * cellW + cellW / 2)
    .attr('y', d => d.rIdx * cellH + cellH / 2 + 4)
    .attr('text-anchor', 'middle')
    .attr('fill', d => {
      if (!d.snap) return '#525660';
      return d.val / maxVal >= 0.55 ? '#ffffff' : '#3f434d';
    })
    .text(d => d.snap ? (d.val >= 1 ? Math.round(d.val) : '·') : 'pub');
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
  if (selectedCellFilter) {
    list = list.filter(p => (p.categories && p.categories[0] === selectedCellFilter.category) && p.date === selectedCellFilter.date);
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
function openModalForPaper(paper) {
  const idx = filteredPapers.findIndex(p => p.id === paper.id);
  currentModalIndex = idx >= 0 ? idx : 0;
  showPaperModal(paper, idx >= 0 ? idx + 1 : null);
}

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
