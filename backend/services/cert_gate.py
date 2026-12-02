"""作废证联剔总览闸 — 单点闸门服务。

骨签 drydock-10-作废证联剔总览闸

工程形态（已择定）：
- 主能力：有效证计数与作废旁影拆开。总览改读「旁路作废指纹集」，
  有效证计数只跟被选边（有效轨），作废影单列于旁路轨。
- 闸键写入坞检快照表 `dock_snapshots` 并拒回刷（trigger 只可追加）。
- 作废影沉坞旁路账册 `void_shadow_ledger`，双写两轨（灵/影），只读禁并轨。
- 同事务双写联查影子对账；作废与总览刷新共用临界区，禁止同刻双成互顶额度。

本模块只依赖 db，不反向依赖 seaworth_cert，避免循环引用。
"""
from __future__ import annotations

import hashlib
import json
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from db import connect, execute, fetch_all, fetch_one

# 每船适航有效证额度（单一有效证，作废影不占额）。
QUOTA_PER_SHIP = 1

# 双写两轨：有效轨（灵）与作废旁影轨（影），联查禁并轨。
TRACK_VALID = "valid"
TRACK_SHADOW = "shadow"

_gate_lock = threading.RLock()
_metric_guard = threading.Lock()
_in_critical = 0
_peak_critical = 0


@contextmanager
def gate_critical() -> Iterator[None]:
    """作废与总览刷新共用临界区：同刻只允许一路进入，杜绝双成互顶。"""
    global _in_critical, _peak_critical
    with _gate_lock:
        with _metric_guard:
            _in_critical += 1
            if _in_critical > _peak_critical:
                _peak_critical = _in_critical
        try:
            yield
        finally:
            with _metric_guard:
                _in_critical -= 1


def reset_race_metrics() -> None:
    global _in_critical, _peak_critical
    with _metric_guard:
        _in_critical = 0
        _peak_critical = 0


def critical_section_peak() -> int:
    with _metric_guard:
        return _peak_critical


def _now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def cert_fingerprint(ship_id: int, cert_no: str) -> str:
    return hashlib.sha256(f"{int(ship_id)}|{cert_no}".encode("utf-8")).hexdigest()


def _shadow_fingerprints(conn, ship_id: int) -> set[str]:
    rows = fetch_all(
        conn,
        "SELECT fingerprint FROM void_shadow_ledger WHERE ship_id = ?",
        (int(ship_id),),
    )
    return {r["fingerprint"] for r in rows}


def _shadow_cert_nos(conn, ship_id: int) -> set[str]:
    rows = fetch_all(
        conn,
        "SELECT cert_no FROM void_shadow_ledger WHERE ship_id = ?",
        (int(ship_id),),
    )
    return {r["cert_no"] for r in rows}


