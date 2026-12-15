"""推荐系统评估：评分准确度（RMSE/MAE）与 Top-N 排序质量（P/R/NDCG/覆盖率）。"""
from __future__ import annotations

from typing import Dict, Iterable, List, Sequence

import numpy as np
import pandas as pd

from .als import mae, rmse


def rating_metrics(pred: np.ndarray, true: np.ndarray) -> Dict[str, float]:
    return {"rmse": round(rmse(pred, true), 4), "mae": round(mae(pred, true), 4)}


def _score_matrix(model, users: np.ndarray, ranking: bool) -> np.ndarray:
    """兼容两类模型接口：带 ranking 开关的 score_users，或纯评分矩阵 score_matrix。"""
    if hasattr(model, "score_users"):
        try:
            return model.score_users(users, ranking=ranking)
        except TypeError:
            return model.score_users(users)
    return model.score_matrix(users)


def topk_indices(scores: np.ndarray, k: int) -> np.ndarray:
    """返回每行得分最高的 k 个物品下标（按得分降序）。"""
    k = min(k, scores.shape[1])
    part = np.argpartition(-scores, k - 1, axis=1)[:, :k]
    ordered = np.take_along_axis(part, np.argsort(-np.take_along_axis(scores, part, axis=1),
                                                  axis=1), axis=1)
    return ordered


def ranking_metrics(
    model,
    split: pd.DataFrame,
    train: pd.DataFrame,
    n_items: int,
    k: int = 10,
    threshold: float = 3.5,
    popularity: np.ndarray | None = None,
    min_popularity: int = 0,
    return_details: bool = False,
) -> Dict[str, object]:
    relevant = (split[split["rating"] >= threshold]
                .groupby("u_idx")["i_idx"].apply(lambda s: set(s.tolist())))
    users = np.array(sorted(relevant.index), dtype=np.int64)
    if len(users) == 0:
        return {"precision": 0.0, "recall": 0.0, "ndcg": 0.0, "coverage": 0.0}

    scores = _score_matrix(model, users, ranking=True).astype(np.float64, copy=True)
    if popularity is not None and min_popularity > 0:
        # 候选池过滤：训练集中交互过少的冷门物品噪声大，不参与 Top-N 竞争
        scores[:, popularity < min_popularity] = -np.inf
    seen = train.groupby("u_idx")["i_idx"].apply(lambda s: s.to_numpy())
    for row, uid in enumerate(users):
        if uid in seen.index:
            scores[row, seen.loc[uid]] = -np.inf

    top = topk_indices(scores, k)
    precisions, recalls, ndcgs, hits = [], [], [], []
    for row, uid in enumerate(users):
        rel = relevant.loc[uid]
        rec = top[row]
        hit = [1 if int(it) in rel else 0 for it in rec]
        n_hit = float(sum(hit))
        precisions.append(n_hit / k)
        recalls.append(n_hit / max(len(rel), 1))
        dcg = sum(h / np.log2(pos + 2) for pos, h in enumerate(hit))
        idcg = sum(1 / np.log2(pos + 2) for pos in range(min(len(rel), k)))
        ndcgs.append(dcg / idcg if idcg > 0 else 0.0)
        hits.append(1.0 if n_hit > 0 else 0.0)

    recommended = np.unique(top)
    denominator = (int((popularity >= min_popularity).sum())
                   if popularity is not None and min_popularity > 0 else n_items)
    result: Dict[str, object] = {
        "k": k,
        "n_users": int(len(users)),
        "candidate_items": denominator,
        "precision": round(float(np.mean(precisions)), 4),
        "recall": round(float(np.mean(recalls)), 4),
        "ndcg": round(float(np.mean(ndcgs)), 4),
        "hit_rate": round(float(np.mean(hits)), 4),
        "coverage": round(float(len(recommended) / max(denominator, 1)), 4),
        "catalog_hit": int(len(recommended)),
    }
    if popularity is not None:
        pop = np.log1p(popularity[recommended]).mean() if len(recommended) else 0.0
        result["avg_log_popularity"] = round(float(pop), 4)
    if return_details:
        result["details"] = [
            {"userId": int(users[row]), "recommended": [int(x) for x in top[row]],
             "hits": int(sum(1 for it in top[row] if int(it) in relevant.loc[users[row]]))}
            for row in range(len(users))
        ]
    return result


def metrics_table(rows: Sequence[Dict[str, object]]) -> pd.DataFrame:
    return pd.DataFrame(rows)
