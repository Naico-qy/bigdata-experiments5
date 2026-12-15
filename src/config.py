"""WebInsight 全局配置。

所有路径均基于项目根目录 ``实验5/``，脚本既可在 Windows 本地运行，
也可在 Linux（WSL / 伪分布式 Hadoop+Spark 环境）中运行。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

# ---------------------------------------------------------------- 路径
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
OUTPUT_DIR = BASE_DIR / "output"
FIGURE_DIR = OUTPUT_DIR / "figures"
WEB_LOG_DIR = RAW_DIR / "weblog"
ML_DIR = RAW_DIR / "ml-latest-small"
SPARK_OUT_DIR = OUTPUT_DIR / "spark"

DB_PATH = OUTPUT_DIR / "webinsight.db"
ANALYTICS_JSON = OUTPUT_DIR / "analytics.json"
METRICS_JSON = OUTPUT_DIR / "metrics.json"
RECOMMEND_JSON = OUTPUT_DIR / "recommendations.json"
SPLIT_JSON = OUTPUT_DIR / "dataset_summary.json"

# ---------------------------------------------------------------- 日志数据生成
SEED = 20240390
SITE_NAME = "数据洞察"
SITE_DOMAIN = "www.data-insight.cn"
LOG_START_DATE = date(2026, 11, 1)
LOG_DAYS = 30
N_VISITORS = 760            # 模拟独立访客数
PROMO_DAY_OFFSET = 18       # 第 19 天做一次活动推广，形成流量尖峰
LOG_FILE = WEB_LOG_DIR / "access.log"
SAMPLE_LOG_FILE = WEB_LOG_DIR / "access_sample.log"
IP_REGION_FILE = RAW_DIR / "ip2region.csv"

# ---------------------------------------------------------------- 分析参数
SESSION_TIMEOUT_MINUTES = 30
TOP_N = 10

# ---------------------------------------------------------------- 推荐算法参数
HOLDOUT_RATIO = 0.2         # 每个用户留出 20% 评分作为测试集
VALID_RATIO = 0.1           # 再从训练集切 10% 作为验证集（调参用）
ALS_RANK = 32
ALS_ITERS = 15
ALS_REG = 0.15
ALS_REG_BIAS = 0.02
TIME_DECAY_TAU_DAYS = 3650  # 时间衰减常数（天）：数据跨度较短，取弱衰减避免过度惩罚历史行为
CONTENT_ALPHA = 0.18        # 内容先验权重
POP_PRIOR_BETA = 0.2        # 流行度先验系数（排序阶段与个性化得分融合）
POP_DAMP_POWER = 0.5
ITEMCF_K = 40
RECOMMEND_TOPN = 10
REC_MIN_POPULARITY = 20     # 排序候选池：训练集评分数低于该值的冷门物品不参与 Top-N 竞争


def ensure_dirs() -> None:
    """确保运行期需要的目录全部存在。"""
    for path in (
        DATA_DIR,
        RAW_DIR,
        PROCESSED_DIR,
        OUTPUT_DIR,
        FIGURE_DIR,
        WEB_LOG_DIR,
        SPARK_OUT_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


if __name__ == "__main__":  # pragma: no cover
    ensure_dirs()
    print("BASE_DIR =", BASE_DIR)
