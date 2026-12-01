def test_seal_dus_then_formal(client, auth):
    seasons = client.get("/api/trials/seasons", headers=auth).json()["items"]
    season = [s for s in seasons if s["code"] == "SQ-2025A"][0]
    vars_ = client.get("/api/trials/varieties", headers=auth).json()["items"]
    rice = [v for v in vars_ if v["code"] == "VN-RY-01"][0]
    up = client.post(
        "/api/dus/reviews",
        headers=auth,
        json={
            "season_id": season["id"],
            "variety_id": rice["id"],
            "specificity": 0.9,
            "uniformity": 0.88,
            "stability": 0.82,
        },
    )
    assert up.status_code == 200
    dus_id = up.json()["id"]
    seal = client.post(f"/api/dus/{dus_id}/seal", headers=auth)
    assert seal.status_code == 200
    receipt = client.post(
        "/api/stubs/molecular_lab/receipts",
        headers=auth,
        json={
            "season_id": season["id"],
            "variety_id": rice["id"],
            "marker_panel": "SSR-24",
            "status": "passed",
            "receipt_no": "MOLAB-RY01-0001",
        },
    )
    assert receipt.status_code == 200, receipt.text
    formal = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season["id"], "variety_id": rice["id"], "conclusion": "审定通过"},
    )
    assert formal.status_code == 200
    assert formal.json()["formal_after"] == formal.json()["formal_before"] + 1
