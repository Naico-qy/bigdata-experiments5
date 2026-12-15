"""对照模型：全局均值/热门推荐、偏置基线、基于物品的协同过滤（ItemCF）。

这些模型用于与 ALS、混合推荐模型做对比，说明"更复杂的模型带来了什么收益"。
"""
from __future__ import annotations

from typing import Iterable, List

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.neighbors import NearestNeighbors

from .als import mae, rmse


class MostPopular:
    """非个性化基线：预测值取全局均值，排序时按贝叶斯平均分。"""

    def __init__(self, prior_count: float = 20.0) -> None:
        self.mu = 0.0
        self.prior_count = prior_count
        self.item_size = None

    def fit(self, train: pd.DataFrame, n_users: int, n_items: int) -> "MostPopular":
        self.mu = float(train["rating"].mean())
        sums = np.bincount(train["i_idx"].to_numpy(), weights=train["rating"].to_numpy(),
                           minlength=n_items)
        counts = np.bincount(train["i_idx"].to_numpy(), minlength=n_items)
        self.item_size = (sums + self.prior_count * self.mu) / (counts + self.prior_count)
        self.n_users, self.n_items = n_users, n_items
        return self

    def predict(self, u, i):
        return np.full(len(np.asarray(u)), self.mu)

    def score_users(self, users) -> np.ndarray:
        return np.tile(self.item_size, (len(np.asarray(users)), 1))


class BiasBaseline:
    """只含用户/物品偏置的基线模型：r_ui ≈ μ + b_u + b_i。"""

    def __init__(self, reg: float = 0.05, n_iters: int = 15) -> None:
        self.reg = reg
        self.n_iters = n_iters
        self.mu = 0.0
        self.bu = np.zeros(0)
        self.bi = np.zeros(0)

    def fit(self, train: pd.DataFrame, n_users: int, n_items: int) -> "BiasBaseline":
        u = train["u_idx"].to_numpy()
        i = train["i_idx"].to_numpy()
        r = train["rating"].to_numpy(np.float64)
        self.mu = float(r.mean())
        self.bu = np.zeros(n_users)
        self.bi = np.zeros(n_items)
        cu = np.bincount(u, minlength=n_users).astype(np.float64)
        ci = np.bincount(i, minlength=n_items).astype(np.float64)
        for _ in range(self.n_iters):
            resid = r - self.mu - self.bi[i]
            self.bu = np.bincount(u, weights=resid, minlength=n_users) / (self.reg + cu)
            resid = r - self.mu - self.bu[u]
            self.bi = np.bincount(i, weights=resid, minlength=n_items) / (self.reg + ci)
        return self

    def predict(self, u, i):
        u = np.asarray(u, dtype=np.int64)
        i = np.asarray(i, dtype=np.int64)
        return self.mu + self.bu[u] + self.bi[i]

    def score_users(self, users) -> np.ndarray:
        users = np.asarray(users, dtype=np.int64)
        return self.mu + self.bu[users][:, None] + self.bi[None, :]

    def metrics(self, df: pd.DataFrame) -> dict:
        pred = self.predict(df["u_idx"], df["i_idx"])
        return {"rmse": rmse(pred, df["rating"]), "mae": mae(pred, df["rating"])}


class ItemCF:
    """基于物品的协同过滤：余弦相似度 + Top-K 近邻 + 基线中心化。"""

    def __init__(self, k_neighbors: int = 40, shrink: float = 0.05) -> None:
        self.k = k_neighbors
        self.shrink = shrink
        self.baseline = BiasBaseline()
        self.neighbors: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        self.user_centered: dict[int, dict[int, float]] = {}
        self.n_items = 0

    def fit(self, train: pd.DataFrame, n_users: int, n_items: int) -> "ItemCF":
        self.n_items = n_items
        self.baseline.fit(train, n_users, n_items)
        u = train["u_idx"].to_numpy()
        i = train["i_idx"].to_numpy()
        r = train["rating"].to_numpy(np.float64)
        centered = r - self.baseline.predict(u, i)

        mat = sparse.csr_matrix((centered, (u, i)), shape=(n_users, n_items))
        norms = np.sqrt(np.asarray(mat.multiply(mat).sum(axis=0)).ravel())
        norms[norms == 0] = 1.0
        normed = (mat @ sparse.diags(1.0 / norms)).T.tocsr()  # items × users

        nn = NearestNeighbors(metric="cosine", algorithm="brute",
                              n_neighbors=min(self.k + 1, n_users))
        nn.fit(normed)
        distances, indices = nn.kneighbors(normed, return_distance=True)
        for item in range(n_items):
            sims = 1.0 - distances[item]
            neigh = indices[item]
            mask = (neigh != item) & (sims > 0)
            sims, neigh = sims[mask], neigh[mask]
            if len(sims) > self.k:
                top = np.argpartition(-sims, self.k)[: self.k]
                sims, neigh = sims[top], neigh[top]
            # 显著性加权：相似度越小越不可靠，做一次收缩
            sims = sims * (sims / (sims + self.shrink))
            self.neighbors[item] = (neigh.astype(np.int64), sims.astype(np.float64))

        for uid in range(n_users):
            row = mat.getrow(uid)
            self.user_centered[uid] = dict(zip(row.indices.tolist(), row.data.tolist()))
        return self

    def _base(self, u: int, i: int) -> float:
        return float(self.baseline.mu + self.baseline.bu[u] + self.baseline.bi[i])

    def predict(self, u, i):
        u = np.asarray(u, dtype=np.int64)
        i = np.asarray(i, dtype=np.int64)
        out = np.empty(len(u))
        for n, (uu, ii) in enumerate(zip(u, i)):
            base = self._base(int(uu), int(ii))
            neigh, sims = self.neighbors.get(int(ii), (np.empty(0), np.empty(0)))
            rated = self.user_centered.get(int(uu), {})
            num = den = 0.0
            for j, s in zip(neigh, sims):
                c = rated.get(int(j))
                if c is not None:
                    num += s * c
                    den += abs(s)
            out[n] = base + (num / den if den > 0 else 0.0)
        return out

    def score_users(self, users) -> np.ndarray:
        users = np.asarray(users, dtype=np.int64)
        out = np.empty((len(users), self.n_items))
        for row, uu in enumerate(users):
            scores = np.zeros(self.n_items)
            denom = np.zeros(self.n_items)
            for j, c in self.user_centered.get(int(uu), {}).items():
                neigh, sims = self.neighbors.get(int(j), (np.empty(0), np.empty(0)))
                if len(neigh) == 0:
                    continue
                scores[neigh] += sims * c
                denom[neigh] += np.abs(sims)
            valid = denom > 0
            scores[valid] /= denom[valid]
            out[row] = self.baseline.mu + self.baseline.bu[uu] + self.baseline.bi + scores
        return out
