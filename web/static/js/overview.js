/* 总览大屏：KPI + 流量趋势 + 健康度 + 时段/终端/来源/地域/页面 */
const barGradient = new echarts.graphic.LinearGradient(0, 0, 0, 1, [
  { offset: 0, color: 'rgba(53,224,255,.95)' },
  { offset: 1, color: 'rgba(74,141,255,.22)' }
]);

function renderKpis(k) {
  const cards = [
    { label: '页面浏览量 PV', value: WS.short(k.pv), cls: 'green',
      hint: `日均 ${WS.fmt(Math.round(k.pv / k.days))} · 环比 ${k.pv_growth >= 0 ? '+' : ''}${k.pv_growth}%` },
    { label: '独立访客 UV', value: WS.fmt(k.uv), hint: `爬虫流量占比 ${k.bot_share}%` },
    { label: '会话数', value: WS.fmt(k.sessions),
      hint: `人均 ${k.pages_per_session} 页 · ${k.avg_session_min} 分钟` },
    { label: '请求总量', value: WS.short(k.requests), hint: `统计跨度 ${k.days} 天` },
    { label: '出站流量', value: `${k.bytes_gb} GB`, cls: 'purple', hint: '含静态资源文件' },
    { label: '平均响应', value: `${k.avg_rt_ms} ms`, hint: `P95 响应 ${k.p95_rt_ms} ms` },
    { label: '跳出率', value: WS.pct(k.bounce_rate, 1), cls: 'orange', hint: '仅 1 个页面访问的会话' },
    { label: '错误率', value: WS.pct(k.error_rate, 2), cls: 'red', hint: '4xx / 5xx 请求占比' },
    { label: '新增访客占比', value: WS.pct(k.new_visitor_share, 1), cls: 'purple', hint: '首次访问会话 / 全部会话' },
    { label: '访问峰值时段', value: `${k.peak_hour}:00`, cls: 'orange',
      hint: `${WS.fmt(k.peak_hour_requests)} 请求 / 小时` }
  ];
  document.getElementById('kpi-grid').innerHTML = cards.map((c) => `
    <div class="kpi ${c.cls || ''}">
      <div class="label">${c.label}</div>
      <div class="value">${c.value}</div>
      <div class="hint">${c.hint}</div>
    </div>`).join('');
}

function renderTraffic(daily) {
  WS.init('chart-traffic', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { ...WS.legend, data: ['PV', 'UV', '会话数'] },
    grid: { ...WS.grid, top: 48 },
    xAxis: { ...WS.axis, type: 'category', data: daily.map((d) => d.date.slice(5)) },
    yAxis: [
      { ...WS.axis, type: 'value', name: 'PV', nameTextStyle: { color: '#7f93b8' } },
      { ...WS.axis, type: 'value', name: 'UV / 会话', splitLine: { show: false },
        nameTextStyle: { color: '#7f93b8' } }
    ],
    series: [
      { name: 'PV', type: 'bar', data: daily.map((d) => d.pv), barMaxWidth: 18,
        itemStyle: { borderRadius: [4, 4, 0, 0], color: barGradient },
        markPoint: { symbolSize: 46, data: [{ type: 'max', name: '峰值' }],
          label: { color: '#041020', fontSize: 10 } } },
      { name: 'UV', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 5,
        data: daily.map((d) => d.uv), lineStyle: { width: 2 },
        areaStyle: { opacity: 0.10 } },
      { name: '会话数', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 4,
        data: daily.map((d) => d.sessions), lineStyle: { width: 1.6, type: 'dashed' } }
    ]
  });
}

