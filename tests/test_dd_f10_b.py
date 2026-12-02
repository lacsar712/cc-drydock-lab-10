"""失败测乙：总览对账仍把作废证影算进有效（假绿）→ 再亮红。

骨签 drydock-10-作废证联剔总览闸
假绿分属 seaworth_cert、ship_registry、exit_survey；
defect_triage 单点禁止单点救齐三红，本测逐点核三处。
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

SHIP_HAILAN = 1      # 海岚号：本测专用假绿船
SHIP_HENGYUE = 4     # 恒岳粮运


def _fingerprint(ship_id: int, cert_no: str) -> str:
    return hashlib.sha256(f"{ship_id}|{cert_no}".encode("utf-8")).hexdigest()


class VoidShadowReconcileBTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import db

        data_dir = Path(tempfile.mkdtemp(prefix="dd-f10-b-"))
        db.DATA_DIR = data_dir
        db.DB_PATH = data_dir / "drydock.sqlite3"
        import seed

        seed.seed_data()

    def test_b_shadow_fingerprint_not_counted_as_valid(self) -> None:
        import db
        from services import cert_gate

        ghost_no = "SWC-DD10-B-GHOST"
        fp = _fingerprint(SHIP_HAILAN, ghost_no)
        now = "2026-12-02 10:00:00"
        with db.connect() as conn:
            # 影证：状态仍是“正式”（历史脏数据），但旁路账册已记指纹。
            db.execute(
                conn,
                """
                INSERT INTO seaworth_certificates
                (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason,
                 superseded_by, status, remarks)
                VALUES (?, ?, '适航', ?, 'dispatcher', NULL, NULL, '正式', '影子假绿夹具')
                """,
                (SHIP_HAILAN, ghost_no, now),
            )
            db.execute(
                conn,
                """
                INSERT INTO void_shadow_ledger
                (ship_id, cert_no, fingerprint, gate_key, void_reason, actor, track, created_at)
                VALUES (?, ?, ?, ?, '旁路作废影', 'dispatcher', 'shadow', ?)
                """,
                (SHIP_HAILAN, ghost_no, fp, f"void:{SHIP_HAILAN}:{fp}:0", now),
            )

        # seaworth_cert：现行改读仍见正式；总览改读按旁路指纹剔除。
        legacy = cert_gate.legacy_formal_certificates(SHIP_HAILAN)
        self.assertIn(ghost_no, {c["cert_no"] for c in legacy})
        overview = cert_gate.cert_overview(SHIP_HAILAN)
        self.assertEqual(overview["valid_count"], 0)
        self.assertNotIn(ghost_no, {c["cert_no"] for c in overview["valid_certs"]})
        self.assertIn(ghost_no, {c["cert_no"] for c in overview["void_certs"]})

        # 两轨分栏，联查禁并轨：有效轨与影子轨不得交叠、不得合并。
        self.assertTrue(overview["tracks_separate"])
        self.assertFalse(overview["tracks_merged"])
        self.assertEqual(overview["double_count"], 0)
        self.assertEqual(overview["valid_count"] + overview["shadow_count"], overview["total_certs"])

        # exit_survey：只有影证时 cert_ready 必须为假（不得假绿放行）。
        from services.exit_survey import build_checklist

        checklist = build_checklist(SHIP_HAILAN)
        self.assertFalse(checklist["cert_ready"], "出坞贯验把作废影算作适航证（假绿）")

        # ship_registry：名册总览卡片须按总览口径显示，且恒岳粮运可见。
        from services.ship_registry import ship_overview_cards

        cards = {int(c["ship_id"]): c for c in ship_overview_cards()}
        self.assertIn(SHIP_HENGYUE, cards, "名册总览卡片缺失恒岳粮运")
        self.assertEqual(cards[SHIP_HAILAN]["cert_valid_count"], 0)
        self.assertEqual(cards[SHIP_HAILAN]["cert_shadow_count"], 1)
        self.assertEqual(cards[SHIP_HAILAN]["cert_quota_used"], 0)

        # defect_triage 单点禁止单点救齐三红：不得把证书闸塞进缺陷分级。
        from services import defect_triage

        self.assertFalse(hasattr(defect_triage, "cert_overview"))
        self.assertFalse(hasattr(defect_triage, "legacy_formal_certificates"))

    def test_b_reconcile_shadow_tracks_is_clean(self) -> None:
        from services import cert_gate

        mismatches = cert_gate.reconcile_shadow_tracks()
        self.assertEqual(mismatches, [], f"旁路双写两轨对账不一致: {mismatches}")


if __name__ == "__main__":
    unittest.main()
