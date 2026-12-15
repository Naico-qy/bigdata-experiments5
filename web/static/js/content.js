/* 内容与来源：页面构成 / 终端 / 响应 / 错误 / 外链 / 爬虫 */
const RESP_COLORS = {
  '<50ms': '#34e0a1', '50-100ms': '#35e0ff', '100-200ms': '#4a8dff',
  '200-300ms': '#9a6bff', '300-500ms': '#ffb648', '0.5-1s': '#ff9f6b',
  '1-3s': '#ff6b81', '>3s': '#c9435c'
};

function renderKpis(k, groups, bots) {
  const contentPv = groups.filter((g) => g.pv > 0).reduce((s, g) => s + g.pv, 0);
  const staticShare = (groups.find((g) => g.page_group === '静态资源') || {}).share || 0;
  const cards = [
    { label: '内容页 PV', value: WS.short(contentPv), cls: 'green',
      hint: `内容页组 ${groups.filter((g) => g.pv > 0).length} 个` },
    { label: '静态资源请求占比', value: WS.pct(staticShare, 1), hint: '带宽优化的重点对象' },
    { label: '平均响应时间', value: `${k.avg_rt_ms} ms`, hint: `P95 ${k.p95_rt_ms} ms` },
    { label: '错误请求', value: WS.pct(k.error_rate, 2), cls: 'red', hint: '状态码 ≥ 400' },
    { label: '爬虫请求', value: WS.fmt(bots.requests), cls: 'purple',
      hint: `占比 ${WS.pct(bots.share, 2)} · ${bots.ips} 个 IP` },
    { label: '人均浏览深度', value: `${k.pages_per_session} 页`, cls: 'orange',
      hint: `跳出率 ${WS.pct(k.bounce_rate, 1)}` }
  ];
  document.getElementById('content-kpis').innerHTML = cards.map((c) => `
    <div class="kpi ${c.cls || ''}">
      <div class="label">${c.label}</div>
      <div class="value">${c.value}</div>
      <div class="hint">${c.hint}</div>
    </div>`).join('');
}

function renderGroups(groups) {
  const rows = groups.filter((g) => g.pv > 0).sort((a, b) => b.pv - a.pv);
  WS.init('chart-groups', {
    color: WS.palette,
    tooltip: { ...WS.tooltip, trigger: 'item',
      formatter: (p) => `${p.name}<br/>PV ${WS.fmt(p.value)}（${p.percent}%）` },
    legend: { ...WS.legend, orient: 'vertical', right: 0, top: 'center', itemGap: 9,
      textStyle: { color: '#9fb6dc', fontSize: 10 } },
    series: [{
      type: 'pie', radius: ['40%', '66%'], center: ['34%', '52%'],
      itemStyle: { borderColor: '#08122a', borderWidth: 2 },
      label: { show: false }, emphasis: { scale: true, scaleSize: 6,
        label: { show: true, formatter: '{b}\n{d}%', color: '#dbe7ff', fontSize: 11 } },
      data: rows.map((r) => ({ name: r.page_group, value: r.pv }))
    }]
  });
}

function renderContentPages(pages) {
  const rows = [...pages].sort((a, b) => a.pv - b.pv);
  WS.init('chart-content-pages', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const d = rows[p[0].dataIndex];
        return `${d.path}<br/>${d.page_group} · PV ${WS.fmt(d.pv)} · UV ${WS.fmt(d.uv)}` +
          `<br/>占比 ${d.share}% · 平均响应 ${d.avg_rt} ms`;
      } },
    grid: { ...WS.grid, left: 176, right: 74, top: 16, bottom: 24 },
    xAxis: { ...WS.axis, type: 'value', splitLine: { show: false }, axisLabel: { show: false } },
    yAxis: { ...WS.axis, type: 'category',
      data: rows.map((r) => (r.path.length > 28 ? r.path.slice(0, 26) + '…' : r.path)),
      axisLabel: { color: '#9fb6dc', fontSize: 11 } },
    series: [{
      type: 'bar', data: rows.map((r) => r.pv), barMaxWidth: 14,
      itemStyle: { borderRadius: [0, 6, 6, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: 'rgba(52,224,161,.25)' },
          { offset: 1, color: '#35e0ff' }]) },
      label: { show: true, position: 'right', color: '#9fb6dc', fontSize: 10,
        formatter: (p) => WS.short(p.value) }
    }]
  });
}

function renderDonut(id, rows, key, unit) {
  WS.init(id, {
    color: WS.palette,
    tooltip: { ...WS.tooltip, trigger: 'item',
      formatter: (p) => `${p.name}<br/>${WS.fmt(p.value)} ${unit}（${p.percent}%）` },
    legend: { ...WS.legend, orient: 'vertical', right: 0, top: 'center', itemGap: 8,
      textStyle: { color: '#9fb6dc', fontSize: 10 } },
    series: [{
      type: 'pie', radius: ['44%', '68%'], center: ['33%', '52%'],
      itemStyle: { borderColor: '#08122a', borderWidth: 2 },
      label: { show: false }, emphasis: { scale: true, scaleSize: 6 },
      data: rows.map((r) => ({ name: r[key], value: r.requests }))
    }]
  });
}

function renderResponse(rows) {
  WS.init('chart-response', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const d = rows[p[0].dataIndex];
        return `${d.bucket}<br/>${WS.fmt(d.count)} 次（${d.share}%）`;
      } },
    grid: { ...WS.grid, left: 52, right: 22, top: 26, bottom: 42 },
    xAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r.bucket),
      axisLabel: { color: '#8ea8cf', fontSize: 9, interval: 0, rotate: 32 } },
    yAxis: { ...WS.axis, type: 'value', name: '请求数' },
    series: [{
      type: 'bar', data: rows.map((r) => ({ value: r.count,
        itemStyle: { color: RESP_COLORS[r.bucket] || '#4a8dff', borderRadius: [4, 4, 0, 0] } })),
      barMaxWidth: 22
    }]
  });
}

