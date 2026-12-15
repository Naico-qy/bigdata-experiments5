# WebInsight · 网站日志分析与个性化推荐系统

> 大数据管理与分析 · 实验五 · 武庆阳 202400390011
> 代码仓库：<https://github.com/Naico-qy/bigdata-experiments5>
> 双引擎实现：PySpark 分布式作业（`spark_job.py`）+ 纯 Python 本地引擎（同一套解析/聚合/推荐口径），
> 前端为 Flask + ECharts 暗色大屏，支持总览、行为、内容、推荐四个页面与 REST 接口。

## 目录结构

```
实验5/
├── src/
│   ├── config.py                 全局配置（路径、日志生成参数、推荐超参）
│   └── webinsight/
│       ├── log_generator.py      模拟访问日志生成
│       ├── ua_parser.py          UA 解析（浏览器/系统/设备/爬虫）
│       ├── preprocess.py         日志解析、维度派生、会话切分
│       ├── analytics.py          指标聚合（KPI/趋势/热力/漏斗/流转/爬虫…）
│       ├── warehouse.py          SQLite 写入与查询
│       ├── webapp.py             Flask 页面与 API
│       ├── figures.py            报告图表导出
│       ├── spark_job.py          PySpark 等价实现 + 一致性校验
│       └── recommend/
│           ├── dataset.py        MovieLens 读取、划分、题材矩阵
│           ├── als.py            带偏置的 ALS（加权参考实现）
│           ├── baselines.py      热门 / 偏置基线 / ItemCF
│           ├── hybrid.py         混合推荐（时间衰减 + 内容先验 + 流行度先验 + 冷启动）
│           ├── evaluate.py       RMSE/MAE + P/R/NDCG/覆盖率
│           └── train.py          训练、调参、消融、结果导出
├── run_all.py                    一键流水线
├── requirements.txt
├── data/
│   ├── raw/weblog/access_sample.log   模拟 Nginx combined 日志（样例，完整版由生成器产出）
│   ├── raw/ml-latest-small/           MovieLens 数据集
│   ├── raw/ip2region.csv              IP 地域库
│   └── processed/                     weblog.parquet / sessions.parquet
├── output/                       运行后自动生成
│   ├── analytics.json            大屏消费的全量指标
│   ├── webinsight.db             SQLite 明细表（复核/演示用）
│   ├── metrics.json              推荐模型评估（对比/消融/超参/曲线）
│   ├── recommendations.json      每个用户的 Top-20 推荐与理由
│   └── figures/*.png             报告用图表（派生数据）
├── scripts/check_pages.js        前端脚本静态自检（Node 模拟浏览器）
└── web/
    ├── templates/                base / overview / behavior / content / recommend
    └── static/                   css/dashboard.css、js/*.js、vendor/echarts.min.js
```

## 快速开始

```bash
cd 实验5
pip install -r requirements.txt

python run_all.py                # 日志生成(复用) → 解析 → 聚合 → 推荐训练 → 图表
python run_all.py --regenerate   # 重新生成模拟日志
python run_all.py --skip-train   # 只跑日志分析
python run_all.py --serve        # 跑完直接起大屏 http://127.0.0.1:5000/
```

单独运行各模块：

```bash
python -m webinsight.log_generator             # 生成 data/raw/weblog/access.log
python -m webinsight.preprocess                # → data/processed/*.parquet
python -m webinsight.analytics                 # → output/analytics.json + webinsight.db
python -m webinsight.recommend.train           # → metrics.json / recommendations.json
python -m webinsight.figures                   # → output/figures/*.png
python -m webinsight.webapp --port 5000        # 大屏
node scripts/check_pages.js                    # 前端脚本自检
```

## 仓库范围

仓库只收录**可运行的系统本体**：

| 纳入 | 不纳入（本地生成 / 随作业单独提交） |
| --- | --- |
| `src/`、`web/`、`run_all.py`、`scripts/check_pages.js`、`README.md`、`requirements.txt`、`data/raw/`（MovieLens 小数据集、IP 地域库、日志样例） | `report/`（实验报告与截图）、`data/processed/`、`output/`（运行产物）、完整日志 `access.log`（`--regenerate` 可重建）、报告插图脚本 |

## 分布式版本（可选，需要 Java 8/11/17）

```bash
pip install pyspark==3.5.1
python -m webinsight.spark_job --mode analytics   # Spark SQL 聚合 → output/spark/
python -m webinsight.spark_job --mode als         # MLlib ALS
python -m webinsight.spark_job --mode check       # 与纯 Python 引擎 KPI 对照
```

## 数据口径

| 指标 | 定义 |
| --- | --- |
| 请求数 | 日志行数（含静态资源与 API） |
| PV | 非静态、非 API 且状态码 < 400 的页面请求，已剔除爬虫 |
| UV | 去重客户端 IP（剔除爬虫） |
| 会话 | 同一 IP 相邻请求间隔 ≤ 30 分钟；`session_id = ip_起始时间戳` |
| 跳出率 | 仅含 1 个页面访问的会话占比 |
| 来源类型 | Referer 归类为 直接访问 / 站内跳转 / 搜索引擎 / 社交媒体 / 外部链接 |
| 爬虫 | UA 关键词识别（bot/spider/crawler…），行为分析中剔除 |

## 推荐模型

| 阶段 | 说明 |
| --- | --- |
| ① 偏置基线 | `r ≈ μ + b_u + b_i`，只用统计量 |
| ② ALS 隐语义 | 加权交替最小二乘，网格搜索 rank/reg |
| ③ 时间衰减 | 样本权重 `exp(-age/τ)` 归一化后加权训练 |
| ④ 内容先验 | 用户题材画像与电影题材余弦相似度作为加分项 |
| ⑤ 流行度先验 + 冷启动 | 排序阶段融合贝叶斯流行度；低交互用户退化为画像 + 热门 |

排序评估统一在留出测试集上做（评分 ≥ 4 视为相关，候选池限定训练集评分数 ≥ 20 的物品，
并剔除用户已评分物品），指标为 P@10 / R@10 / NDCG@10 / 覆盖率 / 命中率。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 总览大屏（KPI、趋势、健康度、时段、终端、来源、地域、热门页面） |
| GET | `/behavior` | 行为与转化（热力图、会话质量、漏斗、流转图、活跃 IP） |
| GET | `/content` | 内容与来源（页面构成、终端、响应、错误、外链、爬虫） |
| GET | `/recommend` | 推荐（模型对比、消融、收敛、超参、用户 Top-N 查询） |
| GET | `/api/analytics` | 日志分析全量 JSON |
| GET | `/api/metrics` | 推荐评估 JSON |
| GET | `/api/users` | 可查询用户列表 |
| GET | `/api/recommend?user=1&k=10` | 单个用户的 Top-N 推荐 |
| GET | `/api/overview` | 首屏 KPI + 最优模型摘要 |
| GET | `/health` | 产物健康检查 |