function renderHealth(k, dist) {
  const availability = Number((100 - k.error_rate).toFixed(2));
  WS.init('chart-health', {
    series: [{
      type: 'gauge', startAngle: 210, endAngle: -30, min: 0, max: 100,
      radius: '92%', center: ['50%', '56%'],
      progress: { show: true, width: 16, roundCap: true,
        itemStyle: { color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: '#34e0a1' }, { offset: 1, color: '#35e0ff' }]) } },
      axisLine: { lineStyle: { width: 16, color: [[1, 'rgba(74,141,255,.16)']] } },
      pointer: { show: false }, axisTick: { show: false }, splitLine: { show: false },
      axisLabel: { show: false }, anchor: { show: false },
      detail: { valueAnimation: true, fontSize: 34, fontWeight: 700, color: '#7df7c2',
        offsetCenter: [0, '8%'], formatter: '{value}%' },
      title: { offsetCenter: [0, '56%'], color: '#9fb6dc', fontSize: 13 },
      data: [{ value: availability, name: '请求成功率' }]
    }]
  });
  const slow = dist.filter((d) => ['0.5-1s', '1-3s', '>3s'].includes(d.bucket))
    .reduce((s, d) => s + d.share, 0);
  document.getElementById('health-note').innerHTML =
    `平均响应 <b style="color:#35e0ff">${k.avg_rt_ms} ms</b>，P95 <b style="color:#ffb648">${k.p95_rt_ms} ms</b>；` +
    `慢请求（&gt;500ms）占比 <b style="color:#ff9aa8">${slow.toFixed(2)}%</b>。` +
    `每日 <b>${WS.fmt(Math.round(k.requests / k.days))}</b> 请求，峰值日 ${k.peak_date}（${WS.fmt(k.peak_date_pv)} PV）。`;
}

function renderHourly(hourly) {
  WS.init('chart-hourly', {
    tooltip: { ...WS.tooltip, trigger: 'axis' },
    legend: { ...WS.legend, data: ['页面浏览', '独立访客'] },
    grid: { ...WS.grid, top: 40 },
    xAxis: { ...WS.axis, type: 'category', boundaryGap: false,
      data: hourly.map((h) => `${String(h.hour).padStart(2, '0')}:00`) },
    yAxis: [{ ...WS.axis, type: 'value', name: 'PV' },
      { ...WS.axis, type: 'value', name: 'UV', splitLine: { show: false } }],
    series: [
      { name: '页面浏览', type: 'line', smooth: true, showSymbol: false,
        data: hourly.map((h) => h.pv), lineStyle: { width: 2.2, color: '#35e0ff' },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: 'rgba(53,224,255,.45)' },
          { offset: 1, color: 'rgba(53,224,255,.02)' }]) } },
      { name: '独立访客', type: 'line', yAxisIndex: 1, smooth: true, showSymbol: false,
        data: hourly.map((h) => h.uv), lineStyle: { width: 1.8, color: '#9a6bff', type: 'dashed' } }
    ]
  });
}

function renderDevices(devices) {
  WS.init('chart-devices', {
    color: WS.palette,
    tooltip: { ...WS.tooltip, trigger: 'item', formatter: '{b}<br/>{c} 次请求 ({d}%)' },
    legend: { ...WS.legend, orient: 'vertical', right: 0, top: 'center',
      itemGap: 12, textStyle: { color: '#9fb6dc', fontSize: 11 } },
    series: [{
      type: 'pie', radius: ['46%', '70%'], center: ['36%', '52%'],
      avoidLabelOverlap: true, itemStyle: { borderColor: '#08122a', borderWidth: 2 },
      label: { show: false }, emphasis: { scale: true, scaleSize: 6 },
      data: devices.map((d) => ({ name: d.device, value: d.requests }))
    }]
  });
}

function renderRefTypes(refs) {
  WS.init('chart-ref-types', {
    color: ['#35e0ff', '#4a8dff', '#9a6bff', '#34e0a1', '#ffb648'],
    tooltip: { ...WS.tooltip, trigger: 'item', formatter: '{b}<br/>{c} 次 ({d}%)' },
    legend: { ...WS.legend, bottom: 0, top: 'auto', left: 'center' },
    series: [{
      type: 'pie', radius: ['38%', '66%'], center: ['50%', '46%'], roseType: 'radius',
      itemStyle: { borderColor: '#08122a', borderWidth: 2 },
      label: { color: '#9fb6dc', fontSize: 10, formatter: '{b}\n{d}%' },
      labelLine: { length: 8, length2: 6 },
      data: refs.map((r) => ({ name: r.referer_type, value: r.count }))
    }]
  });
}

function renderRegions(regions) {
  const rows = [...regions].sort((a, b) => a.requests - b.requests);
  WS.init('chart-regions', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const d = rows[p[0].dataIndex];
        return `${d.province}<br/>请求 ${WS.fmt(d.requests)} · PV ${WS.fmt(d.pv)}<br/>` +
          `UV ${WS.fmt(d.uv)} · 占比 ${d.share}% · 流量 ${d.bytes_mb} MB`;
      } },
    grid: { ...WS.grid, left: 70, right: 64, top: 16, bottom: 20 },
    xAxis: { ...WS.axis, type: 'value', splitLine: { show: false }, axisLabel: { show: false } },
    yAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r.province),
      axisLabel: { color: '#9fb6dc', fontSize: 11 } },
    series: [{
      type: 'bar', data: rows.map((r) => r.requests), barMaxWidth: 14,
      itemStyle: { borderRadius: [0, 6, 6, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: 'rgba(74,141,255,.35)' },
          { offset: 1, color: '#35e0ff' }]) },
      label: { show: true, position: 'right', color: '#9fb6dc', fontSize: 10,
        formatter: (p) => WS.short(p.value) }
    }]
  });
}

