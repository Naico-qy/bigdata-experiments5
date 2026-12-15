"""混合优化推荐模型：ALS 协同信号 + 内容先验 + 时间衰减 + 流行度先验 + 冷启动兜底。

设计动机（即"可优化"的部分）：
1. 时间衰减权重：用户兴趣随时间漂移，旧评分权重更低（指数衰减）；
2. 内容先验：利用电影类型（genre）构造用户兴趣画像，缓解交互稀疏；
3. 流行度先验：排序阶段把贝叶斯流行度作为先验与个性化得分融合，抑制长尾噪声；
4. 冷启动兜底：训练交互不足的用户退化为"内容画像 + 贝叶斯热门分"。
每项改进都可在 ABLATION 中单独开关，用于消融实验。
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from .als import BiasedALS


def time_weights(timestamps: np.ndarray, tau_days: float = 900.0,
                 reference: Optional[float] = None) -> np.ndarray:
    """按时间指数衰减的样本权重，均值归一化为 1，便于与正则项量级对齐。"""
    ts = np.asarray(timestamps, dtype=np.float64)
    ref = float(ts.max()) if reference is None else float(reference)
    age_days = np.maximum(0.0, (ref - ts) / 86400.0)
    w = np.exp(-age_days / max(tau_days, 1.0))
    mean = w.mean()
    return w / mean if mean > 0 else np.ones_like(w)


def _l2_normalize(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return mat / norms


class HybridRecommender:
    def __init__(
        self,
        als: BiasedALS,
        n_users: int,
        n_items: int,
        genre_matrix: np.ndarray,
        popularity: np.ndarray,
        alpha: float = 0.18,
        beta: float = 0.06,
        cold_threshold: int = 5,
        use_content: bool = True,
        use_pop_prior: bool = True,
    ) -> None:
        self.als = als
        self.n_users = n_users
        self.n_items = n_items
        self.genre = genre_matrix
        self.alpha = alpha
        self.beta = beta
        self.cold_threshold = cold_threshold
        self.use_content = use_content
        self.use_pop_prior = use_pop_prior
        self.mu = als.mu

        self.genre_norm = _l2_normalize(genre_matrix.astype(np.float64))
        counts = popularity.astype(np.float64)
        item_sums = None  # 由 fit_content 填充
        self.pop_ratio = np.log1p(counts) / max(np.log1p(counts.max()), 1e-9)
        self.counts = counts
        self.item_sums = item_sums
        self.profiles = np.zeros((n_users, genre_matrix.shape[1]))
        self.train_counts = np.zeros(n_users)

    # ------------------------------------------------------------------
    def fit_content(self, train: pd.DataFrame) -> "HybridRecommender":
        """由训练集构造用户类型偏好画像（评分偏差加权）。"""
        u = train["u_idx"].to_numpy()
        i = train["i_idx"].to_numpy()
        r = train["rating"].to_numpy(np.float64)
        self.train_counts = np.bincount(u, minlength=self.n_users).astype(np.float64)
        sums = np.bincount(i, weights=r, minlength=self.n_items)
        self.item_sums = sums
        user_mean = np.divide(np.bincount(u, weights=r, minlength=self.n_users),
                              np.maximum(self.train_counts, 1.0))
        dev = r - user_mean[u]
        profile = np.zeros_like(self.profiles)
        np.add.at(profile, u, dev[:, None] * self.genre[i])
        # 用户评分方差极小时（全给同一分），回退为未加权类型画像
        zero_rows = np.linalg.norm(profile, axis=1) < 1e-8
        if zero_rows.any():
            np.add.at(profile, u[zero_rows[u]], self.genre[i[zero_rows[u]]])
        self.profiles = _l2_normalize(profile)
        return self

    def content_matrix(self, users: np.ndarray) -> np.ndarray:
        if not self.use_content:
            return np.zeros((len(users), self.n_items))
        return self.profiles[users] @ self.genre_norm.T

    # ------------------------------------------------------------------
    def score_users(self, users: np.ndarray, ranking: bool = False) -> np.ndarray:
        users = np.asarray(users, dtype=np.int64)
        base = self.als.score_matrix(users)
        if self.use_content:
            base = base + self.alpha * self.content_matrix(users)
        if ranking and self.use_pop_prior:
            base = base + self.beta * self.pop_ratio[None, :]
        return base

    def predict(self, u: np.ndarray, i: np.ndarray) -> np.ndarray:
        u = np.asarray(u, dtype=np.int64)
        i = np.asarray(i, dtype=np.int64)
        pred = self.als.predict(u, i)
        if self.use_content:
            sim = np.einsum("ij,ij->i", self.profiles[u], self.genre_norm[i])
            pred = pred + self.alpha * sim
        if self.item_sums is not None:
            cold = self.train_counts[u] < self.cold_threshold
            if cold.any():
                item_bayes = ((self.item_sums + 20 * self.mu) /
                              (np.maximum(self.counts, 0) + 20))
                pred[cold] = 0.6 * pred[cold] + 0.4 * item_bayes[i[cold]]
        return pred
