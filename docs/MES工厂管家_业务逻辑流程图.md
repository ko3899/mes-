# MES工厂管家 · 业务逻辑流程图

> 生成日期：2026-12-21
> 依据：逐行核对 `backend/services/production_flow.py`、`quality_disposition.py`、`procurement_flow.py`、`receiving_service.py`、`machine_access.py`、`backend/blueprints/inventory.py`、`production.py`、`site.py` 等源码。
> 状态值、字段名、校验文案均与代码一致；每张图下附「口径/坑」说明。Mermaid 语法可在 GitHub / VS Code / Obsidian 渲染。

---

## 图 1 · 生产主链蓝图（销售订单 → 报工过账 → 工序转移）

```mermaid
flowchart TB
    subgraph 销售["① 接单"]
        SO["销售订单 prod_sales_order<br/>状态 0草稿 → 1已确认 → 2生产中 → 3已完成<br/>4已取消"]
        SOI["明细 prod_sales_order_item<br/>数量/单价校验 → total_amount 汇总"]
    end

    subgraph 计划["② 排产"]
        PL["生产计划 prod_plan<br/>必须关联已确认(1)销售订单<br/>数量 ≤ 销售明细剩余"]
        PLI["明细 prod_plan_item<br/>车间必须启用"]
        PB["生产批次 prod_batch<br/>数量 ≤ 计划明细剩余<br/>（已取消/已完成计划不可拆分）"]
    end

    subgraph 工单["③ 工单"]
        WO["生产工单 prod_workorder<br/>数量 ≤ 批次剩余<br/>路线必须匹配产品+车间"]
        WORT["工艺路线快照<br/>prod_workorder_route_snapshot<br/>+ route_step"]
        WOMB["BOM 快照<br/>prod_workorder_bom_snapshot<br/>required_qty = 单耗 × 计划量"]
    end

    subgraph 执行["④ 执行"]
        TASK["生成任务 generate_tasks<br/>每个冻结工序一条 prod_task<br/>status 0待执行"]
        MREQ["生成领料需求<br/>generate_material_requirements<br/>每个 BOM 快照一条 prod_material_req"]
        REP["报工 prod_report<br/>approval_status 0已提交 → 1已审核 → 2已过账<br/>（3已驳回）"]
        TR["工序转移 prod_transfer<br/>仅相邻 step_no 差 1<br/>转移量 ≤ 上工序合格 − 已转移"]
    end

    SO --> PL
    SOI --> PL
    PL --> PLI
    PLI --> PB
    PB --> WO
    WO -->|"release_workorder<br/>仅草稿(0)可下达"| WORT
    WO --> WOMB
    WORT --> TASK
    WOMB --> MREQ
    WORT --> REP
    TASK --> REP
    REP -->|"post_report（仅 1→2）"| TR
```

**口径 / 坑**

- 数量强校验四层：`计划 ≤ 销售剩余`、`批次 ≤ 计划明细剩余`、`工单 ≤ 批次剩余`、`报工（合格+不良）≤ 任务可执行量`。
- `release_workorder` 只允许草稿(0)工单；冻结路线要求「每个工序已分配车间」、BOM 必须存在，否则报 `missing_master` 并提示去哪个页面维护。
- 只有**已过账**(2)的报工才会累加任务/工单 `completed_qty`、`defect_qty`；任务 `completed_qty ≥ planned_qty` 才置完成(3)。
- 报工创建必须带 `controlled=true`（受控流程），否则 400 拒绝；带 `client_operation_id` 时按 `(user_id, client_operation_id)` 幂等去重。
- 工序转移只允许冻结路线中的相邻步骤，且数量不超过「上工序已过账合格数 − 已转移数量」。

---

## 图 2 · 状态机汇总（6 个核心实体的合法流转）

