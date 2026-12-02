"""船名册 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services import cert_gate


def list_ships(status: str | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if status:
            return fetch_all(
                conn,
                "SELECT * FROM ships WHERE dock_status = ? ORDER BY ship_name",
                (status,),
            )
        return fetch_all(conn, "SELECT * FROM ships ORDER BY ship_name")


def get_ship(ship_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM ships WHERE id = ?", (ship_id,))


def create_ship(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        sid = execute(
            conn,
            """
            INSERT INTO ships (imo_code, ship_name, ship_type, gross_tonnage, flag_state,
                               dock_status, last_drydock_at, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["imo_code"],
                payload["ship_name"],
                payload["ship_type"],
                float(payload["gross_tonnage"]),
                payload["flag_state"],
                payload.get("dock_status", "在港待坞"),
                payload.get("last_drydock_at"),
                payload.get("notes", ""),
                now,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "create", "ships", sid, payload["ship_name"], now),
        )
    row = get_ship(sid)
    return row or {}


def update_ship_status(ship_id: int, dock_status: str, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        execute(
            conn,
            "UPDATE ships SET dock_status = ? WHERE id = ?",
            (dock_status, ship_id),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "status", "ships", ship_id, dock_status, now),
        )
    return get_ship(ship_id)


def ship_summary() -> list[dict[str, Any]]:
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT dock_status AS label, COUNT(*) AS cnt
            FROM ships GROUP BY dock_status ORDER BY cnt DESC
            """,
        )


def ship_overview_cards() -> list[dict[str, Any]]:
    """名册总览卡片：按作废证联剔总览闸口径展示有效/旁影/额度。"""
    cards: list[dict[str, Any]] = []
    for ship in list_ships():
        ship_id = int(ship["id"])
        overview = cert_gate.cert_overview(ship_id)
        cards.append(
            {
                "ship_id": ship_id,
                "ship_name": ship["ship_name"],
                "imo_code": ship["imo_code"],
                "dock_status": ship["dock_status"],
                "cert_valid_count": overview["valid_count"],
                "cert_shadow_count": overview["shadow_count"],
                "cert_draft_count": overview["draft_count"],
                "cert_quota": overview["quota"],
                "cert_quota_used": overview["quota_used"],
                "cert_quota_remaining": overview["quota_remaining"],
                "cert_tracks_separate": overview["tracks_separate"],
            }
        )
    return cards