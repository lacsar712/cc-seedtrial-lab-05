"""分子标记实验室空桩（501）与真通回执桥。

空桩面板始终返回 501；是否「指纹齐套」只读 molab_receipts 中最新一条真通回执：
- status='passed' 且 receipt_no 非空，才算真通；
- 501 / blocked / failed / 无回执，一律 blocked，禁止当通过。

正式证发证闸（certificate_svc）在同一事务内读取本桥判读，空桩未通则整笔拒写。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from auth import AuthHeader, require_dispatcher, require_user
from db import (
    connect,
    latest_molab_receipt,
    latest_passed_molab_receipt,
    now_iso,
    write_audit,
)

router = APIRouter(prefix="/api/stubs/molecular_lab", tags=["stubs"])

RECEIPT_STATUSES = ("passed", "failed", "blocked")


class MarkerIn(BaseModel):
    variety_code: str
    marker_panel: str = "SSR-24"
    season_id: int | None = None


class ReceiptIn(BaseModel):
    season_id: int
    variety_id: int | None = None
    variety_code: str = ""
    marker_panel: str = "SSR-24"
    status: str
    receipt_no: str = ""
    note: str = ""
    marker_count: int = Field(default=0, ge=0)


def _resolve_variety(conn, season_id: int, variety_id: int | None, variety_code: str):
    if variety_id is not None:
        row = conn.execute("SELECT * FROM varieties WHERE id=?", (variety_id,)).fetchone()
    elif variety_code:
        row = conn.execute("SELECT * FROM varieties WHERE code=?", (variety_code,)).fetchone()
    else:
        row = None
    if not row:
        raise HTTPException(404, "品种不存在")
    entry = conn.execute(
        "SELECT id FROM trial_entries WHERE season_id=? AND variety_id=?",
        (season_id, row["id"]),
    ).fetchone()
    if not entry:
        raise HTTPException(409, "该品种未在本季入试，分子标记回执无处落")
    return row


def record_receipt(
    conn,
    *,
    season_id: int,
    variety_id: int,
    variety_code: str,
    marker_panel: str,
    status: str,
    receipt_no: str,
    source: str,
    note: str,
    user: str,
) -> int:
    cur = conn.execute(
        """INSERT INTO molab_receipts(season_id,variety_id,variety_code,marker_panel,
           status,receipt_no,source,note,created_at,created_by)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            season_id,
            variety_id,
            variety_code,
            marker_panel,
            status,
            receipt_no,
            source,
            note,
            now_iso(),
            user,
        ),
    )
    return cur.lastrowid


def bridge_status_of(conn, season_id: int, variety_id: int) -> dict:
    """空桩桥判读：只有最新一条回执真通，才允许 fingerprint_ready=True。"""
    latest = latest_molab_receipt(conn, season_id, variety_id)
    passed = latest_passed_molab_receipt(conn, season_id, variety_id)
    if latest is None:
        return {
            "season_id": season_id,
            "variety_id": variety_id,
            "fingerprint_ready": False,
            "blocked": True,
            "http_status": 501,
            "stub_status": "not_implemented",
            "reason": "分子标记实验室 501：尚无回执，空桩不得当指纹齐套",
            "receipt": None,
            "passed_receipt": None,
        }
    is_passed = latest["status"] == "passed" and (latest["receipt_no"] or "") != ""
    latest_is_passed = passed is not None and passed["id"] == latest["id"]
    ready = bool(is_passed and latest_is_passed)
    if ready:
        http_status = 200
        stub_status = "passed"
        reason = "分子标记回执真通，指纹齐套"
    elif latest["source"] == "stub_501" or latest["status"] == "blocked":
        http_status = 501
        stub_status = "not_implemented"
        reason = "分子标记实验室 501：空桩未通，禁止当指纹齐套"
    else:
        http_status = 409
        stub_status = latest["status"]
        reason = f"分子标记回执未通（{latest['status']}），禁止当指纹齐套"
    return {
        "season_id": season_id,
        "variety_id": variety_id,
        "fingerprint_ready": ready,
        "blocked": not ready,
        "http_status": http_status,
        "stub_status": stub_status,
        "reason": reason,
        "receipt": dict(latest),
        "passed_receipt": dict(passed) if passed else None,
    }


@router.get("/")
def stub_info():
    return {
        "module": "molecular_lab_bridge",
        "status": "not_implemented",
        "hint": "分子标记实验室尚未接入审定台",
        "fingerprint_ready": False,
        "blocked": True,
    }


@router.post("/run_panel")
def run_panel(body: MarkerIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    if body.season_id is not None:
        with connect() as conn:
            variety = conn.execute(
                "SELECT * FROM varieties WHERE code=?", (body.variety_code,)
            ).fetchone()
            if variety:
                entry = conn.execute(
                    "SELECT id FROM trial_entries WHERE season_id=? AND variety_id=?",
                    (body.season_id, variety["id"]),
                ).fetchone()
                if entry:
                    record_receipt(
                        conn,
                        season_id=body.season_id,
                        variety_id=variety["id"],
                        variety_code=variety["code"],
                        marker_panel=body.marker_panel,
                        status="blocked",
                        receipt_no="",
                        source="stub_501",
                        note="空桩面板返回 501，未出具指纹报告",
                        user=user,
                    )
                    write_audit(
                        conn,
                        user,
                        "分子标记空桩501",
                        f"season:{body.season_id}:var:{variety['id']}",
                        {"marker_panel": body.marker_panel},
                    )
                    conn.commit()
    raise HTTPException(501, "分子标记实验室未实现，无法出具指纹报告")


@router.post("/receipts")
def ingest_receipt(body: ReceiptIn, authorization: AuthHeader):
    """实验室回执入口：只有 passed 且带回执号，才会打开正式发证闸。"""
    user = require_dispatcher(authorization)
    if body.status not in RECEIPT_STATUSES:
        raise HTTPException(400, "回执状态非法")
    if body.status == "passed" and not body.receipt_no.strip():
        raise HTTPException(400, "passed 回执必须带回执号")
    with connect() as conn:
        season = conn.execute("SELECT * FROM trial_seasons WHERE id=?", (body.season_id,)).fetchone()
        if not season:
            raise HTTPException(404, "试验季不存在")
        variety = _resolve_variety(conn, body.season_id, body.variety_id, body.variety_code)
        rid = record_receipt(
            conn,
            season_id=body.season_id,
            variety_id=variety["id"],
            variety_code=variety["code"],
            marker_panel=body.marker_panel,
            status=body.status,
            receipt_no=body.receipt_no.strip(),
            source="molab_bridge",
            note=body.note,
            user=user,
        )
        write_audit(
            conn,
            user,
            "分子标记回执",
            f"molab:{rid}",
            {"status": body.status, "receipt_no": body.receipt_no, "panel": body.marker_panel},
        )
        conn.commit()
    return {
        "id": rid,
        "status": body.status,
        "fingerprint_ready": body.status == "passed",
    }


@router.get("/bridge_status")
def bridge_status(season_id: int, variety_id: int, authorization: AuthHeader):
    require_user(authorization)
    with connect() as conn:
        return bridge_status_of(conn, season_id, variety_id)


@router.get("/reports")
def list_reports(authorization: AuthHeader):
    require_dispatcher(authorization)
    raise HTTPException(501, "分子标记报告目录未接入")