```mermaid
stateDiagram-v2
    direction LR
    state "销售订单/生产计划/批次" as SPC {
        [*] --> s0: 草稿
        s0 --> s1: 确认/发布
        s0 --> s4: 取消
        s1 --> s2: 生产中
        s1 --> s4: 取消
        s2 --> s3: 完成
        s2 --> s4: 取消
    }
    state "生产工单" as WO {
        [*] --> w0: 草稿
        w0 --> w1: release 下达
        w0 --> w6: 取消
        w1 --> w2: 生产
        w1 --> w4: 暂停
        w1 --> w6: 取消
        w2 --> w3: 完工
        w2 --> w4: 暂停
        w4 --> w2: 恢复
        w4 --> w6: 取消
        w3 --> w5: 关闭
    }
    state "任务" as T {
        [*] --> t0: 待执行
        t0 --> t1: 运行
        t1 --> t2: 暂停
        t1 --> t3: 完成
        t2 --> t1: 恢复
        t2 --> t3: 完成
    }
    state "报工" as R {
        [*] --> r0: 已提交
        r0 --> r1: 审核通过
        r0 --> r3: 驳回
        r1 --> r2: 过账
    }
```

**口径 / 坑**（来自 `production_flow._TRANSITIONS`）

- `sales/plan/batch`：`0→{1,4} 1→{2,4} 2→{3}`。
- `workorder`：`0→{1,6} 1→{2,4,6} 2→{3,4} 4→{2,6} 3→{5}`。
- `task`：`0→{1} 1→{2,3} 2→{1,3}`。
- `report`：`0→{1,3} 1→{2}`。
- 状态变更统一走 `transition_status()`：`WHERE status=旧值` 条件更新 + `sys_business_status_log` 记审计；并发下 `rowcount != 1` 返回 409「状态已被其他操作变更」。
- 报工过账 `post_report()` 里还有一道额外闸门：非返工任务要求工单状态 ∈ {1,2}，且 `已完成+不良+本次` 超过任务计划量直接 409。
- 注意：工单下达(`release_workorder`)与报工过账会把工单从 1 推到 2 / 3（见 `production.py::_recalculate_task_and_workorder` 的 `allowed_from`，派生状态只允许向更接近完成推进，不会把取消/暂停/关闭拉回草稿）。

---

## 图 3 · 质量处置闭环（SN 级，NG → 返工/报废/让步）

```mermaid
flowchart TB
    NG["机台检测 NG<br/>import_inspection_report"] --> C{"SN 当前质量状态"}
    C -->|"normal / hold / concession"| QD["create_ng_disposition<br/>status=pending_review<br/>cycle_no+1<br/>SN → quality_hold"]
    C -->|"rework（返工任务 NG）"| HOLD["仅把 SN 置回 quality_hold<br/>不新建处置单<br/>（等已审核 NG 报工过账时开下一轮）"]

    QD --> AP{"approve_disposition<br/>action"}
    AP -->|"rework"| RW["创建草稿返工任务 prod_task<br/>task_type=rework, target_sn<br/>处置单 → approved<br/>SN → rework"]
    AP -->|"scrap"| SC["处置单选 scrap → completed<br/>SN → scrapped（永久阻断）"]
    AP -->|"concession"| CC["写让步接收过站记录<br/>处置单 → completed<br/>SN → concession"]
    AP -->|"无动作"| REJ["reject_disposition<br/>status=rejected（可再提）"]

    RW --> ST["start-task<br/>validate_rework_task_start<br/>任务 0→1, 处置单 → task_started"]
    ST --> RR["返工报工单件约束<br/>合格+不良=1, 不允许同时=1"]
    RR -->|"OK"| OK["apply_posted_rework_result<br/>原任务 completed_qty+1<br/>工单 completed_qty+1<br/>返回 quality_normal + 处置单 completed"]
    RR -->|"NG"| NGY["record_rework_ng_cycle<br/>关闭本处置单<br/>新建下一轮 pending_review<br/>SN → quality_hold"]
```

**口径 / 坑**（来自 `quality_disposition.py`）

- 唯一性：同一 `(sn, route_step_id)` 只允许一个未完成处置单（`pending_review / approved / task_started`），冲突直接 `ValueError('SN当前工序已存在未完成质量处置单')`。
- 幂等：`create_ng_disposition` 用 `INSERT OR IGNORE`（按 `disposition_no = QD-<report_id>`）+ 条件 UPDATE 防重复。
- `approve_disposition` 只接受 `pending_review` 态，重复审批同 action 时幂等返回；非 pending 抛「质量处置单已处理，不能重复变更」。
- 返工报工单件约束：`qualified + defect == 1` 且不能同时为 1（单件 OK/NG）。
- NG 即冻结：检测报告导入时（`machine_access.py` 中 `result == 'NG'`）就置 `quality_hold`，审批窗口期内机台无法再次准入（`evaluate_access` 看到 `QUALITY_HOLD` 直接拒）。
- 返工任务被机台再次检测 NG 时，只置回 `quality_hold`、不立即新建处置单——下一轮 `pending_review` 在「已审核 NG 报工过账」时由 `record_rework_ng_cycle` 创建。

