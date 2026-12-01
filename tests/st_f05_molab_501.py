"""f05 甲：分子标记实验室空桩 501 未通时，正式证册不得放行。

事故夹具「分子标记五零一却正式发证」：DUS 已封存、分子标记面板返回 501，
旧实现只查 DUS 就落 formal 行。本测先红，堵住后应 409 且 formal 零增。
"""
from __future__ import annotations


def _formal_rows(client, auth, season_id: int) -> list[dict]:
    items = client.get("/api/certificates", headers=auth, params={"season_id": season_id}).json()["items"]
    return [x for x in items if x["cert_kind"] == "formal"]


def _post_formal(client, auth, sealed):
    return client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={
            "season_id": sealed["season_id"],
            "variety_id": sealed["variety_id"],
            "conclusion": "审定通过",
        },
    )


def test_molab_501_blocks_formal_cert(client, auth, sealed_dus):
    """空桩面板 501 后，正式发证必须整笔拒写，正式证册无放行行。"""
    run = client.post(
        "/api/stubs/molecular_lab/run_panel",
        headers=auth,
        json={
            "variety_code": sealed_dus["variety_code"],
            "season_id": sealed_dus["season_id"],
        },
    )
    assert run.status_code == 501, run.text

    before = _formal_rows(client, auth, sealed_dus["season_id"])
    resp = _post_formal(client, auth, sealed_dus)
    after = _formal_rows(client, auth, sealed_dus["season_id"])

    assert resp.status_code == 409, resp.text
    assert len(after) == len(before), "空桩 501 未通，正式证册不得增行"


def test_formal_requires_passed_molab_receipt(client, auth, sealed_dus):
    """无任何通过的分子标记回执时，即使 DUS 已封存也不得正式发证。"""
    before = _formal_rows(client, auth, sealed_dus["season_id"])
    resp = _post_formal(client, auth, sealed_dus)
    after = _formal_rows(client, auth, sealed_dus["season_id"])

    assert resp.status_code == 409, resp.text
    assert len(after) == len(before)


def test_promote_blocked_by_molab_501(client, auth, sealed_dus):
    """乙路草案升正同受分子标记闸：501 未通时升正须 409，草案不得进正式区。"""
    draft = client.post(
        "/api/certificates/draft",
        headers=auth,
        json={
            "season_id": sealed_dus["season_id"],
            "variety_id": sealed_dus["variety_id"],
            "conclusion": "影子草案待升正",
        },
    )
    assert draft.status_code == 200, draft.text

    before = _formal_rows(client, auth, sealed_dus["season_id"])
    resp = client.post(
        "/api/certificates/promote",
        headers=auth,
        json={
            "season_id": sealed_dus["season_id"],
            "variety_id": sealed_dus["variety_id"],
        },
    )
    after = _formal_rows(client, auth, sealed_dus["season_id"])

    assert resp.status_code == 409, resp.text
    assert len(after) == len(before), "空桩未通，草案不得升正入正式证册"

    drafts = [
        c
        for c in client.get(
            "/api/certificates", headers=auth, params={"season_id": sealed_dus["season_id"]}
        ).json()["items"]
        if c["cert_kind"] == "draft"
    ]
    assert len(drafts) == 1, "被拒升正后草案应原样留影，不得丢失"


def test_formal_row_links_passed_receipt(client, auth, sealed_dus):
    """正式证行须带分子标记回执号，便于回执与发证行分册对读。"""
    receipt = client.post(
        "/api/stubs/molecular_lab/receipts",
        headers=auth,
        json={
            "season_id": sealed_dus["season_id"],
            "variety_id": sealed_dus["variety_id"],
            "marker_panel": "SSR-24",
            "status": "passed",
            "receipt_no": "MOLAB-RY01-9001",
        },
    )
    assert receipt.status_code == 200, receipt.text
    receipt_id = receipt.json()["id"]

    resp = _post_formal(client, auth, sealed_dus)
    assert resp.status_code == 200, resp.text
    assert resp.json()["molab_receipt_id"] == receipt_id

    formal = _formal_rows(client, auth, sealed_dus["season_id"])
    assert len(formal) == 1
    assert formal[0]["molab_receipt_id"] == receipt_id
    assert formal[0]["dus_id"] == sealed_dus["dus_id"]

