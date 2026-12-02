"""争用失败测：作废与刷新同刻双成 → 亮红；同事务双写联查影子对账 -10。

骨签 drydock-10-作废证联剔总览闸
并发双请求脚本：tests/race_dd_void_sum_10.py
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from race_dd_void_sum_10 import run_race  # noqa: E402


class VoidRaceGateCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import db

        data_dir = Path(tempfile.mkdtemp(prefix="dd-f10-c-"))
        db.DATA_DIR = data_dir
        db.DB_PATH = data_dir / "drydock.sqlite3"
        import seed

        seed.seed_data()

    def test_c_void_and_refresh_do_not_double_top_quota(self) -> None:
        from services.seaworth_cert import create_draft, issue_formal_from_draft

        draft = create_draft(
            {"ship_id": 4, "cert_no": "SWC-DD10-C-DR", "remarks": "f10-c 夹具"},
            "dispatcher",
        )
        issue_formal_from_draft(int(draft["id"]), "SWC-DD10-C-FM", "dispatcher")

        outcome = run_race(4, "SWC-DD10-C-FM")
        self.assertEqual(outcome["errors"], [], f"并发请求异常: {outcome['errors']}")
        # 作废与刷新不得同刻双成：临界区峰值必须为 1。
        self.assertEqual(outcome["peak"], 1, "作废与总览刷新同刻双成（未串行）")

        final = outcome["final"]
        self.assertEqual(final["valid_count"], 0)
        self.assertEqual(final["double_count"], 0)
        self.assertEqual(final["quota_used"], 0)
        self.assertEqual(final["quota_remaining"], 1)
        self.assertLessEqual(final["quota_used"], final["quota"])

    def test_c_same_transaction_double_write_reconciles_clean(self) -> None:
        import db
        from services import cert_gate
        from services.seaworth_cert import create_draft

        create_draft({"ship_id": 3, "cert_no": "SWC-DD10-C1", "remarks": "同事务一"}, "dispatcher")
        create_draft({"ship_id": 3, "cert_no": "SWC-DD10-C2", "remarks": "同事务二"}, "dispatcher")

        # 同一事务内双写（证表作废 + 旁路账册/快照），随后联查影子对账。
        with db.connect() as conn:
            cert_gate.void_exclude(conn, 3, "SWC-DD10-C1", "同事务联剔一", "dispatcher")
            cert_gate.void_exclude(conn, 3, "SWC-DD10-C2", "同事务联剔二", "dispatcher")
            mismatches = cert_gate.reconcile_shadow_tracks(conn)
            ledger = db.fetch_all(
                conn,
                "SELECT cert_no, actor, track FROM void_shadow_ledger WHERE ship_id = 3",
            )
        self.assertEqual(mismatches, [], f"同事务双写对账不一致: {mismatches}")
        led = {r["cert_no"] for r in ledger}
        self.assertIn("SWC-DD10-C1", led)
        self.assertIn("SWC-DD10-C2", led)
        self.assertTrue(all(r["track"] == "shadow" for r in ledger))
        self.assertTrue(all(r["actor"] == "dispatcher" for r in ledger))


if __name__ == "__main__":
    unittest.main()
