"""WebInsight 一键流水线：日志生成 → 解析会话化 → 指标聚合 → 数仓 → 推荐训练 → 图表导出。

用法（项目根目录 实验5/）：
    python run_all.py              # 全流程（复用已有原始日志）
    python run_all.py --regenerate # 重新生成模拟访问日志
    python run_all.py --skip-train # 只跑日志分析与图表
    python run_all.py --serve      # 跑完后直接启动 Web 大屏
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "src"))

# Windows 中文控制台默认 GBK，直接打印 ✓/✗ 会抛 UnicodeEncodeError；
# 这里统一改用 GBK 兼容符号（√ / ×）并加上兜底替换，保证重定向日志时不中断。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):  # 非文本流 / 极旧版本 Python
        pass


def _timed(label: str, fn, *args, **kwargs):
    print(f"\n=== {label} ===")
    t0 = time.time()
    result = fn(*args, **kwargs)
    print(f"--- {label} 完成，用时 {time.time() - t0:.1f}s")
    return result


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="WebInsight 全流程流水线")
    parser.add_argument("--regenerate", action="store_true", help="重新生成模拟访问日志")
    parser.add_argument("--force", action="store_true", help="强制重算预处理与聚合结果")
    parser.add_argument("--skip-train", action="store_true", help="跳过推荐模型训练")
    parser.add_argument("--serve", action="store_true", help="流程结束后启动 Web 大屏")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args(argv)

    import config

    config.ensure_dirs()
    t_all = time.time()

    from webinsight import analytics, figures, log_generator, preprocess
    from webinsight.recommend import train

    _timed("1/6 生成模拟访问日志",
           log_generator.generate_all, force=args.regenerate)

    processed = _timed("2/6 解析日志、会话切分",
                       preprocess.run, force=args.force)

    data = _timed("3/6 指标聚合 + SQLite 数仓",
                  analytics.run, force=args.force)
    kpis = data["kpis"]
    print(f"  请求 {kpis['requests']:,} · PV {kpis['pv']:,} · UV {kpis['uv']:,} · "
          f"会话 {kpis['sessions']:,} · 错误率 {kpis['error_rate']}%")

    if args.skip_train:
        print("\n=== 4/6 推荐训练已跳过 ===")
    else:
        metrics = _timed("4/6 推荐模型训练与评估", train.run)
        best = max(metrics["model_comparison"], key=lambda r: r["ndcg@10"])
        print(f"  最优模型：{best['model']} RMSE={best['rmse']} NDCG@10={best['ndcg@10']}")

    _timed("5/6 导出报告图表", figures.run)
    print("\n=== 6/6 产物检查 ===")
    for path in (config.PROCESSED_DIR / "weblog.parquet",
                 config.PROCESSED_DIR / "sessions.parquet",
                 config.ANALYTICS_JSON, config.DB_PATH,
                 config.METRICS_JSON, config.RECOMMEND_JSON):
        print(f"  {'√' if path.exists() else '×'} {path.relative_to(BASE)}"
              + (f"  ({path.stat().st_size / 1024:.0f} KB)" if path.exists() else ""))

    print(f"\n[run_all] 全流程耗时 {time.time() - t_all:.1f}s")
    if args.serve:
        from webinsight import webapp
        webapp.main(["--port", str(args.port)])


if __name__ == "__main__":  # pragma: no cover
    main()
