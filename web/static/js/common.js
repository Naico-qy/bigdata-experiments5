/* 全局工具：ECharts 主题、数据请求、表格渲染、时钟 */
const WS = {
  palette: ['#35e0ff', '#4a8dff', '#9a6bff', '#34e0a1', '#ffb648',
            '#ff6b81', '#62d6ff', '#c190ff', '#59d2a0', '#ff9f6b'],
  charts: [],
  fmt(n) { return Number(n ?? 0).toLocaleString('zh-CN'); },
  pct(n, d = 2) { return `${Number(n ?? 0).toFixed(d)}%`; },
  short(n) {
    const v = Number(n ?? 0);
    if (Math.abs(v) >= 1e8) return (v / 1e8).toFixed(2) + ' 亿';
    if (Math.abs(v) >= 1e4) return (v / 1e4).toFixed(2) + ' 万';
    return WS.fmt(v);
  },
  async json(url) {
    const res = await fetch(url);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `请求失败：${res.status}`);
    return data;
  },
  init(id, option) {
    const el = document.getElementById(id);
    if (!el) return null;
    const chart = echarts.init(el);
    chart.setOption(option);
    WS.charts.push(chart);
    return chart;
  },
  table(id, columns, rows) {
    const host = document.getElementById(id);
    if (!host) return;
    const head = columns.map((c) => `<th class="${c.cls || ''}">${c.label}</th>`).join('');
    const body = rows.map((row) => '<tr>' + columns.map((c) => {
      const raw = c.render ? c.render(row) : row[c.key];
      const val = raw === undefined || raw === null || raw === '' ? '-' : raw;
      return `<td class="${c.cls || ''}">${val}</td>`;
    }).join('') + '</tr>').join('');
    host.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
  },
  num(v, d = 0) { return Number(v ?? 0).toFixed(d); }
};

WS.axis = {
  axisLine: { lineStyle: { color: 'rgba(122,160,220,.35)' } },
  axisTick: { show: false },
  axisLabel: { color: '#8ea8cf', fontSize: 11 },
  splitLine: { lineStyle: { color: 'rgba(122,160,220,.12)' } }
};
WS.tooltip = {
  backgroundColor: 'rgba(8,18,36,.94)',
  borderColor: 'rgba(74,141,255,.45)',
  borderWidth: 1,
  textStyle: { color: '#dbe7ff', fontSize: 12 },
  extraCssText: 'box-shadow:0 6px 24px rgba(0,0,0,.45);border-radius:8px;'
};
WS.legend = {
  textStyle: { color: '#9fb6dc', fontSize: 11 },
  icon: 'roundRect', itemWidth: 10, itemHeight: 6,
  top: 0, right: 4
};
WS.grid = { left: 52, right: 22, top: 42, bottom: 30, containLabel: true };

/* 面积渐变 */
WS.area = (color, from = 0.42, to = 0.02) => new echarts.graphic.LinearGradient(0, 0, 0, 1, [
  { offset: 0, color: color.replace(')', `, ${from})`).replace('rgb', 'rgba') },
  { offset: 1, color: color.replace(')', `, ${to})`).replace('rgb', 'rgba') }
]);

WS.error = (id, err) => {
  const el = document.getElementById(id);
  if (el) el.innerHTML = `<div class="note" style="color:#ff9aa8">加载失败：${err.message || err}</div>`;
};

window.addEventListener('resize', () => WS.charts.forEach((c) => c.resize()));

setInterval(() => {
  const el = document.getElementById('clock');
  if (el) {
    const now = new Date();
    el.textContent = now.toLocaleTimeString('zh-CN', { hour12: false });
  }
}, 1000);
