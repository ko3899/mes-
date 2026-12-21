# MES 管理端菜单重构 + 采集端「为什么用不了」预检提示 设计文档

- 日期：2026-08-26
- 状态：待用户审阅
- 关联文档：`2026-08-01-mes-enterprise-blue-ui-design.md`（视觉层已完成）、`docs/新项目导入业务流程.md`（业务链已固化）

## 1. 背景与目标

三个诉求一次打通：

1. **菜单信息架构重排（已确认 A1）**：管理端 23 个顶层模块无序混杂（重复入口、生产/现场/查询职责不清），合并为业务域分组，让「一个项目导入走哪个模块」在菜单上一目了然。
2. **流程 × 模块映射**：新项目导入每个阶段用哪个菜单域、缺什么主数据会卡住，在文档与菜单结构中对应起来。
3. **采集端「为什么用不了」提示（本次新增，已确认推荐方案）**：
   - 主动预检：扫码/打开任务时即提示缺哪些数据（不等到操作失败）。
   - 报错卡片：`missing_master`（缺主数据）类错误显示持久卡片——为什么用不了、缺什么、找谁补；其余错误维持 toast。

非目标（保持不变）：
- 不更换页面 key（data-page）、不碰 `admin/static/js/app.js` 的路由/渲染分发表。
- 不改数据库 schema，不新增表。
- 不做管理端页面重写（视觉层已完成）。

## 2. 现状诊断（已核实）

| 项 | 现状 | 问题 |
|---|---|---|
| 管理端菜单 | `admin/static/js/menu.js` MENUS 数组 23 个顶层项，顺序：工作台、数据看板、制程管控、数据查询、基础数据、库存、生产、质量、模具工装、公共事业、人力、5S、售后、数据分析、设备、追溯、审批、排班、工具、报表、消息、文档、系统 | 生产管理与制程现场互相渗透（prod 组含 site/stage 项）、6 个查询散落「数据查询」、`analytics/dashboard` 与 `notifications` 出现重复（`home:true` 顶层 + 组内各一处）、工具/模具/能耗分属三处 |
| 采集端错误展示 | `frontend/static/js/pages.js` 所有失败分支 `ui.toast(result.message)`；`core.js` `normalizeApiResponse` 只透传 `{ok,type,status,message}` | toast 一闪而过；不区分「缺数据 / 状态不允许 / 临时错误」；无「找谁补、去哪补」指引 |
| 后端错误协议 | `BusinessError(message, status=400, details=None)`；`app.py` errorhandler 返回 `{'code': status, 'message': str(e)}` | `details` 未透传（库存不足的数量明细会丢）；无错误分类字段；报错文案已具体（如「工单产品没有BOM，不能下达」）但采集端无法结构化利用 |
| 采集端扫码接口 | `GET /api/collector/barcode/<code>`（`backend/blueprints/production.py` L688）返回 `{kind, entity, tasks}`，tasks 为当前用户待办 | 无就绪/缺失数据信息，一线扫码后扫到「没有可操作任务」就断在空态 |

## 3. 方案一：管理端菜单 IA 重排（10 域）

改动仅限 `admin/static/js/menu.js` 的 `MENUS` 数组（重写条目顺序与归属），`home:true` 标记保留，`goPage`/面包屑逻辑不改。约束：`analytics/dashboard`、`notifications` 各只保留一处，避免面包屑匹配到重复项。

### 3.1 新菜单结构

| 域 | 收编现有条目（原 key） | 说明 |
|---|---|---|
| **工作台**（home 区） | `home`、`analytics/dashboard`、`notifications` | 三个 `home:true` 顶层按钮；`analytics/dashboard` 从 analytics 组内**移除**，`notifications` 保持 home:true 且不出现在 sys 组 |
| **基础数据** | `base/*`（车间、工序、产品、BOM、不良品项、单位、工艺路线、供应商、客户、阶段码） | 全部保留 |
| **生产管理** | `prod/*`（销售订单、生产计划、计划控制、批次、工单、任务、报工、转移、领料、委外、序列号、工时、包装） + `trace/*`（批次管理、追溯查询） | trace 并入生产域；`site/*`、`stage/*` 移去制程现场 |
| **制程现场** | `process/*`（站点配置、过站、操作记录、箱号、锁料、不良接收、料号、异常、统计） + `site/*`（工位、安灯、返工报废） + `stage/*`（阶段记录、阶段统计） | 现场执行集中于此，与采集端职责对应 |
| **质量管理** | `qm/*` 全部 | 不变 |
| **库存仓储** | `inv/*` + `warehouse/*`（仓库/库区/库位/到货/事务） + `tool/*`（台账、领用） | 工具并入仓储域 |
| **设备管理** | `eqp/*`（台账、机台通讯、维修、保养、点检） + `eqp2/*`（模具、工装） + `util/*`（能耗、环境） | 模具/能耗并入设备域 |
| **数据分析** | `analytics/*`（OEE、产能、交期、库存、良率） + `search/*`（六个查询） + `report/*`（生产报表、SPC、成本） | 查询与分析合一，`analytics/dashboard` 已移入工作台 |
| **组织协同** | `hr/*`（培训、技能矩阵） + `5s/*` + `svc/*`（客诉、退换货） + `flow/*`（流程定义、审批） + `sched/*`（班组、排班） | 人与流程协同 |
| **系统管理** | `sys/*` + `doc/*`（文档） | 不变，仅并入文档 |

