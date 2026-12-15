/* 行为与转化：热力图 / 会话质量 / 漏斗 / 流转 / 高活跃 IP */
function renderKpis(k, ss) {
  const cards = [
    { label: '会话总数', value: WS.fmt(k.sessions), hint: `新访客 ${WS.pct(k.new_visitor_share, 1)}` },
    { label: '人均浏览页数', value: `${k.pages_per_session} 页`, cls: 'green',
      hint: `单页会话即跳出，占 ${WS.pct(k.bounce_rate, 1)}` },
    { label: '平均会话时长', value: `${k.avg_session_min} 分钟`, cls: 'purple',
      hint: '超 30 分钟无请求即切分' },
    { label: '跳出率', value: WS.pct(k.bounce_rate, 1), cls: 'orange',
      hint: `统计会话口径，均值页数 ${ss.avg_pages}` },
    { label: '独立访客 UV', value: WS.fmt(k.uv), hint: `人均会话 ${(k.sessions / Math.max(k.uv, 1)).toFixed(2)}` },
    { label: '爬虫请求占比', value: WS.pct(k.bot_share, 1), cls: 'red', hint: 'UA 识别后已从行为分析剔除' }
  ];
  document.getElementById('behavior-kpis').innerHTML = cards.map((c) => `
    <div class="kpi ${c.cls || ''}">
      <div class="label">${c.label}</div>
      <div class="value">${c.value}</div>
      <div class="hint">${c.hint}</div>
    </div>`).join('');
}

function renderHeatmap(hm) {
  const data = [];
  hm.values.forEach((row, wd) => row.forEach((v, h) => data.push([h, wd, v])));
  const max = Math.max(...data.map((d) => d[2]));
  WS.init('chart-heatmap', {
    tooltip: { ...WS.tooltip, formatter: (p) =>
      `${hm.weekdays[p.value[1]]} ${hm.hours[p.value[0]]}:00<br/>请求 ${WS.fmt(p.value[2])}` },
    grid: { left: 56, right: 24, top: 16, bottom: 56 },
    xAxis: { type: 'category', data: hm.hours, splitArea: { show: true },
      axisLabel: { color: '#8ea8cf', fontSize: 10, interval: 1 },
      axisLine: { lineStyle: { color: 'rgba(122,160,220,.3)' } }, axisTick: { show: false } },
    yAxis: { type: 'category', data: hm.weekdays, splitArea: { show: true },
      axisLabel: { color: '#9fb6dc', fontSize: 11 },
      axisLine: { lineStyle: { color: 'rgba(122,160,220,.3)' } }, axisTick: { show: false } },
    visualMap: { min: 0, max, calculable: true, orient: 'horizontal', left: 'center',
      bottom: 0, itemWidth: 12, itemHeight: 90, textStyle: { color: '#8ea8cf', fontSize: 10 },
      inRange: { color: ['#0b1c3a', '#14497f', '#1f86c9', '#35e0ff', '#a6f7ff'] } },
    series: [{
      type: 'heatmap', data, progressive: 0,
      itemStyle: { borderColor: 'rgba(5,10,24,.85)', borderWidth: 1, borderRadius: 2 },
      emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(53,224,255,.6)' } }
    }]
  });
}

function renderDuration(rows) {
  WS.init('chart-duration', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { ...WS.grid, left: 60, right: 30, top: 28, bottom: 44 },
    xAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r.bucket),
      axisLabel: { color: '#8ea8cf', fontSize: 10, interval: 0, rotate: 28 } },
    yAxis: { ...WS.axis, type: 'value', name: '会话数' },
    series: [{
      type: 'bar', data: rows.map((r) => r.count), barMaxWidth: 26,
      itemStyle: { borderRadius: [5, 5, 0, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: '#9a6bff' }, { offset: 1, color: 'rgba(53,224,255,.25)' }]) },
      label: { show: true, position: 'top', color: '#9fb6dc', fontSize: 9,
        formatter: (p) => WS.short(p.value) }
    }]
  });
}

function renderFunnel(stages) {
  WS.init('chart-funnel', {
    tooltip: { ...WS.tooltip, trigger: 'item',
      formatter: (p) => `${p.name}<br/>${WS.fmt(p.value)} 个会话` },
    legend: { ...WS.legend, data: stages.map((s) => s.stage), bottom: 0, top: 'auto',
      left: 'center', textStyle: { color: '#9fb6dc', fontSize: 10 } },
    series: [{
      type: 'funnel', left: '6%', right: '6%', top: 10, bottom: 54,
      minSize: '28%', sort: 'descending', gap: 3,
      label: { position: 'inside', color: '#04121f', fontSize: 11, fontWeight: 600,
        formatter: (p) => {
          const s = stages[p.dataIndex];
          return `${s.stage}  ${WS.pct(s.rate, 1)}`;
        } },
      itemStyle: { borderColor: 'rgba(5,10,24,.9)', borderWidth: 1 },
      emphasis: { label: { fontSize: 12 } },
      data: stages.map((s, idx) => ({
        name: s.stage, value: s.sessions,
        itemStyle: { color: WS.palette[idx % WS.palette.length] }
      }))
    }]
  });
}


