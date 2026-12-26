"""FACET solution-ops/v1 读面（gov-politics / 政心）。

匿名、只读、脱敏：从政心自有库（个人层 / 脉搏环 / LLM 台账 / 审计）聚合真实
运营读数，并对参照系、信息流上游做 TCP 可达性探测。不返回用户内容、内部服务
地址、数据库连接或任何凭据；未配置/不可达的项如实报 fail，不做派生兜底。
"""

from __future__ import annotations

import socket
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter

from . import config, db

router = APIRouter()

SCHEMA = "solution-ops/v1"
DOMAIN = "gov-politics"
SOLUTION = "zhengxin"
TITLE = "政心 · FACET solution ops"

# 脉搏快照与 LLM 最近成功调用超过该天数即判为不新鲜/故障。
PULSE_FRESH_DAYS = 14
LLM_FRESH_DAYS = 14
_CST = timezone(timedelta(hours=8))


def _now_cst() -> str:
    return datetime.now(_CST).isoformat(timespec="seconds")


def _parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _age_days(value: Any) -> float | None:
    dt = _parse_ts(value)
    if dt is None:
        return None
    return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)


def _short_ts(value: Any) -> str:
    dt = _parse_ts(value)
    if dt is None:
        return "无记录"
    return dt.astimezone(_CST).strftime("%Y-%m-%d")


def _int(row: Any, key: str, default: int = 0) -> int:
    try:
        value = row[key] if row is not None else default
    except (KeyError, TypeError, IndexError):
        return default
    if value is None:
        return default
    return int(value)


def _db_snapshot() -> dict[str, Any]:
    """只读聚合；连接或查询失败直接抛出，由调用方转成真实 fail。

    PG 模式下一库多表共用连接；未设 PG 时按本地 SQLite 三库分别读取
    （个人层 / 脉搏环 / 台账），保证本地开发与测试走同一口径。
    """
    started = time.perf_counter()
    if db.is_pg():
        shared = db.connect()
        conns = {"personal": shared, "pulse": shared, "ledger": shared}
    else:
        conns = {
            "personal": db.connect(config.db_path()),
            "pulse": db.connect(config.pulse_db_path()),
            "ledger": db.connect(config.ledger_db_path()),
        }
    try:
        def q(section: str, sql: str) -> Any:
            conn = conns[section]
            try:
                return conn.execute(sql).fetchone()
            except Exception:
                conn.rollback()
                raise

        cards = q(
            "personal",
            "SELECT count(*) AS n FROM understanding_cards "
            "WHERE status = 'active'",
        )
        maps = q("personal", "SELECT count(*) AS n FROM learning_maps")
        spectra = q(
            "pulse",
            "SELECT count(*) AS n, "
            "COALESCE(SUM(CASE WHEN spectrum IS NOT NULL AND spectrum != '[]' "
            "THEN 1 ELSE 0 END), 0) AS with_evidence, "
            "max(last_updated_at) AS last_data, max(updated_at) AS last_touch "
            "FROM pulse_spectra",
        )
        ledger = q(
            "ledger",
            "SELECT count(*) AS n, "
            "COALESCE(SUM(CASE WHEN outcome = 'ok' THEN 1 ELSE 0 END), 0) AS ok, "
            "COALESCE(SUM(CASE WHEN outcome = 'error' THEN 1 ELSE 0 END), 0) AS err, "
            "max(at) AS last_at "
            "FROM llm_ledger",
        )
        last_ok = q(
            "ledger",
            "SELECT max(at) AS last_ok FROM llm_ledger WHERE outcome = 'ok'",
        )
        audit = q(
            "personal",
            "SELECT count(*) AS n, max(at) AS last_at FROM audit_log",
        )
        return {
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "active_cards": _int(cards, "n"),
            "learning_maps": _int(maps, "n"),
            "pulse_issues": _int(spectra, "n"),
            "pulse_evidence_issues": _int(spectra, "with_evidence"),
            "pulse_last_data": spectra["last_data"] if spectra else None,
            "pulse_last_touch": spectra["last_touch"] if spectra else None,
            "llm_calls": _int(ledger, "n"),
            "llm_ok": _int(ledger, "ok"),
            "llm_err": _int(ledger, "err"),
            "llm_last_at": ledger["last_at"] if ledger else None,
            "llm_last_ok": last_ok["last_ok"] if last_ok else None,
            "audit_entries": _int(audit, "n"),
            "audit_last_at": audit["last_at"] if audit else None,
        }
    finally:
        seen: set[int] = set()
        for conn in conns.values():
            if id(conn) in seen:
                continue
            seen.add(id(conn))
            try:
                conn.close()
            except Exception:
                pass