### 3.2 校验规则

- 每个原页面 key 在新结构中**恰好出现一次**（脚本/手工核对 23 个顶层项的 sub 展开后全量 key 集合与旧结构一致）。
- `home:true` 只保留 3 项（home、dashboard、notifications），不新增。
- 面包屑（`goPage` 内 MENUS 遍历）在新结构下每个 key 唯一命中。

## 4. 方案二：新项目导入流程 × 模块映射

该映射作为菜单重排的「业务注解」，写进本文档与 `docs/新项目导入业务流程.md`，并在管理端**工作台首页**增加一个「新项目导入」快捷卡片（`admin/static/js/pages/home.js` 增加入口，渲染对应 key 或打开导入指引，不改路由表）。

| 阶段 | 动作 | 用的菜单域 | 缺什么会卡住（采集端会看到的提示来源） |
|---|---|---|---|
| 0 准备 | 维护车间/工序/产品/客户/BOM/工艺路线 | **基础数据** | — |
| 1 接单 | 建销售订单 | 生产管理 → 销售订单 | 客户不存在/未启用（`生产订单`校验报错） |
| 2 计划 | 编生产计划（仅已确认订单） | 生产管理 → 生产计划 | 订单未确认、产品不存在 |
| 3 批次/工单 | 拆批、建工单 | 生产管理 → 批次/工单 | 批次数量超余量 |
| 4 下达 | 释放工单（冻结路线+BOM） | 生产管理 → 工单 | 缺车间或工艺路线、路线与产品/车间不匹配、路线无步骤、步骤未分配车间、产品无 BOM |
| 5 任务/物料 | 生成任务、物料需求 | 生产管理 → 任务 | 路线未冻结、BOM 未冻结 |
| 6 现场 | 扫码/报工/领料 | **制程现场**（采集端） | 任务未生成 → 扫不到任务 |
| 7 收尾 | 检验、入库、转移 | 质量管理 / 库存仓储 | 仓库/库位未启用、供应商未启用 |

## 5. 方案三：采集端「为什么用不了」预检 + 报错卡片

### 5.1 后端：错误协议结构化（`backend/services/*_flow.py` + `backend/app.py`）

1. `BusinessError` 增加字段（向后兼容，默认值安全）：
   - `category`：`missing_master`（缺主数据）/ `state_conflict`（状态不允许）/ `not_found` / `quantity`（数量/库存问题）/ `validation`（默认）。
   - `hint`：可选，给一线人员的指引文案（如「请联系管理员在 基础数据→工艺路线 中为该产品添加工序」）。
2. `app.py` `handle_business_error` 返回体扩展为：
   ```json
   {"code": 400, "category": "missing_master", "message": "工单产品没有BOM，不能下达", "hint": "请联系管理员在 基础数据→物料清单 中维护该产品的BOM", "details": null}
   ```
3. 关键报错点补 category/hint（**只补采集端可触达的关键点，不逐一改全部约 160 处**），以 `backend/services/production_flow.py` 为主：
   - `工单必须补全车间和工艺路线后才能下达` → missing_master
   - `工单工艺路线与产品或车间不匹配` → missing_master
   - `工艺路线没有可执行步骤` → missing_master（对应「工序未录入」）
   - `路线步骤存在未分配车间的工序` → missing_master
   - `工单产品没有BOM，不能下达` → missing_master
   - `工单尚未冻结工艺路线` / `工单尚未冻结BOM` → state_conflict
   - `库存不足`（已有 details）→ quantity，透传 `{required_qty, available_qty, shortage_qty}`
   - 采购/收货/仓储域：`供应商不存在或未启用`、`仓库/库区/库位不存在或未启用` → missing_master

### 5.2 后端：扫码就绪预检

扩展 `GET /api/collector/barcode/<code>` 响应：对返回的**每个 task** 附加 `readiness`：

```json
{"kind":"workorder","entity":{...},"tasks":[
  {"id":1,"task_no":"TK...","readiness":{
     "ok": false,
     "missing": [
       {"item":"工艺路线","detail":"工单缺少工艺路线（工序未录入）","action":"请联系管理员在 基础数据→工艺路线 中添加"},
       {"item":"BOM","detail":"产品没有BOM","action":"请联系管理员在 基础数据→物料清单 中维护"}
     ]
  }}
]}
```