def legacy_formal_certificates(ship_id: int) -> list[dict[str, Any]]:
    """现行改读：仍按有效正式集合（未做作废联剔的旧口径）。

    保留此口径用于对照与兼容；总览改读请用 cert_overview()。
    """
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT c.*, s.ship_name, s.imo_code
            FROM seaworth_certificates c
            JOIN ships s ON s.id = c.ship_id
            WHERE c.ship_id = ? AND c.status = '正式'
            ORDER BY c.id DESC
            """,
            (int(ship_id),),
        )


def _next_epoch(conn, ship_id: int) -> int:
    row = fetch_one(
        conn,
        "SELECT COALESCE(MAX(epoch), 0) AS e FROM dock_snapshots WHERE ship_id = ?",
        (int(ship_id),),
    )
    return int(row["e"]) + 1 if row else 1


def void_exclude(
    conn,
    ship_id: int,
    cert_no: str,
    reason: str,
    actor: str,
) -> dict[str, Any]:
    """同事务联剔：证表作废 + 旁路影账册 + 坞检快照闸键 + 审计。

    幂等：已作废且已留闸键者直接返回，不重复追加。
    调用方须已持有 gate_critical()。
    """
    ship_id = int(ship_id)
    actor = actor or "anonymous"
    cert = fetch_one(
        conn,
        "SELECT * FROM seaworth_certificates WHERE ship_id = ? AND cert_no = ?",
        (ship_id, cert_no),
    )
    if not cert:
        raise ValueError(f"证书不存在：{cert_no}")

    fingerprint = cert_fingerprint(ship_id, cert_no)
    existing_snap = fetch_one(
        conn,
        "SELECT * FROM dock_snapshots WHERE ship_id = ? AND cert_no = ?",
        (ship_id, cert_no),
    )
    if cert["status"] == "作废" and existing_snap:
        return {
            "cert_no": cert_no,
            "fingerprint": fingerprint,
            "gate_key": existing_snap["gate_key"],
            "epoch": int(existing_snap["epoch"]),
            "idempotent": True,
        }

    execute(
        conn,
        "UPDATE seaworth_certificates SET status = '作废', void_reason = ? WHERE id = ?",
        (reason, int(cert["id"])),
    )

    epoch = _next_epoch(conn, ship_id)
    gate_key = f"void:{ship_id}:{fingerprint}:{epoch}"
    now = _now()

    if not existing_snap:
        execute(
            conn,
            """
            INSERT INTO dock_snapshots
            (ship_id, gate_key, cert_no, epoch, fingerprint, snapshot_kind, actor, created_at)
            VALUES (?, ?, ?, ?, ?, 'void_gate', ?, ?)
            """,
            (ship_id, gate_key, cert_no, epoch, fingerprint, actor, now),
        )

    already_ledger = fetch_one(
        conn,
        "SELECT id FROM void_shadow_ledger WHERE ship_id = ? AND cert_no = ? AND fingerprint = ?",
        (ship_id, cert_no, fingerprint),
    )
    if not already_ledger:
        execute(
            conn,
            """
            INSERT INTO void_shadow_ledger
            (ship_id, cert_no, fingerprint, gate_key, void_reason, actor, track, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ship_id, cert_no, fingerprint, gate_key, reason, actor, TRACK_SHADOW, now),
        )

    detail = json.dumps(
        {
            "cert_no": cert_no,
            "seat": actor,
            "actor": actor,
            "fingerprint": fingerprint,
            "gate_key": gate_key,
            "reason": reason,
        },
        ensure_ascii=False,
    )
    execute(
        conn,
        "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
        (actor, "void_exclude", "seaworth_certificates", int(cert["id"]), detail, now),
    )
    return {
        "cert_no": cert_no,
        "fingerprint": fingerprint,
        "gate_key": gate_key,
        "epoch": epoch,
        "idempotent": False,
    }


def void_certificate(ship_id: int, cert_no: str, reason: str, actor: str) -> dict[str, Any]:
    """作废联剔公开入口：整段临界区 + 单事务双写。"""
    with gate_critical():
        with connect() as conn:
            return void_exclude(conn, ship_id, cert_no, reason, actor)


def void_ship_certificates_except(
    conn,
    ship_id: int,
    keep_cert_no: str | None,
    reason: str,
    actor: str,
) -> list[dict[str, Any]]:
    """联剔同船全部草案/正式证（保留 keep_cert_no）。调用方须持闸。"""
    rows = fetch_all(
        conn,
        """
        SELECT cert_no FROM seaworth_certificates
        WHERE ship_id = ? AND status IN ('草案', '正式') AND cert_no != ?
        """,
        (int(ship_id), keep_cert_no or ""),
    )
    out: list[dict[str, Any]] = []
    for row in rows:
        out.append(void_exclude(conn, int(ship_id), row["cert_no"], reason, actor))
    return out


def cert_overview(ship_id: int, conn=None) -> dict[str, Any]:
    """总览改读旁路作废指纹集：有效计数与作废旁影拆开，联查禁并轨。"""
    with gate_critical():
        if conn is None:
            with connect() as own_conn:
                return _cert_overview(own_conn, ship_id)
        return _cert_overview(conn, ship_id)


