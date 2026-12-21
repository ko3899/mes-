# MES工厂管家 · 工程图纸（系统架构图 + 数据流图）

> 生成依据：以仓库当前代码为准，事实来源包括 `backend/app.py`、`backend/blueprints/*.py`、`backend/services/*.py`、`backend/device_platform/*`、`backend/edge_gateway/*`、`admin/static/js/menu.js`、`admin/index.html`、`docs/前端页面功能规约.md`、`docs/device-platform-foundation.md`。
> 图中所有路径与文件均为仓库内真实存在项。Mermaid 语法可直接在 GitHub / VS Code（Markdown Preview Mermaid Support）/ Obsidian 渲染。
> 版本：仓库 `version.json` = `1.1.0`（build 20260619）。

---

## 图 1 · 系统总架构图

```mermaid
flowchart TB
    subgraph Users["用户与现场"]
        U1["PC 浏览器<br/>管理后台 /admin"]
        U2["移动采集终端<br/>/ 扫码·报工·离线队列"]
        U3["生产看板<br/>/kanban"]
        M1["现场机台<br/>老 AIM V1 / 新 AIM V2 TCP"]
        M2["海康读码器<br/>TCP"]
        M3["边缘网关 / CSV 目录<br/>MQTT·HTTPS·文件"]
    end

    subgraph Front["前端（纯静态，无构建工具）"]
        A["admin/<br/>index.html + static/js/<br/>ui_utils·api·modal·menu·crud·app + pages/*.js"]
        F["frontend/<br/>index.html + static/js/<br/>api·core·scanner·offline_queue·pages·app"]
        K["frontend/kanban.html<br/>kanban.js"]
    end
    CSS["静态样式<br/>admin/static/css/style.css<br/>frontend/static/css/*.css"]

    subgraph Server["Flask 主服务 backend/app.py :: create_app()（端口 8080）"]
        RE["全局中间件<br/>session cookie(Httponly/SameSite)<br/>flask-limiter 限流 2000/天·600/小时<br/>统一错误协议 BusinessError → JSON"]
        subgraph Blueprints["Blueprints 层（55 个蓝图）"]
            B1["auth / system / sys_ext / tenant / backup / security / update / notification / table_order"]
            B2["base_data / supplier / customer / barcode / document"]
            B3["production / prod_ext / process_ctrl / schedule / aps / stage / site"]
            B4["quality / qm_ext / qm_plus / fmea / eqp_schedule / ai"]
            B5["inventory / warehouse / scm / sop_warehouse / receiving"]
            B6["equipment / eqp_plus / tool"]
            B7["machine_iot / iot / device_platform"]
            B8["erp / erp_deep / hr / five_s / svc / cost / util / analytics / dashboard / kanban / report / search / trace_ext / flow / plan_control"]
        end
        subgraph Services["services/ 领域服务（事务化，SAVEPOINT）"]
            S1["production_flow<br/>销售→计划→批次→工单→任务→报工"]
            S2["quality_disposition<br/>SN 级质量处置闭环"]
            S3["procurement_flow<br/>采购订单状态机"]
            S4["machine_access<br/>准入判定 + 检测报告导入"]
            S5["aim_event_bridge / device_event_ingest<br/>device_event_processor / device_commands / mqtt_event_consumer"]
            S6["receiving_service / plan_control_service / samsung_qr"]
        end
        subgraph Utils["utils/ 基础设施"]
            X1["database.py<br/>SQLite(WAL) · 可切 PostgreSQL"]
            X2["helpers.py<br/>login_required·admin_required<br/>permission_required·_REFERENCE_GUARDS"]
            X3["table_order / db_errors / rate_limiter / json_logger / pdf_generator / health_checks"]
        end
        RT["MachineCommunicationRuntime（伴随主进程）<br/>MachineGatewayManager · MachineCsvCollector · AIM 事件派发线程"]
    end

    subgraph Ext["独立进程 / 边缘"]
        EG["edge_gateway_service.py<br/>backend/edge_gateway/<br/>EdgeEventStore 持久箱 + DeliveryPump + HMAC HTTPS / MQTT QoS1 mTLS"]
        MQ["mqtt_event_consumer_service.py<br/>订阅 mes/v1/+/+/+/events/+ → 幂等接收 → ACK"]
    end

    DB[("SQLite database/mes.db（WAL）<br/>~157 张表，备选 PostgreSQL mes_postgresql.sql")]
    FS[("数据目录<br/>database/ · backups/ · machine_archive/")]

    U1 --> A
    U2 --> F
    U3 --> K
    A -->|"/api/* fetch + Cookie Session"| RE
    F -->|"/api/* fetch + 离线队列重放"| RE
    K -->|"轮询快照"| RE
    M1 -->|"TCP Socket"| RT
    M2 -->|"TCP 连接"| RT
    M3 -->|"CSV 目录轮询 / device-platform API"| RT
    RT --> Services
    RE --> Blueprints --> Services
    Blueprints --> Utils
    Services --> X1
    Services --> X3
    X1 --> DB
    X2 --> DB
    RT --> DB
    RT --> FS
    S4 --> S2
    S5 --> X1
    EG -->|"HTTPS HMAC / MQTT"| B7
    MQ -->|"/api/device-platform/gateway-events"| B7
    EG --> FS
    B8 --> X1
```

