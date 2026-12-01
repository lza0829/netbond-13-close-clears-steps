from __future__ import annotations

# 关闸再开后，新会话握手第一步怎么编号，全设备全程只准听一种：
#   "reset"    ：从 1 另起，旧会话的步号行保持原数字（默认）
#   "continue" ：继承该设备历史上出现过的最大步号接着加一；零步历史仍为 1
# 步号仍记在 handshake_steps 表里，不另开累计列。
RESUME_MODE = "reset"


def next_step_no(conn, device_id: int, session_id: int) -> int:
    """返回本会话下一条握手记录应使用的步号。"""
    if RESUME_MODE == "continue":
        # 设备级历史最大步号：跨该设备的所有会话取 MAX，再 +1
        row = conn.execute(
            """
            SELECT COALESCE(MAX(hs.step_no), 0) AS m
            FROM handshake_steps hs
            JOIN join_sessions js ON js.id = hs.session_id
            WHERE js.device_id = ?
            """,
            (device_id,),
        ).fetchone()
        return row["m"] + 1
    # 会话内重计：每个新会话都从 1 另起
    row = conn.execute(
        "SELECT COALESCE(MAX(step_no), 0) + 1 AS n "
        "FROM handshake_steps WHERE session_id=?",
        (session_id,),
    ).fetchone()
    return row["n"]