---

## 图 4 · 库存出入库过账（手工单据）

```mermaid
flowchart LR
    A["新增入库/出库单<br/>inv_inbound / inv_outbound<br/>status=0 草稿"] --> B{"修改/删除"}
    B -->|"仅草稿(0)可改可删"| C["重建明细<br/>inv_*_item"]
    B -->|"已过账(1)"| LOCK["403/409 拒绝"]
    A --> D["POST /api/inv/inbound/<id>/post<br/>(出库同)"]
    D --> E["BEGIN IMMEDIATE<br/>SELECT 单据 FOR 更新"]
    E --> F{"status==0 ?"}
    F -->|"否"| R1["409 已过账不能重复过账"]
    F -->|"是"| G{"出库单？"}
    G -->|"是"| H["按 product 汇总需求<br/>查 inv_balance 可用量"]
    H --> I{"有缺料？"}
    I -->|"有"| R2["409 库存不足<br/>返回缺料清单"]
    I -->|"无"| J
    G -->|"否（入库）"| J["逐条明细更新 inv_balance<br/>入库 += 数量/金额<br/>出库 -= 数量，按移动平均成本扣金额"]
    J --> K["写 inv_transaction + inv_transaction_log"]
    K --> M["UPDATE inv_* SET status=1<br/>WHERE status=0"]
    M --> N["commit 成功"]
```

**口径 / 坑**（来自 `blueprints/inventory.py::_post_document`）

- 出库按 `product_id` 汇总多行明细后再查库存，缺料一次性列出 `shortages`（`required_qty / available_qty / shortage_qty`），整单回滚。
- **移动平均成本**：出库按 `old_amount / old_quantity` 计算平均成本扣减金额；数量归零时金额也归零（`abs(new_quantity) < 1e-9`）。
- 流水两条都写：`inv_transaction`（产品级余额流水）+ `inv_transaction_log`（事务日志，带操作人）。
- 过账用 `BEGIN IMMEDIATE` + `WHERE status=0` 条件更新，并发双过账只有一个成功，另一个 409。
- 单号前缀：入库 `RK`、出库 `CK`（`gen_no_in_transaction` 原子生成）。

---

## 图 5 · 采购订单状态机（procurement_flow）

```mermaid
stateDiagram-v2
    direction TB
    [*] --> draft: 保存 save_purchase_order
    draft --> submitted: 提交 submit
    submitted --> approved: 审核通过 review(approved=true)
    submitted --> rejected: 审核驳回 review(approved=false, 必填原因)
    submitted --> cancelled: 取消（必填原因）
    approved --> partial_arrival: 部分到货（收料过账推进）
    approved --> fully_arrived: 全部到货
    partial_arrival --> fully_arrived: 收料过账推进
    approved --> closed: 关闭（必填原因）
    partial_arrival --> closed: 关闭
    fully_arrived --> closed: 关闭
    draft --> cancelled: 取消
    rejected --> cancelled: 取消
    draft --> draft: 编辑（仅草稿/驳回可改，重建明细）
    rejected --> submitted: 修改后重新提交

    note right of submitted
      审核职责分离：submitted_by == 审核人 → 403
      「不能审核自己提交的采购订单」
    end note
    note right of cancelled
      已发生到货(inv_arrival_notice 存在) → 409
      「只能关闭，不能取消」
    end note
```

**口径 / 坑**（来自 `procurement_flow.py`）

- 状态值 `PURCHASE`：`draft=0, submitted=1, approved=2, partial_arrival=3, fully_arrived=4, closed=5, rejected=6, cancelled=7`。
- 只有 `draft / rejected` 可编辑（重建明细）；审核驳回必填原因；取消必填原因；关闭必填原因。
- **职责分离**：`review` 时如果 `COALESCE(submitted_by, created_by) == user_id` 直接 403。
- 取消限制：`inv_arrival_notice` 里已有该采购单记录 → 409「采购订单已发生到货，不能取消，只能关闭」。
- 关闭允许状态：`approved / partial_arrival / fully_arrived`。
- 状态变化写入 `scm_procurement_status_log`。

