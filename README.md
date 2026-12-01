# cc-seedtrial-lab · 种业田间试验审定台

**所属领域：其它垂类行业 · 子方向：种业审定与田间试验（非 Web3、非电力出清、非矿样化验、非跨链、非岸桥装卸）**

面向省级种业审定办公室的田间小区试验台：试验季排程 → 小区布设 → 性状记载 → DUS（特异性/一致性/稳定性）审查封存 → 正式审定证书落库。支持影子审定草案与争用锁。

## 一键起

```bash
docker compose up -d --build
# 浏览器 http://localhost:12720
```

开发回路（秒级）：

```bash
cd backend && python -c "from db import init_db; init_db()"
uvicorn app:app --app-dir . --reload --port 12720
pytest -q
```

默认账号：`dispatcher` / `seedtrial`（审定调度）、`observer` / `seedtrial`（只读）。

## 主链路骨架

未过 DUS 封存禁发正式审定证。正确性钉在落库路径：甲=封存校验与正式证同事务直写（失败则正式证表无新增）；乙=独立影子审定草案，升正前正式证零改动，齐套后服务端原子迁移。禁止把取舍写成「整笔拒写/回滚」状态机（平台会收进 H1，H3 空）。

**分子标记空桩未通禁正式发证（seedtrial-05 主链路）**：分子标记实验室空桩 `run_panel` 恒返 501，不再能当指纹齐套。正式发证与草案升正两处闸口在同一 `BEGIN IMMEDIATE` 事务内校验：

1. 已封存 DUS；
2. 空桩桥 `bridge_status` 判读真通（`molab_receipts` 最新一条 `status='passed'` 且带回执号）——501 / 无回执 / 未通一律拒，正式证册零增；
3. 抢「空桩发证互斥」行锁，败方只留「空桩锁争用」审计痕，正式证位禁写。

正式证行携带 `molab_receipt_id`，便于回执与发证行分册对读。空桩桥页读 `bridge_status`，禁止把 501 渲染成假绿。

## 模块

- `trial_svc` 试验季与品种入试
- `plot_svc` 小区布设与重复
- `phenotype_svc` 性状记载
- `dus_svc` DUS 审查与封存
- `certificate_svc` 审定证书草案/升正/正式
- `locks_svc` 行级争用
- `audit_svc` 审计
- `stubs_molab` 分子标记实验室空桩（501）与真通回执桥
- `stubs_weather` 田间气象站空桩（501）

## 事故回归（seedtrial-05）

```bash
pytest -q                       # 含 st_f05_*.py 三条事故测
python race_st_f05_molab.py     # 两路并发抢「空桩发证互斥」压测（需服务已起）
```

- `tests/st_f05_molab_501.py` 空桩 501 仍放行正式证 → 必须红后转绿
- `tests/st_f05_mirage_stub.py` 空桩桥把 501 映成指纹齐套假绿 → 必须红后转绿
- `tests/st_f05_race_cert.py` 两路抢锁缺持锁仍双成 → 必须红后转绿，含 P6 压迫 >110 路并发