**图 1 说明**

- 前端通过 `/admin`（PC 管理后台）与 `/`（移动采集终端）由 Flask 的静态路由直接托管；`admin/index.html` 按固定顺序加载 24 个 JS 脚本，没有打包/构建步骤。
- 后端入口 `create_app()` 完成：注册 55 个 Blueprint、静态路由、健康检查、Excel 导入导出 `TABLE_CONFIG`、全局错误处理、限流与 session 安全配置。
- `start_app.py` 在启动 Flask 前调用 `init_db()` + `_init_extra_tables()` + `_create_indexes()`，并拉起 `MachineCommunicationRuntime`。

---

## 图 2 · 后端分层与调用关系

```mermaid
flowchart LR
    subgraph L1["路由层（blueprints/）"]
        direction TB
        R1["auth / system / sys_ext / tenant / backup / security / update / notification / table_order"]
        R2["base_data / supplier / customer / barcode / document"]
        R3["production / prod_ext / process_ctrl / site / stage / schedule / aps"]
        R4["quality / qm_ext / qm_plus / fmea"]
        R5["inventory / warehouse / scm / sop_warehouse / receiving"]
        R6["equipment / eqp_plus / tool / eqp_schedule"]
        R7["machine_iot / iot / device_platform"]
        R8["analytics / dashboard / kanban / report / search / trace_ext / flow / util / hr / five_s / svc / cost / erp / erp_deep / ai / update / plan_control"]
    end

    subgraph L2["领域服务层（services/）"]
        S1["production_flow.py<br/>_atomic SAVEPOINT · _TRANSITIONS"]
        S2["quality_disposition.py<br/>create_ng_disposition / approve / start / apply_posted"]
        S3["procurement_flow.py<br/>save/submit/review/cancel/close"]
        S4["machine_access.py<br/>evaluate_access / import_inspection_report"]
        S5["aim_event_bridge.py → device_event_ingest.py → device_event_processor.py"]
        S6["device_commands.py / machine_protocol.py / gateway_auth.py"]
        S7["mqtt_event_consumer.py / receiving_service.py / plan_control_service.py / samsung_qr.py"]
    end

    subgraph L3["基础设施层（utils/ + device_platform/ + edge_gateway/）"]
        U1["utils/database.py get_db / init_db / _init_extra_tables"]
        U2["utils/helpers.py 装饰器与引用保护"]
        U3["utils/db_errors.py IntegrityError 映射"]
        U4["utils/rate_limiter.py"]
        U5["utils/table_order.py 白名单排序"]
        U6["utils/json_logger / health_checks / pdf_generator"]
        D1["device_platform/contracts.py<br/>DeviceEvent 标准契约"]
        E1["edge_gateway/<br/>config·event_store·delivery·http_transport·mqtt_transport·plugins"]
    end

    L4[("database/mes.db")]

    L1 --> L2
    L1 --> L3
    S1 --> U1
    S2 --> U1
    S3 --> U1
    S4 --> U1
    S5 --> U1
    S5 --> D1
    S6 --> U1
    S7 --> U1
    E1 --> D1
    U1 --> L4
    U2 --> U1
```

**图 2 说明**

