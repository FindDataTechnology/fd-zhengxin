"""solution-ops/v1 读面测试（gov-politics / 政心）。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from fd_zhengxin_api import solution_ops
from fd_zhengxin_api.main import app

client = TestClient(app)


def _ts(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) - delta).isoformat()


def _prepare(tmp_path: Path) -> tuple[Path, Path, Path]:
    personal = tmp_path / "personal.db"
    pulse = tmp_path / "pulse.db"
    ledger = tmp_path / "ledger.db"

    c = sqlite3.connect(personal)
    c.executescript(
        """
        CREATE TABLE understanding_cards (id TEXT, status TEXT);
        CREATE TABLE learning_maps (id TEXT);
        CREATE TABLE audit_log (id TEXT, at TEXT);
        """
    )
    c.execute("INSERT INTO understanding_cards VALUES ('c1', 'active')")
    c.execute("INSERT INTO learning_maps VALUES ('m1')")
    c.execute("INSERT INTO audit_log VALUES ('a1', ?)", (_ts(timedelta(days=1)),))
    c.commit()
    c.close()

    c = sqlite3.connect(pulse)
    c.executescript(
        """
        CREATE TABLE pulse_spectra (
            issue TEXT, spectrum TEXT, last_updated_at TEXT, updated_at TEXT
        );
        """
    )
    c.execute(
        "INSERT INTO pulse_spectra VALUES (?, ?, ?, ?)",
        ("自然资源", '[{"stance_label":"支持推进","evidence":[]}]', _ts(timedelta(days=40)), _ts(timedelta(days=40))),
    )
    c.commit()
    c.close()

    c = sqlite3.connect(ledger)
    c.executescript(
        """
        CREATE TABLE llm_ledger (id TEXT, outcome TEXT, at TEXT);
        """
    )
    c.execute("INSERT INTO llm_ledger VALUES ('l1', 'ok', ?)", (_ts(timedelta(days=40)),))
    c.execute("INSERT INTO llm_ledger VALUES ('l2', 'error', ?)", (_ts(timedelta(days=1)),))
    c.commit()
    c.close()

    return personal, pulse, ledger


def _env(monkeypatch, personal: Path, pulse: Path, ledger: Path) -> None:
    monkeypatch.delenv("FD_ZHENGXIN_PG_URI", raising=False)
    monkeypatch.setenv("FDZX__DB", str(personal))
    monkeypatch.setenv("FDZX__PULSE_DB", str(pulse))
    monkeypatch.setenv("FDZX__LEDGER_DB", str(ledger))
    monkeypatch.setenv("FDZX__REFERENCE_BASE_URL", "http://reference.invalid:8000/mcp")
    monkeypatch.setenv("FDZX__INFOSTREAM_BASE_URL", "http://info.invalid:8080/mcp")
    monkeypatch.setattr(
        solution_ops,
        "_probe_tcp",
        lambda url: {"configured": True, "ok": True, "ms": 2, "reason": ""},
    )


def test_solution_ops_reports_stale_pipeline(tmp_path: Path, monkeypatch) -> None:
    personal, pulse, ledger = _prepare(tmp_path)
    _env(monkeypatch, personal, pulse, ledger)

    resp = client.get("/api/solution/gov-politics/ops")
    assert resp.status_code == 200
    body = resp.json()
    assert body["schema"] == "solution-ops/v1"
    assert body["domain"] == "gov-politics"
    assert body["available"] is True

    checks = {c["id"]: c for c in body["evaluation"]["checks"]}
    assert checks["service_health"]["ok"] is True
    assert checks["personal_layer_sample"]["ok"] is True
    assert checks["pulse_evidence"]["ok"] is True
    assert checks["llm_pipeline_health"]["ok"] is False
    assert checks["upstream_reference"]["ok"] is True
    assert checks["upstream_infostream"]["ok"] is True
    assert checks["audit_trail"]["ok"] is True
    assert body["evaluation"]["status"] == "fail"
    assert body["evaluation"]["counts"]["fail"] == 1

    signals = {s["id"]: s for s in body["monitoring"]["signals"]}
    assert signals["db:zhengxin"]["ok"] is True
    assert signals["data:pulse_freshness"]["ok"] is False
    assert signals["data:llm_success"]["ok"] is False
    assert body["monitoring"]["status"] == "fail"

    metrics = {m["id"]: m for m in body["metrics"]}
    assert metrics["pulse_freshness_days"]["status"] == "fail"
    assert metrics["llm_last_ok_age_days"]["status"] == "fail"

    text = resp.text
    assert "invalid" not in text
    assert "svc.cluster.local" not in text
    assert "postgres" not in text.lower()


def test_solution_ops_all_pass_when_fresh(tmp_path: Path, monkeypatch) -> None:
    personal, pulse, ledger = _prepare(tmp_path)
    fresh = _ts(timedelta(hours=1))
    c = sqlite3.connect(pulse)
    c.execute("UPDATE pulse_spectra SET last_updated_at=?, updated_at=?", (fresh, fresh))
    c.commit()
    c.close()
    c = sqlite3.connect(ledger)
    c.execute("UPDATE llm_ledger SET at=? WHERE id='l1'", (fresh,))
    c.commit()
    c.close()
    _env(monkeypatch, personal, pulse, ledger)

    resp = client.get("/api/solution/gov-politics/ops")
    assert resp.status_code == 200
    body = resp.json()
    assert body["evaluation"]["status"] == "pass"
    assert body["evaluation"]["counts"]["fail"] == 0
    assert body["monitoring"]["status"] == "pass"


def test_solution_ops_reports_db_failure(tmp_path: Path, monkeypatch) -> None:
    personal, pulse, ledger = _prepare(tmp_path)
    _env(monkeypatch, personal, pulse, ledger)
    monkeypatch.setenv("FDZX__DB", str(tmp_path / "missing" / "personal.db"))
    monkeypatch.setenv("FDZX__PULSE_DB", str(tmp_path / "missing" / "pulse.db"))
    monkeypatch.setenv("FDZX__LEDGER_DB", str(tmp_path / "missing" / "ledger.db"))

    resp = client.get("/api/solution/gov-politics/ops")
    assert resp.status_code == 200
    body = resp.json()
    checks = {c["id"]: c for c in body["evaluation"]["checks"]}
    assert checks["service_health"]["ok"] is False
    assert checks["service_health"]["status"] == "fail"
    assert body["evaluation"]["status"] == "fail"
    assert body["monitoring"]["status"] == "fail"