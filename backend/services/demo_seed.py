"""演示种子数据：一键初始化一组可演示的业务主数据与生产链路，让新用户第一次登录就有东西可看。

设计要点：
- **可选**：只由 `POST /api/sys/demo-seed`（或启动脚本）显式触发，不随正常启动自动写入；
- **幂等**：已存在同 code 的主数据或同编号的演示单据时跳过，可重复执行；
- **可辨认**：所有演示数据带 `DEMO-` 前缀的编码/单号，便于在正式数据前识别与清理；
- **覆盖核心链路**：车间 → 工序 → 产品（成品/原材料）→ BOM → 工艺路线 → 客户/供应商 → 设备 →
  销售订单（已确认）→ 生产计划 → 生产批次 → 工单（已下达）→ 任务 → 报工（已过账）→ 库存余额。

调用方需要已处于 `app_context` 内并传入 db 连接；本模块不处理提交（由调用方 commit）。
"""
from datetime import date, timedelta


DEMO_PREFIX = 'DEMO-'


def _row(db, sql, params=()):
    return db.execute(sql, params).fetchone()


def _id_of(db, table, code):
    row = _row(db, f'SELECT id FROM {table} WHERE code=?', (code,))
    return row['id'] if row else None


def _find_code(db, table, code):
    return _id_of(db, table, code)


def demo_counts(db):
    """当前演示数据统计（用于接口回显与前端展示）。"""
    like = DEMO_PREFIX + '%'

    def one(sql):
        try:
            row = db.execute(sql, (like,)).fetchone()
            return row[0] if row else 0
        except Exception:
            return 0

    return {
        'workshops': one("SELECT COUNT(*) FROM base_workshop WHERE code LIKE ?"),
        'products': one("SELECT COUNT(*) FROM base_product WHERE code LIKE ?"),
        'processes': one("SELECT COUNT(*) FROM base_process WHERE code LIKE ?"),
        'routes': one("SELECT COUNT(*) FROM base_process_route WHERE route_name LIKE ?"),
        'equipments': one("SELECT COUNT(*) FROM eqp_ledger WHERE code LIKE ?"),
        'workorders': one("SELECT COUNT(*) FROM prod_workorder WHERE order_no LIKE ?"),
        'reports': one("SELECT COUNT(*) FROM prod_report WHERE report_no LIKE ?"),
    }