- 路由层多数走通用 `crud_*` 模式（`app.py` 的导入导出、`blueprints` 内通用 CRUD），核心链路（生产、库存过账、质量处置、机台准入）显式调用 `services/` 下的事务化领域服务。
- `services/` 统一通过 `utils.database.get_db()` 取连接，写操作使用 `SAVEPOINT`（`_atomic`）保证一致性，冲突通过 `utils.db_errors.INTEGRITY_ERRORS` 映射为 409/JSON。
- `device_platform/contracts.py` 是设备事件的标准契约；`edge_gateway/` 是独立边缘进程（自带 SQLite 事件箱，不触碰主业务库）。

---

## 图 3 · 前端结构图

```mermaid
flowchart TB
    subgraph Admin["PC 管理后台 admin/"]
        H["index.html<br/>登录区 #loginPage / 应用壳 #appPage<br/>侧栏 #sideBar · 内容 #pageContent · 弹窗 #modal"]
        JS1["ui_utils.js<br/>enableTableSorting · manualOrderRegistry · MESUI"]
        JS2["api.js · modal.js · notification.js"]
        JS3["menu.js MENUS（10 组菜单）+ goPage(key)"]
        JS4["crud.js 通用增删改查"]
        JS5["app.js<br/>会话恢复 · 路由 renderPage · 主题 · 批量 · MutationObserver 注入上移下移"]
        PAGES["pages/*.js（21 个）<br/>home·business·more·more2·more3·flow_spc·extensions·prod_ext·qm_ext·analytics·sys_ext·final1·final2·final3·query·stage·process_ctrl·warehouse_schedule·production_chain·machine_iot·plan_control"]
    end

    subgraph Collector["移动采集终端 frontend/"]
        C1["index.html + static/js/app.js"]
        C2["api.js · pages.js · scanner.js"]
        C3["core.js MESCollector<br/>createApiClient · createCollectorApi · createScanner"]
        C4["offline_queue.js 离线队列<br/>排队→网络恢复→重放"]
        C5["kanban.html + kanban.js + kanban.css"]
    end

    MENUS["MENUS 页面键<br/>base/* · prod/* · process/* · qm/* · inv/*<br/>eqp/* · warehouse/* · query/* · analytics/*<br/>report/* · hr/* · 5s/* · svc/* · flow/* · sched/*<br/>sys/* · doc/* · stage/* · site/* · trace/*"]
    API["/api/* 后端接口"]

    Admin --> JS5
    JS3 --> MENUS
    MENUS --> PAGES
    JS5 --> JS2 --> API
    PAGES --> JS2
    PAGES --> JS4
    JS4 --> API
    PAGES --> JS1
    Collector --> C3
    C1 --> C2 --> API
    C1 --> C4
    C5 --> API
```

**图 3 说明**

- 管理后台菜单由 `admin/static/js/menu.js` 的 `MENUS` 数组驱动，共 10 个一级分组（基础数据、生产管理、制程现场、质量管理、库存仓储、设备管理、数据分析、组织协同、系统管理 + 3 个 `home:true` 首页）。每个菜单项 `k` 即页面键，由 `renderPage(key)` 路由到 `pages/*.js` 中对应的渲染函数。
- 列表页通用能力（新增/编辑/删除/列排序/手动排序）由 `crud.js` + `ui_utils.js` + `app.js` 注入；手动排序必须双端白名单同步：`backend/utils/table_order.py::ORDERABLE_TABLES` 与 `admin/static/js/ui_utils.js::manualOrderRegistry`。
- 采集端 `frontend/static/js/app.js` 通过 `window.MESCollector`（`core.js`）构造 API 客户端与扫码器，并接入 `offline_queue.js` 做弱网离线重放。

---

## 图 4 · 数据模型（核心表 ER）

