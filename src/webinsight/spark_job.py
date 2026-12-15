"""PySpark 分布式实现：访问日志聚合 + MovieLens ALS 推荐。

与本地纯 Python 引擎（preprocess / analytics / recommend.train）求解同一问题：
    python -m webinsight.spark_job --mode analytics   # 日志聚合
    python -m webinsight.spark_job --mode als         # MLlib ALS
    python -m webinsight.spark_job --mode check       # 与本地结果一致性校验

运行前提：Java 8/11/17 + `pip install pyspark==3.5.1`。
本机无 Java 时该模块会在启动处给出明确提示，纯 Python 引擎仍可完整跑通，
两者产物可逐项对照（见 --mode check）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / "src"))

import config  # noqa: E402

LOG_PATTERN = (
    r'^(\S+) \S+ \S+ \[([^\]]+)\] "([A-Z]+) (\S+) [^"]*" (\d{3}) (\d+|-) '
    r'"([^"]*)" "([^"]*)"(?: ([\d.]+))?$'
)

PAGE_GROUPS = [
    ("/news/", "新闻资讯"), ("/product/", "产品详情"), ("/tutorial/", "教程文档"),
    ("/blog/", "技术博客"), ("/tag/", "标签专题"), ("/search", "搜索页"),
    ("/login", "账号页"), ("/register", "账号页"), ("/download/", "下载页"),
    ("/api/", "数据接口"),
]

SEARCH_HOSTS = ("baidu.", "google.", "bing.", "sogou.", "so.com", "sm.cn", "yahoo.")
SOCIAL_HOSTS = ("weibo.", "zhihu.", "douyin.", "wechat", "qq.com", "twitter.",
                "facebook.", "linkedin.", "reddit.", "xiaohongshu.")

BOT_TOKENS = ("bot", "spider", "crawler", "slurp", "curl", "wget", "python-requests")


def _spark():
    try:
        from pyspark.sql import SparkSession
    except ImportError as exc:  # pragma: no cover - 取决于运行环境
        raise SystemExit(
            "未安装 pyspark，无法运行分布式版本。\n"
            "安装：pip install pyspark==3.5.1（需 Java 8/11/17）\n"
            "或用纯 Python 引擎：python -m webinsight.analytics"
        ) from exc
    return (SparkSession.builder
            .appName("WebInsight-LogAnalytics")
            .master("local[*]")
            .config("spark.sql.shuffle.partitions", "8")
            .config("spark.driver.memory", "2g")
            .getOrCreate())


def parse_logs(spark, path: Optional[Path] = None):
    """读取 combined 格式日志，拆分为结构化列（等价 preprocess.parse_log）。"""
    from pyspark.sql import functions as F

    path = path or config.LOG_FILE
    raw = spark.read.text(str(path))
    df = (raw.select(F.regexp_extract("value", LOG_PATTERN, 1).alias("ip"),
                     F.regexp_extract("value", LOG_PATTERN, 2).alias("time"),
                     F.regexp_extract("value", LOG_PATTERN, 3).alias("method"),
                     F.regexp_extract("value", LOG_PATTERN, 4).alias("path"),
                     F.regexp_extract("value", LOG_PATTERN, 5).alias("status"),
                     F.regexp_extract("value", LOG_PATTERN, 6).alias("bytes"),
                     F.regexp_extract("value", LOG_PATTERN, 7).alias("referer"),
                     F.regexp_extract("value", LOG_PATTERN, 8).alias("ua"),
                     F.regexp_extract("value", LOG_PATTERN, 9).alias("rt"))
           .filter(F.col("ip") != ""))
    return (df.withColumn("status", F.col("status").cast("int"))
              .withColumn("bytes", F.when(F.col("bytes") == "-", 0)
                          .otherwise(F.col("bytes").cast("long")))
              .withColumn("response_ms", F.coalesce(F.col("rt").cast("double"), F.lit(0.0)) * 1000)
              .withColumn("ts", F.to_timestamp("time", "dd/MMM/yyyy:HH:mm:ss Z"))
              .withColumn("date", F.to_date("ts"))
              .withColumn("hour", F.hour("ts"))
              .withColumn("weekday", F.pmod(F.dayofweek("ts") + 5, 7))
              .withColumn("path_clean", F.split(F.col("path"), r"\?").getItem(0)))


def classify(df):
    """页面分组、来源类型、爬虫标记（等价 preprocess.classify_*）。"""
    from pyspark.sql import functions as F

    group = F.when(F.col("path_clean").isin("/", "/index.html"), "首页")
    for prefix, label in PAGE_GROUPS:
        group = group.when(F.col("path_clean").startswith(prefix), label)
    group = (group.when(F.col("path_clean").startswith("/static/"), "静态资源")
             .otherwise("其他页面"))

    host = F.regexp_extract("referer", r"^https?://([^/]+)", 1)
    ref_type = (F.when((F.col("referer") == "-") | (F.col("referer") == ""), "直接访问")
                .when(host.contains(config.SITE_DOMAIN), "站内跳转")
                .when(F.lower(host).rlike("|".join(SEARCH_HOSTS)), "搜索引擎")
                .when(F.lower(host).rlike("|".join(SOCIAL_HOSTS)), "社交媒体")
                .otherwise("外部链接"))

    ua_lower = F.lower("ua")
    is_bot = F.lit(False)
    for token in BOT_TOKENS:
        is_bot = is_bot | ua_lower.contains(token)

    device = (F.when(ua_lower.contains("mobile") | ua_lower.contains("android")
                     | ua_lower.contains("iphone"), "手机")
              .when(ua_lower.contains("ipad") | ua_lower.contains("tablet"), "平板")
              .otherwise("电脑"))

    return (df.withColumn("page_group", group)
              .withColumn("referer_domain", F.when(host == "", "(direct)").otherwise(host))
              .withColumn("referer_type", ref_type)
              .withColumn("is_bot", is_bot)
              .withColumn("is_pageview", (~F.col("page_group").isin("静态资源", "数据接口"))
                          & (F.col("status") < 400))
              .withColumn("device", device)
              .withColumn("status_class",
                          F.concat(F.substring(F.col("status").cast("string"), 1, 1), F.lit("xx"))))


def aggregate(spark, df) -> Dict[str, object]:
    """多维聚合，写出 Parquet 明细与 JSON 指标（口径与 analytics.py 保持一致）。"""
    from pyspark.sql import functions as F

    human = df.filter(~F.col("is_bot"))
    out_dir = config.SPARK_OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    df.write.mode("overwrite").parquet(str(out_dir / "weblog.parquet"))

    kpis = df.agg(
        F.count("*").alias("requests"),
        F.sum(F.col("is_bot").cast("int")).alias("bot_requests"),
        F.sum(F.when(~F.col("is_bot") & F.col("is_pageview"), 1).otherwise(0)).alias("pv"),
        F.countDistinct(F.when(~F.col("is_bot"), F.col("ip"))).alias("uv"),
        F.round(F.sum("bytes") / 1024 ** 3, 2).alias("bytes_gb"),
        F.round(F.avg("response_ms"), 1).alias("avg_rt_ms"),
        F.round(F.avg(F.when(F.col("status") >= 400, 1.0).otherwise(0.0)) * 100, 2).alias("error_rate"),
        F.countDistinct("date").alias("days"),
    ).collect()[0].asDict()

    daily = (human.groupBy("date")
             .agg(F.count("*").alias("requests"),
                  F.sum(F.col("is_pageview").cast("int")).alias("pv"),
                  F.countDistinct("ip").alias("uv"),
                  F.round(F.avg("response_ms"), 1).alias("avg_rt"))
             .orderBy("date").toPandas())
    hourly = (human.groupBy("hour")
              .agg(F.count("*").alias("requests"),
                   F.sum(F.col("is_pageview").cast("int")).alias("pv"),
                   F.countDistinct("ip").alias("uv"))
              .orderBy("hour").toPandas())
    status = df.groupBy("status").count().orderBy(F.desc("count")).limit(20).toPandas()
    top_pages = (human.filter(F.col("is_pageview")).groupBy("path_clean").agg(
        F.count("*").alias("pv"), F.countDistinct("ip").alias("uv")
    ).orderBy(F.desc("pv")).limit(10).toPandas())
    devices = human.groupBy("device").count().orderBy(F.desc("count")).toPandas()
    referers = human.groupBy("referer_type").count().orderBy(F.desc("count")).toPandas()
    ua_top = (df.filter(F.col("is_bot")).groupBy("ua").count()
              .orderBy(F.desc("count")).limit(10).toPandas())

    payload = {
        "engine": "spark",
        "generated_at": __import__("time").strftime("%Y-%m-%d %H:%M:%S"),
        "kpis": {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in kpis.items()},
        "daily": json.loads(daily.to_json(orient="records", force_ascii=False, date_format="iso")),
        "hourly": json.loads(hourly.to_json(orient="records", force_ascii=False)),
        "status": json.loads(status.to_json(orient="records", force_ascii=False)),
        "top_pages": json.loads(top_pages.to_json(orient="records", force_ascii=False)),
        "devices": json.loads(devices.to_json(orient="records", force_ascii=False)),
        "referer_types": json.loads(referers.to_json(orient="records", force_ascii=False)),
        "bot_agents": json.loads(ua_top.to_json(orient="records", force_ascii=False)),
    }
    (out_dir / "analytics_spark.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[spark] 聚合结果写入 {out_dir / 'analytics_spark.json'}")
    print(f"[spark] KPI: 请求 {kpis['requests']:,} / PV {kpis['pv']:,} / "
          f"UV {kpis['uv']:,} / 错误率 {kpis['error_rate']}%")
    return payload

def train_als(spark) -> Dict[str, object]:
    """MovieLens 显式反馈 ALS（MLlib），与本地 BiasedALS 对照。"""
    from pyspark.ml.evaluation import RegressionEvaluator
    from pyspark.ml.recommendation import ALS
    from pyspark.sql import functions as F

    ratings = (spark.read.csv(str(config.ML_DIR / "ratings.csv"), header=True, inferSchema=True)
               .select(F.col("userId").cast("int"), F.col("movieId").cast("int"),
                       F.col("rating").cast("float")))
    train, test = ratings.randomSplit([1 - config.HOLDOUT_RATIO, config.HOLDOUT_RATIO],
                                      seed=config.SEED)
    als = ALS(userCol="userId", itemCol="movieId", ratingCol="rating",
              rank=config.ALS_RANK, regParam=config.ALS_REG, maxIter=config.ALS_ITERS,
              coldStartStrategy="drop", nonnegative=False, seed=config.SEED)
    model = als.fit(train)
    pred = model.transform(test)
    rmse = RegressionEvaluator(metricName="rmse", labelCol="rating",
                               predictionCol="prediction").evaluate(pred)
    mae = RegressionEvaluator(metricName="mae", labelCol="rating",
                              predictionCol="prediction").evaluate(pred)
    sample = (model.recommendForAllUsers(5).limit(5)
              .select("userId", "recommendations").toPandas())
    payload = {
        "engine": "spark-mllib",
        "rank": config.ALS_RANK, "reg": config.ALS_REG, "iters": config.ALS_ITERS,
        "rmse": round(rmse, 4), "mae": round(mae, 4),
        "n_train": train.count(), "n_test": test.count(),
        "sample": json.loads(sample.to_json(orient="records", force_ascii=False)),
    }
    out = config.SPARK_OUT_DIR / "als_metrics.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[spark] ALS RMSE={payload['rmse']} MAE={payload['mae']} -> {out}")
    return payload


def check_consistency() -> None:
    """对比 Spark 聚合与本地引擎的关键指标，验证两套实现口径一致。"""
    spark_json = config.SPARK_OUT_DIR / "analytics_spark.json"
    if not (spark_json.exists() and config.ANALYTICS_JSON.exists()):
        raise SystemExit("缺少对照产物，请先分别运行 spark 与本地 analytics。")
    a = json.loads(config.ANALYTICS_JSON.read_text(encoding="utf-8"))["kpis"]
    s = json.loads(spark_json.read_text(encoding="utf-8"))["kpis"]
    pairs = [("请求总数", "requests"), ("页面浏览 PV", "pv"), ("独立访客 UV", "uv"),
             ("错误率 %", "error_rate")]
    print("[check] 本地引擎 vs Spark")
    for label, key in pairs:
        left, right = a.get(key), s.get(key)
        diff = abs(float(left) - float(right))
        flag = "✓" if diff <= max(1.0, abs(float(left)) * 0.01) else "⚠"
        print(f"  {flag} {label}: {left} vs {right}（差 {diff:.4g}）")


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="WebInsight PySpark 作业")
    parser.add_argument("--mode", choices=["analytics", "als", "all", "check"],
                        default="all")
    args = parser.parse_args(argv)

    config.ensure_dirs()
    if args.mode == "check":
        check_consistency()
        return
    spark = _spark()
    try:
        if args.mode in ("analytics", "all"):
            aggregate(spark, classify(parse_logs(spark)))
        if args.mode in ("als", "all"):
            train_als(spark)
    finally:
        spark.stop()


if __name__ == "__main__":  # pragma: no cover
    main()

