from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db
from app.services import common as common_svc
from app.services.common import now_iso, row_dict

router = APIRouter(tags=["配网闸"])


class OpenIn(BaseModel):
    device_id: int
    window_sec: int | None = None


@router.get("/配网闸")
def list_sessions():
    with db() as conn:
        rows = conn.execute("SELECT * FROM join_sessions ORDER BY id DESC").fetchall()
        return [row_dict(r) for r in rows]


@router.post("/配网闸/开闸")
def open_session(body: OpenIn):
    try:
        with db() as conn:
            d = conn.execute("SELECT * FROM devices WHERE id=?", (body.device_id,)).fetchone()
            if not d:
                raise HTTPException(404, "设备不存在")
            if d["join_state"] == "已撤":
                raise HTTPException(409, "已撤设备不可开闸")
            rules = conn.execute("SELECT * FROM join_rules WHERE id=1").fetchone()
            contend = rules["contend"] if rules else "互斥拒开"
            existing = conn.execute(
                "SELECT id FROM join_sessions WHERE device_id=? AND status IN ('开闸中','握手中')",
                (body.device_id,),
            ).fetchone()
            if existing and contend == "互斥拒开":
                raise HTTPException(409, "已有开闸会话，互斥拒开")
            win = body.window_sec or (rules["window_sec"] if rules else 120)
            cur = conn.execute(
                "INSERT INTO join_sessions(device_id, status, window_sec, opened_at, detail) VALUES (?,?,?,?,?)",
                (body.device_id, "开闸中", win, now_iso(), "配网窗已开"),
            )
            sid = cur.lastrowid
            conn.execute(
                "INSERT INTO verify_proj(kind, ref_id, projection, at) VALUES (?,?,?,?)",
                ("会话", sid, f"开闸中·窗{win}s", now_iso()),
            )
            return row_dict(conn.execute("SELECT * FROM join_sessions WHERE id=?", (sid,)).fetchone())
    except HTTPException:
        # 校验类拒绝本身就是预期分支，不属中断，原样抛出
        raise
    except Exception:
        # 再开中断：上面的事务已随上下文回滚，新会话不会留下；
        # 用独立连接把这次中断记进回退痕，挂在该设备最近一个已收口的旧会话上。
        with db() as mark_conn:
            old = mark_conn.execute(
                "SELECT id FROM join_sessions WHERE device_id=? "
                "AND status IN ('已关闸','已回退','握手失败') ORDER BY id DESC LIMIT 1",
                (body.device_id,),
            ).fetchone()
            if old:
                mark_conn.execute(
                    "INSERT INTO rollback_marks(session_id, kind, at, note) VALUES (?,?,?,?)",
                    (old["id"], "再开中断", common_svc.now_iso(), "再开事务失败，新会话未建立，旧账保持原样"),
                )
        raise


@router.post("/配网闸/{session_id}/关闸")
def close_session(session_id: int):
    with db() as conn:
        s = conn.execute("SELECT * FROM join_sessions WHERE id=?", (session_id,)).fetchone()
        if not s:
            raise HTTPException(404, "会话不存在")
        if s["status"] in ("已关闸", "已回退"):
            raise HTTPException(409, "会话已收口")
        conn.execute(
            "UPDATE join_sessions SET status='已关闸', closed_at=? WHERE id=?",
            (now_iso(), session_id),
        )
        return row_dict(conn.execute("SELECT * FROM join_sessions WHERE id=?", (session_id,)).fetchone())
