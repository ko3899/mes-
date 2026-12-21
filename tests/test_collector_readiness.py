# -*- coding: utf-8 -*-
"""扫码就绪预检：缺车间/路线/工序/BOM/未下达/未生成任务时给出缺失清单。"""
import os
import sys
import sqlite3

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'backend'))

from utils import database
from conftest import db  # noqa: F401 -- 使用共享 db fixture


def _seed_workorder(conn, order_no='WO-T', route_id=None, workshop_id=None, status=0):
    cur = conn.execute(
        'INSERT INTO prod_workorder(order_no, product_id, route_id, planned_qty, workshop_id, status) '
        'VALUES(?,?,?,?,?,?)',
        (order_no, 1, route_id, 100, workshop_id, status),
    )
    return cur.lastrowid


def _seed_base(conn):
    conn.execute("INSERT INTO base_workshop(workshop_name, code) VALUES('车间A','WS-A')")
    conn.execute("INSERT INTO base_process(process_name, code, workshop_id) VALUES('冲压','P1',1)")
    conn.execute("INSERT INTO base_product(product_name, code) VALUES('产品X','PRD-X')")
    conn.execute("INSERT INTO base_process_route(product_id, route_name, status) VALUES(1,'路线1',1)")
    conn.execute("INSERT INTO base_process_route_detail(route_id, process_id, step_no) VALUES(1,1,1)")
    conn.execute("INSERT INTO base_bom(product_id, material_id, quantity) VALUES(1,1,1)")
    conn.commit()


def test_readiness_reports_missing_workshop_and_route(db):
    _seed_base(db)
    wid = _seed_workorder(db, route_id=None, workshop_id=None, status=0)
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert r['ok'] is False
    items = [m['item'] for m in r['missing']]
    assert '车间/工艺路线' in items


def test_readiness_reports_missing_steps_when_route_has_no_process(db):
    _seed_base(db)
    # 清空路线步骤 -> 工序未录入
    db.execute('DELETE FROM base_process_route_detail')
    db.commit()
    wid = _seed_workorder(db, route_id=1, workshop_id=1, status=0)
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert any(m['item'] == '工序' for m in r['missing'])


def test_readiness_reports_missing_bom(db):
    _seed_base(db)
    db.execute('DELETE FROM base_bom')
    db.commit()
    wid = _seed_workorder(db, route_id=1, workshop_id=1, status=0)
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert any(m['item'] == 'BOM' for m in r['missing'])


def test_readiness_ok_when_ready_and_released(db):
    _seed_base(db)
    wid = _seed_workorder(db, route_id=1, workshop_id=1, status=1)
    db.execute(
        "INSERT INTO prod_task(task_no, workorder_id, process_id, planned_qty, status) "
        "VALUES('TK-1', ?, 1, 100, 0)", (wid,),
    )
    db.commit()
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert r['ok'] is True
    assert r['missing'] == []