function renderFlow(flow) {
  const strength = {};
  flow.links.forEach((l) => {
    strength[l.source] = (strength[l.source] || 0) + l.value;
    strength[l.target] = (strength[l.target] || 0) + l.value;
  });
  const maxS = Math.max(...Object.values(strength), 1);
  const nodes = flow.nodes.map((n) => ({
    name: n.name,
    symbolSize: 20 + 30 * Math.sqrt((strength[n.name] || 0) / maxS)
  }));
  const links = flow.links.map((l) => ({
    source: l.source, target: l.target, value: l.value,
    lineStyle: { width: 0.7 + 3.2 * (l.value / maxS), curveness: 0.28 }
  }));
  WS.init('chart-sankey', {
    tooltip: { ...WS.tooltip, formatter: (p) => p.dataType === 'edge'
      ? `${p.data.source} → ${p.data.target}<br/>跳转 ${WS.fmt(p.data.value)} 次`
      : `${p.name}<br/>关联跳转 ${WS.fmt(strength[p.name] || 0)} 次` },
    series: [{
      type: 'graph', layout: 'circular', circular: { rotateLabel: true }, roam: true,
      label: { position: 'right', color: '#cfe0ff', fontSize: 11 },
      edgeSymbol: ['none', 'arrow'], edgeSymbolSize: 7,
      lineStyle: { color: 'source', opacity: 0.5 },
      emphasis: { focus: 'adjacency', lineStyle: { width: 4, opacity: 0.9 },
        label: { color: '#fff', fontWeight: 600 } },
      data: nodes, links
    }]
  });
}

function renderPagesHist(rows) {
  WS.init('chart-pages-hist', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { ...WS.grid, left: 56, right: 26, top: 26, bottom: 34 },
    xAxis: { ...WS.axis, type: 'category', data: rows.map((r) => `${r.pages} 页`),
      axisLabel: { color: '#8ea8cf', fontSize: 10 } },
    yAxis: { ...WS.axis, type: 'value', name: '会话数' },
    series: [{
      type: 'bar', data: rows.map((r) => r.count), barMaxWidth: 20,
      itemStyle: { borderRadius: [4, 4, 0, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: 'rgba(53,224,255,.95)' },
          { offset: 1, color: 'rgba(53,224,255,.2)' }]) },
      label: { show: true, position: 'top', color: '#9fb6dc', fontSize: 9,
        formatter: (p) => WS.short(p.value) }
    }]
  });
}

function renderBounceTable(rows) {
  const total = rows.reduce((s, r) => s + r.sessions, 0) || 1;
  WS.table('table-bounce', [
    { label: '落地页', render: (r) => `<span title="${r.landing}">${r.landing.length > 18
      ? r.landing.slice(0, 16) + '…' : r.landing}</span>` },
    { label: '跳出会话', cls: 'num', render: (r) => WS.fmt(r.sessions) },
    { label: '占比', cls: 'num', render: (r) => `<span class="tag ${r.sessions / total > 0.2 ? 'warn' : ''}">
      ${WS.pct(r.sessions / total * 100, 1)}</span>` }
  ], rows);
}

function renderSessionHours(rows) {
  WS.init('chart-session-hours', {
    tooltip: { ...WS.tooltip, trigger: 'axis' },
    grid: { ...WS.grid, left: 48, right: 22, top: 26, bottom: 34 },
    xAxis: { ...WS.axis, type: 'category', boundaryGap: false,
      data: rows.map((r) => String(r.hour).padStart(2, '0')) },
    yAxis: { ...WS.axis, type: 'value', name: '会话' },
    series: [{
      type: 'line', smooth: true, showSymbol: false, data: rows.map((r) => r.sessions),
      lineStyle: { width: 2, color: '#ffb648' },
      areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
        { offset: 0, color: 'rgba(255,182,72,.4)' },
        { offset: 1, color: 'rgba(255,182,72,.02)' }]) }
    }]
  });
}

function renderTopIps(rows) {
  WS.table('table-top-ips', [
    { label: 'IP', render: (r) => `<span style="font-family:Consolas,monospace;color:#8ff0ff">${r.ip}</span>` },
    { label: '请求', cls: 'num', render: (r) => WS.fmt(r.requests) },
    { label: 'PV', cls: 'num', render: (r) => WS.fmt(r.pv) },
    { label: '流量', cls: 'num', render: (r) => `${r.bytes_mb} MB` },
    { label: '平均响应', cls: 'num', render: (r) => `${r.avg_rt} ms` },
    { label: '归属', render: (r) => `${r.province} · ${r.city}` },
    { label: '运营商', render: (r) => r.isp },
    { label: '终端', render: (r) => `<span class="tag">${r.device}</span>` },
    { label: '最近访问', render: (r) => `<span style="color:#8ea8cf">${r.last_seen}</span>` }
  ], rows);
}

(async () => {
  try {
    const data = await WS.json('/api/analytics');
    document.getElementById('data-time').textContent = `数据更新 ${data.generated_at}`;
    const ss = data.session_stats;
    renderKpis(data.kpis, ss);
    renderHeatmap(data.heatmap);
    renderDuration(ss.duration_hist);
    renderFunnel(data.funnel);
    renderFlow(data.flow);
    renderPagesHist(ss.pages_hist);
    renderBounceTable(ss.bounce_pages);
    renderSessionHours(ss.hour_dist);
    renderTopIps(data.top_ips);
  } catch (err) {
    WS.error('behavior-kpis', err);
  }
})();
