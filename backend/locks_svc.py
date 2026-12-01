"""行级争用锁（审定发证互斥）。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from auth import AuthHeader, require_dispatcher, require_user
from db import connect, now_iso, write_audit

router = APIRouter(tags=["locks"])

# 空桩发证互斥：占位全局键。两路正式发证争此键，败方只留争用痕。
MOLAB_CERT_LOCK_KEY = "空桩发证互斥"


def try_acquire_in_tx(conn, user: str, lock_key: str, ttl_seconds: int = 300) -> bool:
    """在调用方已开启的写事务内抢锁；被他人持有时返回 False，不提交、不抛。

    查锁与写锁在同一 BEGIN IMMEDIATE 段内，故两路并发不会同时得手。
    """
    busy = conn.execute(
        "SELECT holder FROM row_locks WHERE lock_key=?", (lock_key,)
    ).fetchone()
    if busy and busy["holder"] != user:
        return False
    conn.execute(
        """INSERT INTO row_locks(lock_key,holder,acquired_at,ttl_seconds)
           VALUES (?,?,?,?)
           ON CONFLICT(lock_key) DO UPDATE SET holder=excluded.holder,
             acquired_at=excluded.acquired_at, ttl_seconds=excluded.ttl_seconds""",
        (lock_key, user, now_iso(), ttl_seconds),
    )
    return True


def release_in_tx(conn, user: str, lock_key: str) -> bool:
    row = conn.execute("SELECT holder FROM row_locks WHERE lock_key=?", (lock_key,)).fetchone()
    if not row or row["holder"] != user:
        return False
    conn.execute("DELETE FROM row_locks WHERE lock_key=?", (lock_key,))
    return True


class LockIn(BaseModel):
    lock_key: str
    ttl_seconds: int = 300


@router.get("/api/locks")
def list_locks(authorization: AuthHeader):
    require_user(authorization)
    with connect() as conn:
        rows = conn.execute(
            "SELECT lock_key,holder,acquired_at,ttl_seconds FROM row_locks ORDER BY acquired_at DESC"
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/api/locks/acquire")
def acquire(body: LockIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    with connect() as conn:
        busy = conn.execute(
            "SELECT holder FROM row_locks WHERE lock_key=?", (body.lock_key,)
        ).fetchone()
        if busy and busy["holder"] != user:
            if body.lock_key == MOLAB_CERT_LOCK_KEY:
                write_audit(conn, user, "空桩锁争用", body.lock_key, {"holder": busy["holder"]})
                conn.commit()
                raise HTTPException(409, "空桩发证互斥已被占用")
            write_audit(conn, user, "争用失败", body.lock_key, {"holder": busy["holder"]})
            conn.commit()
            raise HTTPException(409, "资源已被占用")
        conn.execute(
            """INSERT INTO row_locks(lock_key,holder,acquired_at,ttl_seconds)
               VALUES (?,?,?,?)
               ON CONFLICT(lock_key) DO UPDATE SET holder=excluded.holder,
                 acquired_at=excluded.acquired_at, ttl_seconds=excluded.ttl_seconds""",
            (body.lock_key, user, now_iso(), body.ttl_seconds),
        )
        write_audit(conn, user, "获取锁", body.lock_key, {})
        conn.commit()
    return {"lock_key": body.lock_key, "holder": user}


@router.post("/api/locks/release")
def release(body: LockIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    with connect() as conn:
        row = conn.execute("SELECT holder FROM row_locks WHERE lock_key=?", (body.lock_key,)).fetchone()
        if not row:
            return {"released": False}
        if row["holder"] != user:
            raise HTTPException(403, "非锁持有人不可释放")
        conn.execute("DELETE FROM row_locks WHERE lock_key=?", (body.lock_key,))
        write_audit(conn, user, "释放锁", body.lock_key, {})
        conn.commit()
    return {"released": True}