def seed_demo_data(db, user_id=1):
    """生成演示数据。返回字典：{created: [...], skipped: [...]}。

    幂等：每一步先查是否已存在（按 DEMO- 编码 / 编号），存在即跳过。
    """
    created, skipped = [], []
    today = date.today()
    day = today.strftime('%Y-%m-%d')
    week_ago = (today - timedelta(days=7)).strftime('%Y-%m-%d')

    # ---------- 1. 车间 ----------
    ws_id = _find_code(db, 'base_workshop', 'DEMO-WS01')
    if not ws_id:
        ws_id = db.execute(
            "INSERT INTO base_workshop (workshop_name, code, description, status) "
            "VALUES ('演示装配车间', 'DEMO-WS01', '演示数据：装配车间', 1)"
        ).lastrowid
        created.append('workshop')
    else:
        skipped.append('workshop')

    # ---------- 2. 工序（带车间） ----------
    ws_proc = _row(db, 'SELECT id FROM base_workshop WHERE code=?', ('DEMO-WS01',))['id']
    proc_specs = [
        ('DEMO-P01', '演示-来料检验', 1),
        ('DEMO-P02', '演示-组装', 1),
        ('DEMO-P03', '演示-测试', 1),
        ('DEMO-P04', '演示-包装', 1),
    ]
    proc_ids = {}
    for code, name, _ws in proc_specs:
        pid = _find_code(db, 'base_process', code)
        if not pid:
            pid = db.execute(
                "INSERT INTO base_process (process_name, code, workshop_id, standard_time, sort_order, status) "
                "VALUES (?, ?, ?, ?, ?, 1)",
                (name, code, ws_proc, 10, len(proc_ids) + 1),
            ).lastrowid
            created.append('process:' + code)
        else:
            skipped.append('process:' + code)
        proc_ids[code] = pid

    # ---------- 3. 产品（成品 + 原材料） ----------
    fg_id = _find_code(db, 'base_product', 'DEMO-FG01')
    if not fg_id:
        fg_id = db.execute(
            "INSERT INTO base_product (product_name, code, specification, unit, product_type, description, status) "
            "VALUES ('演示成品-控制器', 'DEMO-FG01', 'V1.0', '台', '成品', '演示数据：成品', 1)"
        ).lastrowid
        created.append('product:fg')
    else:
        skipped.append('product:fg')
    rm_id = _find_code(db, 'base_product', 'DEMO-RM01')
    if not rm_id:
        rm_id = db.execute(
            "INSERT INTO base_product (product_name, code, specification, unit, product_type, description, status) "
            "VALUES ('演示原料-PCB板', 'DEMO-RM01', '100x80', '片', '原材料', '演示数据：原料', 1)"
        ).lastrowid
        created.append('product:rm')
    else:
        skipped.append('product:rm')

    # ---------- 4. BOM ----------
    bom = _row(db, "SELECT id FROM base_bom WHERE product_id=? AND material_id=?", (fg_id, rm_id))
    if not bom:
        db.execute(
            "INSERT INTO base_bom (product_id, material_id, quantity, unit, description) VALUES (?,?,?,?,?)",
            (fg_id, rm_id, 2, '片', '演示数据：单台用量 2 片'),
        )
        created.append('bom')
    else:
        skipped.append('bom')

    # ---------- 5. 工艺路线（含步骤） ----------
    route = _row(db, "SELECT id FROM base_process_route WHERE route_name=? AND product_id=?",
                 ('DEMO-ROUTE', fg_id))
    if not route:
        route_id = db.execute(
            "INSERT INTO base_process_route (product_id, route_name, workshop_id, version, status, description) "
            "VALUES (?,?,?,?,?,?)",
            (fg_id, 'DEMO-ROUTE', ws_proc, 1, 1, '演示数据：工艺路线'),
        ).lastrowid
        step_no = 0
        for code in ('DEMO-P01', 'DEMO-P02', 'DEMO-P03', 'DEMO-P04'):
            step_no += 1
            db.execute(
                "INSERT INTO base_process_route_detail (route_id, process_id, step_no, workshop_id, standard_time, is_inspection_point) "
                "VALUES (?,?,?,?,?,?)",
                (route_id, proc_ids[code], step_no, ws_proc, step_no * 10,
                 1 if code in ('DEMO-P01', 'DEMO-P03') else 0),
            )
        created.append('route')
    else:
        route_id = route['id']
        skipped.append('route')

    # ---------- 6. 客户 / 供应商 / 设备 ----------
    cust_id = _find_code(db, 'base_customer', 'DEMO-CUST01')
    if not cust_id:
        cust_id = db.execute(
            "INSERT INTO base_customer (customer_name, code, contact, phone, status) "
            "VALUES ('演示客户', 'DEMO-CUST01', '张工', '13800000001', 1)"
        ).lastrowid
        created.append('customer')
    else:
        skipped.append('customer')

    supp_id = _find_code(db, 'base_supplier', 'DEMO-SUP01')
    if not supp_id:
        supp_id = db.execute(
            "INSERT INTO base_supplier (supplier_name, code, contact, phone, status) "
            "VALUES ('演示供应商', 'DEMO-SUP01', '李工', '13800000002', 1)"
        ).lastrowid
        created.append('supplier')
    else:
        skipped.append('supplier')

    eqp_id = _find_code(db, 'eqp_ledger', 'DEMO-EQP01')
    if not eqp_id:
        eqp_id = db.execute(
            "INSERT INTO eqp_ledger (equipment_name, code, model, manufacturer, workshop_id, status) "
            "VALUES ('演示装配台', 'DEMO-EQP01', 'M-01', '演示厂商', ?, 1)",
            (ws_proc,),
        ).lastrowid
        created.append('equipment')
    else:
        skipped.append('equipment')

    # ---------- 7. 库存余额（演示原料 + 成品各一批） ----------
    for pid, qty, amount in ((rm_id, 500, 5000), (fg_id, 20, 2000)):
        bal = _row(db, 'SELECT id FROM inv_balance WHERE product_id=?', (pid,))
        if not bal:
            db.execute(
                "INSERT INTO inv_balance (product_id, quantity, amount) VALUES (?,?,?)",
                (pid, qty, amount),
            )
            created.append('inv_balance:' + str(pid))
        else:
            skipped.append('inv_balance:' + str(pid))

    # ---------- 8. 生产链路：销售订单 → 计划 → 批次 → 工单 → 任务 → 报工(已过账) ----------
    so_no = 'DEMO-SO-001'
    so = _row(db, 'SELECT id FROM prod_sales_order WHERE order_no=?', (so_no,))
    if so:
        skipped.append('sales_order')
        so_id = so['id']
        so_item = _row(db, 'SELECT id FROM prod_sales_order_item WHERE order_id=? ORDER BY id LIMIT 1', (so_id,))
        so_item_id = so_item['id'] if so_item else None
    else:
        so_id = db.execute(
            "INSERT INTO prod_sales_order (order_no, customer_id, customer, contact, phone, total_amount, delivery_date, status, remark, created_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (so_no, cust_id, '演示客户', '张工', '13800000001', 12000, (today + timedelta(days=20)).strftime('%Y-%m-%d'),
             1, '演示数据：销售订单', user_id),
        ).lastrowid
        so_item_id = db.execute(
            "INSERT INTO prod_sales_order_item (order_id, product_id, quantity, unit_price, amount, remark) "
            "VALUES (?,?,?,?,?,?)",
            (so_id, fg_id, 100, 120, 12000, '演示数据：成品明细'),
        ).lastrowid
        created.append('sales_order')

    plan_no = 'DEMO-PL-001'
    plan = _row(db, 'SELECT id FROM prod_plan WHERE plan_no=?', (plan_no,))
    if plan:
        skipped.append('plan')
        plan_id = plan['id']
        plan_item = _row(db, 'SELECT id FROM prod_plan_item WHERE plan_id=? ORDER BY id LIMIT 1', (plan_id,))
        plan_item_id = plan_item['id'] if plan_item else None
    else:
        plan_id = db.execute(
            "INSERT INTO prod_plan (plan_no, sales_order_id, plan_type, start_date, end_date, status, remark, created_by) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (plan_no, so_id, '月计划', week_ago, (today + timedelta(days=15)).strftime('%Y-%m-%d'),
             1, '演示数据：生产计划', user_id),
        ).lastrowid
        plan_item_id = db.execute(
            "INSERT INTO prod_plan_item (plan_id, sales_order_item_id, product_id, planned_qty, completed_qty, workshop_id, remark) "
            "VALUES (?,?,?,?,?,?,?)",
            (plan_id, so_item_id, fg_id, 100, 0, ws_proc, '演示数据：计划明细'),
        ).lastrowid
        created.append('plan')

    batch_no = 'DEMO-PB-001'
    batch = _row(db, 'SELECT id FROM prod_batch WHERE batch_no=?', (batch_no,))
    if batch:
        skipped.append('batch')
        batch_id = batch['id']
    else:
        batch_id = db.execute(
            "INSERT INTO prod_batch (batch_no, plan_id, plan_item_id, sales_order_id, product_id, workshop_id, planned_qty, status, remark, created_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (batch_no, plan_id, plan_item_id, so_id, fg_id, ws_proc, 100, 1, '演示数据：生产批次', user_id),
        ).lastrowid
        created.append('batch')

    wo_no = 'DEMO-WO-001'
    wo = _row(db, 'SELECT * FROM prod_workorder WHERE order_no=?', (wo_no,))
    if wo:
        skipped.append('workorder')
        wo_id = wo['id']
        wo_status = wo['status']
    else:
        wo_id = db.execute(
            "INSERT INTO prod_workorder (order_no, plan_id, plan_item_id, sales_order_id, production_batch_id, "
            "product_id, route_id, planned_qty, workshop_id, priority, status, start_date, end_date, remark, created_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (wo_no, plan_id, plan_item_id, so_id, batch_id, fg_id, route_id, 100, ws_proc, 1, 0,
             week_ago, (today + timedelta(days=10)).strftime('%Y-%m-%d'), '演示数据：工单', user_id),
        ).lastrowid
        wo_status = 0
        created.append('workorder')

    # 工单下达（幂等：已冻结路线则跳过）
    snap = _row(db, 'SELECT id FROM prod_workorder_route_snapshot WHERE workorder_id=?', (wo_id,))
    if not snap:
        # 直接在事务内复刻 release_workorder 的冻结逻辑（复用 service 更稳，但需要 workorder 草稿态）
        from services.production_flow import release_workorder
        try:
            release_workorder(db, wo_id, user_id, '演示数据：下达工单')
            created.append('workorder_release')
            wo_status = 1
        except Exception as exc:  # pragma: no cover - 演示数据尽力而为
            skipped.append('workorder_release:' + str(exc)[:60])
    else:
        skipped.append('workorder_release')

    # 生成任务
    from services.production_flow import generate_tasks, generate_material_requirements, post_report
    tasks = db.execute('SELECT id FROM prod_task WHERE workorder_id=?', (wo_id,)).fetchall()
    if not tasks:
        try:
            generate_tasks(db, wo_id, user_id)
            tasks = db.execute('SELECT id FROM prod_task WHERE workorder_id=?', (wo_id,)).fetchall()
            created.append('tasks')
        except Exception as exc:  # pragma: no cover
            skipped.append('tasks:' + str(exc)[:60])
    else:
        skipped.append('tasks')

    # 领料需求（可选，不影响演示）
    mreqs = db.execute('SELECT id FROM prod_material_req WHERE workorder_id=?', (wo_id,)).fetchall()
    if not mreqs:
        try:
            generate_material_requirements(db, wo_id, user_id)
            created.append('material_reqs')
        except Exception as exc:  # pragma: no cover
            skipped.append('material_reqs:' + str(exc)[:60])

    # 报工 + 过账（挑第一条任务，生成一条已过账的报工，让 KPI/良率有数据）
    task_rows = db.execute(
        'SELECT t.id, t.workorder_id, t.process_id, t.planned_qty, t.status, t.task_type '
        'FROM prod_task t WHERE t.workorder_id=? ORDER BY t.id', (wo_id,),
    ).fetchall()
    if task_rows:
        first = task_rows[0]
        rep = _row(db, 'SELECT id FROM prod_report WHERE workorder_id=? AND task_id=?',
                   (wo_id, first['id']))
        if rep:
            skipped.append('report')
        elif wo_status not in (1, 2):
            skipped.append('report:workorder-status')
        else:
            qty = float(first['planned_qty'] or 0)
            if qty > 0:
                # 只报一半，避免一次把任务做完（留点余量给演示）
                report_qty = max(1.0, round(qty / 2, 2))
                try:
                    report_no = 'DEMO-BR-001'
                    now = today.strftime('%Y-%m-%d %H:%M:%S')
                    rid = db.execute(
                        "INSERT INTO prod_report (report_no, task_id, workorder_id, process_id, user_id, "
                        "qualified_qty, defect_qty, report_time, remark, approval_status, posted_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (report_no, first['id'], first['workorder_id'], first['process_id'], user_id,
                         report_qty, 0, now, '演示数据：已过账报工', 1, now),
                    ).lastrowid
                    post_report(db, rid, user_id, '演示数据：过账')
                    created.append('report')
                except Exception as exc:  # pragma: no cover
                    skipped.append('report:' + str(exc)[:60])

    # ---------- 9. NG 质量处置单（让质量闭环 / 返工报废页有数据） ----------
    # 直接构造一条 pending_review 处置单 + 一个 SN（quality_hold），不依赖机台检测报告。
    # 选择第一条冻结路线步骤 + 第一条任务作为 source_task；已有同 SN 处置单则跳过。
    try:
        from services.quality_disposition import create_quality_disposition_tables
        create_quality_disposition_tables(db)
    except Exception:
        pass
    try:
        ng_sn = 'DEMO-SN-001'
        sn_row = _row(db, 'SELECT id FROM prod_serial WHERE serial_no=?', (ng_sn,))
        wo_row = _row(db, 'SELECT id FROM prod_workorder WHERE order_no=?', (wo_no,))
        step_row = _row(
            db,
            'SELECT s.id, s.process_name, s.process_id FROM prod_workorder_route_step s '
            'JOIN prod_workorder_route_snapshot h ON h.id=s.snapshot_id '
            'WHERE h.workorder_id=? ORDER BY s.step_no LIMIT 1', (wo_id,),
        ) if wo_id else None
        task_row = _row(db, 'SELECT id FROM prod_task WHERE workorder_id=? ORDER BY id LIMIT 1', (wo_id,)) if wo_id else None
        disp = _row(db, 'SELECT id FROM prod_quality_disposition WHERE sn=? OR disposition_no=?',
                    (ng_sn, 'DEMO-QD-001'))
        if disp:
            skipped.append('ng_disposition')
        elif wo_id and step_row and task_row:
            if not sn_row:
                sn_id = db.execute(
                    "INSERT INTO prod_serial (serial_no, product_id, workorder_id, status, quality_status) "
                    "VALUES (?,?,?,0,'quality_hold')",
                    (ng_sn, fg_id, wo_id),
                ).lastrowid
                created.append('serial:' + ng_sn)
            else:
                db.execute("UPDATE prod_serial SET quality_status='quality_hold' WHERE serial_no=?", (ng_sn,))
            db.execute(
                "INSERT INTO prod_quality_disposition (disposition_no, sn, workorder_id, source_task_id, "
                "route_step_id, action, status, cycle_no, reason) VALUES (?,?,?,?,?,?,?,?,?)",
                ('DEMO-QD-001', ng_sn, wo_id, task_row['id'], step_row['id'],
                 'pending', 'pending_review', 1, '演示数据：机台检测NG（待审核）'),
            )
            created.append('ng_disposition')
        else:
            skipped.append('ng_disposition:missing-chain')
    except Exception as exc:  # pragma: no cover
        skipped.append('ng_disposition:' + str(exc)[:60])

    # ---------- 10. 设备维护计划（让采集端「设备点检」有数据可操作） ----------
    try:
        eqp_row = _find_code(db, 'eqp_ledger', 'DEMO-EQP01')
        eqp_id = db.execute('SELECT id FROM eqp_ledger WHERE code=?', ('DEMO-EQP01',)).fetchone()
        if eqp_id:
            eqp_id = eqp_id['id']
        if eqp_id and not _row(db, 'SELECT id FROM eqp_maintenance_plan WHERE plan_name=?', ('DEMO-日常点检',)):
            db.execute(
                "INSERT INTO eqp_maintenance_plan (plan_name, equipment_id, check_items, frequency, next_date, status) "
                "VALUES (?,?,?,?,?,1)",
                ('DEMO-日常点检', eqp_id, '外观/紧固/润滑', '日', today.strftime('%Y-%m-%d')),
            )
            created.append('maintenance_plan')
        else:
            skipped.append('maintenance_plan')
    except Exception as exc:  # pragma: no cover
        skipped.append('maintenance_plan:' + str(exc)[:60])

    return {'created': created, 'skipped': skipped}

