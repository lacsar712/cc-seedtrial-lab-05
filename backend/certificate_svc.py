"""审定证书：正式须已封存 DUS 且分子标记回执真通；支持影子草案与升正。

甲路径：空桩桥判读、发证互斥抢锁与正式证插入在同一 BEGIN IMMEDIATE 写事务内完成，
任一闸未通则事务失败、正式证册零增。禁止只改空桩桥文案。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from auth import AuthHeader, require_dispatcher, require_user
from db import (
    begin_immediate,
    connect,
    now_iso,
    sealed_dus_for_variety,
    write_audit,
)
from i18n_labels import decorate_cert_item
from locks_svc import MOLAB_CERT_LOCK_KEY, release_in_tx, try_acquire_in_tx
from stubs_molab import bridge_status_of

router = APIRouter(tags=["certificate"])


class FormalCertIn(BaseModel):
    season_id: int
    variety_id: int
    conclusion: str = Field(min_length=2, max_length=200)


class DraftCertIn(BaseModel):
    season_id: int
    variety_id: int
    conclusion: str = Field(min_length=2, max_length=200)


class PromoteIn(BaseModel):
    season_id: int
    variety_id: int


def _next_cert_no(conn, season_id: int) -> str:
    n = conn.execute(
        "SELECT COUNT(*) c FROM certificates WHERE season_id=? AND cert_kind='formal'",
        (season_id,),
    ).fetchone()["c"]
    return f"CERT-{season_id}-{n + 1:04d}"


def _count_formal(conn, season_id: int, variety_id: int) -> int:
    return conn.execute(
        """SELECT COUNT(*) c FROM certificates
           WHERE season_id=? AND variety_id=? AND cert_kind='formal'""",
        (season_id, variety_id),
    ).fetchone()["c"]


def _require_sealed_dus(conn, season_id: int, variety_id: int):
    sealed = sealed_dus_for_variety(conn, season_id, variety_id)
    if not sealed:
        raise HTTPException(409, "未封存 DUS，禁止正式审定证回写")
    return sealed


def _require_molab_passed(conn, season_id: int, variety_id: int) -> dict:
    """空桩桥判读：501 / 无回执 / 未通一律拒，且必须找到真通回执行。"""
    bridge = bridge_status_of(conn, season_id, variety_id)
    if not bridge["fingerprint_ready"] or not bridge.get("passed_receipt"):
        raise HTTPException(409, "分子标记空桩未通（501），禁止正式发证")
    return bridge["passed_receipt"]


def _require_cert_lock(conn, user: str) -> bool:
    return try_acquire_in_tx(conn, user, MOLAB_CERT_LOCK_KEY)


def _record_contention(conn, user: str, stage: str) -> None:
    """争用痕与回滚同一事务段：先撤主事务，再在本连接写下争用痕并提交。

    不开第二连接，避免主事务持 BEGIN IMMEDIATE 时另连接撞 database is locked。
    """
    conn.rollback()
    write_audit(conn, user, "空桩锁争用", MOLAB_CERT_LOCK_KEY, {"stage": stage})
    conn.commit()


@router.get("/api/certificates")
def list_certs(authorization: AuthHeader, season_id: int | None = None):
    require_user(authorization)
    with connect() as conn:
        if season_id:
            rows = conn.execute(
                """SELECT c.*, v.code AS variety_code, v.name AS variety_name, ts.code AS season_code
                   FROM certificates c
                   JOIN varieties v ON v.id=c.variety_id
                   JOIN trial_seasons ts ON ts.id=c.season_id
                   WHERE c.season_id=? ORDER BY c.id DESC""",
                (season_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT c.*, v.code AS variety_code, v.name AS variety_name, ts.code AS season_code
                   FROM certificates c
                   JOIN varieties v ON v.id=c.variety_id
                   JOIN trial_seasons ts ON ts.id=c.season_id
                   ORDER BY c.id DESC LIMIT 200"""
            ).fetchall()
    return {"items": [decorate_cert_item(dict(r)) for r in rows]}


