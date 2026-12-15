"""MovieLens 数据集加载与按用户划分训练/验证/测试集。

划分策略：对每个用户，把其评分按时间顺序保留先后关系后随机打乱，
取 20% 作为测试集、10% 作为验证集（用于调参），其余作为训练集。
这样可以保证每个用户在测试集中至少有一条评分，避免冷启动用户影响评估。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

import config

_YEAR_RE = re.compile(r"\((\d{4})\)\s*$")


@dataclass
class MovieLensData:
    ratings: pd.DataFrame       # userId, movieId, rating, timestamp, u_idx, i_idx
    movies: pd.DataFrame        # movieId, title, year, genres
    genres: List[str]
    train: pd.DataFrame
    valid: pd.DataFrame
    test: pd.DataFrame
    n_users: int
    n_items: int
    user_ids: np.ndarray
    item_ids: np.ndarray
    genre_matrix: np.ndarray    # (n_items, n_genres) 多热编码
    popularity: np.ndarray      # (n_items,) 训练集评分数
    user_index: Dict[int, int]
    item_index: Dict[int, int]

    def movie_info(self, i_idx: int) -> Dict[str, str]:
        row = self.movies.iloc[i_idx]
        return {"movieId": int(row["movieId"]), "title": row["title"],
                "genres": row["genres"], "year": int(row["year"]) if row["year"] else 0}


def _parse_title(title: str) -> Tuple[str, int]:
    m = _YEAR_RE.search(title)
    if m:
        return title[: m.start()].strip(), int(m.group(1))
    return title.strip(), 0


def load_movies(path=None) -> Tuple[pd.DataFrame, List[str]]:
    path = path or config.ML_DIR / "movies.csv"
    movies = pd.read_csv(path)
    parsed = movies["title"].map(_parse_title)
    movies["title"] = [p[0] for p in parsed]
    movies["year"] = [p[1] for p in parsed]
    movies["genres"] = movies["genres"].fillna("(no genres listed)")
    genre_set = set()
    for g in movies["genres"]:
        genre_set.update(g.split("|"))
    genres = sorted(genre_set)
    return movies, genres


def load_data(seed: int = config.SEED) -> MovieLensData:
    ratings_path = config.ML_DIR / "ratings.csv"
    ratings = pd.read_csv(ratings_path)
    movies, genres = load_movies()

    # 只保留出现在 movies.csv 中的电影，并重建连续索引
    ratings = ratings[ratings["movieId"].isin(set(movies["movieId"]))].reset_index(drop=True)
    movies = movies.reset_index(drop=True)

    user_ids = np.sort(ratings["userId"].unique())
    item_ids = np.sort(ratings["movieId"].unique())
    user_index = {int(u): k for k, u in enumerate(user_ids)}
    item_index = {int(m): k for k, m in enumerate(item_ids)}
    ratings["u_idx"] = ratings["userId"].map(user_index).astype(np.int32)
    ratings["i_idx"] = ratings["movieId"].map(item_index).astype(np.int32)

    movies = movies.set_index("movieId").loc[item_ids].reset_index()
    movies["i_idx"] = np.arange(len(movies), dtype=np.int32)

    train_idx, valid_idx, test_idx = [], [], []
    rng = np.random.default_rng(seed)
    for _uid, group in ratings.groupby("userId", sort=False):
        idx = group.index.to_numpy()
        perm = rng.permutation(len(idx))
        n_test = max(1, int(round(len(idx) * config.HOLDOUT_RATIO)))
        n_valid = max(1, int(round(len(idx) * config.VALID_RATIO))) if len(idx) > 4 else 0
        test_idx.append(idx[perm[:n_test]])
        valid_idx.append(idx[perm[n_test:n_test + n_valid]])
        train_idx.append(idx[perm[n_test + n_valid:]])

    train = ratings.loc[np.concatenate(train_idx)].copy()
    valid = ratings.loc[np.concatenate(valid_idx)].copy()
    test = ratings.loc[np.concatenate(test_idx)].copy()

    n_users, n_items = len(user_ids), len(item_ids)
    genre_matrix = np.zeros((n_items, len(genres)), dtype=np.float32)
    genre_pos = {g: k for k, g in enumerate(genres)}
    for row in movies.itertuples():
        for g in str(row.genres).split("|"):
            genre_matrix[row.i_idx, genre_pos[g]] = 1.0

    popularity = np.bincount(train["i_idx"].to_numpy(), minlength=n_items).astype(np.float32)

    return MovieLensData(
        ratings=ratings, movies=movies, genres=genres,
        train=train, valid=valid, test=test,
        n_users=n_users, n_items=n_items, user_ids=user_ids, item_ids=item_ids,
        genre_matrix=genre_matrix, popularity=popularity,
        user_index=user_index, item_index=item_index,
    )


def dataset_summary(data: MovieLensData) -> Dict[str, object]:
    rating_counts = data.train.groupby("u_idx").size()
    return {
        "n_users": data.n_users,
        "n_items": data.n_items,
        "n_ratings": int(len(data.ratings)),
        "n_train": int(len(data.train)),
        "n_valid": int(len(data.valid)),
        "n_test": int(len(data.test)),
        "n_genres": len(data.genres),
        "sparsity": round(1 - len(data.ratings) / (data.n_users * data.n_items), 5),
        "avg_ratings_per_user": round(float(rating_counts.mean()), 2),
        "cold_users": int((rating_counts < 5).sum()),
        "rating_mean": round(float(data.train["rating"].mean()), 4),
        "genres": data.genres,
    }


if __name__ == "__main__":  # pragma: no cover
    d = load_data()
    print(dataset_summary(d))
