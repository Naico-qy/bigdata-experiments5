"""网站访问日志数据集生成器。

以固定随机种子合成一份接近真实站点的 Nginx/Apache Combined 格式日志：
``IP - - [时间] "方法 路径 协议" 状态码 字节数 "来源页" "User-Agent" 响应耗时``

生成过程刻意引入了真实网站的统计特征，使后续的日志分析有意义：
  * 访问量存在 24 小时周期（上午 10 点、下午 15 点、晚上 21 点三个高峰）；
  * 工作日访问量高于周末，并整体呈缓慢增长趋势；
  * 第 19 天有一次活动推广，形成明显的流量尖峰与来源结构变化；
  * 访问者 IP 具有地域/运营商属性，少数访问者贡献了大部分请求（长尾分布）；
  * 会话内按"首页→频道页→详情页"的方式跳转，并伴随静态资源请求；
  * 存在一定比例的 404/301/500 异常响应与搜索引擎爬虫流量。
"""
from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

import config


# ------------------------------------------------------------------ 地域与 IP
# (国家, 省份, 城市, 运营商, IP 前两段, 抽样权重, 网络类型)
REGIONS: List[Tuple[str, str, str, str, str, float, str]] = [
    ("中国", "山东", "济南", "联通", "112.233", 0.13, "家庭宽带"),
    ("中国", "山东", "青岛", "电信", "219.146", 0.09, "家庭宽带"),
    ("中国", "北京", "北京", "联通", "123.125", 0.11, "企业专线"),
    ("中国", "北京", "北京", "电信", "106.37", 0.07, "家庭宽带"),
    ("中国", "上海", "上海", "电信", "101.226", 0.09, "企业专线"),
    ("中国", "广东", "深圳", "电信", "113.87", 0.08, "家庭宽带"),
    ("中国", "广东", "广州", "移动", "120.196", 0.06, "移动网络"),
    ("中国", "浙江", "杭州", "阿里云", "47.96", 0.06, "云主机"),
    ("中国", "江苏", "南京", "电信", "49.77", 0.05, "家庭宽带"),
    ("中国", "四川", "成都", "电信", "171.88", 0.05, "家庭宽带"),
    ("中国", "湖北", "武汉", "联通", "119.96", 0.04, "家庭宽带"),
    ("中国", "陕西", "西安", "电信", "219.144", 0.03, "家庭宽带"),
    ("中国", "河南", "郑州", "移动", "117.158", 0.03, "移动网络"),
    ("中国", "辽宁", "沈阳", "联通", "218.61", 0.02, "家庭宽带"),
    ("中国", "福建", "厦门", "电信", "117.28", 0.03, "家庭宽带"),
    ("中国", "湖南", "长沙", "移动", "120.228", 0.03, "移动网络"),
    ("中国", "天津", "天津", "联通", "60.28", 0.02, "家庭宽带"),
    ("中国", "重庆", "重庆", "电信", "113.204", 0.02, "家庭宽带"),
    ("美国", "加利福尼亚", "圣何塞", "Google", "66.249.66", 0.01, "机房"),
    ("中国", "北京", "北京", "百度", "203.208.60", 0.01, "机房"),
    ("美国", "华盛顿", "西雅图", "Microsoft", "13.107.42", 0.01, "机房"),
    ("新加坡", "新加坡", "新加坡", "阿里云", "47.74", 0.01, "云主机"),
]

BOT_AGENTS = [
    ("Googlebot", "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", 0.30),
    ("Baiduspider", "Mozilla/5.0 (compatible; Baiduspider/2.0; +http://www.baidu.com/search/spider.html)", 0.34),
    ("bingbot", "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)", 0.14),
    ("AhrefsBot", "Mozilla/5.0 (compatible; AhrefsBot/7.0; +http://ahrefs.com/robot/)", 0.10),
    ("SemrushBot", "Mozilla/5.0 (compatible; SemrushBot/7~bl; +http://www.semrush.com/bot.html)", 0.07),
    ("Bytespider", "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)", 0.05),
]

