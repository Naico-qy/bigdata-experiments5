/* 个性化推荐：模型对比 / 消融 / 收敛 / 明细查询 */
let REC_METRICS = null;

function shortModel(name) {
  return name.replace(/（.*?）/g, '').replace(/\s+/g, '');
}

function renderKpis(m) {
  const rows = m.model_comparison;
  const best = rows.reduce((a, b) => (b['ndcg@10'] > a['ndcg@10'] ? b : a));
  const base = rows.find((r) => r.model.includes('偏置基线')) || rows[0];
  const gain = ((base.rmse - best.rmse) / base.rmse * 100).toFixed(2);
  const ds = m.dataset;
  const cards = [
    { label: '最优模型', value: shortModel(best.model), cls: 'green',
      hint: `NDCG@10 = ${best['ndcg@10']}` },
    { label: '测试集 RMSE', value: best.rmse, hint: `较偏置基线下降 ${gain}%` },
    { label: '测试集 MAE', value: best.mae, hint: `命中率 ${best.hit_rate}` },
    { label: 'NDCG@10', value: best['ndcg@10'], cls: 'purple', hint: `P@10 ${best['p@10']} / R@10 ${best['r@10']}` },
    { label: '目录覆盖率', value: WS.pct(best.coverage * 100, 1), cls: 'orange',
      hint: '推荐结果覆盖的电影比例' },
    { label: '用户 / 电影', value: `${WS.fmt(ds.n_users)} / ${WS.fmt(ds.n_items)}`,
      hint: `评分 ${WS.fmt(ds.n_ratings)} 条` },
    { label: '矩阵稀疏度', value: WS.pct(ds.sparsity * 100, 1), hint: `人均评分 ${ds.avg_ratings_per_user} 条` },
    { label: 'ALS 超参', value: `k=${m.config.als.rank}`, cls: 'green',
      hint: `reg=${m.config.als.reg} · ${m.config.als.iters} 轮` },
    { label: '混合权重', value: `α=${m.config.content_alpha}`, cls: 'purple',
      hint: `β=${m.config.pop_beta} · τ=${m.config.time_decay_tau_days} 天` },
    { label: '训练总耗时', value: `${m.elapsed_seconds}s`, hint: `随机种子 ${m.config.seed}` }
  ];
  document.getElementById('rec-kpis').innerHTML = cards.map((c) => `
    <div class="kpi ${c.cls || ''}">
      <div class="label">${c.label}</div>
      <div class="value">${c.value}</div>
      <div class="hint">${c.hint}</div>
    </div>`).join('');
}

function renderModelTable(rows) {
  const bestNdcg = Math.max(...rows.map((r) => r['ndcg@10']));
  WS.table('table-models', [
    { label: '模型', render: (r) => r.model.includes('本文')
      ? `<b style="color:#8ff0c9">${r.model}</b>` : r.model },
    { label: 'RMSE', cls: 'num', render: (r) => `<span class="tag ${r.rmse === Math.min(...rows.map((x) => x.rmse)) ? 'ok' : ''}">${r.rmse}</span>` },
    { label: 'MAE', cls: 'num', render: (r) => r.mae },
    { label: 'P@10', cls: 'num', render: (r) => r['p@10'] },
    { label: 'R@10', cls: 'num', render: (r) => r['r@10'] },
    { label: 'NDCG@10', cls: 'num', render: (r) => `<b style="color:${r['ndcg@10'] === bestNdcg ? '#7df7c2' : '#c9d8f3'}">${r['ndcg@10']}</b>` },
    { label: '覆盖率', cls: 'num', render: (r) => WS.pct(r.coverage * 100, 2) },
    { label: '耗时', cls: 'num', render: (r) => `${r.train_seconds}s` }
  ], rows);
  document.getElementById('models-note').innerHTML =
    '排序指标在测试集上按 4 分及以上视为相关，Top-10 推荐前已剔除训练集中已评分物品；' +
    'RMSE/MAE 衡量评分预测准确度，P/R/NDCG 衡量推荐列表质量，覆盖率反映推荐的多样性。';
}

function renderModelChart(rows) {
  WS.init('chart-models', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { ...WS.legend, data: ['RMSE', 'NDCG@10'] },
    grid: { ...WS.grid, left: 54, right: 56, top: 44, bottom: 68 },
    xAxis: { ...WS.axis, type: 'category', data: rows.map((r) => shortModel(r.model)),
      axisLabel: { color: '#8ea8cf', fontSize: 10, interval: 0, rotate: 22 } },
    yAxis: [{ ...WS.axis, type: 'value', name: 'RMSE', min: 0.8, max: 1.1 },
      { ...WS.axis, type: 'value', name: 'NDCG@10', min: 0, max: 0.5, splitLine: { show: false } }],
    series: [
      { name: 'RMSE', type: 'bar', barMaxWidth: 26, data: rows.map((r) => r.rmse),
        itemStyle: { borderRadius: [5, 5, 0, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(74,141,255,.95)' },
            { offset: 1, color: 'rgba(74,141,255,.2)' }]) },
        label: { show: true, position: 'top', color: '#9fb6dc', fontSize: 9 } },
      { name: 'NDCG@10', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 7,
        data: rows.map((r) => r['ndcg@10']),
        lineStyle: { width: 2.4, color: '#34e0a1' },
        itemStyle: { color: '#34e0a1', borderColor: '#04121f', borderWidth: 2 } }
    ]
  });
}

