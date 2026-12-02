"""race_dd_void_sum_10 — 作废与总览刷新并发双请求脚本。

同一时刻发起「作废联剔」与「总览刷新」两路请求，检验闸门是否串行：
- 原先无闸时两路同刻双成、互顶额度 → 竞态失败。
- 加闸后临界区峰值必须为 1，额度不得双计。

可独立运行：python3 tests/race_dd_void_sum_10.py
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def run_race(ship_id: int, cert_no: str, actor: str = "dispatcher") -> dict[str, Any]:
    from services import cert_gate

    cert_gate.reset_race_metrics()
    barrier = threading.Barrier(2)
    results: dict[str, Any] = {}
    errors: list[tuple[str, str]] = []

    def void_worker() -> None:
        try:
            barrier.wait(timeout=5)
            results["void"] = cert_gate.void_certificate(
                ship_id, cert_no, "race_dd_void_sum_10 并发作废", actor
            )
        except Exception as exc:  # noqa: BLE001 - 竞态探针需保留原始异常
            errors.append(("void", repr(exc)))

    def refresh_worker() -> None:
        try:
            barrier.wait(timeout=5)
            results["overview"] = cert_gate.cert_overview(ship_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(("overview", repr(exc)))

    void_thread = threading.Thread(target=void_worker, name="race-void")
    refresh_thread = threading.Thread(target=refresh_worker, name="race-refresh")
    void_thread.start()
    refresh_thread.start()
    void_thread.join(timeout=10)
    refresh_thread.join(timeout=10)

    final = cert_gate.cert_overview(ship_id)
    return {
        "errors": errors,
        "results": results,
        "final": final,
        "peak": cert_gate.critical_section_peak(),
    }


def main() -> int:
    import tempfile

    import db
    import seed

    data_dir = Path(tempfile.mkdtemp(prefix="dd-race-"))
    db.DATA_DIR = data_dir
    db.DB_PATH = data_dir / "drydock.sqlite3"
    seed.seed_data()

    from services.seaworth_cert import create_draft, issue_formal_from_draft

    draft = create_draft(
        {"ship_id": 4, "cert_no": "SWC-RACE-DR", "remarks": "race_dd_void_sum_10"},
        "dispatcher",
    )
    issue_formal_from_draft(int(draft["id"]), "SWC-RACE-FM", "dispatcher")

    outcome = run_race(4, "SWC-RACE-FM")
    final = outcome["final"]
    print("errors:", outcome["errors"])
    print("peak critical section:", outcome["peak"])
    print(
        "final valid/shadow/quota_used/quota:",
        final["valid_count"],
        final["shadow_count"],
        final["quota_used"],
        final["quota"],
    )
    ok = (
        not outcome["errors"]
        and outcome["peak"] == 1
        and final["valid_count"] == 0
        and final["double_count"] == 0
        and final["quota_used"] <= final["quota"]
    )
    print("race_dd_void_sum_10:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
