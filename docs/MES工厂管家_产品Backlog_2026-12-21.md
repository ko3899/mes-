# MES工厂管家 · 产品待办 Backlog（功能承诺盘点 + 优先级）

> 整理日期：2026-12-21
> 依据：`docs/MES工厂管家_未实现功能排查_2026-12-19.md`（全量代码 + 临时库实测）、`docs/项目用户角色与业务逻辑评估.md`、`backend/blueprints/*`、`admin/static/js/*`、`database/mes.db` 当前数据量。
> 出发点：作为产品经理，先「把已经做了的事说圆」，而不是继续加功能。每条按 **P0 / P1 / P2** 分级，并写清「为什么现在做」和「验收标准」。

---

## 完成状态（2026-12-21 回写）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| P0-1 | 功能承诺盘点（501/503 统一 capability + 前端未启用提示/标签） | ✅ 完成 | `erp.py` 等加 `capability`；`ext_modules.js` 加 `capabilityNotice()` + 页头「未接入/可选」标签 |
| P0-2 | 权限补成上线门槛 | ✅ 完成 | 补 `samsung-qr/next`→`prod:extension:write`、`token/generate`→`admin_required`；7 个业务角色已落本地库；建 planner01/operator01 两个岗位用户并验证 403 闭环 |
| P0-3 | 空态 + 演示种子数据 | ✅ 完成 | 统计接口空库返回 `None`+`has_data:false`；`/api/sys/demo-seed`（POST/DELETE/status）；本地库已落 24 项演示数据 |
| P1-1 | 采购订单+收料闭环页面（3 页） | ✅ 完成 | `admin/static/js/pages/scm_purchase.js` |
| P1-2 | 已实现无入口模块补页面（12 组） | ✅ 完成 | `admin/static/js/pages/ext_modules.js` |
| P1-3 | 半残页面修复 | ✅ 完成 | 通知渠道测试/库存事务只读标注/到货通知跳转/HR 培训记录/技能矩阵编辑 |
| P1-4 | 机台接入向导 + 健康卡 | ✅ 完成 | `machine_iot.js` 配置向导 + 健康卡告警等级 |
| P2-1 | 历史部门/菜单去重 | ✅ 完成 | `scripts/dedup_sys_dept_menu.py` + 测试；本地库预演无重复 |
| P2-2 | 文档漂移修正 | ✅ 完成 | `业务逻辑梳理.md` 两处 + 蓝图数 + 管理员手册；`test_doc_drift_guard.py` |
| P2-3 | CI 防回归检查 | ✅ 完成 | `tests/test_ci_guardrails.py`（3 项，随 `pytest tests/` 进 CI） |
| P2-4 | 前端规约审计 | ✅ 完成 | `node --test tests/admin_*.test.js` 105 通过；浏览器审计 130 页全绿 |

> 验证总表：后端 pytest **424 passed**；前端 node test **105 passed**；浏览器审计 130 页全绿；工程图纸 14 张全部 fresh。
> 未做：git 提交（项目无 `.git`）；`admin`/`user` 两个内置角色 `menu_ids` 为空（admin 靠 role_key 短路，属设计）。

## 0. 一句话结论

当前状态是 **工程完成度 > 产品完成度**：核心链路（生产、库存过账、质量处置、机台准入、标准事件）做得扎实，但**菜单承诺了 113 个页面、其中 8 个接口是 501/503 占位、十余个后端已完整实现的模块在前端零入口、业务库全空（0 行）、权限仅 admin 一人可用**。下一个动作不是扩功能，而是把这几个差距抹平。

---

## P0 · 先做（不做会直接影响上线 / 直接影响信任）

### P0-1 功能承诺盘点：菜单与入口「说到做到」

**问题**  
菜单/入口里出现了但实际不可用/未实现的：
- ERP 基础同步 3 个接口 + 用友/金蝶/SAP 3 个接口 → 永远 501（`erp.py` L49-81、`erp_deep.py` L9-34）；`/api/erp/status` 固定 `connected:false`
- 通知渠道「测试」按钮 → 501（`sys_ext.py` L527-534）
- 自动更新下载 → 501（`update.py` L21-30）
- AI 质检：代码已实现但未配置 API Key 时 503，且无前端入口（`ai.py` L74-119）

**动作**
1. 对所有「外部集成 / 可选能力」（ERP、AI、自动更新、通知渠道测试）在界面上**要么接通、要么标灰隐藏**，不能保持「能点但报 501」。
2. 若确定短期不接 ERP/更新：入口移入「系统设置 → 可选扩展」，加明确文案「未配置 / 未接入」。
3. 给 501/503 接口统一一个「未启用」的 UI 态（不是直接弹原始 message）。

