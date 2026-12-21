"""2026-09-07 Bug 排查报告修复项的回归测试。

覆盖:
- P1-2 删除报工重算时不得把已取消/暂停的工单拉回草稿
- P2-9 过账超报校验必须把缺陷数计入占用（与报工创建口径一致）
- P2-10 已取消/暂停的工单禁止再报工过账（与机台路径口径一致）
"""
import os
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(__file__))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from utils import database  # noqa: E402
from services.production_flow import (  # noqa: E402
    BusinessError,
    generate_tasks,
    post_report,
    release_workorder,
)

from blueprints.production import _recalculate_task_and_workorder  # noqa: E402


@pytest.fixture()
def db(tmp_path, monkeypatch):
    path = tmp_path / 'regression.db'
    monkeypatch.setattr(database, 'DB_PATH', str(path))
    database.init_db()
    database._init_extra_tables()
    connection = sqlite3_connect(path)
    yield connection
    connection.close()


def sqlite3_connect(path):
    import sqlite3
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    return connection


def seed_flow(db):
    workshop_id = db.execute(
        "INSERT INTO base_workshop(workshop_name,code) VALUES('装配车间','WS-R')"
    ).lastrowid
    product_id = db.execute(
        "INSERT INTO base_product(product_name,code,unit) VALUES('回归成品','FG-R','件')"
    ).lastrowid
    process_id = db.execute(
        'INSERT INTO base_process(process_name,code,workshop_id) VALUES(?,?,?)',
        ('回归工序', 'PROC-R', workshop_id),
    ).lastrowid
    route_id = db.execute(
        '''INSERT INTO base_process_route(product_id,route_name,workshop_id,version)
           VALUES(?,?,?,?)''', (product_id, '回归路线', workshop_id, 2)
    ).lastrowid
    db.execute(
        '''INSERT INTO base_process_route_detail
           (route_id,process_id,step_no,workshop_id,standard_time)
           VALUES(?,?,?,?,?)''',
        (route_id, process_id, 1, workshop_id, 10),
    )
    material_id = db.execute(
        "INSERT INTO base_product(product_name,code,unit,product_type) VALUES('回归物料','RM-R','个','原材料')"
    ).lastrowid
    db.execute(
        '''INSERT INTO base_bom(product_id,material_id,quantity,unit,description)
           VALUES(?,?,?,?,?)''', (product_id, material_id, 2, '个', '回归测试')
    )
    plan_id = db.execute(
        "INSERT INTO prod_plan(plan_no,status,remark) VALUES('PLAN-R',1,'回归测试')"
    ).lastrowid
    plan_item_id = db.execute(
        '''INSERT INTO prod_plan_item(plan_id,product_id,planned_qty,workshop_id,remark)
           VALUES(?,?,?,?,?)''', (plan_id, product_id, 100, workshop_id, '回归测试')
    ).lastrowid
    workorder_id = db.execute(
        '''INSERT INTO prod_workorder
           (order_no,plan_id,plan_item_id,product_id,route_id,planned_qty,workshop_id,status,remark)
           VALUES(?,?,?,?,?,?,?,?,?)''',
        ('WO-REGRESS', plan_id, plan_item_id, product_id, route_id, 10,
         workshop_id, 0, '回归测试'),
    ).lastrowid
    db.commit()
    return {'workorder_id': workorder_id, 'process_id': process_id}


def _prepared_running(db):
    """冻结路线并生成任务，返回 (ids, task_id)。"""
    ids = seed_flow(db)
    release_workorder(db, ids['workorder_id'], 1)
    tasks = generate_tasks(db, ids['workorder_id'], 1)
    return ids, tasks[0]['id']


def _insert_report(db, task, qualified, defect, approval_status):
    return db.execute(
        '''INSERT INTO prod_report
           (report_no,task_id,workorder_id,process_id,user_id,qualified_qty,
            defect_qty,approval_status,remark)
           VALUES(?,?,?,?,?,?,?,?,?)''',
        (f'BR-REGRESS-{qualified}-{defect}-{approval_status}', task['id'],
         task['workorder_id'], task['process_id'], 1, qualified, defect,
         approval_status, '回归测试'),
    ).lastrowid


def test_recalc_never_resurrects_cancelled_workorder(db):
    ids, task_id = _prepared_running(db)
    task = db.execute('SELECT * FROM prod_task WHERE id=?', (task_id,)).fetchone()
    _insert_report(db, task, 6, 0, 2)
    db.execute('UPDATE prod_workorder SET status=6 WHERE id=?', (ids['workorder_id'],))
    db.commit()

    _recalculate_task_and_workorder(db, task_id, ids['workorder_id'])

    status = db.execute(
        'SELECT status,completed_qty FROM prod_workorder WHERE id=?',
        (ids['workorder_id'],),
    ).fetchone()
    assert status['status'] == 6
    assert float(status['completed_qty']) == 6.0


def test_recalc_keeps_paused_workorder_paused(db):
    ids, task_id = _prepared_running(db)
    task = db.execute('SELECT * FROM prod_task WHERE id=?', (task_id,)).fetchone()
    _insert_report(db, task, 4, 1, 2)
    db.execute('UPDATE prod_workorder SET status=4 WHERE id=?', (ids['workorder_id'],))
    db.commit()

    _recalculate_task_and_workorder(db, task_id, ids['workorder_id'])

    status = db.execute(
        'SELECT status FROM prod_workorder WHERE id=?', (ids['workorder_id'],)
    ).fetchone()
    assert status['status'] == 4


def test_post_report_counts_defect_against_planned_qty(db):
    ids, task_id = _prepared_running(db)
    task = db.execute('SELECT * FROM prod_task WHERE id=?', (task_id,)).fetchone()
    # 计划 10：合格 5 + 缺陷 6 = 11 > 10，创建口径会拒绝，过账口径同样必须拒绝
    report_id = _insert_report(db, task, 5, 6, 1)
    db.commit()
    with pytest.raises(BusinessError, match='报工数量超过任务剩余数量'):
        post_report(db, report_id, 1)


def test_post_report_rejects_cancelled_workorder(db):
    ids, task_id = _prepared_running(db)
    task = db.execute('SELECT * FROM prod_task WHERE id=?', (task_id,)).fetchone()
    report_id = _insert_report(db, task, 5, 0, 1)
    db.execute('UPDATE prod_workorder SET status=6 WHERE id=?', (ids['workorder_id'],))
    db.commit()
    with pytest.raises(BusinessError, match='工单不在生产中'):
        post_report(db, report_id, 1)


def test_post_report_allows_normal_flow(db):
    ids, task_id = _prepared_running(db)
    task = db.execute('SELECT * FROM prod_task WHERE id=?', (task_id,)).fetchone()
    report_id = _insert_report(db, task, 10, 0, 1)
    db.commit()
    posted = post_report(db, report_id, 1)
    assert posted['approval_status'] == 2
    row = db.execute('SELECT status,completed_qty FROM prod_task WHERE id=?', (task_id,)).fetchone()
    assert row['status'] == 3
    assert float(row['completed_qty']) == 10.0
