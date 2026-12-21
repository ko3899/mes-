"""采购订单流程 API 回归测试（defect 6：/api/scm/purchase/* 六条新路由）。

覆盖：
- 未登录 / 无 scm:write 权限 → 401 / 403
- save → submit → review(通过) → close 完整链路
- 参数校验：缺明细、approved 非布尔、cancel/close 缺原因、分页参数非法
- 列表分页与关键词搜索
"""
import os
import sqlite3
import sys

import pytest


PROJECT_ROOT = os.path.dirname(os.path.dirname(__file__))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from utils import database  # noqa: E402


def _make_role_and_user(db, role_key, role_name, perms, username, password='x'):
    """插入角色与用户，返回 (role_id, user_id)。同名角色复用。"""
    existing = db.execute('SELECT id FROM sys_role WHERE role_key=?', (role_key,)).fetchone()
    role_id = existing['id'] if existing else db.execute(
        'INSERT INTO sys_role(role_name,role_key,description,menu_ids,status) '
        'VALUES(?,?,?,?,1)',
        (role_name, role_key, role_name, perms),
    ).lastrowid
    user_id = db.execute(
        'INSERT INTO sys_user(username,password,real_name,role_id,tenant_id,status) '
        'VALUES(?,?,?,?,1,1)',
        (username, password, username, role_id),
    ).lastrowid
    return role_id, user_id


def _make_references(db):
    """插入供应商与物料（均启用 status=1）。"""
    supplier_id = db.execute(
        "INSERT INTO base_supplier(supplier_name,code,status) "
        "VALUES('采购测试供应商','PO-SUP',1)"
    ).lastrowid
    product_id = db.execute(
        "INSERT INTO base_product(product_name,code,status) "
        "VALUES('采购测试物料','PO-P1',1)"
    ).lastrowid
    return supplier_id, product_id


@pytest.fixture()
def db(tmp_path, monkeypatch):
    path = tmp_path / 'purchase-order-api.db'
    monkeypatch.setattr(database, 'DB_PATH', str(path))
    database.init_db()
    database._init_extra_tables()
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    yield connection
    connection.close()


@pytest.fixture()
def references(db):
    """供应商与物料（均启用 status=1）。"""
    supplier_id, product_id = _make_references(db)
    db.commit()
    return {'supplier_id': supplier_id, 'product_id': product_id}


@pytest.fixture()
def order_payload(references):
    return {
        'supplier_id': references['supplier_id'],
        'expected_date': '2026-09-10',
        'currency': 'CNY',
        'remark': '采购流程回归测试',
        'items': [
            {'product_id': references['product_id'], 'ordered_qty': 10, 'unit_price': 12.5, 'tax_rate': 13},
        ],
    }


def _make_client(db_path, username):
    """构造已登录的测试客户端（基于真实用户 id）。"""
    connection = sqlite3.connect(db_path)
    user_id = connection.execute(
        'SELECT u.id FROM sys_user u JOIN sys_role r ON u.role_id=r.id '
        'WHERE u.username=?', (username,)
    ).fetchone()[0]
    connection.close()

    from app import create_app
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='purchase-order-http-test')
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['user_id'] = user_id
        sess['username'] = username
    return client


# ---------- 鉴权 ----------

def test_purchase_save_without_login_returns_401(db, order_payload):
    from app import create_app
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='x')
    response = app.test_client().post('/api/scm/purchase/save', json=order_payload)
    assert response.status_code == 401


def test_purchase_save_without_permission_returns_403(db, order_payload):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'qc',
        '质检员',
        '["quality:write"]',
        'qc_user',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'qc_user')
    response = client.post('/api/scm/purchase/save', json=order_payload)
    assert response.status_code == 403
    assert response.get_json()['code'] == 403


# ---------- 完整链路 ----------

