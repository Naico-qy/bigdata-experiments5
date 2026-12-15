"""训练与评估流水线：多模型对比、超参搜索、消融实验、推荐结果导出。

用法：
    python -m webinsight.recommend.train
产物：
    output/metrics.json          综合评估指标（模型对比 / 消融 / 超参 / 训练曲线）
    output/recommendations.json  每个用户的 Top-N 推荐及推荐理由
    output/tables/model_comparison.csv 等明细表
"""
from __future__ import annotations

import json
import time
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

import config
from .als import BiasedALS, mae, rmse
from .baselines import BiasBaseline, ItemCF, MostPopular
from .dataset import MovieLensData, dataset_summary, load_data
from .evaluate import ranking_metrics, rating_metrics, topk_indices
from .hybrid import HybridRecommender, time_weights


def _rating_block(model, data: MovieLensData) -> Dict[str, float]:
    pred = model.predict(data.test["u_idx"].to_numpy(), data.test["i_idx"].to_numpy())
    block = rating_metrics(pred, data.test["rating"].to_numpy())
    cold_mask = data.test["u_idx"].map(
        data.train.groupby("u_idx").size()).fillna(0).to_numpy() < 5
    if cold_mask.any():
        block["cold_rmse"] = round(rmse(pred[cold_mask],
                                        data.test["rating"].to_numpy()[cold_mask]), 4)
    return block


def _evaluate(model, name: str, data: MovieLensData, seconds: float) -> Dict[str, object]:
    block: Dict[str, object] = {"model": name, "train_seconds": round(seconds, 2)}
    block.update(_rating_block(model, data))
    rank = ranking_metrics(model, data.test, data.train, data.n_items,
                           k=config.RECOMMEND_TOPN, popularity=data.popularity,
                           min_popularity=config.REC_MIN_POPULARITY)
    block.update({f"p@10": rank["precision"], f"r@10": rank["recall"],
                  f"ndcg@10": rank["ndcg"], "coverage": rank["coverage"],
                  "hit_rate": rank["hit_rate"]})
    return block


def search_als(data: MovieLensData, verbose: bool = True) -> Tuple[Dict[str, float], List[dict]]:
    """在验证集上搜索 ALS 的秩与正则系数（网格取自预实验的收敛区间）。"""
    grid = [(16, 0.12), (16, 0.18), (32, 0.12), (32, 0.18), (64, 0.15)]
    trials: List[dict] = []
    best = {"rank": config.ALS_RANK, "reg": config.ALS_REG, "valid_rmse": float("inf")}
    for rank, reg in grid:
        t0 = time.time()
        model = BiasedALS(n_factors=rank, reg=reg, n_iters=10, seed=config.SEED,
                          genre_init=None).fit(data.train, data.n_users, data.n_items,
                                               valid=data.valid)
        v = model.eval_rmse(data.valid)
        trials.append({"rank": rank, "reg": reg, "valid_rmse": round(v, 4),
                       "seconds": round(time.time() - t0, 1)})
        if verbose:
            print(f"  [search] rank={rank:2d} reg={reg:.2f} valid_rmse={v:.4f}")
        if v < best["valid_rmse"]:
            best = {"rank": rank, "reg": reg, "valid_rmse": round(v, 4)}
    return best, trials