---

## 图 6 · 采购到货 → 收料过账 → 库存联动（receiving_service）

```mermaid
flowchart TB
    PO["采购订单 已审核/部分到货/全部到货"] --> AR["register_arrival 到货登记<br/>POST /api/scm/receiving/arrival/add"]
    AR --> AR1["校验采购明细属于该采购单<br/>同一明细不可重复<br/>数量 > 0, 物料一致"]
    AR1 --> AR2["写 inv_arrival_notice + item<br/>arrived_qty 累计<br/>normal_qty = min(数量, 剩余)<br/>excess_qty = 超收部分<br/>pending_qty 初始 = normal_qty"]
    AR2 --> POST["post_receipt 收料过账<br/>POST /api/scm/receiving/post"]
    POST --> P1["幂等：operator_id+client_operation_id<br/>已存在 → 返回原过账记录"]
    P1 --> P2["校验到货明细存在<br/>收料数量 ≤ pending_qty<br/>采购单状态在可收范围<br/>可关联来料检验(inspection_id)"]
    P2 --> P3["必须指定 warehouse/area/location<br/>库位必须启用且属于该库区"]
    P3 --> P4["写 inv_receipt_posting（posting_no 唯一）<br/>upsert inv_stock_balance（库位+批次维度）"]
    P4 --> P5["同步产品级总账 inv_balance<br/>（生产领料/余额列表/低库存预警只读它）"]
    P5 --> P6["写 inv_transaction（采购入库）<br/>+ inv_transaction_log（带库位批次）"]
    P6 --> P7["更新 inv_arrival_notice_item<br/>pending_qty 减 / accepted_qty 加<br/>更新 scm_purchase_order_item posted_qty"]
    P7 --> P8["_advance_order_status<br/>全部明细 posted_qty ≥ ordered_qty<br/>→ fully_arrived 否则 → partial_arrival"]
    P8 --> LOG["写 scm_procurement_status_log"]
```

**口径 / 坑**（来自 `receiving_service.py`）

- 允许收料的采购单状态：`approved / partial_arrival / fully_arrived`（`_RECEIVABLE_STATUSES`）。
- 到货允许超收：超收部分记 `excess_qty`，`normal_qty` 才计入待收；`pending_qty` 初始 = `normal_qty`。
- 收料过账一次事务内完成：写过账记录 → 库位批次库存 upsert → **产品级 `inv_balance` 同步** → 两条流水 → 到货明细/采购明细数量 → 采购单状态推进。
- 幂等：`client_operation_id` 重复提交返回既有记录；`posting_no` 唯一约束兜底并发。
- 状态推进：全部采购明细 `posted_qty ≥ ordered_qty` → `fully_arrived`(4)，否则 `partial_arrival`(3)；已经是 `fully_arrived` 的不会回退。
- 「产品级 `inv_balance` 同步」是坑点：不同步的话收料入库的物料**领不出来也查不到**（生产领料、库存余额、低库存预警、看板都只读 `inv_balance`）。

---

## 图 7 · AIM 机台准入判定（evaluate_access，L1/L3）