判定规则（复用 `release_workorder`/`generate_tasks` 的查询逻辑，不抛错而是收集）：
1. 工单无 `route_id` 或 `workshop_id` → 「缺少车间/工艺路线」
2. 路线与产品/车间不匹配或无步骤 → 「工艺路线无效或未配置工序」
3. 路线步骤存在未分配车间的工序 → 「工序未分配车间」
4. 产品无 BOM → 「缺少BOM」
5. 工单未下达（status ≠ released）→ 「工单未下达，任务不可用」
6. 下达但未生成任务 → 「任务未生成，请联系管理员执行生成任务」

实现位置：`backend/blueprints/production.py` 新增模块级函数 `_workorder_readiness(db, workorder_id)`，在 `collector_barcode` 组装 tasks 时调用（同一工单只算一次）。

### 5.3 前端采集端

1. `frontend/static/js/core.js` `normalizeApiResponse`：透传 `category`、`hint`、`details` 到返回对象（`result.category` / `result.hint` / `result.details`）。
2. `frontend/static/js/pages.js`：
   - 新增 `showError(result, host?)`：`result.category === 'missing_master'` 时渲染**持久错误卡片**（标题=`无法操作：缺少数据`，正文=`result.message`，指引=`result.hint`，缺省文案=`请联系管理员补齐数据后重试`），其余仍 `ui.toast(result.message)`。
   - `taskCard`：`task.readiness && !task.readiness.ok` 时在卡片顶部加**警示条**（「该任务暂不可用：工艺路线（工序）未配置 / 缺少BOM …」+ 联系管理员）。
   - `renderScanResult`：空任务场景（`!data.tasks.length`）结合 `readiness` 显示具体缺失原因，替代笼统的「没有可操作任务」。
   - 报工 `ui.openReport`、质检提交、领料等失败分支统一走 `showError`。
3. `frontend/static/css/collector.css`：新增 `.notice-block`（错误卡片）、`.readiness-warning`（警示条）样式，沿用现有设计语言。

### 5.4 用户可见效果（示例）

- 扫码一个未配置工序的工单 → 任务卡片出现黄色警示：「工单 WOxxx 缺少工艺路线（工序未录入），请联系管理员在 基础数据→工艺路线 中添加，然后重新生成任务」。
- 点「生产报工」时后端报「工单产品没有BOM，不能下达」→ 不再一闪而过，显示卡片：「为什么用不了：工单产品没有BOM；请联系管理员在 基础数据→物料清单 中维护该产品的BOM」。

## 6. 改动文件清单

| 文件 | 改动 |
|---|---|
| `admin/static/js/menu.js` | 重写 MENUS 数组（10 域，去重，key 全集不变） |
| `admin/static/js/pages/home.js` | 工作台增加「新项目导入」快捷卡片（可选，见 §4） |
| `backend/services/production_flow.py` | BusinessError 增加 category/hint 字段；关键报错点补分类与指引 |
| `backend/services/procurement_flow.py` | 同上（供应商/到货 missing_master 点） |
| `backend/blueprints/production.py` | `collector_barcode` 附加 readiness；新增 `_workorder_readiness` |
| `backend/app.py` | errorhandler 返回体扩展 category/hint/details |
| `frontend/static/js/core.js` | 透传 category/hint/details |
| `frontend/static/js/pages.js` | showError 卡片、taskCard 警示条、scan/report/quality/material 失败分支改用 showError |
| `frontend/static/css/collector.css` | 新增错误卡片/警示条样式 |
| `docs/新项目导入业务流程.md` | 补充「阶段 × 菜单域 × 缺失卡点」映射表 |

## 7. 验收标准

1. 管理端全部菜单项 key（顶层 + 所有 sub 子项）全集 == 旧 MENUS 展开后的 key 全集（diff 为空），每个 key 恰出现一次（脚本对比新旧 MENUS 的 `data-page` 集合）。
2. `home:true` 3 项，面包屑对 dashboard/notifications 显示正确。
3. 采集端错误响应含 `category/hint/details`（构造触发后实测）。
4. 构造「无工艺路线/无BOM/未冻结」场景：扫码任务卡片显示警示条 + 原因 + 找谁补。
5. 报工/检检验/领料失败展示持久卡片而非仅 toast。
6. 全量回归：`tests/` 全绿；服务 8080 正常，管理端/采集端首页 200。

## 8. 风险与回退

- 菜单改动是纯前端数组，key 全集校验（验收 1）通过即可放心；出错仅影响展示，回退 = 还原 menu.js。
- 后端错误协议扩展向后兼容：旧客户端无 category/hint 时走默认 toast 分支，功能不回退。
- readiness 查询为只读 SQL，无事务/写入风险；扫码接口响应略增，性能可接受（仅当前用户的任务数）。