```mermaid
erDiagram
    PROD_SALES_ORDER ||--o{ PROD_PLAN : "plan.sales_order_id"
    PROD_PLAN ||--o{ PROD_PLAN_ITEM : "明细"
    PROD_PLAN_ITEM ||--o{ PROD_BATCH : "plan_item_id"
    PROD_BATCH ||--o{ PROD_WORKORDER : "batch_id"
    PROD_WORKORDER ||--o{ PROD_WORKORDER_ROUTE_SNAPSHOT : "下达冻结"
    PROD_WORKORDER_ROUTE_SNAPSHOT ||--o{ PROD_WORKORDER_ROUTE_STEP : "route_step"
    PROD_WORKORDER ||--o{ PROD_WORKORDER_BOM_SNAPSHOT : "bom_snapshot"
    PROD_WORKORDER ||--o{ PROD_TASK : "workorder_id"
    PROD_TASK ||--o{ PROD_REPORT : "task_id"
    PROD_WORKORDER_ROUTE_STEP ||--o{ PROD_TASK : "route_step_id"
    PROD_TASK ||--o{ PROD_TRANSFER : "from/to_route_step"
    PROD_WORKORDER ||--o{ PROD_SERIAL : "serial_no"
    PROD_SERIAL ||--o{ PROD_STATION_RECORD : "sn"
    PROD_SERIAL ||--o{ PROD_QUALITY_DISPOSITION : "sn"
    PROD_QUALITY_DISPOSITION ||--o{ PROD_TASK : "rework_task_id"
    PROD_QUALITY_DISPOSITION ||--o{ PROD_STATION_RECORD : "quality_disposition_id"
    PROD_WORKORDER ||--o{ PROD_MATERIAL_REQ : "领料需求"
    PROD_REPORT }o--|| INV_BALANCE : "过账影响(产品维度)"
    INV_INBOUND ||--o{ INV_INBOUND_ITEM : "明细"
    INV_OUTBOUND ||--o{ INV_OUTBOUND_ITEM : "明细"
    INV_BALANCE ||--o{ INV_TRANSACTION : "余额流水"
    INV_TRANSACTION ||--o{ INV_TRANSACTION_LOG : "事务日志"
    INV_ARRIVAL_NOTICE ||--o{ INV_ARRIVAL_NOTICE_ITEM : "明细(写入口已停用)"
    SCM_PURCHASE_ORDER ||--o{ SCM_PURCHASE_ORDER_ITEM : "明细"
    QM_INCOMING_INSPECTION ||--o{ QM_INCOMING_INSPECTION_ITEM : "明细"
    IOT_MACHINE_ENDPOINT ||--o{ IOT_MACHINE_SESSION : "会话"
    IOT_MACHINE_SESSION ||--o{ IOT_MACHINE_REQUEST : "请求/判定"
    IOT_MACHINE_REQUEST ||--o{ IOT_INSPECTION_REPORT : "report_status"
    IOT_INSPECTION_REPORT ||--o{ IOT_INSPECTION_VALUE : "检验值"
    IOT_INSPECTION_REPORT ||--o{ PROD_REPORT : "prod_report_id"
    IOT_AIM_EVENT_OUTBOX }o--|| IOT_DEVICE_EVENT : "标准事件"
    SYS_USER ||--o{ SYS_BUSINESS_STATUS_LOG : "operator_id"
    SYS_NUMBERING ||--o{ PROD_WORKORDER : "单号生成"
```

**图 4 说明**

- 生产主链：`prod_sales_order → prod_plan → prod_batch → prod_workorder → prod_workorder_route_snapshot/route_step → prod_task → prod_report`；工单下达时冻结 `route_snapshot`、`route_step`、`bom_snapshot`。
- 质量闭环：`prod_serial.quality_status`（normal / quality_hold / rework / scrapped / concession）与 `prod_quality_disposition`、返工任务 `prod_task(task_type='rework')`、`prod_station_record` 关联。
- 机台链路：`iot_machine_endpoint → iot_machine_session → iot_machine_request（decision L1/L3）→ iot_inspection_report → prod_report / prod_station_record / prod_quality_disposition`，事件经 `iot_aim_event_outbox` 进入 `iot_device_event` 标准事件。
- 表命名规律：`sys_` 系统 / `base_` 基础主数据 / `prod_` 生产 / `inv_` 库存 / `qm_` 质量 / `eqp_` 设备 / `sched_` 排班 / `tool_` 工具 / `scm_` 供应链 / `iot_` 机台与设备 / `flow_` 审批 / `hr_` 人事 / `svc_` 售后 / `util_` 能源环境 / 其余单表（`spc_data`、`prod_andon`、`prod_cost` 等）。

---

## 图 5 · 核心数据流：生产主链（销售订单 → 工单 → 报工过账）