function renderTopPages(pages) {
  const rows = [...pages].sort((a, b) => a.pv - b.pv);
  const shorten = (p) => (p.length > 26 ? p.slice(0, 24) + '…' : p);
  WS.init('chart-top-pages', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const d = rows[p[0].dataIndex];
        return `${d.path}<br/>分组：${d.page_group}<br/>PV ${WS.fmt(d.pv)} · UV ${WS.fmt(d.uv)}` +
          `<br/>占比 ${d.share}% · 平均响应 ${d.avg_rt} ms`;
      } },
    grid: { ...WS.grid, left: 168, right: 70, top: 16, bottom: 20 },
    xAxis: { ...WS.axis, type: 'value', splitLine: { show: false }, axisLabel: { show: false } },
    yAxis: { ...WS.axis, type: 'category', data: rows.map((r) => shorten(r.path)),
      axisLabel: { color: '#9fb6dc', fontSize: 11 } },
    series: [{
      type: 'bar', data: rows.map((r) => r.pv), barMaxWidth: 13,
      itemStyle: { borderRadius: [0, 6, 6, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: 'rgba(154,107,255,.3)' },
          { offset: 1, color: '#9a6bff' }]) },
      label: { show: true, position: 'right', color: '#9fb6dc', fontSize: 10,
        formatter: (p) => WS.short(p.value) }
    }]
  });
}

function renderVisitors(trend) {
  WS.init('chart-visitors', {
    tooltip: { ...WS.tooltip, trigger: 'axis' },
    legend: { ...WS.legend, data: ['新访客会话', '回访会话', 'UV'] },
    grid: { ...WS.grid, top: 40 },
    xAxis: { ...WS.axis, type: 'category', data: trend.map((t) => t.date.slice(5)) },
    yAxis: [{ ...WS.axis, type: 'value', name: '会话' },
      { ...WS.axis, type: 'value', name: 'UV', splitLine: { show: false } }],
    series: [
      { name: '新访客会话', type: 'bar', stack: 'sess', barMaxWidth: 16,
        data: trend.map((t) => t.new), itemStyle: { color: '#35e0ff' } },
      { name: '回访会话', type: 'bar', stack: 'sess', barMaxWidth: 16,
        data: trend.map((t) => t.returning), itemStyle: { color: 'rgba(74,141,255,.55)' } },
      { name: 'UV', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 4,
        data: trend.map((t) => t.uv), lineStyle: { color: '#ffb648', width: 2 } }
    ]
  });
}

function renderCities(cities) {
  const rows = [...cities].sort((a, b) => a.requests - b.requests);
  WS.init('chart-cities', {
    tooltip: { ...WS.tooltip, trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { ...WS.grid, left: 88, right: 60, top: 16, bottom: 24 },
    xAxis: { ...WS.axis, type: 'value', splitLine: { show: false } },
    yAxis: { ...WS.axis, type: 'category', data: rows.map((r) => r.city),
      axisLabel: { color: '#9fb6dc', fontSize: 11 } },
    series: [{
      type: 'bar', data: rows.map((r) => r.requests), barMaxWidth: 12,
      itemStyle: { borderRadius: [0, 6, 6, 0], color: 'rgba(52,224,161,.75)' },
      label: { show: true, position: 'right', color: '#7df7c2', fontSize: 10,
        formatter: (p) => WS.short(p.value) }
    }]
  });
}

(async () => {
  try {
    const data = await WS.json('/api/analytics');
    document.getElementById('data-time').textContent = `数据更新 ${data.generated_at}`;
    renderKpis(data.kpis);
    renderTraffic(data.daily);
    renderHealth(data.kpis, data.response_dist);
    renderHourly(data.hourly);
    renderDevices(data.devices);
    renderRefTypes(data.referer_types);
    renderRegions(data.regions);
    renderTopPages(data.top_pages);
    renderVisitors(data.visitor_trend);
    renderCities(data.cities);
  } catch (err) {
    WS.error('kpi-grid', err);
  }
})();