function renderAblation(rows) {
  WS.init('chart-ablation', {
    tooltip: { ...WS.tooltip, trigger: 'axis' },
    legend: { ...WS.legend, data: ['RMSE', 'NDCG@10'] },
    grid: { ...WS.grid, left: 54, right: 54, top: 44, bottom: 62 },
    xAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r.model),
      axisLabel: { color: '#8ea8cf', fontSize: 10, interval: 0, rotate: 18 } },
    yAxis: [{ ...WS.axis, type: 'value', name: 'RMSE', min: 0.8, max: 1.0 },
      { ...WS.axis, type: 'value', name: 'NDCG@10', min: 0, max: 0.4, splitLine: { show: false } }],
    series: [
      { name: 'RMSE', type: 'bar', barMaxWidth: 34, data: rows.map((r) => r.rmse),
        itemStyle: { borderRadius: [5, 5, 0, 0], color: 'rgba(154,107,255,.8)' },
        label: { show: true, position: 'top', color: '#caa9ff', fontSize: 10 } },
      { name: 'NDCG@10', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 7,
        data: rows.map((r) => r['ndcg@10']), lineStyle: { width: 2.4, color: '#35e0ff' },
        itemStyle: { color: '#35e0ff', borderColor: '#04121f', borderWidth: 2 },
        label: { show: true, position: 'top', color: '#8ff0ff', fontSize: 10 } }
    ]
  });
  const host = document.getElementById('chart-ablation');
  if (host) {
    const last = rows[rows.length - 1];
    host.insertAdjacentHTML('afterend',
      `<div class="note">最终模型 RMSE ${last.rmse}、NDCG@10 ${last['ndcg@10']}、` +
      `覆盖率 ${WS.pct(last.coverage * 100, 1)}：ALS 提供隐语义表达，时间衰减追踪兴趣漂移，` +
      `内容先验缓解长尾稀疏，流行度先验抑制冷门噪声，冷启动兜底覆盖低交互用户。</div>`);
  }
}


function renderHistory(hist) {
  WS.init('chart-history', {
    tooltip: { ...WS.tooltip, trigger: 'axis' },
    legend: { ...WS.legend, data: ['训练集 RMSE', '验证集 RMSE'] },
    grid: { ...WS.grid, top: 44 },
    xAxis: { ...WS.axis, type: 'category', boundaryGap: false,
      data: hist.map((h) => `第 ${h.iter} 轮`) },
    yAxis: { ...WS.axis, type: 'value', name: 'RMSE', scale: true },
    series: [
      { name: '训练集 RMSE', type: 'line', smooth: true, showSymbol: false,
        data: hist.map((h) => h.train_rmse), lineStyle: { width: 2.2, color: '#35e0ff' },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: 'rgba(53,224,255,.35)' },
          { offset: 1, color: 'rgba(53,224,255,.02)' }]) } },
      { name: '验证集 RMSE', type: 'line', smooth: true, showSymbol: false,
        data: hist.map((h) => h.valid_rmse), lineStyle: { width: 2.2, color: '#ffb648', type: 'dashed' } }
    ]
  });
}

function renderSearchTable(rows) {
  const best = Math.min(...rows.map((r) => r.valid_rmse));
  WS.table('table-search', [
    { label: 'rank', cls: 'num', render: (r) => r.rank },
    { label: 'reg', cls: 'num', render: (r) => r.reg },
    { label: '验证 RMSE', cls: 'num', render: (r) => `<span class="tag ${r.valid_rmse === best ? 'ok' : ''}">${r.valid_rmse}</span>` },
    { label: '耗时', cls: 'num', render: (r) => `${r.seconds}s` }
  ], rows);
}

function renderRatingDist(rows) {
  WS.init('chart-rating-dist', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { ...WS.grid, left: 54, right: 22, top: 26, bottom: 30 },
    xAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r.rating) },
    yAxis: { ...WS.axis, type: 'value', name: '评分数' },
    series: [{
      type: 'bar', data: rows.map((r) => r.count), barMaxWidth: 22,
      itemStyle: { borderRadius: [4, 4, 0, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: '#34e0a1' }, { offset: 1, color: 'rgba(52,224,161,.18)' }]) }
    }]
  });
}

function renderDecades(rows) {
  WS.init('chart-decades', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { ...WS.grid, left: 54, right: 22, top: 26, bottom: 38 },
    xAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r.decade),
      axisLabel: { color: '#8ea8cf', fontSize: 10, rotate: 20 } },
    yAxis: { ...WS.axis, type: 'value', name: '影片数' },
    series: [{
      type: 'bar', data: rows.map((r) => r.count), barMaxWidth: 24,
      itemStyle: { borderRadius: [4, 4, 0, 0], color: 'rgba(74,141,255,.8)' },
      label: { show: true, position: 'top', color: '#9fb6dc', fontSize: 9 }
    }]
  });
}

