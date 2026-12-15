"""WebInsight 可视化大屏：Flask 后端。

启动方式（项目根目录 实验5/）：
    python -m webinsight.webapp --port 5000
页面：
    /            总览大屏（流量趋势 / 设备 / 地域 / 健康度）
    /behavior    用户行为与转化（漏斗 / 桑基图 / 热力图 / 会话质量）
    /content     内容与来源分析（热门页面 / 来源 / 错误 / 爬虫）
    /recommend   个性化推荐（模型对比 / 消融实验 / 推荐明细查询）
接口：
    /api/analytics       日志分析全量 JSON
    /api/metrics         推荐模型评估 JSON
    /api/users           可选用户列表
    /api/recommend?user= 单个用户 Top-N 推荐
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, Optional

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flask import Flask, jsonify, render_template, request  # noqa: E402

import config  # noqa: E402

app = Flask(
    __name__,
    template_folder=str(BASE / "web" / "templates"),
    static_folder=str(BASE / "web" / "static"),
)
app.json.ensure_ascii = False

_CACHE: Dict[str, tuple] = {}


def load_json(path: Path) -> Optional[dict]:
    """带 mtime 校验的 JSON 读取，避免每次刷新都重新解析大文件。"""
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    cached = _CACHE.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    _CACHE[str(path)] = (mtime, data)
    return data


def analytics():
    return load_json(config.ANALYTICS_JSON)


def metrics():
    return load_json(config.METRICS_JSON)


def recommendations():
    return load_json(config.RECOMMEND_JSON)


@app.route("/")
def page_overview():
    return render_template("overview.html", page="overview",
                           has_data=analytics() is not None)


@app.route("/behavior")
def page_behavior():
    return render_template("behavior.html", page="behavior",
                           has_data=analytics() is not None)


@app.route("/content")
def page_content():
    return render_template("content.html", page="content",
                           has_data=analytics() is not None)


@app.route("/recommend")
def page_recommend():
    return render_template("recommend.html", page="recommend",
                           has_metrics=metrics() is not None)


@app.route("/api/analytics")
def api_analytics():
    data = analytics()
    if data is None:
        return jsonify({"error": "analytics.json 不存在，请先运行 python -m webinsight.analytics"}), 404
    return jsonify(data)


@app.route("/api/metrics")
def api_metrics():
    data = metrics()
    if data is None:
        return jsonify({"error": "metrics.json 不存在，请先运行 python -m webinsight.recommend.train"}), 404
    return jsonify(data)


@app.route("/api/users")
def api_users():
    data = recommendations()
    if data is None:
        return jsonify({"error": "recommendations.json 不存在"}), 404
    users = [{"userId": u["userId"], "train_count": u["train_count"],
              "cold_start": u["cold_start"]} for u in data["users"]]
    return jsonify({"k": data.get("k", 10), "users": users})


@app.route("/api/recommend")
def api_recommend():
    data = recommendations()
    if data is None:
        return jsonify({"error": "recommendations.json 不存在"}), 404
    raw = request.args.get("user", "")
    try:
        user_id = int(raw)
    except ValueError:
        return jsonify({"error": f"非法用户 ID: {raw!r}"}), 400
    k = request.args.get("k", type=int) or config.RECOMMEND_TOPN
    for user in data["users"]:
        if user["userId"] == user_id:
            return jsonify({**{kk: vv for kk, vv in user.items() if kk != "items"},
                            "k": k, "items": user["items"][:k]})
    return jsonify({"error": f"用户 {user_id} 不在 MovieLens 数据集中"}), 404


@app.route("/api/overview")
def api_overview():
    """KPI 卡片 + 模型摘要，供大屏首屏快速渲染。"""
    a, m = analytics(), metrics()
    if a is None:
        return jsonify({"error": "analytics.json 不存在"}), 404
    best = None
    if m:
        best = max(m["model_comparison"], key=lambda r: r["ndcg@10"])
    return jsonify({"kpis": a["kpis"], "generated_at": a["generated_at"],
                    "best_model": best})


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "analytics": config.ANALYTICS_JSON.exists(),
        "metrics": config.METRICS_JSON.exists(),
        "recommendations": config.RECOMMEND_JSON.exists(),
        "db": config.DB_PATH.exists(),
    })


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="WebInsight 可视化大屏")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    print(f"[web] WebInsight 大屏启动：http://{args.host}:{args.port}/")
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)


if __name__ == "__main__":  # pragma: no cover
    main()
