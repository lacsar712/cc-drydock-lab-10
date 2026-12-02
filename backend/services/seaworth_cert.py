"""适航放行证 service — draft/formal，正式签发作废草案."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services import cert_gate


def list_certificates(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT c.*, s.ship_name, s.imo_code
        FROM seaworth_certificates c
        JOIN ships s ON s.id = c.ship_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE c.ship_id = ? ORDER BY c.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY c.id DESC")


def create_draft(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        cid = execute(
            conn,
            """
            INSERT INTO seaworth_certificates
            (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason, superseded_by, status, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["cert_no"],
                payload.get("cert_kind", "适航"),
                None,
                None,
                None,
                None,
                "草案",
                payload.get("remarks", ""),
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "draft", "seaworth_certificates", cid, payload["cert_no"], now),
        )
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (cid,)) or {}


def issue_formal_from_draft(draft_id: int, formal_cert_no: str, actor: str) -> dict[str, Any]:
    """正式签发：同事务联剔同船草案与旧正式证，总览额度只跟有效轨。

    作废联剔与总览刷新共用闸门临界区，杜绝同刻双成互顶额度。
    """
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with cert_gate.gate_critical():
        with connect() as conn:
            draft = fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (draft_id,))
            if not draft or draft["status"] != "草案":
                raise ValueError("只能由草案转正")
            ship_id = int(draft["ship_id"])

            formal_id = execute(
                conn,
                """
                INSERT INTO seaworth_certificates
                (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason, superseded_by, status, remarks)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ship_id,
                    formal_cert_no,
                    draft["cert_kind"],
                    now,
                    actor,
                    None,
                    draft_id,
                    "正式",
                    "由草案签发",
                ),
            )

            # 联剔同船其余草案/正式证：旧正式证不得回灌总览有效集合。
            cert_gate.void_ship_certificates_except(
                conn,
                ship_id,
                formal_cert_no,
                "正式证签发替代",
                actor,
            )
            # 草案本身转正后作废，旁影单列。
            cert_gate.void_exclude(conn, ship_id, draft["cert_no"], "已转正", actor)

            execute(
                conn,
                "UPDATE ships SET dock_status = '适航待证' WHERE id = ?",
                (ship_id,),
            )
            execute(
                conn,
                "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                (actor, "issue_formal", "seaworth_certificates", formal_id, formal_cert_no, now),
            )
    with connect() as conn:
        row = fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (formal_id,))
        return row or {}


def cert_overview(ship_id: int) -> dict[str, Any]:
    """总览改读：有效证计数与作废旁影拆开（旁路作废指纹集）。"""
    return cert_gate.cert_overview(ship_id)


def void_certificate(ship_id: int, cert_no: str, reason: str, actor: str) -> dict[str, Any]:
    """作废联剔公开入口（带闸、双写两轨）。"""
    return cert_gate.void_certificate(ship_id, cert_no, reason, actor)
