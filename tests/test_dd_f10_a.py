"""失败测甲：作废后总览仍计有效证（有效计数仍多）→ 先亮红。

骨签 drydock-10-作废证联剔总览闸
夹具「作废后总览仍计有效证」：恒岳粮运签发新正式证后，
旧正式证必须被联剔作废，总览有效证计数不得双计。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

SHIP_HENGYUE = 4  # 恒岳粮运
OLD_FORMAL = "SWC-2025-901-FM"


class VoidOverviewGateATest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import db

        data_dir = Path(tempfile.mkdtemp(prefix="dd-f10-a-"))
        db.DATA_DIR = data_dir
        db.DB_PATH = data_dir / "drydock.sqlite3"
        import seed

        seed.seed_data()

    def test_a_void_then_overview_counts_single_valid_cert(self) -> None:
        from services import cert_gate
        from services.seaworth_cert import create_draft, issue_formal_from_draft

        draft = create_draft(
            {
                "ship_id": SHIP_HENGYUE,
                "cert_no": "SWC-DD10-A-DR",
                "remarks": "f10-a 夹具草案",
            },
            "dispatcher",
        )
        formal = issue_formal_from_draft(int(draft["id"]), "SWC-DD10-A-FM", "dispatcher")
        self.assertEqual(formal["status"], "正式")

        # 现行改读仍有效正式集合：旧正式证必须已被作废，集合里只剩新证。
        legacy = cert_gate.legacy_formal_certificates(SHIP_HENGYUE)
        legacy_nos = {c["cert_no"] for c in legacy}
        self.assertEqual(legacy_nos, {"SWC-DD10-A-FM"})
        self.assertNotIn(OLD_FORMAL, legacy_nos)

        # 总览改读旁路作废指纹集：有效计数与作废旁影拆开，不得双计。
        overview = cert_gate.cert_overview(SHIP_HENGYUE)
        self.assertEqual(overview["valid_count"], 1)
        self.assertEqual(overview["quota"], 1)
        self.assertEqual(overview["quota_used"], 1)
        self.assertEqual(overview["quota_remaining"], 0)

        valid_nos = {c["cert_no"] for c in overview["valid_certs"]}
        shadow_nos = {c["cert_no"] for c in overview["void_certs"]}
        self.assertEqual(valid_nos, {"SWC-DD10-A-FM"})
        self.assertIn(OLD_FORMAL, shadow_nos)
        self.assertIn("SWC-DD10-A-DR", shadow_nos)
        self.assertTrue(valid_nos.isdisjoint(shadow_nos))

        # 作废联剔日志要留操作席与证号。
        import db

        with db.connect() as conn:
            rows = db.fetch_all(
                conn,
                "SELECT actor, detail FROM audit_log WHERE action = 'void_exclude'",
            )
        self.assertTrue(rows, "作废联剔日志缺失")
        matched = False
        for row in rows:
            detail = json.loads(row["detail"])
            if detail.get("cert_no") == OLD_FORMAL:
                self.assertEqual(row["actor"], "dispatcher")
                self.assertEqual(detail.get("seat"), "dispatcher")
                self.assertTrue(detail.get("fingerprint"))
                matched = True
        self.assertTrue(matched, "旧正式证未留作废联剔日志（操作席+证号）")

        # 恒岳粮运作废闸键写入坞检快照表，并留下可核对的闸键。
        with db.connect() as conn:
            snaps = db.fetch_all(
                conn,
                "SELECT gate_key, cert_no, epoch FROM dock_snapshots WHERE ship_id = ?",
                (SHIP_HENGYUE,),
            )
        snap_certs = {s["cert_no"] for s in snaps}
        self.assertIn(OLD_FORMAL, snap_certs)
        self.assertTrue(all(s["gate_key"] for s in snaps))

    def test_a_snapshot_rejects_back_write(self) -> None:
        """坞检快照拒回刷：已写入的闸键不得被改写。"""
        import db

        with db.connect() as conn:
            snap = db.fetch_one(conn, "SELECT * FROM dock_snapshots LIMIT 1")
        self.assertIsNotNone(snap)
        with self.assertRaises(Exception):
            with db.connect() as conn:
                conn.execute(
                    "UPDATE dock_snapshots SET cert_no = 'TAMPERED' WHERE id = ?",
                    (int(snap["id"]),),
                )


if __name__ == "__main__":
    unittest.main()
