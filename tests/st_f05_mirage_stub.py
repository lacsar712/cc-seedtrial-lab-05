"""f05 乙：空桩桥页不得把 501 映成「指纹齐套」假绿。

服务端必须以机器可读态区分：501/无回执 = blocked，只有 passed 回执才 ready。
本测先红（旧桥只有一句 not_implemented 文案，没有指纹齐套判读）。
"""
from __future__ import annotations


def test_bridge_does_not_map_501_to_fingerprint_ready(client, auth, sealed_dus):
    run = client.post(
        "/api/stubs/molecular_lab/run_panel",
        headers=auth,
        json={
            "variety_code": sealed_dus["variety_code"],
            "season_id": sealed_dus["season_id"],
        },
    )
    assert run.status_code == 501, run.text

    resp = client.get(
        "/api/stubs/molecular_lab/bridge_status",
        headers=auth,
        params={
            "season_id": sealed_dus["season_id"],
            "variety_id": sealed_dus["variety_id"],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["fingerprint_ready"] is False, "501 不得当指纹齐套"
    assert body["blocked"] is True
    assert body["http_status"] == 501
    assert body["stub_status"] == "not_implemented"
    assert "501" in body["reason"]


def test_bridge_without_receipt_is_blocked(client, auth, sealed_dus):
    """从未跑过面板时同样不是齐套，发证闸保持关闭。"""
    resp = client.get(
        "/api/stubs/molecular_lab/bridge_status",
        headers=auth,
        params={
            "season_id": sealed_dus["season_id"],
            "variety_id": sealed_dus["variety_id"],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["fingerprint_ready"] is False
    assert body["blocked"] is True
    assert body["receipt"] is None


def test_bridge_root_contract_never_claims_ready(client):
    """空桩根状态也不得自带齐套绿灯。"""
    body = client.get("/api/stubs/molecular_lab/").json()
    assert body["status"] == "not_implemented"
    assert body["fingerprint_ready"] is False
    assert body["blocked"] is True