def _probe_tcp(url: str) -> dict[str, Any]:
    """TCP 可达性探测；不暴露 URL、不发起业务调用。"""
    url = (url or "").strip()
    if not url:
        return {"configured": False, "ok": False, "ms": None, "reason": "未配置"}
    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not host:
        return {"configured": True, "ok": False, "ms": None, "reason": "地址无效"}
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=1.5):
            pass
        return {
            "configured": True,
            "ok": True,
            "ms": round((time.perf_counter() - started) * 1000),
            "reason": "",
        }
    except OSError:
        return {
            "configured": True,
            "ok": False,
            "ms": round((time.perf_counter() - started) * 1000),
            "reason": "TCP 不可达",
        }


def _check(check_id: str, label: str, ok: bool, detail: str) -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "ok": ok,
        "status": "pass" if ok else "fail",
        "detail": detail,
    }


def _signal(signal_id: str, label: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"id": signal_id, "label": label, "ok": ok, "detail": detail}


def _metric(
    metric_id: str,
    label: str,
    value: Any,
    status: str,
    threshold: str,
    source: str = "fd-zhengxin:solution-ops",
) -> dict[str, Any]:
    return {
        "id": metric_id,
        "label": label,
        "value": value,
        "status": status,
        "threshold": threshold,
        "source": source,
    }