@router.post("/api/certificates/draft")
def draft_cert(body: DraftCertIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO certificates(season_id,variety_id,dus_id,cert_no,cert_kind,conclusion,created_at,created_by)
               VALUES (?,?,?,?,?,?,?,?)""",
            (body.season_id, body.variety_id, None, None, "draft", body.conclusion, now_iso(), user),
        )
        write_audit(conn, user, "审定草案", f"var:{body.variety_id}", {})
        conn.commit()
    return {"id": cur.lastrowid, "cert_kind": "draft"}


@router.post("/api/certificates/promote")
def promote_draft(body: PromoteIn, authorization: AuthHeader):
    """乙路升正：与正式发证同口径，须空桩回执真通与持锁，整段一事务。"""
    user = require_dispatcher(authorization)
    conn = connect()
    try:
        begin_immediate(conn)
        sealed = _require_sealed_dus(conn, body.season_id, body.variety_id)
        molab = _require_molab_passed(conn, body.season_id, body.variety_id)
        if not _require_cert_lock(conn, user):
            _record_contention(conn, user, "promote")
            raise HTTPException(409, "空桩发证互斥被他人持有，禁止升正正式证位")
        drafts = conn.execute(
            """SELECT * FROM certificates WHERE season_id=? AND variety_id=? AND cert_kind='draft'""",
            (body.season_id, body.variety_id),
        ).fetchall()
        if not drafts:
            conn.rollback()
            raise HTTPException(404, "无可升正草案")
        cert_no = _next_cert_no(conn, body.season_id)
        promoted = 0
        for d in drafts:
            conn.execute(
                """UPDATE certificates SET cert_kind='formal', dus_id=?, molab_receipt_id=?,
                   cert_no=?, created_by=? WHERE id=?""",
                (sealed["id"], molab["id"], f"{cert_no}-P{d['id']}", user, d["id"]),
            )
            promoted += 1
        write_audit(
            conn,
            user,
            "草案升正",
            f"season:{body.season_id}",
            {"count": promoted, "dus_id": sealed["id"], "molab_receipt_id": molab["id"]},
        )
        release_in_tx(conn, user, MOLAB_CERT_LOCK_KEY)
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"promoted": promoted}


@router.post("/api/certificates/post_formal")
def post_formal(body: FormalCertIn, authorization: AuthHeader):
    """正式发证：空桩未通整笔拒写；空桩发证互斥缺持锁不得双成。"""
    user = require_dispatcher(authorization)
    conn = connect()
    try:
        begin_immediate(conn)
        sealed = _require_sealed_dus(conn, body.season_id, body.variety_id)
        molab = _require_molab_passed(conn, body.season_id, body.variety_id)
        if not _require_cert_lock(conn, user):
            _record_contention(conn, user, "post_formal")
            raise HTTPException(409, "空桩发证互斥被他人持有，禁止写入正式证位")
        if _count_formal(conn, body.season_id, body.variety_id):
            _record_contention(conn, user, "post_formal_dup")
            raise HTTPException(409, "该品种本季已有正式审定证，禁止重复发证")

        before = _count_formal(conn, body.season_id, body.variety_id)
        cert_no = _next_cert_no(conn, body.season_id)
        cur = conn.execute(
            """INSERT INTO certificates(season_id,variety_id,dus_id,molab_receipt_id,cert_no,
               cert_kind,conclusion,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                body.season_id,
                body.variety_id,
                sealed["id"],
                molab["id"],
                cert_no,
                "formal",
                body.conclusion,
                now_iso(),
                user,
            ),
        )
        after = _count_formal(conn, body.season_id, body.variety_id)
        write_audit(
            conn,
            user,
            "正式审定发证",
            cert_no,
            {
                "before": before,
                "after": after,
                "dus_id": sealed["id"],
                "molab_receipt_id": molab["id"],
                "lock": MOLAB_CERT_LOCK_KEY,
            },
        )
        # 证册落库后释放互斥，令下一次发证可再抢锁
        release_in_tx(conn, user, MOLAB_CERT_LOCK_KEY)
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {
        "id": cur.lastrowid,
        "cert_no": cert_no,
        "formal_before": before,
        "formal_after": after,
        "dus_id": sealed["id"],
        "molab_receipt_id": molab["id"],
    }