DESKTOP_AGENTS = [
    ("Chrome", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", 0.44),
    ("Edge", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0", 0.16),
    ("Chrome-mac", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36", 0.09),
    ("Firefox", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0", 0.06),
    ("Safari-mac", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                   "(KHTML, like Gecko) Version/17.6 Safari/605.1.15", 0.04),
    ("Edge-win7", "Mozilla/5.0 (Windows NT 6.1; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/109.0.0.0 Safari/537.36 Edg/109.0.1518.78", 0.01),
]

MOBILE_AGENTS = [
    ("MobileChrome", "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36", 0.40),
    ("MobileChrome-cn", "Mozilla/5.0 (Linux; Android 13; SM-G9910) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/129.0.0.0 Mobile Safari/537.36", 0.13),
    ("iOS", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1", 0.20),
    ("iOS-old", "Mozilla/5.0 (iPhone; CPU iPhone OS 16_7 like Mac OS X) AppleWebKit/605.1.15 "
                "(KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1", 0.06),
    ("WeChat", "Mozilla/5.0 (Linux; Android 13; V2218A) AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/116.0.0.0 Mobile Safari/537.36 MicroMessenger/8.0.49.2600(0x2800313D)", 0.15),
    ("iPad", "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1", 0.06),
]

# ------------------------------------------------------------------ 站点页面
ARTICLES = [f"/news/202611{d:02d}.html" for d in range(1, 29)]
PRODUCTS = [f"/product/p{i:03d}.html" for i in range(1, 19)]
TUTORIALS = [f"/tutorial/spark-{i:02d}.html" for i in range(1, 13)]
BLOGS = [f"/blog/etl-note-{i:02d}.html" for i in range(1, 11)]
TAGS = [f"/tag/{t}.html" for t in ("spark", "hadoop", "pandas", "viz", "recsys", "etl", "sql", "hive")]
SEARCH_KEYS = ["Spark%20%E6%95%99%E7%A8%8B", "ALS%20%E6%8E%A8%E8%8D%90",
               "Hadoop%20%E5%AE%89%E8%A3%85", "ETL%20%E6%B5%81%E7%A8%8B",
               "%E6%97%A5%E5%BF%97%E5%88%86%E6%9E%90", "PySpark"]
ASSETS = [
    ("/static/css/main.css", 62_000, 0.28),
    ("/static/css/article.css", 41_000, 0.14),
    ("/static/js/app.js", 238_000, 0.22),
    ("/static/js/chart.min.js", 312_000, 0.12),
    ("/static/img/banner-{}.jpg", 356_000, 0.12),
    ("/static/img/logo.png", 18_000, 0.06),
    ("/static/fonts/icon.woff2", 45_000, 0.04),
    ("/favicon.ico", 4_286, 0.02),
]
STATIC_IMAGES = [f"/static/img/banner-{i}.jpg" for i in range(1, 7)]
BROKEN_PAGES = [f"/news/2019/archive-{i:02d}.html" for i in range(1, 9)] + [
    "/wp-login.php", "/admin/config.php", "/api/v1/unknown", "/old/index.html",
]
BROKEN_ASSETS = [f"/static/img/missing-{i}.png" for i in range(1, 7)] + [
    "/static/js/vendor/jquery-1.7.min.js", "/static/css/old-style.css",
]
EXTERNAL_REFERERS = [
    ("https://www.baidu.com/s?wd=Spark+%E6%95%B0%E6%8D%AE%E5%88%86%E6%9E%90", 0.36),
    ("https://www.google.com/", 0.12),
    ("https://weixin.qq.com/", 0.18),
    ("https://www.zhihu.com/question/485123", 0.13),
    ("https://weibo.com/ttarticle/p/show?id=2309404", 0.10),
    ("https://www.csdn.net/nav/big-data", 0.07),
    ("https://www.bing.com/search?q=web+log+analysis", 0.04),
]

# 24 小时访问强度（三个高峰：10 点、15 点、21 点）
HOUR_WEIGHTS = [
    0.75, 0.45, 0.28, 0.20, 0.24, 0.42, 0.85, 1.65,
    2.70, 3.70, 4.30, 3.90, 2.95, 2.75, 3.30, 4.00,
    4.10, 3.55, 3.05, 3.45, 3.85, 4.00, 2.85, 1.55,
]


@dataclass
class Visitor:
    vid: int
    ip: str
    ua: str
    device: str
    weight: float
    region: Tuple[str, str, str, str, str, float, str]
    is_bot: bool = False
    bot_name: str = ""


def _weighted_choice(rng: random.Random, items: Sequence[Tuple[str, float]]) -> str:
    total = sum(w for _, w in items)
    x = rng.random() * total
    acc = 0.0
    for value, weight in items:
        acc += weight
        if x <= acc:
            return value
    return items[-1][0]


def _zipf_pool(rng: random.Random, paths: Sequence[str], alpha: float = 0.85) -> List[Tuple[str, float]]:
    """为页面生成 Zipf 型热度权重，模拟"少数页面占据多数流量"的长尾分布。"""
    return [(p, 1.0 / ((i + 1) ** alpha)) for i, p in enumerate(paths)]


class LogGenerator:
    def __init__(self, seed: int = config.SEED) -> None:
        self.rng = random.Random(seed)
        self.visitors: List[Visitor] = []
        self._used_ips: set[str] = set()
        self._region_weights = [r[5] for r in REGIONS]
        self.landing_pool: List[Tuple[str, float]] = []
        self.content_groups: Dict[str, List[str]] = {}
        self._build_pages()
        self._build_visitors()

    # -------------------------------------------------------------- 初始化
    def _build_pages(self) -> None:
        self.content_groups = {
            "home": ["/", "/index.html"],
            "news": ARTICLES,
            "product": PRODUCTS,
            "tutorial": TUTORIALS,
            "blog": BLOGS,
            "tag": TAGS,
            "search": [f"/search?q={k}" for k in SEARCH_KEYS],
        }
        weights = {"home": 0.30, "news": 0.24, "product": 0.12, "tutorial": 0.10,
                   "blog": 0.08, "tag": 0.06, "search": 0.05}
        for group, paths in self.content_groups.items():
            pool = _zipf_pool(self.rng, paths)
            share = weights[group] / sum(w for _, w in pool)
            self.landing_pool.extend((p, w * share) for p, w in pool)
        # 下载页、登录页作为较低的入口
        self.landing_pool.append(("/download/report-2026.pdf", 0.02))
        self.landing_pool.append(("/login", 0.03))

    def _next_ip(self, prefix: str) -> str:
        while True:
            ip = f"{prefix}.{self.rng.randint(1, 254)}.{self.rng.randint(1, 254)}"
            if ip not in self._used_ips:
                self._used_ips.add(ip)
                return ip

    def _build_visitors(self) -> None:
        rng = self.rng
        for vid in range(config.N_VISITORS):
            region = rng.choices(REGIONS, weights=self._region_weights)[0]
            ip = self._next_ip(region[4])
            roll = rng.random()
            if roll < 0.60:
                device = "桌面端"
                ua = _weighted_choice(rng, [(u, w) for _, u, w in DESKTOP_AGENTS])
            elif roll < 0.97:
                device = "移动端"
                ua = _weighted_choice(rng, [(u, w) for _, u, w in MOBILE_AGENTS])
            else:
                device = "平板"
                ua = [u for n, u, _ in MOBILE_AGENTS if n == "iPad"][0]
            weight = min(4.5, rng.lognormvariate(0.0, 0.55))
            self.visitors.append(Visitor(vid, ip, ua, device, max(0.12, weight), region))

        # 爬虫访客：固定 UA，分布在机房 IP 段
        bot_regions = [r for r in REGIONS if r[6] in ("机房", "云主机")]
        for bid, (name, ua, _w) in enumerate(BOT_AGENTS):
            region = bot_regions[bid % len(bot_regions)]
            ip = self._next_ip(region[4])
            self.visitors.append(Visitor(10_000 + bid, ip, ua, "Bot", 0.0, region, True, name))

    # -------------------------------------------------------------- 时间模型
    @staticmethod
    def _day_factor(day_index: int) -> float:
        weekday = (config.LOG_START_DATE + timedelta(days=day_index)).weekday()
        weekend_factor = 0.78 if weekday >= 5 else 1.0
        growth = 1.0 + 0.015 * day_index
        promo = 2.45 if day_index == config.PROMO_DAY_OFFSET else 1.0
        return weekend_factor * growth * promo

    def _session_start(self, day_index: int) -> datetime:
        rng = self.rng
        hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
        base = datetime.combine(config.LOG_START_DATE + timedelta(days=day_index), datetime.min.time())
        return base + timedelta(hours=hour, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))

    # -------------------------------------------------------------- 页面选择
    def _landing_page(self, promo: bool) -> str:
        if promo and self.rng.random() < 0.35:
            return self.rng.choice(ARTICLES[:6])
        return _weighted_choice(self.rng, self.landing_pool)

    def _next_page(self, current: str) -> Optional[str]:
        rng = self.rng
        roll = rng.random()
        if roll < 0.14:
            return None  # 结束会话
        group = None
        for name, paths in self.content_groups.items():
            if current in paths:
                group = name
                break
        if roll < 0.60 and group and group not in ("home",):
            return rng.choice(self.content_groups[group])
        if roll < 0.70:
            return rng.choice(self.content_groups["home"])
        if roll < 0.76:
            return rng.choice(self.content_groups["search"])
        if roll < 0.94:
            return _weighted_choice(rng, self.landing_pool)
        return "/download/report-2026.pdf"

    # -------------------------------------------------------------- 响应模型
    def _response(self, path: str, is_bot: bool) -> Tuple[int, int]:
        rng = self.rng
        if path in BROKEN_PAGES:
            return (403 if path.startswith("/admin") else 404), rng.randint(180, 900)
        if path in BROKEN_ASSETS:
            return 404, rng.randint(150, 600)
        if path in ("/old/index.html", "/news/2019/archive-01.html"):
            return 301, rng.randint(180, 260)
        if path.startswith("/static/") or path == "/favicon.ico":
            if rng.random() < 0.055:
                return 304, 0
            return 200, self._size_of(path)
        if path.startswith("/api/"):
            if rng.random() < 0.03:
                return 500, rng.randint(300, 1200)
            return 200, int(rng.lognormvariate(math.log(1_800), 0.5))
        if path.startswith("/download/"):
            return 200, int(rng.lognormvariate(math.log(4_600_000), 0.15))
        return 200, self._size_of(path)

    def _size_of(self, path: str) -> int:
        rng = self.rng
        if path.startswith("/static/img/"):
            base = 356_000
        elif path.endswith(".css"):
            base = 58_000
        elif path.endswith(".js"):
            base = 260_000
        elif path.endswith(".woff2"):
            base = 45_000
        elif path == "/favicon.ico":
            base = 4_286
        elif path.startswith("/search"):
            base = 18_000
        elif path.startswith("/tag/"):
            base = 24_000
        elif path.startswith("/tutorial/"):
            base = 48_000
        elif path.startswith("/blog/"):
            base = 31_000
        elif path.startswith("/product/"):
            base = 27_000
        elif path.startswith("/news/"):
            base = 36_000
        elif path == "/login":
            base = 11_000
        else:
            base = 62_000
        return int(rng.lognormvariate(math.log(base), 0.28))

    def _response_time(self, path: str) -> float:
        rng = self.rng
        if path.startswith("/static/"):
            mu, sigma = math.log(0.02), 0.45
        elif path.startswith("/api/"):
            mu, sigma = math.log(0.09), 0.55
        elif path.startswith("/download/"):
            mu, sigma = math.log(1.4), 0.5
        elif path.startswith("/news/") or path.startswith("/tutorial/"):
            mu, sigma = math.log(0.18), 0.45
        else:
            mu, sigma = math.log(0.12), 0.45
        return min(6.0, max(0.004, rng.lognormvariate(mu, sigma)))

    # -------------------------------------------------------------- 会话生成
    def _assets_for(self, path: str) -> List[str]:
        rng = self.rng
        if not (path.endswith(".html") or path in ("/", "/login") or path.startswith("/search")):
            return []
        count = rng.choices([2, 3, 4, 5], weights=[0.25, 0.4, 0.25, 0.1])[0]
        chosen: List[str] = []
        pool = [(p, w) for p, _size, w in ASSETS]
        for _ in range(count):
            template = _weighted_choice(rng, pool)
            asset = template.format(rng.randint(1, 6)) if "{}" in template else template
            if asset not in chosen:
                chosen.append(asset)
        return chosen

    def _human_session(self, visitor: Visitor, start: datetime, promo: bool) -> List[tuple]:
        rng = self.rng
        n_pages = min(12, 1 + int(rng.expovariate(0.42)))
        t = start
        referer = _weighted_choice(rng, [(r, w) for r, w in EXTERNAL_REFERERS]) if rng.random() < 0.58 else "-"
        events: List[tuple] = []
        path = self._landing_page(promo)
        for idx in range(n_pages):
            method = "GET"
            if path == "/login" and rng.random() < 0.7:
                method = "POST"
            elif path.startswith("/api/") and rng.random() < 0.5:
                method = "POST"
            status, size = self._response(path, False)
            events.append((t, visitor.ip, method, path, status, size, referer,
                           visitor.ua, self._response_time(path)))

            for asset in self._assets_for(path):
                t_asset = t + timedelta(seconds=rng.uniform(0.01, 0.4))
                status_a, size_a = self._response(asset, False)
                events.append((t_asset, visitor.ip, "GET", asset, status_a, size_a,
                               f"https://{config.SITE_DOMAIN}{path}", visitor.ua,
                               self._response_time(asset)))

            t = t + timedelta(seconds=rng.uniform(6, 160) if idx < n_pages - 1 else rng.uniform(1, 15))

            if rng.random() < 0.05:  # 偶发的坏链接访问
                broken = rng.choice(BROKEN_PAGES + BROKEN_ASSETS)
                status_b, size_b = self._response(broken, False)
                events.append((t, visitor.ip, "GET", broken, status_b, size_b,
                               f"https://{config.SITE_DOMAIN}{path}", visitor.ua,
                               self._response_time(broken)))
                t = t + timedelta(seconds=rng.uniform(1, 6))

            referer = f"https://{config.SITE_DOMAIN}{path}"
            nxt = self._next_page(path)
            if nxt is None:
                break
            path = nxt
        return events

    def _bot_session(self, bot: Visitor, start: datetime) -> List[tuple]:
        rng = self.rng
        events: List[tuple] = []
        t = start
        n = rng.randint(12, 45)
        for _ in range(n):
            if rng.random() < 0.84:
                path = rng.choice(ARTICLES + PRODUCTS + TUTORIALS + BLOGS)
            else:
                path = rng.choice(BROKEN_PAGES + BROKEN_ASSETS)
            status, size = self._response(path, True)
            events.append((t, bot.ip, "GET", path, status, size, "-", bot.ua,
                           self._response_time(path) * 0.5))
            t = t + timedelta(seconds=rng.uniform(0.3, 4.0))
        return events

    # -------------------------------------------------------------- 主流程
    def generate(self) -> List[tuple]:
        rng = self.rng
        events: List[tuple] = []
        humans = [v for v in self.visitors if not v.is_bot]
        bots = [v for v in self.visitors if v.is_bot]

        for day in range(config.LOG_DAYS):
            factor = self._day_factor(day)
            promo = day == config.PROMO_DAY_OFFSET
            for v in humans:
                p = min(0.93, 0.33 * v.weight * factor)
                if rng.random() < p:
                    for _ in range(1 + (1 if rng.random() < 0.16 else 0)):
                        events.extend(self._human_session(v, self._session_start(day), promo))
            for bot in bots:
                for _ in range(rng.randint(1, 3)):
                    events.extend(self._bot_session(bot, self._session_start(day)))

        events.sort(key=lambda e: e[0])
        return events


def _format_line(event: tuple) -> str:
    ts, ip, method, path, status, size, referer, ua, rt = event
    stamp = ts.strftime("%d/%b/%Y:%H:%M:%S +0800")
    return f'{ip} - - [{stamp}] "{method} {path} HTTP/1.1" {status} {size} "{referer}" "{ua}" {rt:.3f}'


def _write_ip2region(generator: LogGenerator) -> int:
    config.IP_REGION_FILE.parent.mkdir(parents=True, exist_ok=True)
    with config.IP_REGION_FILE.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["ip", "country", "province", "city", "isp", "network"])
        for v in generator.visitors:
            country, province, city, isp, _prefix, _w, network = v.region
            writer.writerow([v.ip, country, province, city, isp, network])
    return len(generator.visitors)


def generate_all(force: bool = False) -> Dict[str, object]:
    """生成日志与 IP 归属表，返回概要统计。"""
    config.ensure_dirs()
    if config.LOG_FILE.exists() and not force:
        with config.LOG_FILE.open("rb") as fh:
            lines = sum(1 for _ in fh)
        print(f"[generate] 已存在 {config.LOG_FILE.name}（{lines:,} 行），跳过生成。")
        return {"requests": lines, "skipped": True}

    gen = LogGenerator()
    print(f"[generate] 访客 {len(gen.visitors)} 个（含爬虫），开始生成 {config.LOG_DAYS} 天日志 ...")
    events = gen.generate()

    with config.LOG_FILE.open("w", encoding="utf-8", newline="\n") as fh:
        for event in events:
            fh.write(_format_line(event))
            fh.write("\n")

    with config.SAMPLE_LOG_FILE.open("w", encoding="utf-8", newline="\n") as fh:
        for event in events[:4000]:
            fh.write(_format_line(event))
            fh.write("\n")

    n_ip = _write_ip2region(gen)

    n_pv = sum(1 for e in events if "/static/" not in e[3] and not e[3].endswith(".ico"))
    n_error = sum(1 for e in events if e[4] >= 400)
    total_bytes = sum(e[5] for e in events)
    summary = {
        "requests": len(events),
        "page_views": n_pv,
        "error_requests": n_error,
        "total_bytes": total_bytes,
        "visitors": len(gen.visitors),
        "ips": n_ip,
        "days": config.LOG_DAYS,
        "skipped": False,
    }
    print(f"[generate] 完成：{len(events):,} 条请求，{n_pv:,} 次页面访问，"
          f"错误请求 {n_error:,} 条，总流量 {total_bytes / 1024 ** 3:.2f} GB，IP {n_ip} 个。")
    return summary


if __name__ == "__main__":  # pragma: no cover
    generate_all(force=True)
