"""脉搏光谱刷新 CLI（CronJob 入口）。

用法：
    python -m fd_zhengxin_api.pulse_cli

默认刷新全部在营议题（``FDZX__PULSE_ISSUES`` 逗号分隔可覆盖）。
每议题调用 ``pulse.ingest_spectrum_update`` 做增量摄取；失败如实打印并
让进程以非零退出（K8s Job 记录失败，不静默吞掉）。
"""

from __future__ import annotations

import json
import os
import sys
import time

from . import pulse

DEFAULT_ISSUES = ("自然资源", "部委发布")


def _issues() -> list[str]:
    raw = os.environ.get("FDZX__PULSE_ISSUES") or ",".join(DEFAULT_ISSUES)
    return [x.strip() for x in raw.split(",") if x.strip()]


def main() -> int:
    failed = False
    for issue in _issues():
        last_err: Exception | None = None
        for attempt in range(2):
            try:
                report = pulse.ingest_spectrum_update(issue)
                print(json.dumps({"issue": issue, "report": report}, ensure_ascii=False), flush=True)
                last_err = None
                break
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt == 0 and "deadlock" in str(exc).lower():
                    time.sleep(3)
                    continue
                break
        if last_err is not None:
            failed = True
            print(
                json.dumps(
                    {"issue": issue, "error": f"{type(last_err).__name__}: {last_err}"},
                    ensure_ascii=False,
                ),
                file=sys.stderr,
                flush=True,
            )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())