"""关闸再开后步号记账的回归测试。

两种听法用同一组场景各跑一遍：
- reset    ：新会话第一步从 1 重计，旧会话步号行保持原数字；
- continue ：新会话第一步继承该设备历史最大步号 + 1，零步历史时仍为 1。
另含：再开中断不留新会话、旧会话最后一步不改写、回退痕留中断；
旁侧未参与关闸的设备步号一行不动；待入网册不得提前变已入网；
核读廊按会话同时列出旧会话末步与新会话首步。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.services import step_flow

API = "/api"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app import db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "step_resume.db")
    from app.seed import seed_if_empty
    seed_if_empty()
    from app.main import app
    return TestClient(app, raise_server_exceptions=False)


def _new_device(client, serial: str) -> int:
    r = client.post(f"{API}/待入网册", json={"name": f"设备-{serial}", "serial": serial})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _open(client, device_id: int) -> dict:
    r = client.post(f"{API}/配网闸/开闸", json={"device_id": device_id})
    assert r.status_code == 200, r.text
    return r.json()


def _advance(client, session_id: int) -> dict:
    r = client.post(f"{API}/握手轨/推进一步", json={"session_id": session_id, "ok": True})
    assert r.status_code == 200, r.text
    return r.json()


def _close(client, session_id: int) -> None:
    r = client.post(f"{API}/配网闸/{session_id}/关闸")
    assert r.status_code == 200, r.text


def _steps_of(client, session_id: int) -> list[dict]:
    rows = client.get(f"{API}/握手轨").json()
    return sorted((r for r in rows if r["session_id"] == session_id), key=lambda r: r["id"])


def _device_state(client, device_id: int) -> str:
    for d in client.get(f"{API}/待入网册").json():
        if d["id"] == device_id:
            return d["join_state"]
    raise AssertionError("设备不在册")


def _ledger(client) -> dict[int, dict]:
    r = client.get(f"{API}/核读廊/步号账")
    assert r.status_code == 200, r.text
    return {row["session_id"]: row for row in r.json()}


@pytest.mark.parametrize("mode,expected_first", [("reset", 1), ("continue", 3)])
def test_推进两步关闸再开_新会话第一步按所选听法(client, monkeypatch, mode, expected_first):
    monkeypatch.setattr(step_flow, "RESUME_MODE", mode)
    dev = _new_device(client, f"T2-{mode}")

    s1 = _open(client, dev)["id"]
    _advance(client, s1)
    _advance(client, s1)
    old_rows_before = _steps_of(client, s1)
    assert [r["step_no"] for r in old_rows_before] == [1, 2]
    _close(client, s1)

    # 旁侧设备：闸还开着、自己推过一步，全程不参与这次关闸
    side = _new_device(client, f"SIDE-{mode}")
    side_sid = _open(client, side)["id"]
    _advance(client, side_sid)
    side_rows_before = _steps_of(client, side_sid)

    s2 = _open(client, dev)["id"]
    assert s2 != s1
    first = _advance(client, s2)

    # 新会话第一步：重计=1，继承=旧最大2+1=3
    assert first["step_no"] == expected_first
    assert first["session_id"] == s2

    # 旧会话步号行原数字不动，各记各的
    old_rows_after = _steps_of(client, s1)
    assert [(r["id"], r["step_no"]) for r in old_rows_after] == [
        (r["id"], r["step_no"]) for r in old_rows_before
    ]
    assert [r["step_no"] for r in old_rows_after] == [1, 2]

    # 旁侧设备一行都不能动
    side_rows_after = _steps_of(client, side_sid)
    assert [(r["id"], r["step_no"], r["result"]) for r in side_rows_after] == [
        (r["id"], r["step_no"], r["result"]) for r in side_rows_before
    ]

    # 新会话只推了一步，步号哪怕是 3 也不得按满步入网，册子仍待入网
    assert _device_state(client, dev) == "待入网"
    lamps = {r["device_id"]: r["lamp"] for r in client.get(f"{API}/在线灯").json()}
    assert lamps.get(dev) != "亮"
    s2_status = next(s for s in client.get(f"{API}/配网闸").json() if s["id"] == s2)["status"]
    assert s2_status == "握手中"

    # 核读廊按会话出两行：旧会话末步 2，新会话首步即所选听法算出的号
    book = _ledger(client)
    assert book[s1]["step_count"] == 2
    assert book[s1]["first_step_no"] == 1
    assert book[s1]["last_step_no"] == 2
    assert book[s2]["step_count"] == 1
    assert book[s2]["first_step_no"] == expected_first
    assert book[s2]["last_step_no"] == expected_first
    assert book[side_sid]["step_count"] == 1
    assert book[side_sid]["first_step_no"] == 1
    assert book[side_sid]["last_step_no"] == 1


@pytest.mark.parametrize("mode", ["reset", "continue"])
def test_零步关闸再开_两种听法第一步都是1(client, monkeypatch, mode):
    monkeypatch.setattr(step_flow, "RESUME_MODE", mode)
    dev = _new_device(client, f"T0-{mode}")

    s1 = _open(client, dev)["id"]
    assert _steps_of(client, s1) == []
    _close(client, s1)

    s2 = _open(client, dev)["id"]
    first = _advance(client, s2)
    assert first["step_no"] == 1
    assert first["session_id"] == s2
    assert _device_state(client, dev) == "待入网"

    book = _ledger(client)
    assert book[s1]["step_count"] == 0
    assert book[s1]["first_step_no"] is None
    assert book[s1]["last_step_no"] is None
    assert book[s2]["step_count"] == 1
    assert book[s2]["first_step_no"] == 1
    assert book[s2]["last_step_no"] == 1


def test_再开过程中断_新会话不建立旧账不改写回退痕留痕(client, monkeypatch):
    dev = _new_device(client, "INT-1")
    s1 = _open(client, dev)["id"]
    _advance(client, s1)
    _advance(client, s1)
    _close(client, s1)
    old_rows_before = _steps_of(client, s1)
    sessions_before = client.get(f"{API}/配网闸").json()
    assert all(s["device_id"] != dev or s["id"] == s1 for s in sessions_before)

    # 让再开事务在插完会话、写投影时炸掉：开闸时间戳正常，第二个时间戳调用抛错
    from app.routers import sessions as sessions_mod
    real_now = sessions_mod.now_iso
    calls = {"n": 0}

    def flaky_now():
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("注入的再开中断")
        return real_now()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sessions_mod, "now_iso", flaky_now)
        r = client.post(f"{API}/配网闸/开闸", json={"device_id": dev})
        assert r.status_code == 500

    # 新会话没建出来，设备名下还是只有旧会话，状态仍是已关闸
    sessions_after = client.get(f"{API}/配网闸").json()
    dev_sessions = [s for s in sessions_after if s["device_id"] == dev]
    assert len(dev_sessions) == 1
    assert dev_sessions[0]["id"] == s1
    assert dev_sessions[0]["status"] == "已关闸"

    # 旧会话最后一步不改写
    old_rows_after = _steps_of(client, s1)
    assert [(r["id"], r["step_no"], r["result"]) for r in old_rows_after] == [
        (r["id"], r["step_no"], r["result"]) for r in old_rows_before
    ]
    assert [r["step_no"] for r in old_rows_after] == [1, 2]

    # 回退痕留着这次中断，挂在旧会话上
    marks = client.get(f"{API}/回退痕").json()
    interrupt = [m for m in marks if m["session_id"] == s1 and "中断" in m["kind"]]
    assert len(interrupt) == 1
    assert _device_state(client, dev) == "待入网"

    # 中断后再开仍能正常走通
    s2 = _open(client, dev)["id"]
    assert _advance(client, s2)["step_no"] == 1
