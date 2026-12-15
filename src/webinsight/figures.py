"""把 analytics.json / metrics.json 渲染为报告用图表（PNG）。

用法（项目根目录）：
    python -m webinsight.figures
产物：output/figures/*.png
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import config  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 130
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.25
plt.rcParams["axes.spines.top"] = False
plt.rcParams["axes.spines.right"] = False

CYAN, BLUE, PURPLE, GREEN, ORANGE, RED = (
    "#1f9ed1", "#3d6fd6", "#8257d8", "#22a06b", "#e08a1e", "#d64550")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _save(fig, name: str) -> Path:
    config.FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    out = config.FIGURE_DIR / name
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"  [figure] {out.name}")
    return out


def fig_traffic(a: dict) -> None:
    daily = a["daily"]
    dates = [d["date"][5:] for d in daily]
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    ax.bar(dates, [d["pv"] for d in daily], color=CYAN, alpha=0.75, label="PV")
    ax.set_ylabel("页面浏览量 PV")
    ax2 = ax.twinx()
    ax2.plot(dates, [d["uv"] for d in daily], color=ORANGE, marker="o", ms=3, lw=1.4, label="UV")
    ax2.plot(dates, [d["sessions"] for d in daily], color=PURPLE, ls="--", lw=1.4, label="会话数")
    ax2.set_ylabel("UV / 会话数")
    ax2.grid(False)
    ax.set_xticks(dates[::3])
    ax.tick_params(axis="x", rotation=30, labelsize=8)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8, ncol=3)
    ax.set_title("全站每日流量趋势", fontsize=10)
    _save(fig, "fig01_traffic.png")


def fig_heatmap(a: dict) -> None:
    hm = a["heatmap"]
    values = np.array(hm["values"], dtype=float)
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    im = ax.imshow(values, aspect="auto", cmap="YlGnBu")
    ax.set_yticks(range(len(hm["weekdays"])), hm["weekdays"], fontsize=8)
    ax.set_xticks(range(0, 24, 2), hm["hours"][::2], fontsize=8)
    ax.set_xlabel("小时")
    ax.grid(False)
    fig.colorbar(im, ax=ax, shrink=0.85, label="请求数")
    ax.set_title("访问热力图（周 × 小时）", fontsize=10)
    _save(fig, "fig02_heatmap.png")


def fig_funnel(a: dict) -> None:
    stages = a["funnel"]
    fig, ax = plt.subplots(figsize=(4.6, 2.8))
    names = [s["stage"] for s in stages]
    vals = [s["sessions"] for s in stages]
    colors = [CYAN, BLUE, PURPLE, GREEN]
    ax.barh(names[::-1], vals[::-1], color=colors[::-1], alpha=0.85)
    for i, v in enumerate(vals[::-1]):
        ax.text(v, i, f" {v:,}", va="center", fontsize=8)
    ax.set_xlabel("会话数")
    ax.tick_params(labelsize=8)
    ax.set_title("访问转化漏斗", fontsize=10)
    _save(fig, "fig03_funnel.png")


def fig_devices(a: dict) -> None:
    rows = a["devices"]
    fig, ax = plt.subplots(figsize=(3.6, 2.8))
    ax.pie([r["requests"] for r in rows], labels=[r["device"] for r in rows],
           autopct="%1.1f%%", startangle=120,
           colors=[CYAN, BLUE, PURPLE, GREEN, ORANGE], textprops={"fontsize": 8})
    ax.set_title("终端设备分布", fontsize=10)
    ax.grid(False)
    _save(fig, "fig04_devices.png")


def fig_model_compare(m: dict) -> None:
    rows = m["model_comparison"]
    names = [r["model"].split("（")[0] for r in rows]
    fig, ax = plt.subplots(figsize=(7.0, 3.1))
    x = np.arange(len(rows))
    ax.bar(x - 0.2, [r["rmse"] for r in rows], width=0.4, color=BLUE, alpha=0.85, label="RMSE")
    ax.set_ylabel("RMSE（越低越好）")
    ax.set_ylim(0.8, max(r["rmse"] for r in rows) + 0.06)
    ax2 = ax.twinx()
    ax2.plot(x + 0.0, [r["ndcg@10"] for r in rows], color=GREEN, marker="o", ms=5, lw=1.6,
             label="NDCG@10")
    ax2.set_ylabel("NDCG@10（越高越好）")
    ax2.grid(False)
    ax.set_xticks(x, names, rotation=18, ha="right", fontsize=8)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=8, loc="upper right")
    ax.set_title("模型对比：评分准确度与 Top-10 排序质量", fontsize=10)
    _save(fig, "fig05_model_compare.png")


def fig_ablation(m: dict) -> None:
    rows = m["ablation"]
    x = np.arange(len(rows))
    fig, ax = plt.subplots(figsize=(7.0, 3.1))
    ax.bar(x, [r["rmse"] for r in rows], width=0.5, color=PURPLE, alpha=0.8, label="RMSE")
    ax.set_ylabel("RMSE")
    ax.set_ylim(0.8, max(r["rmse"] for r in rows) + 0.05)
    ax2 = ax.twinx()
    ax2.plot(x, [r["ndcg@10"] for r in rows], color=ORANGE, marker="s", ms=5, lw=1.6,
             label="NDCG@10")
    ax2.plot(x, [r["coverage"] for r in rows], color=CYAN, marker="^", ms=5, lw=1.4, ls="--",
             label="覆盖率")
    ax2.set_ylabel("NDCG@10 / 覆盖率")
    ax2.grid(False)
    ax.set_xticks(x, [r["model"] for r in rows], rotation=16, ha="right", fontsize=8)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=8, loc="upper center")
    ax.set_title("消融实验：逐项改进的效果", fontsize=10)
    _save(fig, "fig06_ablation.png")


def fig_als_curve(m: dict) -> None:
    hist = m["als_history"]
    iters = [h["iter"] for h in hist]
    fig, ax = plt.subplots(figsize=(4.8, 2.8))
    ax.plot(iters, [h["train_rmse"] for h in hist], color=BLUE, marker="o", ms=3, label="训练集")
    ax.plot(iters, [h["valid_rmse"] for h in hist], color=ORANGE, marker="s", ms=3,
            ls="--", label="验证集")
    ax.set_xlabel("迭代轮次")
    ax.set_ylabel("RMSE")
    ax.legend(fontsize=8)
    ax.set_title("ALS 训练收敛曲线", fontsize=10)
    _save(fig, "fig07_als_curve.png")


def run() -> None:
    config.ensure_dirs()
    analytics = _load(config.ANALYTICS_JSON)
    fig_traffic(analytics)
    fig_heatmap(analytics)
    fig_funnel(analytics)
    fig_devices(analytics)
    if config.METRICS_JSON.exists():
        metrics = _load(config.METRICS_JSON)
        fig_model_compare(metrics)
        fig_ablation(metrics)
        fig_als_curve(metrics)
    else:
        print("  [figure] 跳过推荐图表（metrics.json 不存在）")
    print(f"[figures] 图表输出目录：{config.FIGURE_DIR}")


if __name__ == "__main__":  # pragma: no cover
    run()