**验收**：菜单中不存在「点击后直接 501/503」的按钮；或按钮有明确的「未接入」标识与注释。

### P0-2 权限补成上线门槛：普通角色不能改任何数据

**问题**  
当前只有 admin 一个用户；`sys_role` 里普通角色 `menu_ids` 为空；`docs/项目用户角色与业务逻辑评估.md` 明确写「大量生产/库存/现场接口只有登录校验，没有按岗位权限控制」。实际源码中：
- `sys_ext.py` 29 个管理接口用 `@admin_required`（OK），但不少蓝图写接口只有 `login_required` 或完全没有权限装饰器；
- `device_platform.py`、`security.py`、`notification.py`、`table_order.py`、`tenant.py`、`backup.py` 等无 `permission_required`；
- `base_data.py` / `prod_ext.py` 已用 `_base_write` / `_prod_ext_write` 修饰器（覆盖尚可），但 `production.py` 26 个 POST 只有 14 处权限装饰。

**动作**
1. 盘点每个写接口（POST）是否挂了 `permission_required` 或 `admin_required`，缺的补上。
2. 角色配置页面把 `ACTION_PERMISSION_CATALOG` 可视化（权限目录接口 `/api/sys/permissions/catalog` 已有）。
3. 创建至少 2 个真实业务角色（计划员 / 质检员 / 仓管），并做一次「普通角色登录 → 只读能看、写被 403」的验证。

**验收**：非 admin 用户登录，未授权写接口返回 403；角色配置页面可勾选权限并生效。

### P0-3 空库空态：别让 0 显示成 100%

**问题**  
业务库全空（`prod_sales_order=0, prod_workorder=0, prod_task=0, prod_report=0, base_product=0, inv_balance=0, prod_serial=0, iot_machine_request=0`）。多个统计接口在分母为 0 时返回 100/0 的固定值：
- `analytics.py` OEE：`performance = 100 if total_planned==0`、`quality = 100 if total_output==0`、`availability = 0 if total_eqp==0`
- `capacity / yield / inventory-turnover / dashboard/charts` 同类逻辑
- 结果：新用户第一次登录看到 OEE = 0%、表现率 100%、良品率 100%，像「算错了」或缺数据，实际是没数据。

**动作**
1. 统计接口区分「无数据」与「0 值」：返回 `null` 或 `has_data:false`，前端显示「暂无数据 / 完成一笔报工后生成」而不是 0/100%。
2. 种子数据：提供一个可选的演示数据集（1 个产品 + 1 条工艺路线 + BOM + 1 张销售订单 → 一路走到报工过账），或在新项目引导里「一键初始化示例数据」。

**验收**：空库登录后，所有指标页是空态文案；种子数据一键导入后可跑通「销售订单 → 报工过账」全程。

---

## P1 · 接着做（后端已就绪，只差前端接线 = 最高性价比）

> 这些模块**后端接口已经完整实现并能正常返回**，只是前端 `/api/*` 引用为 0 —— 接通它们比新开发功能更快见效。

### P1-1 采购订单 + 收料闭环（`/api/scm/purchase/*`、`/api/scm/receiving/*`）

**现状**：`scm.py` + `receiving.py` + `receiving_service.py` 已完整实现（采购 8 态状态机、职责分离、到货登记、收料过账、`inv_stock_balance` + `inv_balance` 同步、两条流水、采购单状态推进）；**前端零引用**。
**动作**：新增「采购订单」+「到货登记」+「收料过账」三个页面；到货通知页 `warehouse/arrival` 的新增/编辑/删除按钮从禁用改为跳转/接入 `/api/scm/receiving/arrival/add`（现在后端 `/api/arrival/add` 已 410，写入口在 receiving）。
**验收**：从「采购订单 → 提交 → 审核（另一人）→ 到货登记 → 收料过账 → 库存 + 采购单状态变化」全链路可在 UI 完成。

### P1-2 已实现无入口的模块补页面（挑高频的做）

| 模块 | 接口 | 优先级判断 |
|---|---|---|
| FMEA | `/api/fmea/*`（5 个接口，表 `qm_fmea` 存在） | **高**（质量体系常见，后端已算 RPN） |
| 电子 SOP | `/api/sop/*` | **高**（现场直接用） |
| 线边仓 | `/api/line-warehouse/*` | 中 |
| 多租户 | `/api/tenant/*` | 中（取决于是否真的要多租户） |
| 5M1E 追溯 | `/api/trace/5m1e/<sn>` | 中 |
| 碳排放 | `/api/carbon/emission` | 低（概念展示） |
| 工序流转卡 | `/api/routing-card/*` | 低 |
| APS 排程 | `/api/aps/*` | 低（目前只是 preview，不落库） |
| IoT 数据 | `/api/iot/device/*`、`/api/iot/data/*`、`/api/iot/webhook` | 中（设备管理面的补充） |
| 条码 | `/api/barcode/*` | 中 |
| ERP 配置 / AI 配置 / 更新检查 | `/api/erp/config`、`/api/ai/config`、`/api/update/check` | 与 P0-1 一起定 |

