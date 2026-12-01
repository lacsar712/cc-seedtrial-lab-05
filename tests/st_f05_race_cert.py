"""f05 并发：两路抢「空桩发证互斥」，缺持锁仍双成必须红。

第二路只许留「空桩锁争用」审计痕，正式证位禁写。
"""
from __future__ import annotations

import threading

LOCK_KEY = "空桩发证互斥"


def _formal_rows(client, auth, season_id: int) -> list[dict]:
    items = client.get("/api/certificates", headers=auth, params={"season_id": season_id}).json()["items"]
    return [x for x in items if x["cert_kind"] == "formal"]


def _ingest_pass(client, auth, sealed):
    # 先让分子标记回执真通，确保并发争的是「空桩发证互斥」而不是分子标记闸。
    return client.post(
        "/api/stubs/molecular_lab/receipts",
        headers=auth,
        json={
            "season_id": sealed["season_id"],
            "variety_id": sealed["variety_id"],
            "marker_panel": "SSR-24",
            "status": "passed",
            "receipt_no": "MOLAB-RACE-PASS",
            "note": "并发争用夹具：分子标记已真通",
        },
    )


def test_two_paths_race_requires_molab_cert_mutex(client, auth, second_dispatcher, sealed_dus):
    _ingest_pass(client, auth, sealed_dus)

    barrier = threading.Barrier(2, timeout=15)
    results: list = []
    guard = threading.Lock()

    def fire(headers):
        barrier.wait()
        r = client.post(
            "/api/certificates/post_formal",
            headers=headers,
            json={
                "season_id": sealed_dus["season_id"],
                "variety_id": sealed_dus["variety_id"],
                "conclusion": "并发发证",
            },
        )
        with guard:
            results.append(r)

    threads = [
        threading.Thread(target=fire, args=(auth,)),
        threading.Thread(target=fire, args=(second_dispatcher,)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    codes = sorted(r.status_code for r in results)
    assert codes == [200, 409], f"缺持锁仍双成：{codes} / {[r.text for r in results]}"
    assert len(_formal_rows(client, auth, sealed_dus["season_id"])) == 1

    logs = client.get(
        "/api/audit/logs",
        headers=auth,
        params={"action": "空桩锁争用", "limit": 50},
    ).json()["items"]
    assert logs, "第二路必须留下「空桩锁争用」审计痕"


def test_molab_cert_lock_key_contention(client, auth, second_dispatcher):
    first = client.post(
        "/api/locks/acquire",
        headers=auth,
        json={"lock_key": LOCK_KEY, "ttl_seconds": 60},
    )
    assert first.status_code == 200, first.text

    second = client.post(
        "/api/locks/acquire",
        headers=second_dispatcher,
        json={"lock_key": LOCK_KEY, "ttl_seconds": 60},
    )
    assert second.status_code == 409, second.text

    logs = client.get(
        "/api/audit/logs",
        headers=auth,
        params={"action": "空桩锁争用", "limit": 50},
    ).json()["items"]
    assert logs, "争用败方须记「空桩锁争用」，不得写正式证"


def test_p6_pressure_over_110_concurrent_formal(client, auth, second_dispatcher, sealed_dus):
    """P6 压迫：>110 路并发正式发证，正式证只准落一行，其余全部 409。"""
    _ingest_pass(client, auth, sealed_dus)

    pressure = 120
    barrier = threading.Barrier(pressure, timeout=30)
    results: list = []
    guard = threading.Lock()

    def fire(i: int):
        headers = auth if i % 2 == 0 else second_dispatcher
        barrier.wait()
        r = client.post(
            "/api/certificates/post_formal",
            headers=headers,
            json={
                "season_id": sealed_dus["season_id"],
                "variety_id": sealed_dus["variety_id"],
                "conclusion": f"P6 压迫 #{i}",
            },
        )
        with guard:
            results.append(r.status_code)

    threads = [threading.Thread(target=fire, args=(i,)) for i in range(pressure)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert len(results) == pressure, f"仅完成 {len(results)}/{pressure} 路并发"

    successes = [c for c in results if c == 200]
    assert len(successes) == 1, f"P6 压迫下正式发证双成：{sorted(results)[:10]}"
    assert all(c in (200, 409) for c in results), f"出现非预期状态：{set(results)}"
    assert len(_formal_rows(client, auth, sealed_dus["season_id"])) == 1

