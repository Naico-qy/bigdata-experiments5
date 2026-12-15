"""带偏置项、支持时间衰减权重的 ALS 矩阵分解（非并行参考实现）。

模型： r_ui ≈ μ + b_u + b_i + p_u^T q_i
求解： 固定 Q 时对每个用户 u 求解带 L2 正则的最小二乘问题
        (Q_u^T W_u Q_u + λ·tr(W_u) I) p_u = Q_u^T W_u (r_u - μ - b_u - b_i)
      固定 P 时对每个物品 i 做对称更新。偏置项同理用加权均值 + 正则更新。
该实现与 Spark MLlib 的显式反馈 ALS（含 regParam / nonnegative 等参数）
求解的是同一目标函数，因此在伪分布式上可直接对照两种实现的结果。
"""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd


def _group_indices(keys: np.ndarray, n: int):
    """按 key 分组，返回 (排序后的原始下标, 每组起始位置)。"""
    order = np.argsort(keys, kind="stable")
    sorted_keys = keys[order]
    bounds = np.searchsorted(sorted_keys, np.arange(n + 1), side="left")
    return order, bounds


def rmse(pred: np.ndarray, true: np.ndarray) -> float:
    return float(np.sqrt(np.mean((np.asarray(pred) - np.asarray(true)) ** 2)))


def mae(pred: np.ndarray, true: np.ndarray) -> float:
    return float(np.mean(np.abs(np.asarray(pred) - np.asarray(true))))


class BiasedALS:
    def __init__(
        self,
        n_factors: int = 32,
        reg: float = 0.06,
        reg_bias: float = 0.02,
        n_iters: int = 15,
        seed: int = 42,
        genre_init: Optional[np.ndarray] = None,
        verbose: bool = False,
    ) -> None:
        self.k = n_factors
        self.reg = reg
        self.reg_bias = reg_bias
        self.n_iters = n_iters
        self.seed = seed
        self.genre_init = genre_init
        self.verbose = verbose
        self.mu = 0.0
        self.bu: np.ndarray = np.zeros(0)
        self.bi: np.ndarray = np.zeros(0)
        self.P: np.ndarray = np.zeros((0, 0))
        self.Q: np.ndarray = np.zeros((0, 0))
        self.history: List[Dict[str, float]] = []

    # ------------------------------------------------------------------
    def fit(
        self,
        train: pd.DataFrame,
        n_users: int,
        n_items: int,
        valid: Optional[pd.DataFrame] = None,
        y: Optional[np.ndarray] = None,
    ) -> "BiasedALS":
        rng = np.random.default_rng(self.seed)
        u = train["u_idx"].to_numpy(np.int64)
        i = train["i_idx"].to_numpy(np.int64)
        r = train["rating"].to_numpy(np.float64)
        if "w" in train.columns:
            w = train["w"].to_numpy(np.float64)
        else:
            w = np.ones_like(r)
        if y is not None:
            r = np.asarray(y, dtype=np.float64)

        self.mu = float(np.average(r, weights=w))
        self.bu = np.zeros(n_users)
        self.bi = np.zeros(n_items)
        order_u, bounds_u = _group_indices(u, n_users)
        order_i, bounds_i = _group_indices(i, n_items)

        P = rng.normal(0.0, 0.05, (n_users, self.k))
        Q = rng.normal(0.0, 0.05, (n_items, self.k))
        if self.genre_init is not None:
            g = min(self.k, self.genre_init.shape[1])
            Q[:, :g] = 0.25 * self.genre_init[:, :g]
        reg = self.reg
        reg_bias = self.reg_bias
        eye = np.eye(self.k)

        for it in range(self.n_iters):
            # ---- 固定 P（含偏置），更新 Q
            for t in range(n_items):
                s, e = bounds_i[t], bounds_i[t + 1]
                if s == e:
                    continue
                idx = order_i[s:e]
                us, ww = u[idx], w[idx]
                Pu = P[us]
                resid = r[idx] - self.mu - self.bu[us] - self.bi[t]
                A = (Pu * ww[:, None]).T @ Pu + reg * ww.sum() * eye
                b = (Pu * (ww * resid)[:, None]).sum(axis=0)
                Q[t] = np.linalg.solve(A, b)

            # ---- 固定 Q（含偏置），更新 P
            for t in range(n_users):
                s, e = bounds_u[t], bounds_u[t + 1]
                if s == e:
                    continue
                idx = order_u[s:e]
                items, ww = i[idx], w[idx]
                Qt = Q[items]
                resid = r[idx] - self.mu - self.bu[t] - self.bi[items]
                A = (Qt * ww[:, None]).T @ Qt + reg * ww.sum() * eye
                b = (Qt * (ww * resid)[:, None]).sum(axis=0)
                P[t] = np.linalg.solve(A, b)

            # ---- 偏置项：以最新因子残差做一次串行块更新（精确最小化）
            resid = r - self.mu - self.bu[u] - self.bi[i] - np.einsum("ij,ij->i", P[u], Q[i])
            self.bu = (np.bincount(u, weights=w * resid, minlength=n_users)
                       / (reg_bias + np.bincount(u, weights=w, minlength=n_users)))
            resid = r - self.mu - self.bu[u] - self.bi[i] - np.einsum("ij,ij->i", P[u], Q[i])
            self.bi = (np.bincount(i, weights=w * resid, minlength=n_items)
                       / (reg_bias + np.bincount(i, weights=w, minlength=n_items)))

            self.P, self.Q = P, Q
            row = {"iter": it + 1, "train_rmse": self.eval_rmse(train, r)}
            if valid is not None and len(valid):
                row["valid_rmse"] = self.eval_rmse(valid)
            self.history.append(row)
            if self.verbose:
                print(f"  [ALS] iter {it + 1:02d} " +
                      " ".join(f"{k}={v:.4f}" for k, v in row.items() if k != "iter"))
        return self

    # ------------------------------------------------------------------
    def predict(self, u: np.ndarray, i: np.ndarray) -> np.ndarray:
        u = np.asarray(u, dtype=np.int64)
        i = np.asarray(i, dtype=np.int64)
        base = self.mu + self.bu[u] + self.bi[i]
        return base + np.einsum("ij,ij->i", self.P[u], self.Q[i])

    def eval_rmse(self, df: pd.DataFrame, y: Optional[np.ndarray] = None) -> float:
        pred = self.predict(df["u_idx"].to_numpy(), df["i_idx"].to_numpy())
        true = df["rating"].to_numpy(np.float64) if y is None else np.asarray(y, dtype=np.float64)
        return rmse(pred, true)

    def score_matrix(self, users: np.ndarray) -> np.ndarray:
        """返回 users × items 的完整预测评分矩阵。"""
        users = np.asarray(users, dtype=np.int64)
        return (self.mu + self.bu[users][:, None] + self.bi[None, :]
                + self.P[users] @ self.Q.T)
