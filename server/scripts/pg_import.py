#!/usr/bin/env python3
"""SQLite → 共享 PostgreSQL 幂等导入 + 行数/全表对拍（fd-zhengxin-api）。

用法：
    FD_ZHENGXIN_PG_URI=postgresql://... \\
        python pg_import.py --source-dir <目录，含 personal.db / pulse.db / ledger.db>

口径：
- 幂等：先 ``ensure_schema``（CREATE TABLE/INDEX IF NOT EXISTS），再逐表 DELETE
  后重灌；脚本可重复执行，不依赖人工清库。
- 对拍：逐表比对行数；全表行规范化后做快照哈希比对（生产体量小，全表校验）；
  并抽取前若干行逐字段打印，供人工核对。
- 不写别人的库/schema；只连 FD_ZHENGXIN_PG_URI 指向的 fd_zhengxin 库 public。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

# 允许从服务根目录直接运行：把 server/ 加入 sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fd_zhengxin_api import db  # noqa: E402

# 目标表 → 主键列（PG public schema；与 db.ZHENGXIN_DDL 对齐）
TABLES: dict[str, str] = {
    "understanding_cards": "id",
    "learning_maps": "id",
    "understanding_annals": "id",
    "audit_log": "id",
    "situation_declarations": "id",
    "decision_notes": "id",
    "judgment_prefs": "user_id",
    "pulse_spectra": "issue",
    "llm_ledger": "id",
    "grey_queue": "id",
}

SAMPLE_ROWS = 20


def _norm(v: object) -> object:
    """规范化取值用于比对：None 保持 None，其余转字符串（TEXT/INTEGER/REAL 同口径）。"""
    if v is None:
        return None
    return str(v)


def _sqlite_tables(src: sqlite3.Connection) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for (name,) in src.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ):
        if name.startswith("sqlite_"):
            continue
        out[name] = [r[1] for r in src.execute(f'PRAGMA table_info("{name}")')]
    return out


def _load_source(source_dir: Path) -> dict[str, sqlite3.Connection]:
    dbs: dict[str, sqlite3.Connection] = {}
    for f in sorted(source_dir.glob("*.db")):
        conn = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
        dbs[f.name] = conn
    if not dbs:
        raise SystemExit(f"源目录未找到 *.db：{source_dir}")
    return dbs


def _source_for_table(dbs: dict[str, sqlite3.Connection], table: str) -> sqlite3.Connection | None:
    for conn in dbs.values():
        if table in _sqlite_tables(conn):
            return conn
    return None


def _snapshot_hash(rows: list[tuple], cols: list[str]) -> str:
    payload = json.dumps(
        [[_norm(v) for v in row] for row in rows],
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="SQLite → PG 幂等导入 + 对拍（fd-zhengxin-api）")
    ap.add_argument("--source-dir", required=True, help="含 SQLite .db 的目录（只读打开）")
    ap.add_argument("--reset", action="store_true", default=True,
                    help="导入前逐表 DELETE（默认开；幂等重放）")
    args = ap.parse_args()

    source_dir = Path(args.source_dir)
    if not source_dir.is_dir():
        raise SystemExit(f"源目录不存在：{source_dir}")

    if not db.is_pg():
        raise SystemExit(
            f"未设置 {db.PG_URI_ENV}；本脚本只导入共享 PG，SQLite 回退路径不需要导入。"
        )

    pg = db.connect()
    db.ensure_schema(pg)
    dbs = _load_source(source_dir)

    print(f"== 源目录：{source_dir}")
    for name, conn in dbs.items():
        tabs = _sqlite_tables(conn)
        print(f"  {name}: " + ", ".join(tabs))

    failures: list[str] = []
    report: list[dict] = []

    for table, pk in TABLES.items():
        src = _source_for_table(dbs, table)
        if src is None:
            # 目标表在源快照里没有对应库（如 grey_queue 生产空表）：PG 侧保持空表
            pg.execute(f'DELETE FROM "{table}"')
            pg.commit()
            pg_n = pg.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            report.append({"table": table, "sqlite": 0, "pg": pg_n, "hash_match": True})
            print(f"  · {table}: 源无此表，PG 清空为 {pg_n} 行")
            continue

        cols = _sqlite_tables(src)[table]
        col_list = ", ".join(f'"{c}"' for c in cols)
        placeholders = ", ".join(["%s"] * len(cols))

        src_rows = src.execute(
            f'SELECT {col_list} FROM "{table}" ORDER BY "{pk}"'
        ).fetchall()

        if args.reset:
            pg.execute(f'DELETE FROM "{table}"')
        pg.executemany(
            f'INSERT INTO "{table}" ({col_list}) VALUES ({placeholders})',
            [list(r) for r in src_rows],
        )
        pg.commit()

        pg_rows = pg.execute(
            f'SELECT {col_list} FROM "{table}" ORDER BY "{pk}"'
        ).fetchall()
        pg_n = len(pg_rows)
        sqlite_n = len(src_rows)

        src_hash = _snapshot_hash(src_rows, cols)
        pg_hash = _snapshot_hash([tuple(r) for r in pg_rows], cols)
        match = src_hash == pg_hash

        report.append({"table": table, "sqlite": sqlite_n, "pg": pg_n,
                       "hash_match": match})
        status = "OK" if match else "MISMATCH"
        print(f"  · {table}: sqlite={sqlite_n} pg={pg_n} 快照哈希={status}")
        if not match:
            failures.append(table)

        # 抽样逐字段打印（前 SAMPLE_ROWS 行）
        for r in src_rows[:SAMPLE_ROWS]:
            print("      src | " + " | ".join(f"{c}={_norm(v)}" for c, v in zip(cols, r)))

    pg.close()
    for conn in dbs.values():
        conn.close()

    print("\n== 对拍汇总 ==")
    for row in report:
        print(f"  {row['table']}: sqlite={row['sqlite']} pg={row['pg']} "
              f"hash_match={row['hash_match']}")

    if failures:
        print(f"\nFAILED 表：{failures}")
        return 1
    print("\n全部表行数 + 全表快照哈希对拍通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