```mermaid
sequenceDiagram
    autonumber
    actor 计划员 as 计划员（管理后台）
    participant API as Flask /api/prod/*
    participant SVC as services/production_flow.py
    participant DB as SQLite mes.db
    actor 现场 as 现场（采集端/管理后台）
    actor 审核 as 审核员

    计划员->>API: POST /api/prod/sales/save
    API->>SVC: save_sales_order
    SVC->>DB: 写 prod_sales_order(+item) 校验客户/数量/金额
    计划员->>API: POST /api/prod/plan/save
    API->>SVC: save_plan 校验关联"已确认"销售订单、数量≤剩余
    计划员->>API: POST /api/prod/batch/save
    API->>SVC: save_batch 数量≤计划明细剩余
    计划员->>API: POST /api/prod/workorder/save
    API->>SVC: save_workorder 路线须与产品/车间匹配
    计划员->>API: POST /api/prod/workorder/<id>/release
    API->>SVC: release_workorder 冻结路线快照 + BOM 快照
    SVC->>DB: prod_workorder_route_snapshot/route_step + bom_snapshot
    计划员->>API: POST /api/prod/workorder/<id>/generate-tasks
    API->>SVC: generate_tasks 每个冻结工序生成一条 prod_task
    SVC->>DB: prod_task + prod_material_req（BOM 快照逐行）
    现场->>API: POST /api/prod/material/<id>/request|issue|receive|return
    API->>SVC: 发料扣减 inv_balance、写 inv_transaction；退料回补
    现场->>API: POST /api/prod/report/add（采集端离线队列亦可）
    API->>SVC: save_report 生成 prod_report approval_status=0
    审核->>API: POST /api/prod/report/<id>/approve
    API->>SVC: 0→1 已审核
    审核->>API: POST /api/prod/report/<id>/post
    API->>SVC: post_report 1→2 已过账
    SVC->>DB: 累加 prod_task/prod_workorder completed_qty / defect_qty
    现场->>API: POST /api/prod/transfer（相邻工序、数量≤上工序合格-已转移）
```

**图 5 说明**

- 数量强校验贯穿四层：销售 → 计划 → 批次 → 工单，每层累计不得超过上层剩余。
- 报工状态机：`0 已提交 → 1 已审核 → 2 已过账`，另有 `3 已驳回`；**只有已过账报工影响任务/工单数量**。
- 任务完成判定：`completed_qty >= planned_qty` 才置 `status=3`（完成）；不良数不代替合格产出。
- 工序转移仅允许冻结路线中相邻工序（`step_no` 差 1）。

---

## 图 6 · 核心数据流：AIM 机台过站准入 + 检测报告导入 + NG 质量闭环

```mermaid
flowchart TB
    subgraph 现场["现场层"]
        T1["老 AIM 机台（V1：报文=SN）"]
        T2["新 AIM 机台（V2：REQ|2|设备|工站|穴位|请求号|时间戳|[nonce]|SN|HMAC）"]
        T3["CSV 检测文件<br/>2D Barcode, Date, Time, OK(1), NG(0)"]
    end

    subgraph 准入["准入判定（services/machine_access.evaluate_access）"]
        P1["machine_protocol.parse_request<br/>V1 纯 SN / V2 HMAC 校验"]
        P2["逐级校验<br/>端点启用·设备启用·SN 存在·质量状态<br/>工单状态∈{1,2}·产品匹配·路线已冻结<br/>当前应执行工序 == 端点 process_id<br/>任务存在且状态=1·V2 模板配置<br/>nonce 防重放 + dedupe_key 幂等"]
        P3["L1 允许（附模板）<br/>写 iot_machine_request(decision=L1, report_status=pending)"]
        P4["L3 拒绝（附 reason_code）"]
    end

    subgraph 导入["检测报告导入（import_inspection_report）"]
        I1["归档 machine_archive/YYYY/MM/DD<br/>file_hash 防重 + 表头校验"]
        I2["写 iot_inspection_report + iot_inspection_value"]
        I3["生成草稿报工 prod_report(approval_status=0)"]
        I4["写 prod_station_record<br/>PASS 过站 / FAIL 检测不良"]
    end

    subgraph 质量["NG 质量处置闭环（quality_disposition）"]
        Q1["create_ng_disposition<br/>pending_review + SN quality_hold"]
        Q2{"审批 action"}
        Q3["rework：草稿返工任务 prod_task(task_type='rework')<br/>SN→quality_rework"]
        Q4["scrap：SN→quality_scrapped 永久阻断"]
        Q5["concession：让步接收记录 + SN→quality_concession"]
        Q6["返工报工过账 apply_posted_rework_result<br/>OK→补回合格数 SN→normal 处置单 completed<br/>NG→record_rework_ng_cycle 下一轮 cycle_no+1"]
    end

    EV["iot_aim_event_outbox<br/>→ aim_event_bridge → 标准事件<br/>→ 常驻派发线程 / device-platform"]
    SOCK["machine_socket_server.py<br/>每 endpoint 独立子进程监听 TCP"]
    CSV["machine_csv_collector.py<br/>轮询 CSV 目录，失败进 _failed"]

    T1 --> SOCK
    T2 --> SOCK
    SOCK --> P1 --> P2
    P2 -->|通过| P3
    P2 -->|拒绝| P4
    T3 --> CSV --> I1 --> I2 --> I3
    I2 --> I4
    I4 -->|NG| Q1
    Q1 --> Q2
    Q2 --> Q3
    Q2 --> Q4
    Q2 --> Q5
    Q3 --> Q6
    I2 --> EV
    P3 --> EV
```

