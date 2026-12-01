#!/usr/bin/env python3
"""race_st_f05_molab：两路并发抢「空桩发证互斥」的独立压测脚本。

用法（仓库根目录，已装 requirements；服务已起）：
    python race_st_f05_molab.py

脚本自建一个独立试验季（含入试/小区/性状/DUS 封存/分子标记真通回执），
再让 dispatcher 与 dispatcher2 两路同时发正式证，要求：
  - 恰好一路 200、一路 409；
  - 正式证只落一行；
  - 败方留下「空桩锁争用」审计痕。

第二路调度员直接写入审定台库（SEEDTRIAL_DB，默认 data/seedtrial.db），
不读任何外部不受信文件。
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("SEEDTRIAL_BASE", "http://127.0.0.1:12805")
DB_PATH = os.environ.get("SEEDTRIAL_DB", os.path.join(os.path.dirname(__file__), "data", "seedtrial.db"))
LOCK_KEY = "空桩发证互斥"


def _req(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            payload = json.loads(raw or b"null")
        except json.JSONDecodeError:
            payload = raw.decode(errors="replace")
        return e.code, payload


def _ensure_second_dispatcher() -> None:
    import hashlib

    pw = "seedtrial"
    h = hashlib.sha256(f"seedtrial::{pw}".encode()).hexdigest()
    with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users(username,password_hash,display_name,role) VALUES (?,?,?,?)",
            ("dispatcher2", h, "审定调度员二号", "dispatcher"),
        )
        conn.commit()


def login(username: str, password: str) -> str:
    code, body = _req("POST", "/api/auth/login", body={"username": username, "password": password})
    if code != 200:
        raise SystemExit(f"登录失败 {username}: {code} {body}")
    return body["token"]


def provision_season(token: str) -> tuple[int, int]:
    """建一个全新的水稻季，走到 DUS 封存 + 分子标记真通，返回 (season_id, variety_id)。"""
    stamp = int(time.time() * 1000)
    code, season = _req("POST", "/api/trials/seasons", token,
                        {"code": f"RACE-{stamp}", "crop": "水稻", "region": "长江中游", "year": 2026})
    if code != 200:
        raise SystemExit(f"开季失败: {code} {season}")
    season_id = season["id"]

    code, varieties = _req("GET", "/api/trials/varieties", token)
    variety = next(v for v in varieties["items"] if v["code"] == "VN-RY-01")
    variety_id = variety["id"]

    code, entry = _req("POST", "/api/trials/entries", token,
                       {"season_id": season_id, "variety_id": variety_id, "entry_role": "candidate"})
    if code != 200:
        raise SystemExit(f"入试失败: {code} {entry}")

    code, plots = _req("POST", "/api/plots/batch", token,
                       {"season_id": season_id, "entry_id": entry["id"], "prefix": f"R{stamp % 10000}",
                        "replicates": 3, "plot_role": "candidate", "area_m2": 20.0})
    if code != 200:
        raise SystemExit(f"布设失败: {code} {plots}")
    plot_ids = [p["id"] for p in plots["created"]]

    traits = {"T-PH": 100.0, "T-HD": 90.0, "T-YL": 500.0, "T-RS": 3.0, "T-GL": 2.0}
    for pid in plot_ids:
        for tc, val in traits.items():
            code, res = _req("POST", "/api/phenotypes", token,
                             {"plot_id": pid, "trait_code": tc, "value_num": val})
            if code != 200:
                raise SystemExit(f"性状失败: {code} {res}")

    code, dus = _req("POST", "/api/dus/reviews", token,
                     {"season_id": season_id, "variety_id": variety_id,
                      "specificity": 0.91, "uniformity": 0.89, "stability": 0.83})
    if code != 200:
        raise SystemExit(f"DUS 审查失败: {code} {dus}")
    code, seal = _req("POST", f"/api/dus/{dus['id']}/seal", token)
    if code != 200:
        raise SystemExit(f"DUS 封存失败: {code} {seal}")

    code, rec = _req("POST", "/api/stubs/molecular_lab/receipts", token,
                     {"season_id": season_id, "variety_id": variety_id, "marker_panel": "SSR-24",
                      "status": "passed", "receipt_no": f"MOLAB-RACE-{stamp}"})
    if code != 200:
        raise SystemExit(f"回执失败: {code} {rec}")

    return season_id, variety_id


def main() -> int:
    _ensure_second_dispatcher()
    token_a = login("dispatcher", "seedtrial")
    token_b = login("dispatcher2", "seedtrial")

    season_id, variety_id = provision_season(token_a)
    payload = {"season_id": season_id, "variety_id": variety_id, "conclusion": "并发压测发证"}

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fut = [pool.submit(_req, "POST", "/api/certificates/post_formal", tok, payload) for tok in (token_a, token_b)]
        outcomes = [f.result() for f in fut]

    codes = sorted(c for c, _ in outcomes)
    code, certs = _req("GET", f"/api/certificates?season_id={season_id}", token_a)
    formal = [c for c in certs["items"] if c["cert_kind"] == "formal"]
    from urllib.parse import quote

    code, logs = _req("GET", "/api/audit/logs?action=" + quote("空桩锁争用") + "&limit=50", token_a)
    contention = [x for x in logs["items"] if str(season_id) in json.dumps(x, ensure_ascii=False)
                  or x.get("target") == LOCK_KEY]

    print("season_id  :", season_id)
    print("status codes:", codes)
    print("formal rows :", len(formal))
    print("contention audit rows:", len(contention))

    ok = codes == [200, 409] and len(formal) == 1 and len(contention) >= 1
    print("RACE RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
