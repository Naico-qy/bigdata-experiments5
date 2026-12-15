"""日志解析与会话化：把 Apache 访问日志变成结构化表格。

流程：
1. 正则解析 Combined 格式（额外包含响应耗时字段），得到 IP/时间/URL/状态码/字节数/来源/UA；
2. 关联 IP 归属地表（模拟 ip2region 离线库）补充省份/城市/运营商；
3. 解析 UA 得到浏览器、操作系统、设备类型与爬虫标识；
4. 识别页面类型（首页/新闻/产品/教程/博客/标签/搜索/账号/下载/接口/静态资源）；
5. 依据 30 分钟不活跃阈值切分会话，沉淀会话级指标（时长、页面数、入口页、跳出）。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Dict, List, Tuple
from urllib.parse import urlparse

import numpy as np
import pandas as pd

import config
from .ua_parser import parse_ua

LOG_RE = re.compile(
    r'(?P<ip>\S+)\s+\S+\s+\S+\s+\[(?P<time>[^\]]+)\]\s+'
    r'"(?P<method>[A-Z]+)\s+(?P<path>\S+)\s+[^"]*"\s+'
    r'(?P<status>\d{3})\s+(?P<bytes>\d+|-)\s+'
    r'"(?P<referer>[^"]*)"\s+"(?P<ua>[^"]*)"'
    r'(?:\s+(?P<rt>[\d.]+))?'
)

PAGE_RULES: List[Tuple[str, str]] = [
    ("/news/", "新闻资讯"),
    ("/product/", "产品详情"),
    ("/tutorial/", "教程文档"),
    ("/blog/", "技术博客"),
    ("/tag/", "标签专题"),
    ("/search", "搜索页"),
    ("/login", "账号页"),
    ("/register", "账号页"),
    ("/download/", "下载页"),
    ("/api/", "数据接口"),
]

SEARCH_HOSTS = ("baidu.", "google.", "bing.", "sogou.", "so.com", "sm.cn", "yahoo.")
SOCIAL_HOSTS = ("weibo.", "zhihu.", "douyin.", "wechat", "qq.com", "twitter.", "facebook.",
                "linkedin.", "reddit.", "xiaohongshu.")


def classify_page(path: str) -> str:
    clean = path.split("?")[0]
    if clean in ("/", "/index.html"):
        return "首页"
    if clean.startswith("/static/") or clean.endswith((".css", ".js", ".png", ".jpg",
                                                      ".svg", ".ico", ".woff2")):
        return "静态资源"
    for prefix, label in PAGE_RULES:
        if clean.startswith(prefix):
            return label
    return "其他页面"


def classify_referer(referer: str) -> Tuple[str, str]:
    """返回 (来源域名, 来源类型)。"""
    if not referer or referer == "-":
        return "(direct)", "直接访问"
    host = urlparse(referer).netloc.lower()
    if not host:
        return "(direct)", "站内跳转"
    host = host.split(":")[0]
    if config.SITE_DOMAIN in host:
        return host, "站内跳转"
    if any(token in host for token in SEARCH_HOSTS):
        return host, "搜索引擎"
    if any(token in host for token in SOCIAL_HOSTS):
        return host, "社交媒体"
    return host, "外部链接"


def _status_class(status: int) -> str:
    return f"{status // 100}xx"


def parse_log(path=None, limit: int | None = None) -> pd.DataFrame:
    path = path or config.LOG_FILE
    rows: List[dict] = []
    skipped = 0
    ua_cache: Dict[str, Dict[str, str]] = {}
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = LOG_RE.match(line)
            if not m:
                skipped += 1
                continue
            gd = m.groupdict()
            ua = gd["ua"]
            if ua not in ua_cache:
                ua_cache[ua] = parse_ua(ua)
            info = ua_cache[ua]
            host, ref_type = classify_referer(gd["referer"])
            page = classify_page(gd["path"])
            rows.append({
                "ip": gd["ip"],
                "time": gd["time"],
                "method": gd["method"],
                "path": gd["path"],
                "page_group": page,
                "status": int(gd["status"]),
                "bytes": 0 if gd["bytes"] == "-" else int(gd["bytes"]),
                "referer": gd["referer"],
                "referer_domain": host,
                "referer_type": ref_type,
                "ua": ua,
                "browser": info["browser"],
                "os": info["os"],
                "device": info["device"],
                "is_bot": info["is_bot"] == "1",
                "response_ms": float(gd["rt"] or 0.0) * 1000.0,
            })
            if limit and len(rows) >= limit:
                break
    df = pd.DataFrame(rows)
    df.attrs["skipped"] = skipped
    df.attrs["ua_cache"] = len(ua_cache)
    return df


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """补充时间维度、状态码分组、地域归属等派生字段。"""
    df["ts"] = (pd.to_datetime(df["time"], format="%d/%b/%Y:%H:%M:%S %z", utc=True)
                .dt.tz_convert("Asia/Shanghai").dt.tz_localize(None))
    df["date"] = df["ts"].dt.strftime("%Y-%m-%d")
    df["hour"] = df["ts"].dt.hour.astype("int8")
    df["weekday"] = df["ts"].dt.weekday.astype("int8")
    df["status_class"] = df["status"].map(_status_class)
    df["is_static"] = df["page_group"] == "静态资源"
    df["is_api"] = df["page_group"] == "数据接口"
    df["is_pageview"] = (~df["is_static"]) & (~df["is_api"]) & (df["status"] < 400)
    df["is_human"] = ~df["is_bot"]

    region = pd.read_csv(config.IP_REGION_FILE)
    df = df.merge(region, on="ip", how="left")
    for col in ("country", "province", "city", "isp", "network"):
        df[col] = df[col].fillna("未知")
    return df


def sessionize(df: pd.DataFrame, timeout_minutes: int = config.SESSION_TIMEOUT_MINUTES):
    """按"同一 IP + 30 分钟不活跃"切分会话，返回 (明细表, 会话表)。"""
    df = df.sort_values(["ip", "ts"], kind="mergesort").reset_index(drop=True)
    gap = df["ts"].diff().dt.total_seconds()
    new_ip = df["ip"] != df["ip"].shift()
    timeout = timeout_minutes * 60.0
    new_session = new_ip | gap.isna() | (gap > timeout)
    df["session_seq"] = new_session.cumsum().astype("int64")
    start = df.groupby("session_seq")["ts"].transform("min")
    df["session_id"] = (df["ip"] + "_" + start.dt.strftime("%Y%m%d%H%M%S"))

    grp = df.groupby("session_seq", sort=True)
    sessions = grp.agg(
        ip=("ip", "first"),
        session_id=("session_id", "first"),
        start=("ts", "min"),
        end=("ts", "max"),
        requests=("path", "size"),
        pv=("is_pageview", "sum"),
        bytes=("bytes", "sum"),
        errors=("status", lambda s: int((s >= 400).sum())),
        avg_ms=("response_ms", "mean"),
        device=("device", "first"),
        os=("os", "first"),
        browser=("browser", "first"),
        province=("province", "first"),
        city=("city", "first"),
        referer_type=("referer_type", "first"),
        is_bot=("is_bot", "first"),
    ).reset_index()

    landing = (df[df["is_pageview"]].groupby("session_seq")["path"].first()
               .rename("landing"))
    sessions = sessions.merge(landing, on="session_seq", how="left")
    sessions["landing"] = sessions["landing"].fillna("-")
    sessions["duration"] = (sessions["end"] - sessions["start"]).dt.total_seconds()
    sessions["bounce"] = sessions["pv"] <= 1
    sessions["date"] = sessions["start"].dt.strftime("%Y-%m-%d")
    sessions["hour"] = sessions["start"].dt.hour.astype("int8")
    first_seq = sessions.groupby("ip")["session_seq"].transform("min")
    sessions["is_new_visitor"] = sessions["session_seq"] == first_seq

    df["session_pv"] = df["session_seq"].map(sessions.set_index("session_seq")["pv"])
    df["session_seconds"] = df["session_seq"].map(sessions.set_index("session_seq")["duration"])
    df["is_bounce"] = df["session_seq"].map(sessions.set_index("session_seq")["bounce"])
    df["is_new_visitor"] = df["session_seq"].map(sessions.set_index("session_seq")["is_new_visitor"])
    return df, sessions


def run(force: bool = False):
    config.ensure_dirs()
    parquet = config.PROCESSED_DIR / "weblog.parquet"
    session_parquet = config.PROCESSED_DIR / "sessions.parquet"
    if parquet.exists() and session_parquet.exists() and not force:
        df = pd.read_parquet(parquet)
        sessions = pd.read_parquet(session_parquet)
        print(f"[preprocess] 复用已有结果：{len(df):,} 条请求 / {len(sessions):,} 个会话")
        return df, sessions

    print(f"[preprocess] 解析 {config.LOG_FILE} ...")
    df = parse_log()
    print(f"  解析成功 {len(df):,} 行，跳过 {df.attrs.get('skipped', 0)} 行，"
          f"UA 去重后 {df.attrs.get('ua_cache', 0)} 种")
    df = enrich(df)
    df, sessions = sessionize(df)
    df.drop(columns=["time"]).to_parquet(parquet, index=False)
    sessions.to_parquet(session_parquet, index=False)
    print(f"  会话化完成：{len(sessions):,} 个会话，平均 "
          f"{sessions['pv'].mean():.2f} PV/会话，平均时长 "
          f"{sessions['duration'].mean():.0f} 秒")
    print(f"  写入 {parquet.name} / {session_parquet.name}")
    return df, sessions


if __name__ == "__main__":  # pragma: no cover
    run(force=True)