def tune_hybrid(data: MovieLensData, als: BiasedALS) -> Tuple[float, float, List[dict], List[dict]]:
    """先在验证集上选内容先验权重 α，再选流行度惩罚 β（NDCG@10 优先）。"""
    def make(alpha: float, beta: float, pop_prior: bool) -> HybridRecommender:
        return HybridRecommender(als, data.n_users, data.n_items, data.genre_matrix,
                                 data.popularity, alpha=alpha, beta=beta,
                                 use_content=alpha > 0, use_pop_prior=pop_prior
                                 ).fit_content(data.train)

    alpha_trials = []
    best_alpha, best_rmse = 0.0, float("inf")
    for alpha in (0.0, 0.1, 0.2, 0.3):
        model = make(alpha, 0.0, False)
        v = rmse(model.predict(data.valid["u_idx"].to_numpy(), data.valid["i_idx"].to_numpy()),
                 data.valid["rating"].to_numpy())
        alpha_trials.append({"alpha": alpha, "valid_rmse": round(v, 4)})
        if v < best_rmse:
            best_alpha, best_rmse = alpha, v

    beta_trials = []
    best_beta, best_key = 0.0, (-1.0, -1.0)
    for beta in (0.0, 0.1, 0.2, 0.3, 0.5, 0.8):
        model = make(best_alpha, beta, beta > 0)
        rank = ranking_metrics(model, data.valid, data.train, data.n_items,
                               k=config.RECOMMEND_TOPN, popularity=data.popularity,
                               min_popularity=config.REC_MIN_POPULARITY)
        beta_trials.append({"beta": beta, "ndcg@10": rank["ndcg"],
                            "coverage": rank["coverage"]})
        key = (rank["ndcg"], rank["coverage"])
        if key > best_key:
            best_beta, best_key = beta, key
    return best_alpha, best_beta, alpha_trials, beta_trials


def build_recommendations(data: MovieLensData, hybrid: HybridRecommender,
                          k: int = 20) -> Dict[str, object]:
    users = np.arange(data.n_users, dtype=np.int64)
    scores = hybrid.score_users(users, ranking=True)
    scores[:, data.popularity < config.REC_MIN_POPULARITY] = -np.inf
    for uid, group in data.train.groupby("u_idx"):
        scores[int(uid), group["i_idx"].to_numpy()] = -np.inf
    top = topk_indices(scores, k)

    sim = hybrid.profiles @ hybrid.genre_norm.T
    users_out = []
    for uid in range(data.n_users):
        profile = hybrid.profiles[uid]
        top_genres = [data.genres[j] for j in np.argsort(-profile)[:3] if profile[j] > 0.05]
        cold = hybrid.train_counts[uid] < hybrid.cold_threshold
        items = []
        for rank, item in enumerate(top[uid], start=1):
            info = data.movie_info(int(item))
            matched = [g for g in info["genres"].split("|") if g in top_genres]
            if cold:
                reason = "冷启动：类型画像 + 贝叶斯热门"
            elif matched:
                reason = "类型匹配：" + "、".join(matched[:2])
            elif sim[uid, item] > 0.15:
                reason = "类型偏好相近"
            else:
                reason = "相似用户群体偏好"
            items.append({**info, "rank": rank,
                          "score": round(float(scores[uid, item]), 3),
                          "content_sim": round(float(sim[uid, item]), 3),
                          "reason": reason})
        users_out.append({
            "userId": int(data.user_ids[uid]),
            "user_index": uid,
            "train_count": int(hybrid.train_counts[uid]),
            "cold_start": bool(cold),
            "top_genres": top_genres,
            "items": items,
        })
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": "混合推荐（ALS + 时间衰减 + 内容先验 + 流行度先验 + 冷启动兜底）",
        "k": k,
        "users": users_out,
    }


def _save_tables(data: MovieLensData, comparison: List[dict], ablation: List[dict],
                 history: List[dict], trials: List[dict]) -> None:
    table_dir = config.OUTPUT_DIR / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(comparison).to_csv(table_dir / "model_comparison.csv",
                                    index=False, encoding="utf-8-sig")
    pd.DataFrame(ablation).to_csv(table_dir / "ablation.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(history).to_csv(table_dir / "als_training_curve.csv", index=False,
                                 encoding="utf-8-sig")
    pd.DataFrame(trials).to_csv(table_dir / "als_search.csv", index=False, encoding="utf-8-sig")

    catalog = data.movies.copy()
    sums = np.bincount(data.ratings["i_idx"].to_numpy(), weights=data.ratings["rating"].to_numpy(),
                       minlength=data.n_items)
    counts = np.bincount(data.ratings["i_idx"].to_numpy(), minlength=data.n_items)
    catalog["n_ratings"] = counts
    catalog["avg_rating"] = np.where(counts > 0, sums / np.maximum(counts, 1), 0).round(3)
    catalog.to_csv(table_dir / "movie_catalog.csv", index=False, encoding="utf-8-sig")