**验收**：每个接通的模块在菜单里有可点击的页面，且至少能「列表 + 新增/编辑」走通。

### P1-3 页面半残项修复

- 通知渠道「测试」按钮：要么实现适配器，要么从 UI 移除（P0-1 同款原则）。
- 库存事务 `warehouse/transaction`：只读可以接受，但要在页面标注「只读」并说明写操作在「入库/出库单」。
- 到货通知 `warehouse/arrival`：禁用按钮 → 换成「前往收料」（跳 receiving）。
- `hr/training`、`hr/skill-matrix`：补接 `/api/hr/training/<id>/records`、`/api/hr/training/record/add`、`/api/hr/skill-matrix/update`。

### P1-4 机台接入做成「卖点」

**现状**：`machine_access.py`（L1/L3 准入、HMAC V2、防重放、dedupe 幂等、NG 处置、CSV 导入、标准事件箱）是全项目完成度最高的链路；机台通讯页已有 `/api/iot/machine/health` 可读（`enabled_endpoints`、`failed_reports`、`collector_status`）。
**动作**：把机台通讯页做成「配置向导 + 实时健康卡」，降低填 10 个字段的门槛；把 L1/L3 拒绝原因做成可读提示。

---

## P2 · 以后做

- **P2-1 数据质量清理**：历史 562 条部门、4480 条菜单（`docs/项目用户角色与业务逻辑评估.md`）需要人工确认后可回滚的迁移去重；不要直接按名称批量删。
- **P2-2 文档漂移修正**：`docs/MES工厂管家_业务逻辑梳理.md` 中「receiving_service 不存在、到货链路未闭环」已过时（实际 `backend/services/receiving_service.py` 525 行已实现）。建立一份「文档关键断言 vs 代码」核对清单，逐条修。
- **P2-3 CI 防回归**：把「菜单里每个页面有实现」「写接口都有权限装饰器」「统计接口分母为 0 不返回 100%」做成自动化检查。
- **P2-4 前端规约执行**：按 `docs/前端页面功能规约.md` 跑 `node --test tests/admin_*.test.js` 与 `tests/browser/admin_page_capability_audit.cjs`，确认新页面满足「新增/编辑/删除/列排序/手动排序（双端白名单）」。

---

## 附：优先级汇总表

| 编号 | 事项 | 级别 | 状态 | 依据 | 工作量预估 |
|---|---|---|---|---|---|
| P0-1 | 菜单/入口「说到做到」：501/503 与未接入入口 | P0 | ✅ 完成 | `erp.py` `erp_deep.py` `sys_ext.py` `update.py` `ai.py` | 小（改前端+文案） |
| P0-2 | 权限补成上线门槛 | P0 | ✅ 完成 | `permission_required` 覆盖缺口；普通角色 `menu_ids` 空 | 中 |
| P0-3 | 空态 + 演示种子数据 | P0 | ✅ 完成 | `analytics.py` 分母为 0 返回 100；全库业务表 0 行 | 中 |
| P1-1 | 采购订单 + 收料闭环页面 | P1 | ✅ 完成 | `scm.py` `receiving.py` `receiving_service.py` 已实现，前端 0 引用 | 中 |
| P1-2 | 已实现无入口模块补页面（FMEA/SOP/线边仓/5M1E…） | P1 | ✅ 完成 | 未实现排查报告第二节 | 中~大（按模块） |
| P1-3 | 页面半残项（通知渠道测试/库存事务只读/到货通知按钮/HR 记录） | P1 | ✅ 完成 | 未实现排查报告第三节 | 小 |
| P1-4 | 机台接入向导 + 健康卡 | P1 | ✅ 完成 | `machine_iot.js` 已有 health；`machine_access.py` 最完整 | 中 |
| P2-1 | 历史部门/菜单去重 | P2 | ✅ 完成 | 项目用户角色评估 | 中 |
| P2-2 | 文档漂移修正 | P2 | ✅ 完成 | 业务逻辑梳理 vs receiving_service | 小 |
| P2-3 | CI 防回归检查 | P2 | ✅ 完成 | 本次排查手段 | 小~中 |
| P2-4 | 前端规约审计脚本执行 | P2 | ✅ 完成 | `前端页面功能规约.md` | 小 |
