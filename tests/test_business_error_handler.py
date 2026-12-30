# -*- coding: utf-8 -*-
"""验证 services 层 BusinessError 被全局 errorhandler 正确映射为业务状态码（而非 500）。"""
import os
import sys
import sqlite3

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'backend'))

from app import create_app
from services.production_flow import BusinessError as ProdBusinessError
from services.procurement_flow import BusinessError as PurchBusinessError
from utils import database


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', str(tmp_path / 't.db'))
    database.init_db()
    database._init_extra_tables()
    conn = sqlite3.connect(str(tmp_path / 't.db'))
    conn.execute(
        "INSERT OR IGNORE INTO sys_role(role_name,role_key,menu_ids,status) "
        "VALUES('超级管理员','admin','',1)"
    )
    role = conn.execute("SELECT id FROM sys_role WHERE role_key='admin'").fetchone()[0]
    conn.execute(
        "INSERT INTO sys_user(username,password,real_name,status,role_id) VALUES('adm','x','A',1,?)",
        (role,),
    )
    conn.commit()
    conn.close()
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='be-test')

    @app.route('/api/_test/biz-error/production')
    def _prod_err():
        raise ProdBusinessError('任务不存在或未关联冻结路线', 404)

    @app.route('/api/_test/biz-error/procurement')
    def _purch_err():
        raise PurchBusinessError('采购单状态不允许此操作', 409)

    return app.test_client()


def test_production_business_error_maps_to_404(client):
    r = client.get('/api/_test/biz-error/production')
    assert r.status_code == 404
    body = r.get_json()
    assert body['code'] == 404
    assert '任务不存在' in body['message']


def test_procurement_business_error_maps_to_409(client):
    r = client.get('/api/_test/biz-error/procurement')
    assert r.status_code == 409
    body = r.get_json()
    assert body['code'] == 409
    assert '采购单状态' in body['message']


def test_business_error_exposes_category_and_hint(client):
    @client.application.route('/api/_test/biz-error/structured')
    def _structured():
        raise ProdBusinessError('工单产品没有BOM，不能下达', 400,
                                details={'product_id': 7},
                                category='missing_master',
                                hint='请联系管理员在 基础数据→物料清单 中维护该产品的BOM')
    r = client.get('/api/_test/biz-error/structured')
    assert r.status_code == 400
    body = r.get_json()
    assert body['category'] == 'missing_master'
    assert body['hint'] == '请联系管理员在 基础数据→物料清单 中维护该产品的BOM'
    assert body['details'] == {'product_id': 7}
    assert body['message'] == '工单产品没有BOM，不能下达'


def test_business_error_defaults_to_validation(client):
    r = client.get('/api/_test/biz-error/production')
    body = r.get_json()
    assert body['category'] == 'validation'
    assert body['hint'] is None
    assert body['details'] is None


def test_critical_messages_are_classified_missing_master():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    src = (root / 'backend/services/production_flow.py').read_text(encoding='utf-8')
    for message in ('工单必须补全车间和工艺路线后才能下达',
                    '工单工艺路线与产品或车间不匹配',
                    '工艺路线没有可执行步骤',
                    '路线步骤存在未分配车间的工序',
                    '工单产品没有BOM，不能下达'):
        assert f"category='missing_master'" in src.split(message, 1)[0].rsplit('BusinessError(', 1)[-1] or \
               f"category='missing_master'" in src[src.find(message) - 200:src.find(message) + 200]
    assert "category='state_conflict'" in src[src.find('工单尚未冻结工艺路线') - 200:src.find('工单尚未冻结工艺路线') + 200]
    assert "category='quantity'" in src[src.find('库存不足') - 300:src.find('库存不足') + 200]


def test_oversized_integer_input_returns_400_not_500(client):
    """超大整数 id 等输入（SQLite INTEGER 溢出）按参数不合法处理（400），不应 500。"""
    with client.session_transaction() as session:
        session['user_id'] = 1
        session['username'] = 'adm'
    response = client.post('/api/base/process/delete', json={'id': 999999999999999999999})
    assert response.status_code == 400, response.get_json()
    body = response.get_json()
    assert body.get('code') == 400
    response2 = client.post('/api/prod/task/update', json={'id': 999999999999999999999, 'status': 1})
    assert response2.status_code == 400, response2.get_json()
