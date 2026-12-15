"""指标聚合：从结构化日志生成大屏所需的全部图表数据。

输出：
    output/analytics.json   前端直接消费的 JSON（各图表 dataset + KPI）
    output/webinsight.db    SQLite 明细表（便于用 SQL 复核、答辩演示）
"""
from __future__ import annotations

import json
import time
from typing import Dict, List

import numpy as np
import pandas as pd

import config
from . import warehouse

WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
CONTENT_GROUPS = ["新闻资讯", "产品详情", "教程文档", "技术博客", "标签专题"]


def _records(df: pd.DataFrame) -> List[dict]:
    """DataFrame → 纯 Python 列表，避免 numpy 类型无法 JSON 序列化。"""
    return json.loads(df.to_json(orient="records", force_ascii=False))


def _kpis(df: pd.DataFrame, sessions: pd.DataFrame) -> Dict[str, object]:
    human = df[df["is_human"]]
    human_sessions = sessions[~sessions["is_bot"]]
    pv = int(human["is_pageview"].sum())
    daily_pv = (human[human["is_pageview"]].groupby("date").size())
    half = max(len(daily_pv) // 2, 1)
    early, late = daily_pv.iloc[:half].sum(), daily_pv.iloc[half:].sum()
    hourly = human.groupby("hour").size()
    return {
        "requests": int(len(df)),
        "human_requests": int(len(human)),
        "pv": pv,
        "uv": int(human["ip"].nunique()),
        "sessions": int(len(human_sessions)),
        "bytes_gb": round(float(df["bytes"].sum()) / 1024 ** 3, 2),
        "avg_rt_ms": round(float(df["response_ms"].mean()), 1),
        "p95_rt_ms": round(float(df["response_ms"].quantile(0.95)), 1),
        "error_rate": round(float((df["status"] >= 400).mean()) * 100, 2),
        "bounce_rate": round(float(human_sessions["bounce"].mean()) * 100, 2),
        "pages_per_session": round(float(human_sessions["pv"].mean()), 2),
        "avg_session_min": round(float(human_sessions["duration"].mean()) / 60, 2),
        "bot_share": round(float((~df["is_human"]).mean()) * 100, 2),
        "new_visitor_share": round(float(human_sessions["is_new_visitor"].mean()) * 100, 2),
        "peak_hour": int(hourly.idxmax()),
        "peak_hour_requests": int(hourly.max()),
        "peak_date": str(daily_pv.idxmax()),
        "peak_date_pv": int(daily_pv.max()),
        "pv_growth": round((late - early) / max(early, 1) * 100, 2),
        "days": int(df["date"].nunique()),
        "start_date": str(df["date"].min()),
        "end_date": str(df["date"].max()),
    }


def _hourly(df: pd.DataFrame) -> pd.DataFrame:
    human = df[df["is_human"]]
    rows = human.groupby("hour").agg(
        requests=("path", "size"),
        pv=("is_pageview", "sum"),
        uv=("ip", "nunique"),
        bytes_mb=("bytes", lambda s: round(s.sum() / 1024 ** 2, 2)),
        avg_rt=("response_ms", "mean"),
    ).reindex(range(24), fill_value=0).reset_index()
    rows["avg_rt"] = rows["avg_rt"].round(1)
    rows["pv"] = rows["pv"].astype(int)
    return rows


def _daily(df: pd.DataFrame, sessions: pd.DataFrame) -> pd.DataFrame:
    human = df[df["is_human"]]
    base = human.groupby("date").agg(
        requests=("path", "size"),
        pv=("is_pageview", "sum"),
        uv=("ip", "nunique"),
        bytes_gb=("bytes", lambda s: s.sum() / 1024 ** 3),
        avg_rt=("response_ms", "mean"),
        errors=("status", lambda s: int((s >= 400).sum())),
    )
    sess = sessions[~sessions["is_bot"]].groupby("date").agg(
        sessions=("session_id", "size"),
        bounce_rate=("bounce", lambda s: float(s.mean()) * 100),
        avg_minutes=("duration", lambda s: float(s.mean()) / 60),
    )
    out = base.join(sess).reset_index()
    out["error_rate"] = (out["errors"] / out["requests"] * 100)
    for col in ("bytes_gb", "avg_rt", "bounce_rate", "avg_minutes", "error_rate"):
        out[col] = out[col].round(2)
    out["pv"] = out["pv"].astype(int)
    out["sessions"] = out["sessions"].fillna(0).astype(int)
    return out


def _heatmap(df: pd.DataFrame) -> Dict[str, object]:
    human = df[df["is_human"]]
    pivot = (human.groupby(["weekday", "hour"]).size().unstack(fill_value=0)
             .reindex(index=range(7), columns=range(24), fill_value=0))
    return {"weekdays": WEEKDAY_LABELS, "hours": [f"{h:02d}" for h in range(24)],
            "values": pivot.to_numpy().astype(int).tolist()}


def _status(df: pd.DataFrame) -> tuple:
    exact = (df.groupby("status").size().reset_index(name="count")
             .sort_values("count", ascending=False))
    cls = (df.groupby("status_class").size().reset_index(name="count")
           .sort_values("status_class"))
    return _records(exact), _records(cls)


def _dimension(df: pd.DataFrame, col: str, top: int = 10) -> List[dict]:
    human = df[df["is_human"]]
    out = (human.groupby(col).agg(requests=("path", "size"), pv=("is_pageview", "sum"),
                                  uv=("ip", "nunique"))
           .sort_values("requests", ascending=False).head(top).reset_index())
    out["share"] = (out["requests"] / len(human) * 100).round(2)
    return _records(out)


def _regions(df: pd.DataFrame, top: int = 12) -> List[dict]:
    human = df[df["is_human"]]
    out = (human.groupby("province").agg(requests=("path", "size"),
                                         pv=("is_pageview", "sum"),
                                         uv=("ip", "nunique"),
                                         bytes_mb=("bytes", lambda s: round(s.sum() / 1024 ** 2, 1)))
           .sort_values("requests", ascending=False).head(top).reset_index())
    out["share"] = (out["requests"] / len(human) * 100).round(2)
    return _records(out)


def _top_pages(df: pd.DataFrame, top: int = 10) -> List[dict]:
    human = df[df["is_human"] & df["is_pageview"]]
    out = (human.groupby(["path", "page_group"]).agg(
        pv=("path", "size"), uv=("ip", "nunique"),
        avg_rt=("response_ms", "mean"),
        kb=("bytes", lambda s: round(s.sum() / 1024, 1)))
        .sort_values("pv", ascending=False).head(top).reset_index())
    out["avg_rt"] = out["avg_rt"].round(1)
    out["share"] = (out["pv"] / len(human) * 100).round(2)
    return _records(out)


def _errors(df: pd.DataFrame, top: int = 10) -> List[dict]:
    bad = df[df["status"] >= 400]
    out = (bad.groupby(["path", "status"]).agg(count=("path", "size"),
                                               ips=("ip", "nunique"))
           .sort_values("count", ascending=False).head(top).reset_index())
    out["share"] = (out["count"] / max(len(bad), 1) * 100).round(2)
    return _records(out)


def _slow_pages(df: pd.DataFrame, top: int = 10) -> List[dict]:
    ok = df[df["is_human"] & (~df["is_static"]) & (df["status"] < 400)]
    out = (ok.groupby("path").agg(
        requests=("path", "size"),
        avg_rt=("response_ms", "mean"),
        p95_rt=("response_ms", lambda s: s.quantile(0.95)))
        .query("requests >= 30").sort_values("avg_rt", ascending=False)
        .head(top).reset_index())
    out["avg_rt"] = out["avg_rt"].round(1)
    out["p95_rt"] = out["p95_rt"].round(1)
    return _records(out)


def _referers(df: pd.DataFrame, top: int = 10) -> tuple:
    human = df[df["is_human"]]
    domains = (human.groupby("referer_domain").size().reset_index(name="count")
               .sort_values("count", ascending=False).head(top))
    types = (human.groupby("referer_type").size().reset_index(name="count")
             .sort_values("count", ascending=False))
    for frame in (domains, types):
        frame["share"] = (frame["count"] / len(human) * 100).round(2)
    return _records(domains), _records(types)


def _top_ips(df: pd.DataFrame, top: int = 15) -> List[dict]:
    human = df[df["is_human"]]
    out = (human.groupby("ip").agg(
        requests=("path", "size"), pv=("is_pageview", "sum"),
        bytes_mb=("bytes", lambda s: round(s.sum() / 1024 ** 2, 1)),
        avg_rt=("response_ms", "mean"),
        province=("province", "first"), city=("city", "first"),
        isp=("isp", "first"), device=("device", "first"),
        last_seen=("ts", "max"))
        .sort_values("requests", ascending=False).head(top).reset_index())
    out["avg_rt"] = out["avg_rt"].round(1)
    out["last_seen"] = out["last_seen"].dt.strftime("%Y-%m-%d %H:%M")
    return _records(out)


def _session_hists(sessions: pd.DataFrame) -> Dict[str, object]:
    human = sessions[~sessions["is_bot"]]
    dur_bins = [-1, 10, 30, 60, 180, 300, 600, 1800, np.inf]
    dur_labels = ["<10s", "10-30s", "30s-1m", "1-3m", "3-5m", "5-10m", "10-30m", ">30m"]
    dur = pd.cut(human["duration"], bins=dur_bins, labels=dur_labels).value_counts()
    dur = dur.reindex(dur_labels).reset_index()
    dur.columns = ["bucket", "count"]

    pv = human["pv"].clip(upper=8)
    pv_counts = pv.value_counts().sort_index()
    pv_rows = [{"pages": (str(int(k)) if k < 8 else "8+"), "count": int(v)}
               for k, v in pv_counts.items()]

    hour = (human.groupby("hour").size().reindex(range(24), fill_value=0)
            .reset_index(name="sessions"))
    return {
        "duration_hist": _records(dur),
        "pages_hist": pv_rows,
        "hour_dist": _records(hour.assign(hour=hour["hour"].astype(int))),
        "avg_pages": round(float(human["pv"].mean()), 2),
        "bounce_pages": _records(
            human.groupby("landing").size().reset_index(name="sessions")
            .sort_values("sessions", ascending=False).head(8)),
    }


def _visitor_trend(df: pd.DataFrame, sessions: pd.DataFrame) -> List[dict]:
    human = sessions[~sessions["is_bot"]]
    grouped = (human.groupby(["date", "is_new_visitor"]).size().unstack(fill_value=0))
    grouped = grouped.rename(columns={True: "new", False: "returning"})
    for col in ("new", "returning"):
        if col not in grouped:
            grouped[col] = 0
    uv = df[df["is_human"]].groupby("date")["ip"].nunique()
    out = grouped.reset_index()
    out["uv"] = out["date"].map(uv).fillna(0).astype(int)
    return _records(out[["date", "new", "returning", "uv"]])


def _funnel(df: pd.DataFrame, sessions: pd.DataFrame) -> List[dict]:
    human = sessions[~sessions["is_bot"]]
    pv = df[df["is_pageview"] & df["is_human"]]
    content = set(pv[pv["page_group"].isin(CONTENT_GROUPS)]["session_seq"].unique())
    convert = set(pv[pv["page_group"].isin(["下载页", "数据接口"])]["session_seq"].unique())
    deep = set(human[human["pv"] >= 3]["session_seq"])
    total = len(human)
    stages = [
        ("访问站点", total),
        ("浏览内容", int(human["session_seq"].isin(content).sum())),
        ("深度浏览(≥3页)", int(human["session_seq"].isin(deep).sum())),
        ("下载/接口转化", int(human["session_seq"].isin(convert).sum())),
    ]
    return [{"stage": name, "sessions": count,
             "rate": round(count / max(total, 1) * 100, 2),
             "step_rate": round(count / max(stages[i - 1][1], 1) * 100, 2) if i else 100.0}
            for i, (name, count) in enumerate(stages)]


def _page_sequences(df: pd.DataFrame) -> pd.DataFrame:
    pv = df[df["is_pageview"] & df["is_human"]].sort_values(["session_seq", "ts"])
    pv = pv.assign(next_group=pv.groupby("session_seq")["page_group"].shift(-1))
    pairs = pv.dropna(subset=["next_group"])
    return pairs[pairs["page_group"] != pairs["next_group"]]


def _transitions(df: pd.DataFrame, top: int = 15) -> List[dict]:
    pairs = _page_sequences(df)
    out = (pairs.groupby(["page_group", "next_group"]).size()
           .reset_index(name="count").sort_values("count", ascending=False).head(top))
    out["share"] = (out["count"] / max(len(pairs), 1) * 100).round(2)
    return _records(out)


def _flow(df: pd.DataFrame, top: int = 24) -> Dict[str, object]:
    pairs = _page_sequences(df)
    order = df[df["is_human"]].groupby("page_group").size().sort_values(ascending=False)
    nodes = [name for name in order.index if name != "静态资源"]
    links = (pairs[pairs["page_group"].isin(nodes) & pairs["next_group"].isin(nodes)]
             .groupby(["page_group", "next_group"]).size()
             .reset_index(name="value").sort_values("value", ascending=False).head(top))
    total = float(links["value"].sum())
    return {
        "nodes": [{"name": n} for n in nodes],
        "links": [{"source": r.page_group, "target": r.next_group,
                   "value": int(r.value),
                   "share": round(float(r.value) / max(total, 1) * 100, 2)}
                  for r in links.itertuples()],
    }


def _bots(df: pd.DataFrame) -> Dict[str, object]:
    per_date = (df.groupby(["date", "is_human"]).size().unstack(fill_value=0)
                .rename(columns={True: "human", False: "bot"}))
    for col in ("human", "bot"):
        if col not in per_date:
            per_date[col] = 0
    per_date["bot_share"] = (per_date["bot"] /
                             (per_date["human"] + per_date["bot"]) * 100).round(2)
    bots = df[~df["is_human"]]
    agents = (bots.groupby("browser").agg(
        requests=("path", "size"),
        bytes_mb=("bytes", lambda s: round(s.sum() / 1024 ** 2, 1)),
        ips=("ip", "nunique"))
        .sort_values("requests", ascending=False).head(8).reset_index())
    agents["share"] = (agents["requests"] / max(len(bots), 1) * 100).round(2)
    return {
        "trend": _records(per_date.reset_index()),
        "agents": _records(agents),
        "requests": int(len(bots)),
        "ips": int(bots["ip"].nunique()),
        "share": round(float(len(bots)) / max(len(df), 1) * 100, 2),
    }


def _response_dist(df: pd.DataFrame) -> List[dict]:
    human = df[df["is_human"]]
    bins = [-1, 50, 100, 200, 300, 500, 1000, 3000, np.inf]
    labels = ["<50ms", "50-100ms", "100-200ms", "200-300ms",
              "300-500ms", "0.5-1s", "1-3s", ">3s"]
    counts = pd.cut(human["response_ms"], bins=bins, labels=labels).value_counts()
    counts = counts.reindex(labels).fillna(0).astype(int)
    total = max(len(human), 1)
    return [{"bucket": lb, "count": int(v), "share": round(int(v) / total * 100, 2)}
            for lb, v in counts.items()]


def collect(force: bool = False) -> Dict[str, object]:
    """聚合所有图表数据，返回可直接 JSON 化的字典。"""
    from . import preprocess

    df, sessions = preprocess.run(force=force)
    status_exact, status_class = _status(df)
    domains, ref_types = _referers(df)
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "site": {"name": config.SITE_NAME, "domain": config.SITE_DOMAIN},
        "meta": {
            "requests": int(len(df)),
            "sessions": int(len(sessions)),
            "ua_kinds": int(df["ua"].nunique()),
            "ip_kinds": int(df["ip"].nunique()),
            "timeout_minutes": config.SESSION_TIMEOUT_MINUTES,
        },
        "kpis": _kpis(df, sessions),
        "hourly": _records(_hourly(df)),
        "daily": _records(_daily(df, sessions)),
        "heatmap": _heatmap(df),
        "status": status_exact,
        "status_class": status_class,
        "browsers": _dimension(df, "browser"),
        "os": _dimension(df, "os"),
        "devices": _dimension(df, "device"),
        "regions": _regions(df),
        "cities": _dimension(df, "city", 10),
        "isps": _dimension(df, "isp", 8),
        "top_pages": _top_pages(df),
        "page_groups": _dimension(df, "page_group", 12),
        "errors": _errors(df),
        "slow_pages": _slow_pages(df),
        "referer_domains": domains,
        "referer_types": ref_types,
        "top_ips": _top_ips(df),
        "session_stats": _session_hists(sessions),
        "visitor_trend": _visitor_trend(df, sessions),
        "funnel": _funnel(df, sessions),
        "transitions": _transitions(df),
        "flow": _flow(df),
        "bots": _bots(df),
        "response_dist": _response_dist(df),
    }