**图 6 说明**

- 准入是执行链路的“闸门”：`iot_machine_request.decision` 取 `L1`（允许）/`L3`（拒绝，带 `reason_code`）；`report_status` 取 `pending → received / not_required`。
- 检测报告导入是报工与质量处置的自动化来源：OK 生成待审核报工 + PASS 过站；NG 生成待审核报工 + 质量处置单 + SN 冻结（`quality_hold`）。
- 质量处置唯一性约束：`(sn, route_step_id)` 上部分唯一索引，同一 SN 同一工序只允许一个未完成处置单；状态推进使用条件 UPDATE 保证幂等。
- `aim_event_bridge.py` 将旧 AIM 检测报告映射为标准设备事件（`device_platform/contracts.py` 的 `DeviceEvent`）写入事件箱，由运行时派发线程推送；跨网络接入走边缘网关。

---

## 图 7 · 设备接入与边缘网关数据流

```mermaid
flowchart LR
    subgraph 设备侧["设备 / 边缘侧"]
        G1["edge_gateway_service.py<br/>backed by backend/edge_gateway/<br/>EdgeEventStore（本地 SQLite 事件箱）"]
        G2["DeliveryPump.run_once<br/>pending(limit=100) → 传输 → ack / fail"]
        G3["HttpEventTransport<br/>HMAC 鉴权 HTTPS"]
        G4["MqttEventTransport<br/>QoS1 + mTLS"]
        G5["PluginRegistry / PluginWorker<br/>设备插件构造标准事件"]
        G6["mqtt_event_consumer_service.py<br/>订阅 mes/v1/+/+/+/events/+"]
    end
    subgraph 平台侧["MES 主服务"]
        C1["POST /api/device-platform/events<br/>（登录会话，仅本机开发验证）"]
        C2["POST /api/device-platform/gateway-events<br/>（网关鉴权）"]
        C3["services/device_event_ingest.py<br/>event_id 幂等 · 序列号游标 · 缺号/冲突隔离"]
        C4["iot_device_event（processing_status=pending）"]
        C5["services/device_event_processor.py<br/>应用业务效果（quality.completed 等）<br/>幂等 effect 表"]
        C6["services/device_commands.py<br/>命令队列 queued→leased→acknowledged"]
        C7["POST /api/device-platform/commands<br/>gateway-commands/claim · ack"]
    end

    G5 -->|"store.append 成功后才向设备 ACK"| G1
    G1 --> G2
    G2 -->|"接收成功/重复成功才 ack"| G3
    G2 --> G4
    G2 -->|"网络/超时/错误 fail 继续重传"| G1
    G3 -->|"HMAC 网关鉴权"| C2
    G4 -->|"MQTT QoS1"| G6
    G6 -->|"解析 → 幂等接收 → ACK 到 acks"| C3
    C2 --> C3
    C1 --> C3
    C3 --> C4 --> C5
    C6 --> C7
    C7 -->|"下发"| G2
```

**图 7 说明**