def _catalog_stats(data: MovieLensData) -> Dict[str, object]:
    ratings = data.ratings
    dist = ratings["rating"].round(1).value_counts().sort_index()
    genre_counts = {g: int((data.genre_matrix[:, k] > 0).sum())
                    for k, g in enumerate(data.genres)}
    counts = np.bincount(ratings["i_idx"].to_numpy(), minlength=data.n_items)
    sums = np.bincount(ratings["i_idx"].to_numpy(), weights=ratings["rating"].to_numpy(),
                       minlength=data.n_items)
    bayes = (sums + 20 * data.train["rating"].mean()) / (counts + 20)
    idx = np.where(counts >= 50)[0]
    top = idx[np.argsort(-bayes[idx])[:10]]
    top_movies = [{"movieId": int(data.item_ids[i]), "title": data.movies.iloc[i]["title"],
                   "genres": data.movies.iloc[i]["genres"],
                   "avg_rating": round(float(sums[i] / counts[i]), 2),
                   "n_ratings": int(counts[i])} for i in top]
    decades = sorted(set((data.movies["year"] // 10 * 10).tolist()))
    return {
        "rating_distribution": [{"rating": float(k), "count": int(v)} for k, v in dist.items()],
        "genre_counts": genre_counts,
        "top_rated": top_movies,
        "year_hist": [{"decade": f"{int(d)}s", "count": int(((data.movies['year'] // 10 * 10) == d).sum())}
                      for d in decades if d > 1900],
    }


def run(skip_search: bool = False) -> Dict[str, object]:
    t_start = time.time()
    config.ensure_dirs()
    print("[train] 载入 MovieLens 数据集 ...")
    data = load_data()
    print(f"  {data.n_users} 个用户 / {data.n_items} 部电影 / {len(data.ratings):,} 条评分")

    comparison: List[dict] = []

    t0 = time.time()
    pop = MostPopular().fit(data.train, data.n_users, data.n_items)
    comparison.append(_evaluate(pop, "热门推荐（贝叶斯均值）", data, time.time() - t0))
    print(f"  [model] 热门推荐 RMSE={comparison[-1]['rmse']:.4f}")

    t0 = time.time()
    bias = BiasBaseline().fit(data.train, data.n_users, data.n_items)
    comparison.append(_evaluate(bias, "偏置基线（μ+b_u+b_i）", data, time.time() - t0))
    print(f"  [model] 偏置基线 RMSE={comparison[-1]['rmse']:.4f}")

    t0 = time.time()
    itemcf = ItemCF(k_neighbors=config.ITEMCF_K).fit(data.train, data.n_users, data.n_items)
    comparison.append(_evaluate(itemcf, f"ItemCF（K={config.ITEMCF_K}）", data, time.time() - t0))
    print(f"  [model] ItemCF RMSE={comparison[-1]['rmse']:.4f}")

    if skip_search:
        best, trials = {"rank": config.ALS_RANK, "reg": config.ALS_REG}, []
    else:
        best, trials = search_als(data)
    print(f"  [search] 最优 rank={best['rank']} reg={best['reg']} "
          f"valid_rmse={best.get('valid_rmse', '-')}")

    t0 = time.time()
    als_plain = BiasedALS(n_factors=best["rank"], reg=best["reg"],
                          n_iters=config.ALS_ITERS, seed=config.SEED).fit(
        data.train, data.n_users, data.n_items, valid=data.valid)
    comparison.append(_evaluate(als_plain, "ALS 矩阵分解", data, time.time() - t0))
    print(f"  [model] ALS RMSE={comparison[-1]['rmse']:.4f} "
          f"NDCG@10={comparison[-1]['ndcg@10']:.4f}")

    train_w = data.train.copy()
    train_w["w"] = time_weights(train_w["timestamp"].to_numpy(), config.TIME_DECAY_TAU_DAYS)
    t0 = time.time()
    als_time = BiasedALS(n_factors=best["rank"], reg=best["reg"],
                         n_iters=config.ALS_ITERS, seed=config.SEED).fit(
        train_w, data.n_users, data.n_items, valid=data.valid)
    comparison.append(_evaluate(als_time, "ALS + 时间衰减权重", data, time.time() - t0))
    print(f"  [model] ALS+时间衰减 RMSE={comparison[-1]['rmse']:.4f}")

    alpha, beta, alpha_trials, beta_trials = tune_hybrid(data, als_time)
    print(f"  [tune] 内容先验 α={alpha} 流行度惩罚 β={beta}")

    t0 = time.time()
    hybrid = HybridRecommender(als_time, data.n_users, data.n_items, data.genre_matrix,
                               data.popularity, alpha=alpha, beta=beta,
                               use_content=True, use_pop_prior=True).fit_content(data.train)
    comparison.append(_evaluate(hybrid, "混合推荐模型（本文）", data, time.time() - t0))
    print(f"  [model] 混合模型 RMSE={comparison[-1]['rmse']:.4f} "
          f"NDCG@10={comparison[-1]['ndcg@10']:.4f} 覆盖率={comparison[-1]['coverage']:.4f}")

    content_only = HybridRecommender(als_time, data.n_users, data.n_items, data.genre_matrix,
                                     data.popularity, alpha=alpha, beta=beta,
                                     use_content=True, use_pop_prior=False).fit_content(data.train)
    ablation = [
        _evaluate(bias, "① 偏置基线", data, 0.0),
        _evaluate(als_plain, "② +ALS 隐语义", data, 0.0),
        _evaluate(als_time, "③ +时间衰减权重", data, 0.0),
        _evaluate(content_only, "④ +内容先验", data, 0.0),
        _evaluate(hybrid, "⑤ +流行度先验/冷启动（最终）", data, 0.0),
    ]

    recs = build_recommendations(data, hybrid, k=20)
    metrics = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dataset": dataset_summary(data),
        "config": {
            "seed": config.SEED, "holdout_ratio": config.HOLDOUT_RATIO,
            "valid_ratio": config.VALID_RATIO, "topn": config.RECOMMEND_TOPN,
            "als": {"rank": best["rank"], "reg": best["reg"], "iters": config.ALS_ITERS},
            "time_decay_tau_days": config.TIME_DECAY_TAU_DAYS,
            "content_alpha": alpha, "pop_beta": beta,
            "itemcf_k": config.ITEMCF_K, "cold_threshold": hybrid.cold_threshold,
            "min_popularity": config.REC_MIN_POPULARITY,
        },
        "model_comparison": comparison,
        "ablation": ablation,
        "als_search": trials,
        "als_history": als_time.history,
        "alpha_trials": alpha_trials,
        "beta_trials": beta_trials,
        "catalog": _catalog_stats(data),
        "elapsed_seconds": round(time.time() - t_start, 1),
    }

    metrics_path = config.OUTPUT_DIR / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    recs_path = config.OUTPUT_DIR / "recommendations.json"
    recs_path.write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
    _save_tables(data, comparison, ablation, als_time.history, trials)
    print(f"[train] 指标写入 {metrics_path}")
    print(f"[train] 推荐结果写入 {recs_path}（{len(recs['users'])} 个用户 × {recs['k']} 条）")
    print(f"[train] 总耗时 {metrics['elapsed_seconds']}s")
    return metrics


if __name__ == "__main__":  # pragma: no cover
    run()
