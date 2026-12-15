"""SQLite 数据仓库：把明细/聚合结果落到 output/webinsight.db。

作用有两个：
1. 大屏页面可直接用 SQL 复核指标，避免"黑盒 JSON"；
2. 答辩演示时可用任意 SQLite 客户端查询，证明指标口径统一。
"""
from __future__ import annotations

import sqlite3
from typing import Dict, Iterable, List

import pandas as pd

import config


def write_tables(tables: Dict[str, pd.DataFrame]) -> None:
    """整表覆盖写入（幂等，可重复执行）。"""
    config.ensure_dirs()
    with sqlite3.connect(config.DB_PATH) as con:
        for name, frame in tables.items():
            frame.to_sql(name, con, if_exists="replace", index=False)


def load_table(name: str) -> pd.DataFrame:
    with sqlite3.connect(config.DB_PATH) as con:
        return pd.read_sql_query(f'SELECT * FROM "{name}"', con)


def query(sql: str, params: Iterable | None = None) -> pd.DataFrame:
    with sqlite3.connect(config.DB_PATH) as con:
        return pd.read_sql_query(sql, con, params=list(params) if params else None)


def table_names() -> List[str]:
    if not config.DB_PATH.exists():
        return []
    with sqlite3.connect(config.DB_PATH) as con:
        rows = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    return [r[0] for r in rows]


if __name__ == "__main__":  # pragma: no cover
    print(config.DB_PATH, table_names())