function renderGenres(counts) {
  const rows = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 12)
    .sort((a, b) => a[1] - b[1]);
  WS.init('chart-genres', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => `${p[0].name}<br/>${WS.fmt(p[0].value)} 部` },
    grid: { ...WS.grid, left: 118, right: 66, top: 14, bottom: 22 },
    xAxis: { ...WS.axis, type: 'value', splitLine: { show: false }, axisLabel: { show: false } },
    yAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r[0]),
      axisLabel: { color: '#9fb6dc', fontSize: 11 } },
    series: [{
      type: 'bar', data: rows.map((r) => r[1]), barMaxWidth: 13,
      itemStyle: { borderRadius: [0, 6, 6, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: 'rgba(53,224,255,.25)' },
          { offset: 1, color: '#4a8dff' }]) },
      label: { show: true, position: 'right', color: '#9fb6dc', fontSize: 10,
        formatter: (p) => WS.fmt(p.value) }
    }]
  });
}

async function loadRecommend() {
  const uid = document.getElementById('user-select').value;
  const k = document.getElementById('k-select').value;
  const list = document.getElementById('rec-list');
  if (!uid) return;
  list.innerHTML = '<div class="note">正在生成推荐 …</div>';
  try {
    const rec = await WS.json(`/api/recommend?user=${uid}&k=${k}`);
    const genres = (rec.top_genres || []).map((g) => `<span class="tag">${g}</span>`).join(' ');
    document.getElementById('rec-summary').innerHTML =
      `用户 <b style="color:#35e0ff">${rec.userId}</b> 在训练集中有 <b>${rec.train_count}</b> 条评分；` +
      `类型偏好：${genres || '<span class="tag">暂无（冷启动）</span>'}`;
    document.getElementById('tag-cold').style.display = rec.cold_start ? '' : 'none';
    list.innerHTML = rec.items.map((item) => `
      <div class="rec-card">
        <div class="rank">${item.rank}</div>
        <div>
          <div class="title">${item.title}${item.year ? `（${item.year}）` : ''}</div>
          <div class="genres">${item.genres.split('|').join(' · ')}</div>
          <div class="reason">${item.reason}</div>
          <div class="score">推荐分 ${item.score} · 内容相似度 ${item.content_sim} · movieId ${item.movieId}</div>
        </div>
      </div>`).join('');
    document.getElementById('rec-meta').textContent =
      `用户 ${rec.userId} 的 Top-${rec.k} 推荐（ALS + 内容先验 + 流行度再排序）`;
  } catch (err) {
    list.innerHTML = `<div class="note" style="color:#ff9aa8">${err.message}</div>`;
  }
}

async function initUsers() {
  const sel = document.getElementById('user-select');
  try {
    const data = await WS.json('/api/users');
    sel.innerHTML = data.users.map((u) => `<option value="${u.userId}">用户 ${u.userId} · ${u.train_count} 条评分${u.cold_start ? ' · 冷启动' : ''}</option>`).join('');
    const rich = [...data.users].sort((a, b) => b.train_count - a.train_count)[0];
    if (rich) sel.value = rich.userId;
    await loadRecommend();
  } catch (err) {
    sel.innerHTML = '<option value="">推荐数据缺失</option>';
    document.getElementById('rec-summary').innerHTML =
      `<span style="color:#ff9aa8">${err.message}</span>`;
  }
}

(async () => {
  try {
    const m = await WS.json('/api/metrics');
    REC_METRICS = m;
    document.getElementById('data-time').textContent =
      `模型更新 ${m.generated_at}`;
    renderKpis(m);
    renderModelTable(m.model_comparison);
    renderModelChart(m.model_comparison);
    renderAblation(m.ablation);
    renderHistory(m.als_history);
    renderSearchTable(m.als_search);
    renderRatingDist(m.catalog.rating_distribution);
    renderDecades(m.catalog.year_hist);
    renderGenres(m.catalog.genre_counts);
    renderTopRated(m.catalog.top_rated);
    document.getElementById('rec-btn').addEventListener('click', loadRecommend);
    document.getElementById('user-select').addEventListener('change', loadRecommend);
    document.getElementById('k-select').addEventListener('change', loadRecommend);
    await initUsers();
  } catch (err) {
    WS.error('rec-kpis', err);
  }
})();

function renderTopRated(rows) {
  WS.table('table-top-rated', [
    { label: '#', cls: 'num', render: (r) => rows.indexOf(r) + 1 },
    { label: '电影', render: (r) => `<span title="${r.title}">${r.title.length > 34
      ? r.title.slice(0, 32) + '…' : r.title}</span>` },
    { label: '题材', render: (r) => `<span class="tag">${r.genres.split('|')[0]}</span>` },
    { label: '平均分', cls: 'num', render: (r) => `<span class="tag ok">${r.avg_rating}</span>` },
    { label: '评分人数', cls: 'num', render: (r) => WS.fmt(r.n_ratings) }
  ], rows);
}