```mermaid
flowchart TB
    REQ["机台 TCP 请求<br/>V1 纯 SN / V2 带 HMAC 报文"] --> NONCE{"V2 nonce 是否已用？"}
    NONCE -->|"是"| R0["L3 REQUEST_REPLAY<br/>V2请求重复使用"]
    NONCE -->|"否"| DEDUP{"dedupe_key = endpoint:request_no<br/>已存在？"}
    DEDUP -->|"是"| R1["返回既有判定（幂等）"]
    DEDUP -->|"否"| E1{"SN == 'noread' ?"}
    E1 -->|"是"| R2["L3 NO_READ 读码失败"]
    E1 -->|"否"| E2{"端点启用 且 设备状态=运行 ?"}
    E2 -->|"否"| R3["L3 ENDPOINT_DISABLED / EQUIPMENT_UNAVAILABLE"]
    E2 -->|"是"| E3{"SN 存在 ?"}
    E3 -->|"否"| R4["L3 UNKNOWN_SN"]
    E3 -->|"是"| E4{"SN status == 0 ?"}
    E4 -->|"否"| R5["L3 SN_UNAVAILABLE"]
    E4 -->|"是"| E5{"SN 关联工单存在、<br/>状态∈{1,2}、产品一致 ?"}
    E5 -->|"否"| R6["L3 WORKORDER_NOT_FOUND /<br/>WORKORDER_UNAVAILABLE / PRODUCT_MISMATCH"]
    E5 -->|"是"| E6{"工单有冻结路线步骤 ?"}
    E6 -->|"否"| R7["L3 ROUTE_NOT_RELEASED"]
    E6 -->|"是"| E7{"存在首个未 PASS 的步骤 ?"}
    E7 -->|"否"| R8["L3 ROUTE_COMPLETED"]
    E7 -->|"是"| E8{"当前步骤 process_id == 端点 process_id ?"}
    E8 -->|"否"| R9["L3 WRONG_STEP 当前应执行工序：xxx"]
    E8 -->|"是"| E9{"质量状态：hold / scrapped / rework ?"}
    E9 -->|"hold"| R10["L3 QUALITY_HOLD"]
    E9 -->|"scrapped"| R11["L3 SN_SCRAPPED"]
    E9 -->|"rework 且返工任务未启动"| R12["L3 REWORK_TASK_NOT_STARTED"]
    E9 -->|"normal"| E10{"当前工序有 production 任务且 status==1 ?"}
    E10 -->|"否"| R13["L3 TASK_NOT_FOUND / TASK_UNAVAILABLE"]
    E10 -->|"是"| E11{"V2 模板配置：laser 只查镭雕，aim 查镭雕+检测 ?"}
    E11 -->|"缺"| R14["L3 TEMPLATE_MISSING"]
    E11 -->|"齐"| E12{"存在未报告的同 SN L1 待报告请求 ?"}
    E12 -->|"是"| R15["返回既有 pending 判定（幂等）"]
    E12 -->|"否"| OK["L1 允许加工（附 laser / inspection 模板）<br/>写 iot_machine_request report_status=pending"]
```

**口径 / 坑**（来自 `machine_access.py::evaluate_access`）

- 判断顺序即代码顺序：先消费 nonce → 查 dedupe 幂等 → SN 读码 → 端点/设备 → SN → 工单 → 路线 → 当前工序 → 质量 → 任务 → 模板 → 未报告 L1。
- 当前应执行工序 = 冻结路线里**第一个没有 PASS 过站记录**的步骤（`result='PASS' AND action IN ('过站','让步接收')`）。
- SN 质量门：`quality_hold` 等审批、`scrapped` 永久拒、`rework` 需要返工任务**已启动**（`task_type='rework'` 且 `status != 0`）。
- V2 协议模板：`machine_type='laser'` 只要求镭雕模板，其余（aim）要求「镭雕+检测」双模板，缺 → `TEMPLATE_MISSING`。
- 同 `(endpoint, sn, route_step)` 已有 `L1 + pending` 请求时直接复用（防重复准入、防重复报告）。
- 每次判定都写 `iot_machine_request(decision, reason_code, reason_message, laser_template, inspection_template, elapsed_ms, dedupe_key, report_status)`；拒绝(not_required)也算一次审计。

---

## 图 8 · AIM 检测报告导入 → 报工 / 过站 / NG 处置 / 标准事件