def _cert_overview(conn, ship_id: int) -> dict[str, Any]:
    ship_id = int(ship_id)
    certs = fetch_all(
        conn,
        """
        SELECT c.id, c.ship_id, c.cert_no, c.cert_kind, c.status, c.issued_at,
               c.issued_by, c.void_reason, c.remarks
        FROM seaworth_certificates c
        WHERE c.ship_id = ?
        ORDER BY c.id DESC
        """,
        (ship_id,),
    )
    shadow_nos = _shadow_cert_nos(conn, ship_id)
    shadow_fps = _shadow_fingerprints(conn, ship_id)

    valid_certs: list[dict[str, Any]] = []
    void_certs: list[dict[str, Any]] = []
    draft_certs: list[dict[str, Any]] = []

    for cert in certs:
        fp = cert_fingerprint(ship_id, cert["cert_no"])
        is_shadow = cert["cert_no"] in shadow_nos or fp in shadow_fps
        if is_shadow or cert["status"] == "作废":
            item = dict(cert)
            item["fingerprint"] = fp
            item["track"] = TRACK_SHADOW
            void_certs.append(item)
        elif cert["status"] == "正式":
            item = dict(cert)
            item["fingerprint"] = fp
            item["track"] = TRACK_VALID
            valid_certs.append(item)
        else:
            item = dict(cert)
            item["fingerprint"] = fp
            item["track"] = "draft"
            draft_certs.append(item)

    valid_nos = {c["cert_no"] for c in valid_certs}
    shadow_set = {c["cert_no"] for c in void_certs}
    overlap = valid_nos & shadow_set

    valid_count = len(valid_certs)
    shadow_count = len(void_certs)
    draft_count = len(draft_certs)
    quota = QUOTA_PER_SHIP
    return {
        "ship_id": ship_id,
        "valid_certs": valid_certs,
        "void_certs": void_certs,
        "draft_certs": draft_certs,
        "valid_count": valid_count,
        "shadow_count": shadow_count,
        "draft_count": draft_count,
        "total_certs": valid_count + shadow_count + draft_count,
        "quota": quota,
        "quota_used": valid_count,
        "quota_remaining": max(0, quota - valid_count),
        "double_count": len(overlap),
        "tracks_separate": True,
        "tracks_merged": False,
        "quota_bound_track": TRACK_VALID,
    }


def reconcile_shadow_tracks(conn=None) -> list[dict[str, Any]]:
    """联查影子对账：旁路账册指纹与证表作废状态须一致。

    返回不一致清单；空列表即两轨干净。
    """
    with gate_critical():
        if conn is None:
            with connect() as own_conn:
                return _reconcile_shadow_tracks(own_conn)
        return _reconcile_shadow_tracks(conn)


def _reconcile_shadow_tracks(conn) -> list[dict[str, Any]]:
    mismatches: list[dict[str, Any]] = []

    ledger = fetch_all(
        conn,
        "SELECT ship_id, cert_no, fingerprint, track FROM void_shadow_ledger",
    )
    for row in ledger:
        expected = cert_fingerprint(int(row["ship_id"]), row["cert_no"])
        if row["fingerprint"] != expected:
            mismatches.append(
                {
                    "kind": "fingerprint_mismatch",
                    "ship_id": int(row["ship_id"]),
                    "cert_no": row["cert_no"],
                    "expected": expected,
                    "actual": row["fingerprint"],
                }
            )
        if row["track"] != TRACK_SHADOW:
            mismatches.append(
                {
                    "kind": "track_not_shadow",
                    "ship_id": int(row["ship_id"]),
                    "cert_no": row["cert_no"],
                    "track": row["track"],
                }
            )

    voided = fetch_all(
        conn,
        "SELECT ship_id, cert_no FROM seaworth_certificates WHERE status = '作废'",
    )
    ledger_keys = {(int(r["ship_id"]), r["cert_no"]) for r in ledger}
    for row in voided:
        key = (int(row["ship_id"]), row["cert_no"])
        if key not in ledger_keys:
            mismatches.append(
                {
                    "kind": "void_without_shadow_ledger",
                    "ship_id": key[0],
                    "cert_no": key[1],
                }
            )
    return mismatches