def test_purchase_full_flow(db, order_payload):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:read","scm:write","scm:receipt"]',
        'po_user',
    )
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:read","scm:write","scm:receipt"]',
        'po_reviewer',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'po_user')
    reviewer_client = _make_client(db_path, 'po_reviewer')

    # save
    response = client.post('/api/scm/purchase/save', json=order_payload)
    assert response.status_code == 200
    body = response.get_json()
    assert body['code'] == 0
    order_id = body['data']['id']
    assert body['data']['items'] == 1

    # list 应能看到草稿
    response = client.get('/api/scm/purchase/order/list?page=1&size=10')
    assert response.status_code == 200
    body = response.get_json()
    assert body['code'] == 0
    assert any(row['id'] == order_id for row in body['data']['list'])

    # submit
    response = client.post('/api/scm/purchase/%d/submit' % order_id, json={})
    assert response.status_code == 200
    assert response.get_json()['code'] == 0

    # review 通过（审核人与提交人分离）
    response = reviewer_client.post('/api/scm/purchase/%d/review' % order_id,
                                    json={'approved': True})
    assert response.status_code == 200
    assert response.get_json()['code'] == 0

    # close（带原因）
    response = client.post('/api/scm/purchase/%d/close' % order_id,
                           json={'reason': '订单执行完毕'})
    assert response.status_code == 200
    assert response.get_json()['code'] == 0

    # 关闭后不可再关闭
    response = client.post('/api/scm/purchase/%d/close' % order_id,
                           json={'reason': '重复关闭'})
    assert response.status_code == 409


# ---------- 参数校验 ----------

def test_purchase_save_missing_items_returns_400(db, order_payload):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:write"]',
        'po_user',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'po_user')

    payload = dict(order_payload)
    payload['items'] = []
    response = client.post('/api/scm/purchase/save', json=payload)
    assert response.status_code == 400


def test_purchase_review_non_bool_approved_returns_400(db, order_payload):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:write"]',
        'po_user',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'po_user')

    response = client.post('/api/scm/purchase/save', json=order_payload)
    order_id = response.get_json()['data']['id']
    client.post('/api/scm/purchase/%d/submit' % order_id, json={})
    response = client.post('/api/scm/purchase/%d/review' % order_id,
                           json={'approved': 'yes'})
    assert response.status_code == 400


def test_purchase_cancel_without_reason_returns_400(db, order_payload):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:write"]',
        'po_user',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'po_user')

    response = client.post('/api/scm/purchase/save', json=order_payload)
    order_id = response.get_json()['data']['id']
    response = client.post('/api/scm/purchase/%d/cancel' % order_id, json={})
    assert response.status_code == 400


def test_purchase_close_without_reason_returns_400(db, order_payload):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:write"]',
        'po_user',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'po_user')

    response = client.post('/api/scm/purchase/save', json=order_payload)
    order_id = response.get_json()['data']['id']
    client.post('/api/scm/purchase/%d/submit' % order_id, json={})
    client.post('/api/scm/purchase/%d/review' % order_id, json={'approved': True})
    response = client.post('/api/scm/purchase/%d/close' % order_id, json={})
    assert response.status_code == 400


def test_purchase_order_list_bad_pagination_returns_400(db):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:write"]',
        'po_user',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'po_user')

    response = client.get('/api/scm/purchase/order/list?page=abc&size=10')
    assert response.status_code == 400


# ---------- 列表搜索 ----------

def test_purchase_order_list_keyword_search(db, order_payload):
    db_path = os.path.join(database.DB_PATH)
    _make_role_and_user(
        db,
        'purchaser',
        '采购员',
        '["scm:read","scm:write"]',
        'po_user',
    )
    db.commit()
    db.close()
    client = _make_client(db_path, 'po_user')

    client.post('/api/scm/purchase/save', json=order_payload)
    response = client.get('/api/scm/purchase/order/list?keyword=采购测试供应商')
    assert response.status_code == 200
    body = response.get_json()
    assert body['code'] == 0
    assert body['data']['total'] >= 1

    response = client.get('/api/scm/purchase/order/list?keyword=不存在供应商XYZ')
    assert response.status_code == 200
    assert response.get_json()['data']['total'] == 0