- 边缘网关使用独立数据库（不得指向主库 `database/mes.db`），发送顺序：设备插件构造 `DeviceEvent` → `store.append` 提交 → `store.pending` → 中央接收成功/重复成功后 `store.ack`；网络/超时/中央错误 `store.fail` 保留重传。
- 标准事件契约在 `backend/device_platform/contracts.py`：`event_id`、`customer_code`、`factory_code`、`gateway_code`、`device_code`、`event_type`、`occurred_at`（必须带时区）、`sequence`（正整数）、`correlation_id`、`payload`（JSON 对象）。
- 中央接收侧：`device_event_ingest` 负责幂等与序列号断点续传/冲突隔离，`device_event_processor` 负责业务效果应用，二者职责分离。
- 当前 `POST /api/device-platform/events` 依赖登录会话，仅用于本机开发验证；正式跨网络接入必须走网关鉴权接口（`gateway-events`）与 MQTT/mTLS 或 HMAC HTTPS。

---

## 图 8 · 认证、权限与统一错误处理

```mermaid
flowchart TB
    R["HTTP 请求 /api/*"] --> MW["Flask 前置<br/>session cookie（HttpOnly·SameSite=Lax，生产 Secure）<br/>flask-limiter（2000/天·600/小时）或 SimpleRateLimiter"]
    MW --> AUTH{"装饰器"}
    AUTH -->|"login_required"| L1["_load_session_user 实时查库<br/>用户不存在/停用 → 清会话 401/403"]
    AUTH -->|"admin_required"| L2["校验 role_key=admin 且角色启用<br/>session username 与库一致"]
    AUTH -->|"permission_required(*perms)"| L3["管理员短路放行<br/>普通用户读 sys_role.menu_ids<br/>与 ACTION_PERMISSION_CATALOG 求交集<br/>含遗留读权限别名"]
    L1 --> H["业务 handler"]
    L2 --> H
    L3 --> H
    H -->|"抛出 BusinessError(status,details,category,hint)"| E1["全局 errorhandler<br/>→ {code, category, message, hint, details}"]
    H -->|"HTTPException / ValueError / TypeError / KeyError"| E2["统一 JSON 4xx/400"]
    H -->|"INTEGRITY_ERRORS"| E3["统一 409 数据冲突"]
    H -->|"未捕获异常"| E4["日志记录 → 500 服务器内部错误 JSON"]
    H --> OK["200 {code:0, data, message}"]
```

**图 8 说明**

- 认证采用 Cookie Session，`_load_session_user()` 每次请求实时查库（防 session 过期/停用用户逃逸）；`admin_required` 还会校验角色启用与 session username 一致（防篡改）。
- 权限双轨：动作权限目录 `ACTION_PERMISSION_CATALOG`（`/api/sys/permissions/catalog`）与菜单级 `perms`（如 `base:product:list`）并存，`permission_required` 内置遗留读权限别名兼容旧菜单权限。
- 全局错误协议：`services/` 抛出的 `BusinessError` 按自身 `status` 返回，避免“任务不存在”等业务 404 变成 500；所有 `/api/*` 路径的异常一律返回 JSON，不泄漏 HTML 错误页。

---

## 附：图纸索引与关键文件对照

| 图纸 | 主题 | 关键源码 |
|---|---|---|
| 图 1 | 系统总架构 | `backend/app.py` `create_app()`、`start_app.py`、`backend/blueprints/*` |
| 图 2 | 后端分层与调用 | `backend/services/*.py`、`backend/utils/*.py`、`backend/device_platform/contracts.py`、`backend/edge_gateway/*` |
| 图 3 | 前端结构 | `admin/index.html`、`admin/static/js/menu.js`、`admin/static/js/app.js`、`admin/static/js/ui_utils.js`、`frontend/static/js/core.js` |
| 图 4 | 数据模型 ER | `backend/utils/database.py`（建表）、`database/mes_postgresql.sql` |
| 图 5 | 生产主链数据流 | `backend/services/production_flow.py`、`backend/blueprints/production.py`、`prod_ext.py` |
| 图 6 | 机台准入与 NG 闭环 | `backend/services/machine_access.py`、`quality_disposition.py`、`machine_socket_server.py`、`machine_csv_collector.py` |
| 图 7 | 边缘网关与设备事件 | `backend/edge_gateway/*`、`backend/services/device_event_ingest.py`、`device_event_processor.py`、`device_commands.py`、`mqtt_event_consumer.py` |
| 图 8 | 认证权限与错误处理 | `backend/utils/helpers.py`、`backend/app.py` 错误处理区、`backend/blueprints/sys_ext.py` |

> 配套文字版背景见 `docs/MES工厂管家_业务逻辑梳理.md`（状态机、权限目录、表分组、设备接入边界），前端防回归规约见 `docs/前端页面功能规约.md`。
