"""DB 后端桥：PG 优先 + 显式 SQLite 回退。

背景：fd-zhengxin-api 原全部落 SQLite（personal.db / pulse.db / ledger.db）。
本桥把连接打开点收口到一处：

- 设置 ``FD_ZHENGXIN_PG_URI``（共享 cheap-ts PG，role=fd_zhengxin，db=fd_zhengxin）
  → 所有个人层 / 脉搏环 / 台账 / 灰区队列连接走 PostgreSQL（psycopg2 同步驱动，
  事务语义与 sqlite3 一致：execute 后显式 ``commit()``）。
- 未设置 → 回退本机 SQLite（原路径 / 原行为，测试与本地开发不受影响）。

对外最小接口（两端一致，老代码直接可用）：

- ``conn.execute(sql, params=None) -> Cursor``
- ``conn.executemany(sql, seq)``
- ``conn.executescript(sql)``（多语句 DDL，逐条执行）
- ``conn.commit() / conn.rollback() / conn.close()``
- ``Cursor.fetchone() / fetchall() / rowcount``
- 行对象：``r["col"]``、``r.keys()``、``r[0]``、``len(r)``、迭代、``dict(r)``

方言适配只在 PG 侧做（SQLite 侧保留原生行为）：
- 占位符 ``?`` → ``%s``
- ``INSERT OR IGNORE`` → ``INSERT ... ON CONFLICT DO NOTHING``
- ``rowid`` → 代理序列列 ``_seq``（PG 无 rowid）
- ``COLLATE NOCASE`` → 剥离（PG 侧比较大小写敏感；个人层查询不依赖该排序）
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Sequence

PG_URI_ENV = "FD_ZHENGXIN_PG_URI"

try:  # PG 驱动可选：SQLite 回退路径不要求安装
    import psycopg2

    PgError = psycopg2.Error
except ImportError:  # pragma: no cover - 无 PG 驱动环境
    class PgError(Exception):  # type: ignore[no-redef]
        """占位异常：未装 psycopg2 时与 sqlite3.Error 同口径捕获。"""


# ---------------------------------------------------------------------------
# 行对象：按列名 / 按下标取值，同时兼容 sqlite3.Row 的使用习惯
# ---------------------------------------------------------------------------


class _Row:
    """只读行包装；``dict(r)`` 经 ``keys()`` 取值。"""

    __slots__ = ("_names", "_values")

    def __init__(self, names: list[str], values: Sequence[Any]):
        self._names = list(names)
        self._values = tuple(values)

    def keys(self) -> list[str]:
        return list(self._names)

    def _idx(self, key: str | int) -> int:
        if isinstance(key, int):
            return key
        try:
            return self._names.index(key)
        except ValueError as exc:
            raise KeyError(key) from exc

    def __getitem__(self, key: str | int) -> Any:
        return self._values[self._idx(key)]

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self):
        return iter(self._values)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _Row):
            return self._names == other._names and self._values == other._values
        return NotImplemented

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"_Row({dict(zip(self._names, self._values))})"


# ---------------------------------------------------------------------------
# PG 方言翻译
# ---------------------------------------------------------------------------

_INSERT_OR_IGNORE_RE = re.compile(r"(?is)^INSERT\s+OR\s+IGNORE\s+INTO\b")
_ROWID_RE = re.compile(r"\browid\b")
_COLLATE_NOCASE_RE = re.compile(r"(?is)\bCOLLATE\s+NOCASE\b")


def _translate_sql(sql: str) -> str:
    s = sql.strip()
    s = s.replace("?", "%s")
    if _INSERT_OR_IGNORE_RE.search(s):
        s = _INSERT_OR_IGNORE_RE.sub("INSERT INTO", s)
        s = s.rstrip().rstrip(";")
        s = f"{s} ON CONFLICT DO NOTHING"
    s = _ROWID_RE.sub("_seq", s)
    s = _COLLATE_NOCASE_RE.sub("", s)
    return s


def _split_script(sql: str) -> list[str]:
    """按分号拆 DDL。本服务 DDL 无内嵌字符串/函数体，朴素拆分即可。"""
    parts: list[str] = []
    buf: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            parts.append("\n".join(buf))
            buf = []
    if buf:
        parts.append("\n".join(buf))
    return [p for p in parts if p.strip()]


# ---------------------------------------------------------------------------
# PG 连接 / 游标包装
# ---------------------------------------------------------------------------


class _PgCursor:
    def __init__(self, cur: Any):
        self._cur = cur
        self.rowcount: int = cur.rowcount

    def _row(self, rec: Any) -> _Row | None:
        if rec is None:
            return None
        names = [d[0] for d in self._cur.description]
        return _Row(names, rec)

    def fetchone(self) -> _Row | None:
        return self._row(self._cur.fetchone())

    def fetchall(self) -> list[_Row]:
        return [self._row(r) for r in self._cur.fetchall()]

    def close(self) -> None:
        self._cur.close()


class _PgConn:
    """psycopg2 同步连接包装，暴露与 sqlite3.Connection 一致的最小接口。"""

    def __init__(self, uri: str):
        import psycopg2  # 延迟导入：SQLite 回退路径不依赖 PG 驱动

        self._conn = psycopg2.connect(uri, connect_timeout=10)
        self._conn.autocommit = False
        # 兼容老代码对 conn.row_factory 的属性探测（PG 侧由 _Row 提供命名访问）
        self.row_factory: Any = None

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> _PgCursor:
        cur = self._conn.cursor()
        cur.execute(_translate_sql(sql), params or ())
        return _PgCursor(cur)

    def executemany(self, sql: str, seq: Sequence[Sequence[Any]]) -> _PgCursor:
        cur = self._conn.cursor()
        cur.executemany(_translate_sql(sql), list(seq))
        return _PgCursor(cur)

    def executescript(self, sql: str) -> None:
        for stmt in _split_script(sql):
            self._conn.cursor().execute(stmt)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


# ---------------------------------------------------------------------------
# SQLite 回退
# ---------------------------------------------------------------------------


def _sqlite_open(path: str) -> sqlite3.Connection:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def pg_uri() -> str:
    return os.environ.get(PG_URI_ENV, "").strip()


def is_pg() -> bool:
    return bool(pg_uri())


def connect(sqlite_path: str | None = None) -> Any:
    """按环境选择后端：PG URI 已设 → PG；否则 SQLite 回退。

    ``sqlite_path``：SQLite 模式下的库文件路径（PG 模式忽略）。
    """
    uri = pg_uri()
    if uri:
        return _PgConn(uri)
    return _sqlite_open(sqlite_path or ":memory:")


# ---------------------------------------------------------------------------
# 幂等 PG DDL（CREATE TABLE / INDEX IF NOT EXISTS；可重复执行）
#
# 隔离口径：role=fd_zhengxin / db=fd_zhengxin / schema=public，表名与原 SQLite
# 一致（个人层 / 脉搏环 / 台账 / 灰区队列同库 public 下，靠表名区分，不再分 schema）。
# JSON 列在 SQLite 本就是 TEXT；PG 侧同样落 TEXT，序列化/反序列化仍在应用层。
# ---------------------------------------------------------------------------

ZHENGXIN_DDL: list[str] = [
    # 个人层：理解卡
    """
    CREATE TABLE IF NOT EXISTS understanding_cards (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        topic TEXT NOT NULL,
        digest TEXT NOT NULL,
        key_points TEXT,
        refs TEXT,
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        sealed_at TEXT,
        state TEXT NOT NULL DEFAULT 'restating'
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_cards_user ON understanding_cards(user_id, status)",
    # 个人层：学习地图
    """
    CREATE TABLE IF NOT EXISTS learning_maps (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        title TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        version INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_maps_user ON learning_maps(user_id, created_at)",
    # 个人层：理解年轮
    """
    CREATE TABLE IF NOT EXISTS understanding_annals (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        card_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_annals_user ON understanding_annals(user_id, at)",
    # 审计
    """
    CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY,
        user_id TEXT,
        action TEXT NOT NULL,
        resource TEXT,
        outcome TEXT NOT NULL,
        detail TEXT,
        at TEXT NOT NULL
    )
    """,
    # 处境档案
    """
    CREATE TABLE IF NOT EXISTS situation_declarations (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('region','industry','occupation','asset_class')),
        value TEXT NOT NULL,
        declared_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        revoked_at TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_situation_user ON situation_declarations(user_id, kind)",
    # 决策留痕
    """
    CREATE TABLE IF NOT EXISTS decision_notes (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        at TEXT NOT NULL,
        target_kind TEXT NOT NULL,
        target_ref TEXT NOT NULL,
        target_label TEXT,
        note TEXT NOT NULL,
        refs TEXT,
        revises TEXT,
        UNIQUE (user_id, target_kind, target_ref, note)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_decision_user ON decision_notes(user_id, at)",
    # 判断偏好
    """
    CREATE TABLE IF NOT EXISTS judgment_prefs (
        user_id TEXT PRIMARY KEY,
        statistical INTEGER NOT NULL DEFAULT 1,
        means INTEGER NOT NULL DEFAULT 1,
        personal_j INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL
    )
    """,
    # 脉搏环
    """
    CREATE TABLE IF NOT EXISTS pulse_spectra (
        issue TEXT PRIMARY KEY,
        spectrum TEXT NOT NULL DEFAULT '[]',
        cursor TEXT,
        last_item_id TEXT,
        dropped_no_evidence INTEGER NOT NULL DEFAULT 0,
        last_updated_at TEXT,
        frozen_reason TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    # LLM 成本台账
    """
    CREATE TABLE IF NOT EXISTS llm_ledger (
        id TEXT PRIMARY KEY,
        surface TEXT NOT NULL,
        model TEXT NOT NULL,
        prompt_tokens INTEGER NOT NULL,
        completion_tokens INTEGER NOT NULL,
        usage_method TEXT NOT NULL DEFAULT 'estimated',
        outcome TEXT NOT NULL,
        detail TEXT,
        at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ledger_surface ON llm_ledger(surface, at)",
    # 灰区队列
    """
    CREATE TABLE IF NOT EXISTS grey_queue (
        id TEXT PRIMARY KEY,
        payload TEXT NOT NULL,
        llm_opinion TEXT NOT NULL,
        reason_code TEXT NOT NULL DEFAULT '',
        ruleset_version TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL
    )
    """,
]


def ensure_schema(conn: Any) -> None:
    """幂等建表/索引（PG 模式调用；SQLite 模式走各模块自带 migrate()）。"""
    for stmt in ZHENGXIN_DDL:
        conn.execute(stmt)
    conn.commit()
