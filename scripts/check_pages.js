/* 前端脚本静态自检：用 Node 模拟浏览器环境，逐个渲染页面脚本，捕获运行时错误。
 * 用法：node scripts/check_pages.js
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const JS_DIR = path.join(ROOT, 'web', 'static', 'js');
const readJson = (p) => JSON.parse(fs.readFileSync(path.join(ROOT, 'output', p), 'utf8'));

const analytics = readJson('analytics.json');
const metrics = readJson('metrics.json');
const recs = readJson('recommendations.json');

const usersPayload = {
  k: recs.k,
  users: recs.users.map((u) => ({ userId: u.userId, train_count: u.train_count, cold_start: u.cold_start }))
};

function recommendPayload(url) {
  const query = new URL(url, 'http://local').searchParams;
  const uid = Number(query.get('user'));
  const k = Number(query.get('k') || 10);
  const user = recs.users.find((u) => u.userId === uid) || recs.users[0];
  return { ...user, items: user.items.slice(0, k), k, items_count: k };
}

const PAGES = {
  'overview.js': ['chart-traffic', 'chart-health', 'chart-hourly', 'chart-devices',
    'chart-ref-types', 'chart-regions', 'chart-top-pages', 'chart-visitors', 'chart-cities'],
  'behavior.js': ['chart-heatmap', 'chart-duration', 'chart-funnel', 'chart-sankey',
    'chart-pages-hist', 'chart-session-hours'],
  'content.js': ['chart-groups', 'chart-content-pages', 'chart-browsers', 'chart-os',
    'chart-response', 'chart-referers', 'chart-bots'],
  'recommend.js': ['chart-models', 'chart-ablation', 'chart-history', 'chart-rating-dist',
    'chart-decades', 'chart-genres']
};

function makeSandbox(name) {
  const elements = new Map();
  const charts = [];
  const makeEl = (id) => ({
    id, innerHTML: '', textContent: '', style: {}, value: id === 'user-select' ? '1' : '10',
    insertAdjacentHTML(_, html) { this.html = (this.html || '') + html; },
    addEventListener() {}
  });
  const sandbox = {
    console,
    document: { getElementById(id) { if (!elements.has(id)) elements.set(id, makeEl(id)); return elements.get(id); } },
    window: { addEventListener() {} },
    setInterval: () => 0,
    setTimeout,
    URL,
    Math, Date, Number, Object, Array, JSON, Promise, Error, String,
    echarts: {
      init(el) {
        const chart = { el, option: null, setOption(o) { this.option = o; }, resize() {} };
        charts.push(chart);
        return chart;
      },
      graphic: { LinearGradient: class { constructor(x, y, x2, y2, stops) { this.stops = stops; } } }
    },
    fetch: async (url) => {
      let data;
      if (url.startsWith('/api/analytics')) data = analytics;
      else if (url.startsWith('/api/metrics')) data = metrics;
      else if (url.startsWith('/api/users')) data = usersPayload;
      else if (url.startsWith('/api/recommend')) data = recommendPayload(url);
      else throw new Error('未知接口 ' + url);
      return { ok: true, status: 200, json: async () => data };
    }
  };
  sandbox.globalThis = sandbox;
  const context = vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(JS_DIR, 'common.js'), 'utf8'), context, { filename: 'common.js' });
  vm.runInContext(fs.readFileSync(path.join(JS_DIR, name), 'utf8'), context, { filename: name });
  return { context, elements, charts, sandbox };
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;

(async () => {
  for (const [page, chartIds] of Object.entries(PAGES)) {
    const { elements, charts } = makeSandbox(page);
    try {
      await wait(400);
    } catch (err) {
      failures += 1;
      console.log(`✗ ${page}: 未捕获异常 ${err.message}`);
      continue;
    }
    const missing = chartIds.filter((id) => !elements.has(id));
    const rendered = charts.filter((c) => c.option && Array.isArray(c.option.series) && c.option.series.length);
    const empties = rendered.filter((c) => c.option.series.some((s) => {
      const d = s.data;
      return d !== undefined && (!Array.isArray(d) || d.length === 0);
    }));
    const errPanels = [...elements.values()].filter((e) => String(e.innerHTML).includes('加载失败'));
    const tables = [...elements.entries()].filter(([, e]) => String(e.innerHTML).startsWith('<table>'));
    const ok = missing.length === 0 && rendered.length === chartIds.length && empties.length === 0
      && errPanels.length === 0;
    if (!ok) failures += 1;
    console.log(`${ok ? '✓' : '✗'} ${page}：地图 ${rendered.length}/${chartIds.length} 已渲染，表格 ${tables.length}` +
      (missing.length ? `，缺失容器 ${missing.join(',')}` : '') +
      (empties.length ? `，空数据 ${empties.map((c) => c.el.id).join(',')}` : '') +
      (errPanels.length ? `，错误面板 ${errPanels.map((e) => e.id).join(',')}` : ''));
  }
  console.log(failures === 0 ? '\n全部页面脚本检查通过' : `\n存在 ${failures} 个页面检查失败`);
  process.exit(failures === 0 ? 0 : 1);
})();