def build_snapshot() -> dict[str, Any]:
    """组装 solution-ops/v1 快照。"""
    generated_at = _now_cst()

    # 真实上游探测（无论数据库是否可读都测）。
    ref_probe = _probe_tcp(config.reference_base_url())
    info_probe = _probe_tcp(config.infostream_base_url())

    db_error = ""
    snap: dict[str, Any] = {}
    try:
        snap = _db_snapshot()
    except Exception as exc:  # 不把连接串写进响应
        db_error = type(exc).__name__

    db_ok = not db_error

    # ---- 时间窗口 ----
    pulse_age = _age_days(snap.get("pulse_last_data"))
    llm_ok_age = _age_days(snap.get("llm_last_ok"))
    pulse_fresh = pulse_age is not None and pulse_age <= PULSE_FRESH_DAYS
    llm_ok_fresh = llm_ok_age is not None and llm_ok_age <= LLM_FRESH_DAYS

    pulse_age_text = f"{pulse_age:.0f} 天前" if pulse_age is not None else "无时间"
    llm_ok_age_text = f"{llm_ok_age:.0f} 天前" if llm_ok_age is not None else "无成功记录"

    if db_ok:
        service_detail = f"API 可达；数据库可读（{snap['latency_ms']}ms）"
        pulse_detail = (
            f"{snap['pulse_issues']} 个议题快照，其中 "
            f"{snap['pulse_evidence_issues']} 个含立场证据；"
            f"最近数据 {_short_ts(snap.get('pulse_last_data'))}（{pulse_age_text}）"
        )
        llm_rate = (
            round(100.0 * snap["llm_ok"] / snap["llm_calls"], 1)
            if snap["llm_calls"]
            else 0.0
        )
        llm_detail = (
            f"LLM 台账 {snap['llm_calls']} 条（成功 {snap['llm_ok']}、"
            f"失败 {snap['llm_err']}，成功率 {llm_rate}%）；"
            f"最近成功 {_short_ts(snap.get('llm_last_ok'))}（{llm_ok_age_text}）"
        )
    else:
        service_detail = f"API 可达；数据库不可读（{db_error}）"
        pulse_detail = "数据库不可读，脉搏读数缺失"
        llm_detail = "数据库不可读，LLM 台账读数缺失"
        pulse_fresh = False
        llm_ok_fresh = False

    if ref_probe["ok"]:
        ref_detail = f"TCP 可达（{ref_probe['ms']}ms）"
    elif not ref_probe["configured"]:
        ref_detail = "未配置（不发起调用）"
    else:
        ref_detail = f"TCP 不可达（{ref_probe['ms']}ms）"

    if info_probe["ok"]:
        info_detail = f"TCP 可达（{info_probe['ms']}ms）"
    elif not info_probe["configured"]:
        info_detail = "未配置（不发起调用）"
    else:
        info_detail = f"TCP 不可达（{info_probe['ms']}ms）"

    # 个人层样本：要求有可用理解卡与学习地图，而不是把空库当通过。
    personal_ok = db_ok and snap["active_cards"] >= 1 and snap["learning_maps"] >= 1
    if db_ok:
        personal_detail = (
            f"有效理解卡 {snap['active_cards']} 张、"
            f"学习地图 {snap['learning_maps']} 份"
        )
    else:
        personal_detail = "数据库不可读，无法核验个人层样本"

    evidence_ok = (
        db_ok and snap["pulse_issues"] >= 1 and snap["pulse_evidence_issues"] >= 1
    )
    audit_ok = db_ok and snap["audit_entries"] >= 1
    if db_ok:
        audit_detail = (
            f"审计记录 {snap['audit_entries']} 条，"
            f"最近 {_short_ts(snap.get('audit_last_at'))}"
        )
    else:
        audit_detail = "数据库不可读，无法核验审计记录"

    checks = [
        _check("service_health", "核心服务与数据库探针", db_ok, service_detail),
        _check("personal_layer_sample", "个人层核心样本", personal_ok, personal_detail),
        _check("pulse_evidence", "脉搏环立场证据", evidence_ok, pulse_detail),
        _check(
            "llm_pipeline_health",
            "LLM 台账近期成功率",
            llm_ok_fresh,
            llm_detail,
        ),
        _check(
            "upstream_reference",
            "参照系上游可达",
            bool(ref_probe["ok"]),
            ref_detail,
        ),
        _check(
            "upstream_infostream",
            "信息流上游可达",
            bool(info_probe["ok"]),
            info_detail,
        ),
        _check("audit_trail", "审计记录可读", audit_ok, audit_detail),
    ]

    counts = {"pass": 0, "warn": 0, "fail": 0, "blocked": 0}
    for c in checks:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    eval_status = "pass" if counts["fail"] == 0 else "fail"
    summary = (
        f"{len(checks)} 项政心域验证检查：pass {counts['pass']}、"
        f"warn {counts['warn']}、fail {counts['fail']}、blocked {counts['blocked']}"
        "（pass 仅表示该项实测通过）"
    )

    # ---- 监控信号 ----
    if db_ok:
        db_signal_detail = (
            f"可读 · {snap['latency_ms']}ms · 理解卡 {snap['active_cards']} / "
            f"学习地图 {snap['learning_maps']} / 脉搏 {snap['pulse_issues']} / "
            f"LLM 台账 {snap['llm_calls']} / 审计 {snap['audit_entries']}"
        )
        pulse_signal_detail = (
            f"最近数据 {_short_ts(snap.get('pulse_last_data'))}（{pulse_age_text}）"
            f" · 阈值 ≤ {PULSE_FRESH_DAYS} 天"
        )
        llm_signal_detail = (
            f"成功 {snap['llm_ok']}/{snap['llm_calls']} · "
            f"最近成功 {_short_ts(snap.get('llm_last_ok'))}（{llm_ok_age_text}）"
            f" · 阈值 ≤ {LLM_FRESH_DAYS} 天"
        )
        audit_signal_detail = (
            f"{snap['audit_entries']} 条 · 最近 "
            f"{_short_ts(snap.get('audit_last_at'))}"
        )
    else:
        db_signal_detail = f"数据库不可读（{db_error}）"
        pulse_signal_detail = "数据库不可读，脉搏读数缺失"
        llm_signal_detail = "数据库不可读，LLM 台账缺失"
        audit_signal_detail = "数据库不可读，审计读数缺失"

    signals = [
        _signal("db:zhengxin", "政心数据库", db_ok, db_signal_detail),
        _signal(
            "service:reference",
            "参照系上游",
            bool(ref_probe["ok"]),
            ref_detail,
        ),
        _signal(
            "service:infostream",
            "信息流上游",
            bool(info_probe["ok"]),
            info_detail,
        ),
        _signal(
            "data:pulse_freshness",
            "脉搏数据新鲜度",
            pulse_fresh,
            pulse_signal_detail,
        ),
        _signal(
            "data:llm_success",
            "LLM 近期成功水位",
            llm_ok_fresh,
            llm_signal_detail,
        ),
        _signal(
            "data:audit_trail",
            "审计日志可读",
            db_ok and snap["audit_entries"] >= 1,
            audit_signal_detail,
        ),
    ]
    mon_status = "pass" if all(s["ok"] for s in signals) else "fail"

    # ---- 指标投影 ----
    metrics: list[dict[str, Any]] = [
        _metric(
            "service_db",
            "核心服务 + 数据库",
            "1/1" if db_ok else "0/1",
            "pass" if db_ok else "fail",
            "API 可达且数据库可读",
        ),
        _metric(
            "personal_cards",
            "有效理解卡",
            snap.get("active_cards", "unavailable") if db_ok else "unavailable",
            "pass" if personal_ok else "fail",
            "≥ 1 张有效理解卡",
            "fd-zhengxin:understanding_cards",
        ),
        _metric(
            "personal_maps",
            "学习地图",
            snap.get("learning_maps", "unavailable") if db_ok else "unavailable",
            "pass"
            if db_ok and snap.get("learning_maps", 0) >= 1
            else "fail",
            "≥ 1 份学习地图",
            "fd-zhengxin:learning_maps",
        ),
        _metric(
            "pulse_issues",
            "脉搏议题快照",
            snap.get("pulse_issues", "unavailable") if db_ok else "unavailable",
            "pass" if evidence_ok else "fail",
            "≥ 1 个议题且含立场证据",
            "fd-zhengxin:pulse_spectra",
        ),
        _metric(
            "pulse_evidence_issues",
            "含立场证据议题",
            snap.get("pulse_evidence_issues", "unavailable")
            if db_ok
            else "unavailable",
            "pass" if evidence_ok else "fail",
            "≥ 1 个议题含证据",
            "fd-zhengxin:pulse_spectra",
        ),
        _metric(
            "pulse_freshness_days",
            "脉搏数据年龄（天）",
            round(pulse_age, 1) if pulse_age is not None else "unavailable",
            "pass" if pulse_fresh else "fail",
            f"≤ {PULSE_FRESH_DAYS} 天",
            "fd-zhengxin:pulse_spectra.last_updated_at",
        ),
        _metric(
            "llm_calls",
            "LLM 台账条目",
            snap.get("llm_calls", "unavailable") if db_ok else "unavailable",
            "info",
            "只读计数",
            "fd-zhengxin:llm_ledger",
        ),
        _metric(
            "llm_last_ok_age_days",
            "LLM 最近成功距今（天）",
            round(llm_ok_age, 1) if llm_ok_age is not None else "unavailable",
            "pass" if llm_ok_fresh else "fail",
            f"≤ {LLM_FRESH_DAYS} 天",
            "fd-zhengxin:llm_ledger",
        ),
        _metric(
            "audit_entries",
            "审计记录",
            snap.get("audit_entries", "unavailable") if db_ok else "unavailable",
            "pass" if audit_ok else "fail",
            "≥ 1 条",
            "fd-zhengxin:audit_log",
        ),
        _metric(
            "upstream_reference",
            "参照系上游",
            "可达" if ref_probe["ok"] else ("未配置" if not ref_probe["configured"] else "不可达"),
            "pass" if ref_probe["ok"] else "fail",
            "TCP 可达",
            "fd-zhengxin:reference_base_url",
        ),
        _metric(
            "upstream_infostream",
            "信息流上游",
            "可达" if info_probe["ok"] else ("未配置" if not info_probe["configured"] else "不可达"),
            "pass" if info_probe["ok"] else "fail",
            "TCP 可达",
            "fd-zhengxin:infostream_base_url",
        ),
    ]

    return {
        "schema": SCHEMA,
        "domain": DOMAIN,
        "solution": SOLUTION,
        "title": TITLE,
        "generated_at": generated_at,
        "available": True,
        "evaluation": {
            "available": True,
            "status": eval_status,
            "summary": summary,
            "counts": counts,
            "checks": checks,
        },
        "monitoring": {
            "available": True,
            "status": mon_status,
            "source": "fd-zhengxin:solution-ops",
            "generated_at": generated_at,
            "signals": signals,
        },
        "metrics": metrics,
        "honesty": [
            "读数由政心自有库只读聚合与上游 TCP 探测组成；不含用户内容、内部服务地址、数据库连接或凭据",
            "pass 仅表示该项实测通过；TCP 可达不等于上游业务调用成功",
            "未配置或不可达项如实判 fail，不采用派生兜底",
        ],
    }


@router.get("/api/solution/gov-politics/ops")
def solution_ops() -> dict[str, Any]:
    """匿名只读 FACET solution-ops/v1 快照。"""
    return build_snapshot()