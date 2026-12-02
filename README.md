# cc-drydock-lab · 坞检台

**领域**：其他垂类 · 其他（船舶坞修适航）  
**题号前缀**：`drydock-*`  
**端口**：12920  
**栈**：Starlette + Uvicorn + SQLite；多 HTML 真翻页 + 左侧钢蓝导航轨

## 主链（中文 UI）

船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证（草案/正式，正式签发作废草案）→ 扣留匣 → 出坞贯验

## 账号

| 用户名 | 密码 | 权限 |
|--------|------|------|
| dispatcher | drydock | 写库 |
| observer | drydock | 只读 |

## 启动

```powershell
cd claude-workspace/cc-drydock-lab
docker compose up -d --build
```

登录：http://127.0.0.1:12920/login

## 自检

```powershell
cd claude-workspace/scripts
python _baseline_thickness.py cc-drydock-lab
python _smoke_lab_access.py --dir ../cc-drydock-lab
```

## 外部设备占位

- `GET/POST /api/stubs/ultrasonic-gauge` → 501
- `GET/POST /api/stubs/dock-gate-plc` → 501

## 作废证联剔总览闸（drydock-10）

正式证签发时同事务联剔同船草案与旧正式证；总览改读旁路作废指纹集，有效证计数与作废旁影拆开：

- 有效轨：`/api/certificates/overview?ship_id=N` 的 `valid_certs`，额度只跟此轨（`quota_used`）。
- 旁影轨：`void_certs` / `void_shadow_ledger`，旁路单列，联查禁并轨、禁回灌。
- 闸键：`dock_snapshots.gate_key` 只追加，trigger 拒回刷；`actor` 留操作席，`cert_no` 留证号。
- 闸门：作废联剔与总览刷新共用 `services.cert_gate.gate_critical()` 临界区，禁止同刻双成互顶。
- 作废入口：`POST /api/certificates/void`（`ship_id`、`cert_no`、`reason`）。
- 出坞贯验 `cert_ready`、名册总览卡片均按总览有效轨判定，作废影不得回灌假绿。

并发与对账：

```bash
python3 tests/race_dd_void_sum_10.py          # 作废×总览刷新并发双请求
python3 -m unittest tests.test_dd_f10_a tests.test_dd_f10_b tests.test_dd_f10_c
```

## 目录

- `backend/` Starlette 路由、services、seed、db
- `frontend/` 多页 HTML + `js/pages/*.js`
- `tests/` 主链与 seed 单测；`test_dd_f10_*.py` 作废证联剔总览闸三测；`race_dd_void_sum_10.py` 并发脚本