def clear_demo_data(db):
    """删除全部演示数据（DEMO- 前缀 / 演示编号）。返回删除计数。

    顺序遵守外键依赖：先删子表（报工/处置/SN/任务/工单快照/订单明细/计划明细/批次/需求），
    再删单据主表，最后删主数据（路线/工序/BOM/产品/车间/客户/供应商/设备/库存余额）。
    """
    like = DEMO_PREFIX + '%'
    removed = {}

    def delete(sql, *params):
        try:
            cur = db.execute(sql, params)
            return cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        except Exception:
            return 0

    # 1) 单据链（子 → 父）
    removed['prod_report'] = delete(
        "DELETE FROM prod_report WHERE report_no LIKE ? OR workorder_id IN "
        "(SELECT id FROM prod_workorder WHERE order_no LIKE ?)", like, like)
    removed['prod_quality_disposition'] = delete(
        "DELETE FROM prod_quality_disposition WHERE disposition_no LIKE ? OR sn LIKE ?", like, like)
    removed['prod_serial'] = delete(
        "DELETE FROM prod_serial WHERE serial_no LIKE ?", like)
    removed['prod_material_req'] = delete(
        "DELETE FROM prod_material_req WHERE req_no LIKE ? OR workorder_id IN "
        "(SELECT id FROM prod_workorder WHERE order_no LIKE ?)", like, like)
    removed['prod_task'] = delete(
        "DELETE FROM prod_task WHERE task_no LIKE ? OR workorder_id IN "
        "(SELECT id FROM prod_workorder WHERE order_no LIKE ?)", like, like)
    removed['prod_workorder_bom_snapshot'] = delete(
        "DELETE FROM prod_workorder_bom_snapshot WHERE workorder_id IN "
        "(SELECT id FROM prod_workorder WHERE order_no LIKE ?)", like)
    removed['prod_workorder_route_step'] = delete(
        "DELETE FROM prod_workorder_route_step WHERE snapshot_id IN "
        "(SELECT id FROM prod_workorder_route_snapshot WHERE workorder_id IN "
        "(SELECT id FROM prod_workorder WHERE order_no LIKE ?))", like)
    removed['prod_workorder_route_snapshot'] = delete(
        "DELETE FROM prod_workorder_route_snapshot WHERE workorder_id IN "
        "(SELECT id FROM prod_workorder WHERE order_no LIKE ?)", like)
    removed['prod_workorder'] = delete("DELETE FROM prod_workorder WHERE order_no LIKE ?", like)
    removed['prod_batch'] = delete("DELETE FROM prod_batch WHERE batch_no LIKE ?", like)
    removed['prod_plan_item'] = delete(
        "DELETE FROM prod_plan_item WHERE plan_id IN (SELECT id FROM prod_plan WHERE plan_no LIKE ?)", like)
    removed['prod_plan'] = delete("DELETE FROM prod_plan WHERE plan_no LIKE ?", like)
    removed['prod_sales_order_item'] = delete(
        "DELETE FROM prod_sales_order_item WHERE order_id IN "
        "(SELECT id FROM prod_sales_order WHERE order_no LIKE ?)", like)
    removed['prod_sales_order'] = delete("DELETE FROM prod_sales_order WHERE order_no LIKE ?", like)

    # 2) 库存
    removed['inv_balance'] = delete(
        "DELETE FROM inv_balance WHERE product_id IN (SELECT id FROM base_product WHERE code LIKE ?)", like)
    removed['inv_transaction'] = delete(
        "DELETE FROM inv_transaction WHERE product_id IN (SELECT id FROM base_product WHERE code LIKE ?)", like)

    # 3) 主数据（外键子表先删）
    removed['base_bom'] = delete(
        "DELETE FROM base_bom WHERE product_id IN (SELECT id FROM base_product WHERE code LIKE ?) "
        "OR material_id IN (SELECT id FROM base_product WHERE code LIKE ?)", like, like)
    removed['base_process_route_detail'] = delete(
        "DELETE FROM base_process_route_detail WHERE route_id IN "
        "(SELECT id FROM base_process_route WHERE route_name LIKE ?)", like)
    removed['base_process_route'] = delete("DELETE FROM base_process_route WHERE route_name LIKE ?", like)
    removed['base_process'] = delete("DELETE FROM base_process WHERE code LIKE ?", like)
    removed['base_product'] = delete("DELETE FROM base_product WHERE code LIKE ?", like)
    removed['base_workshop'] = delete("DELETE FROM base_workshop WHERE code LIKE ?", like)
    removed['base_customer'] = delete("DELETE FROM base_customer WHERE code LIKE ?", like)
    removed['base_supplier'] = delete("DELETE FROM base_supplier WHERE code LIKE ?", like)
    removed['eqp_check_workorder'] = delete(
        "DELETE FROM eqp_check_workorder WHERE plan_id IN "
        "(SELECT id FROM eqp_maintenance_plan WHERE plan_name LIKE ?)", like)
    removed['eqp_maintenance_plan'] = delete(
        "DELETE FROM eqp_maintenance_plan WHERE plan_name LIKE ?", like)
    removed['eqp_ledger'] = delete("DELETE FROM eqp_ledger WHERE code LIKE ?", like)
    return removed