```mermaid
flowchart TB
    CSV["检测 CSV<br/>表头: 2D Barcode, Date, Time, OK(1)/NG(0)<br/>（其余列是检测项）"] --> H{"file_hash 已存在？<br/>（同端点）"}
    H -->|"是（非重试）"| DUP["返回既有报告<br/>并尝试重发标准事件"]
    H -->|"否"| H2{"表头/数据行完整？"}
    H2 -->|"否"| FAIL1["ValueError<br/>CSV表头或数据行不完整 / 不符合AIM规范"]
    H2 -->|"是"| L1{"该端点有匹配 SN 的<br/>L1+pending 请求？"}
    L1 -->|"否"| FAIL2["ValueError<br/>没有对应的L1准入请求 /<br/>CSV中的SN与待报告准入请求不一致"]
    L1 -->|"是"| ARCH["归档 machine_archive/YYYY/MM/DD<br/>文件名为 hash前12位_原名"]
    ARCH --> BR["BEGIN IMMEDIATE<br/>再查一次并发 hash"]
    BR --> WR["写 iot_inspection_report(imported)<br/>+ iot_inspection_value（逐检测项）"]
    WR --> PR["生成 prod_report：OK→qual=1,def=0<br/>NG→qual=0,def=1，approval_status=0 草稿<br/>client_operation_id=machine-report:<id>"]
    PR --> SR["写/复用 prod_station_flow<br/>prod_station_record：OK=过站 PASS<br/>NG=检测不良 FAIL"]
    SR --> RS{"result == 'NG' ?"}
    RS -->|"否 OK"| DONE1["report_status=received"]
    RS -->|"是"| TASK{"该报告关联任务是返工任务？"}
    TASK -->|"是"| HOLD["只把 SN 置 quality_hold<br/>（等 NG 报工过账时开下一轮处置）"]
    TASK -->|"否"| QD["create_ng_disposition<br/>+ SN → quality_hold"]
    HOLD --> DONE2["commit"]
    QD --> DONE2
    DONE2 --> EV["写标准事件：next_aim_sequence<br/>aim_report_event → iot_aim_event_outbox<br/>→ dispatch 到 device_event_ingest / 边缘网关"]
```

**口径 / 坑**（来自 `machine_access.py::import_inspection_report`）

- 幂等两道锁：先按 `(endpoint_id, file_hash)` 查（存在就复用并重发事件）；进事务后再查一次并发 hash（避免两个导入线程同时写）。重试入口 `_retry_report_id` 可以更新原失败记录。
- 报告必须能找到对应 `L1 + pending` 的准入请求；找不到报两种不同错误（全无 L1 vs SN 不匹配）。
- 报告自动生成的报工是**草稿**（`approval_status=0`），仍需走「审核 → 过账」才会累加任务/工单数量。
- NG 时立刻 `quality_hold`：审批窗口期机台不可再准入；处置单由 `create_ng_disposition` 创建（若关联任务是返工任务，则只 hold，等过账时 `record_rework_ng_cycle` 开下一轮）。
- 标准事件：`next_aim_sequence` 分配序号 + `enqueue_aim_event` 写入 `iot_aim_event_outbox`，**同一事务**提交（防崩溃留下永久序号缺口）；随后 `dispatch_aim_event` 投递到 `device_event_ingest`（或 edge 模式写 `EdgeEventStore`）。

---

## 附：业务状态常数速查

| 实体 | 状态字段 | 取值 |
|---|---|---|
| 销售订单 `prod_sales_order` | status | 0 草稿 / 1 已确认 / 2 生产中 / 3 已完成 / 4 已取消 |
| 生产计划 `prod_plan` | status | 0 草稿 / 1 已发布 / 2 生产中 / 3 已完成 / 4 已取消 |
| 生产批次 `prod_batch` | status | 0 草稿 / 1 已排产 / 2 生产中 / 3 已完成 / 4 已取消 |
| 生产工单 `prod_workorder` | status | 0 草稿 / 1 已下达 / 2 生产中 / 3 已完工 / 4 已暂停 / 5 已关闭 / 6 已取消 |
| 任务 `prod_task` | status | 0 待执行 / 1 运行中 / 2 已暂停 / 3 已完成 |
| 报工 `prod_report` | approval_status | 0 已提交 / 1 已审核 / 2 已过账 / 3 已驳回 |
| 出入库单 `inv_inbound/outbound` | status | 0 草稿 / 1 已过账 |
| 采购单 `scm_purchase_order` | status | 0 草稿 / 1 已提交 / 2 已审核 / 3 部分到货 / 4 全部到货 / 5 已关闭 / 6 已驳回 / 7 已取消 |
| 质量处置单 `prod_quality_disposition` | status | pending_review 待审核 / approved 已批准返工 / task_started 返工任务已启动 / completed 已闭环 / rejected 已驳回 |
| SN 质量状态 `prod_serial.quality_status` | — | normal / quality_hold / rework / scrapped / concession |
| 机台请求 `iot_machine_request` | decision / report_status | L1 允许 / L3 拒绝；pending / received / not_required |