def run(force: bool = False) -> Dict[str, object]:
    config.ensure_dirs()
    started = time.time()
    payload = collect(force=force)
    config.ANALYTICS_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    df = pd.read_parquet(config.PROCESSED_DIR / "weblog.parquet")
    sessions = pd.read_parquet(config.PROCESSED_DIR / "sessions.parquet")
    tables = {
        "fact_requests": df.head(5000),
        "dim_sessions": sessions.head(5000),
        "agg_hourly": pd.DataFrame(payload["hourly"]),
        "agg_daily": pd.DataFrame(payload["daily"]),
        "agg_top_pages": pd.DataFrame(payload["top_pages"]),
        "agg_regions": pd.DataFrame(payload["regions"]),
        "agg_errors": pd.DataFrame(payload["errors"]),
        "agg_transitions": pd.DataFrame(payload["transitions"]),
    }
    warehouse.write_tables(tables)

    kpi = payload["kpis"]
    print(f"[analytics] PV={kpi['pv']:,}  UV={kpi['uv']:,}  会话={kpi['sessions']:,}  "
          f"跳出率={kpi['bounce_rate']}%  错误率={kpi['error_rate']}%  "
          f"爬虫占比={kpi['bot_share']}%")
    print(f"  写入 {config.ANALYTICS_JSON.name} 与 {config.DB_PATH.name}，"
          f"耗时 {time.time() - started:.1f}s")
    return payload


if __name__ == "__main__":  # pragma: no cover
    run(force=False)
