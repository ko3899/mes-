import os
import sqlite3
import sys

import pytest


PROJECT_ROOT = os.path.dirname(os.path.dirname(__file__))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from utils import database  # noqa: E402
from app import create_app  # noqa: E402


@pytest.fixture()
def material_client(tmp_path, monkeypatch):
    path = tmp_path / 'material-flow.db'
    monkeypatch.setattr(database, 'DB_PATH', str(path))
    database.init_db()
    database._init_extra_tables()
    db = sqlite3.connect(path)
    product = db.execute("INSERT INTO base_product(product_name,code) VALUES('领料成品','MAT-FG')").lastrowid
    material = db.execute("INSERT INTO base_product(product_name,code) VALUES('领料物料','MAT-RM')").lastrowid
    workorder = db.execute(
        "INSERT INTO prod_workorder(order_no,product_id,planned_qty,status,remark) VALUES('MAT-WO',?,10,1,'生产业务链测试')",
        (product,),
    ).lastrowid
    snapshot = db.execute(
        '''INSERT INTO prod_workorder_bom_snapshot
           (workorder_id,material_id,material_name,quantity_per_unit,required_qty,unit)
           VALUES(?,?,?,1,10,'个')''', (workorder, material, '领料物料')
    ).lastrowid
    request_id = db.execute(
        '''INSERT INTO prod_material_req
           (req_no,workorder_id,bom_snapshot_id,product_id,quantity,required_qty,status,remark)
           VALUES('MAT-REQ',?,?,?,?,10,0,'生产业务链测试')''',
        (workorder, snapshot, material, 10),
    ).lastrowid
    db.execute('INSERT INTO inv_balance(product_id,quantity) VALUES(?,6)', (material,))
    db.commit()
    db.close()
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='material-flow-test')
    client = app.test_client()
    with client.session_transaction() as session:
        session['user_id'] = 1
        session['username'] = 'admin'
    client.ids = {'material': material, 'workorder': workorder, 'request': request_id}
    return client


def stock_of(material_id):
    db = sqlite3.connect(database.DB_PATH)
    value = db.execute('SELECT quantity FROM inv_balance WHERE product_id=?', (material_id,)).fetchone()[0]
    db.close()
    return value


def test_material_issue_is_atomic_and_rejects_short_stock(material_client):
    request_id = material_client.ids['request']
    requested = material_client.post(f'/api/prod/material/{request_id}/request', json={'quantity': 10})
    assert requested.status_code == 200
    response = material_client.post(f'/api/prod/material/{request_id}/issue', json={
        'quantity': 10, 'warehouse_id': 1, 'batch_no': 'RM-BATCH-TEST',
    })
    assert response.status_code == 409
    assert response.get_json()['data']['shortage_qty'] == 4
    assert stock_of(material_client.ids['material']) == 6


def test_issue_receive_and_return_update_stock_once(material_client):
    request_id = material_client.ids['request']
    material_client.post(f'/api/prod/material/{request_id}/request', json={'quantity': 6})
    issued = material_client.post(f'/api/prod/material/{request_id}/issue', json={
        'quantity': 6, 'warehouse_id': 1, 'batch_no': 'RM-BATCH-TEST',
    })
    assert issued.status_code == 200
    assert stock_of(material_client.ids['material']) == 0
    assert material_client.post(f'/api/prod/material/{request_id}/receive', json={'quantity': 6}).status_code == 200
    returned = material_client.post(f'/api/prod/material/{request_id}/return', json={'quantity': 2})
    assert returned.status_code == 200
    assert stock_of(material_client.ids['material']) == 2
    db = sqlite3.connect(database.DB_PATH)
    row = db.execute('SELECT trans_type,quantity FROM inv_transaction ORDER BY id DESC LIMIT 1').fetchone()
    totals = db.execute('SELECT issued_qty,received_qty,returned_qty FROM prod_material_req WHERE id=?', (request_id,)).fetchone()
    db.close()
    assert row == ('生产退料', 2)
    assert totals == (6, 6, 2)


def test_material_action_rejects_unrelated_user(material_client):
    """业务逻辑：非管理岗位、非该工单任务执行人不能操作领料单（403）。"""
    from init_business_roles import init_business_roles
    init_business_roles(database.DB_PATH)
    db = sqlite3.connect(database.DB_PATH)
    role = db.execute("SELECT id FROM sys_role WHERE role_key='operator'").fetchone()
    uid = db.execute(
        "INSERT INTO sys_user(username,password,real_name,status,role_id) VALUES('mat_out','x','外人',1,?)",
        (role[0],),
    ).lastrowid
    db.commit(); db.close()

    with material_client.session_transaction() as session:
        session['user_id'] = uid
        session['username'] = 'mat_out'
    request_id = material_client.ids['request']
    r = material_client.post(f'/api/prod/material/{request_id}/request', json={'quantity': 1})
    assert r.status_code == 403, r.get_json()
    assert '领料单' in (r.get_json().get('message') or '')


def test_operator_can_request_but_cannot_issue_material(material_client):
    """职责分离：操作员（该工单任务执行人）可以申请领料，但不能自己发料（403）。"""
    from init_business_roles import init_business_roles
    init_business_roles(database.DB_PATH)
    db = sqlite3.connect(database.DB_PATH)
    role = db.execute("SELECT id FROM sys_role WHERE role_key='operator'").fetchone()
    uid = db.execute(
        "INSERT INTO sys_user(username,password,real_name,status,role_id) VALUES('mat_op','x','操作员',1,?)",
        (role[0],),
    ).lastrowid
    db.execute(
        "INSERT INTO prod_task(task_no,workorder_id,process_id,planned_qty,status,assigned_to) "
        "VALUES('MAT-TASK-1',?,1,10,1,?)", (material_client.ids['workorder'], uid),
    )
    db.commit(); db.close()

    with material_client.session_transaction() as session:
        session['user_id'] = uid
        session['username'] = 'mat_op'
    request_id = material_client.ids['request']
    r = material_client.post(f'/api/prod/material/{request_id}/request', json={'quantity': 2})
    assert r.status_code == 200, r.get_json()
    issued = material_client.post(f'/api/prod/material/{request_id}/issue', json={
        'quantity': 2, 'warehouse_id': 1, 'batch_no': 'MAT-BATCH-X',
    })
    assert issued.status_code == 403, issued.get_json()
    msg = issued.get_json().get('message') or ''
    assert ('发料' in msg) or ('权限' in msg)


def test_warehouse_keeper_can_issue_material(material_client):
    """仓管员具备 prod:material:issue 后可以发料（200）；操作员不能。"""
    from init_business_roles import init_business_roles
    init_business_roles(database.DB_PATH)
    db = sqlite3.connect(database.DB_PATH)
    role = db.execute("SELECT id FROM sys_role WHERE role_key='warehouse_keeper'").fetchone()
    uid = db.execute(
        "INSERT INTO sys_user(username,password,real_name,status,role_id) VALUES('mat_wh','x','仓管员',1,?)",
        (role[0],),
    ).lastrowid
    db.commit(); db.close()

    request_id = material_client.ids['request']
    with material_client.session_transaction() as session:
        session['user_id'] = uid
        session['username'] = 'mat_wh'
    # 仓管先看领料需求列表（prod:extension:read）
    lst = material_client.get('/api/prod/material/list?size=10')
    assert lst.status_code == 200, lst.get_json()
    issued = material_client.post(f'/api/prod/material/{request_id}/issue', json={
        'quantity': 6, 'warehouse_id': 1, 'batch_no': 'MAT-BATCH-WH',
    })
    assert issued.status_code == 200, issued.get_json()