function renderSlowTable(rows) {
  WS.table('table-slow', [
    { label: '页面', render: (r) => `<span title="${r.path}">${r.path.length > 26
      ? r.path.slice(0, 24) + '…' : r.path}</span>` },
    { label: '请求数', cls: 'num', render: (r) => WS.fmt(r.requests) },
    { label: '平均响应', cls: 'num', render: (r) => `<span class="tag ${r.avg_rt > 1000
      ? 'bad' : r.avg_rt > 300 ? 'warn' : 'ok'}">${r.avg_rt} ms</span>` },
    { label: 'P95', cls: 'num', render: (r) => `${r.p95_rt} ms` }
  ], rows);
}

function renderErrors(rows) {
  const total = rows.reduce((s, r) => s + r.count, 0) || 1;
  WS.table('table-errors', [
    { label: '状态码', render: (r) => `<span class="tag ${r.status >= 500 ? 'bad' : 'warn'}">${r.status}</span>` },
    { label: '页面 / 接口', render: (r) => `<span title="${r.path}">${r.path.length > 26
      ? r.path.slice(0, 24) + '…' : r.path}</span>` },
    { label: '次数', cls: 'num', render: (r) => WS.fmt(r.count) },
    { label: '影响 IP', cls: 'num', render: (r) => WS.fmt(r.ips) },
    { label: '占错误', cls: 'num', render: (r) => WS.pct(r.count / total * 100, 1) }
  ], rows);
}

function renderBotAgents(rows) {
  WS.table('table-bot-agents', [
    { label: 'UA / 爬虫名', render: (r) => `<span style="color:#caa9ff">${r.browser}</span>` },
    { label: '请求数', cls: 'num', render: (r) => WS.fmt(r.requests) },
    { label: '流量', cls: 'num', render: (r) => `${r.bytes_mb} MB` },
    { label: 'IP 数', cls: 'num', render: (r) => WS.fmt(r.ips) },
    { label: '占爬虫流量', cls: 'num', render: (r) => `<span class="tag">${WS.pct(r.share, 2)}</span>` }
  ], rows);
}

function renderReferers(rows) {
  const data = [...rows].sort((a, b) => a.count - b.count);
  WS.init('chart-referers', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const d = data[p[0].dataIndex];
        return `${d.referer_domain}<br/>${WS.fmt(d.count)} 次（${d.share}%）`;
      } },
    grid: { ...WS.grid, left: 132, right: 62, top: 14, bottom: 22 },
    xAxis: { ...WS.axis, type: 'value', splitLine: { show: false }, axisLabel: { show: false } },
    yAxis: { ...WS.axis, type: 'category', data: data.map((r) => r.referer_domain),
      axisLabel: { color: '#9fb6dc', fontSize: 11 } },
    series: [{
      type: 'bar', data: data.map((r) => r.count), barMaxWidth: 13,
      itemStyle: { borderRadius: [0, 6, 6, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: 'rgba(74,141,255,.25)' },
          { offset: 1, color: '#4a8dff' }]) },
      label: { show: true, position: 'right', color: '#9fb6dc', fontSize: 10,
        formatter: (p) => `${WS.short(p.value)}（${data[p.dataIndex].share}%）` }
    }]
  });
}

function renderBotsTrend(trend, share) {
  WS.init('chart-bots', {
    tooltip: { ...WS.tooltip, trigger: 'axis' },
    legend: { ...WS.legend, data: ['真人请求', '爬虫请求', '爬虫占比'] },
    grid: { ...WS.grid, top: 40 },
    xAxis: { ...WS.axis, type: 'category', data: trend.map((t) => t.date.slice(5)) },
    yAxis: [{ ...WS.axis, type: 'value', name: '请求' },
      { ...WS.axis, type: 'value', name: '占比 %', max: 60, splitLine: { show: false } }],
    series: [
      { name: '真人请求', type: 'bar', stack: 'req', barMaxWidth: 16,
        data: trend.map((t) => t.human), itemStyle: { color: 'rgba(53,224,255,.75)' } },
      { name: '爬虫请求', type: 'bar', stack: 'req', barMaxWidth: 16,
        data: trend.map((t) => t.bot), itemStyle: { color: 'rgba(154,107,255,.8)' } },
      { name: '爬虫占比', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 4,
        data: trend.map((t) => t.bot_share), lineStyle: { width: 2, color: '#ffb648' } }
    ]
  });
  const notes = document.getElementById('chart-bots');
  if (notes) {
    notes.insertAdjacentHTML('afterend',
      `<div class="note">全站爬虫请求 ${WS.fmt(share.requests)} 次，占 ${WS.pct(share.share, 2)}；` +
      `建议对高频 UA 做 robots 校验与限速，避免带宽被索引抓取吞噬。</div>`);
  }
}

(async () => {
  try {
    const data = await WS.json('/api/analytics');
    document.getElementById('data-time').textContent = `数据更新 ${data.generated_at}`;
    renderKpis(data.kpis, data.page_groups, data.bots);
    renderGroups(data.page_groups);
    renderContentPages(data.top_pages);
    renderDonut('chart-browsers', data.browsers, 'browser', '次请求');
    renderDonut('chart-os', data.os, 'os', '次请求');
    renderResponse(data.response_dist);
    renderSlowTable(data.slow_pages);
    renderErrors(data.errors);
    renderReferers(data.referer_domains);
    renderBotsTrend(data.bots.trend, data.bots);
    renderBotAgents(data.bots.agents);
  } catch (err) {
    WS.error('content-kpis', err);
  }
})();

