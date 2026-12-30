# -*- coding: utf-8 -*-
"""P0-3 空态 + 演示种子数据：统计接口零分母不伪造 100%；演示数据一键初始化且幂等。"""
import os
import sqlite3
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'backend'))

from app import create_app  # noqa: E402
from utils import database  # noqa: E402


def _login_admin(client):
    with client.session_transaction() as sess:
        sess['user_id'] = 1
        sess['username'] = 'admin'


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', str(tmp_path / 't.db'))
    database.init_db()
    database._init_extra_tables()
    conn = sqlite3.connect(str(tmp_path / 't.db'))
    conn.execute(
        "INSERT OR IGNORE INTO sys_role(role_name,role_key,menu_ids,status) "
        "VALUES('系统管理员','admin','',1)"
    )
    role = conn.execute("SELECT id FROM sys_role WHERE role_key='admin'").fetchone()[0]
    conn.execute(
        "INSERT INTO sys_user(username,password,real_name,status,role_id) VALUES('adm','x','A',1,?)",
        (role,),
    )
    conn.commit()
    conn.close()
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='demo-seed-test')
    c = app.test_client()
    _login_admin(c)
    return c


def test_empty_oee_reports_no_data_not_fake_100(client):
    r = client.get('/api/analytics/oee')
    assert r.status_code == 200
    d = r.get_json()['data']
    assert d['has_data'] is False
    assert d['oee'] is None
    assert d['performance'] is None
    assert d['quality'] is None
    assert d['availability'] is None


def test_empty_yield_reports_no_data(client):
    d = client.get('/api/analytics/yield').get_json()['data']
    assert d['has_data'] is False
    assert d['overall_yield'] is None
    assert d['avg_yield'] is None


def test_empty_dashboard_charts_reports_no_data(client):
    d = client.get('/api/dashboard/charts').get_json()['data']
    assert d['has_data'] is False
    assert d['pass_rate'] is None
    assert d['eqp_rate'] is None


def test_empty_qm_statistics_reports_no_data(client):
    d = client.get('/api/qm/statistics').get_json()['data']
    assert d['has_data'] is False
    assert d['incoming_rate'] is None
    assert d['process_rate'] is None
    assert d['outgoing_rate'] is None


def test_empty_inventory_turnover_and_data_dashboard(client):
    turnover = client.get('/api/analytics/inventory-turnover').get_json()['data']
    assert turnover['turnover_rate'] is None
    dash = client.get('/api/analytics/data-dashboard').get_json()['data']
    assert dash['has_data'] is False
    assert dash['today']['yield_rate'] is None
    assert all(i['rate'] is None for i in dash['yield_trend'])


def test_demo_seed_creates_data_and_is_idempotent(client):
    r = client.post('/api/sys/demo-seed')
    assert r.status_code == 200
    body = r.get_json()
    assert body['code'] == 0
    created = body['data']['created']
    assert 'workorder' in created
    assert 'report' in created
    counts = body['data']['counts']
    assert counts['products'] >= 2
    assert counts['workorders'] >= 1
    assert counts['reports'] >= 1

    # 第二次执行：幂等，不再创建
    second = client.post('/api/sys/demo-seed').get_json()
    assert second['code'] == 0
    assert second['data']['created'] == []

    # 种子数据后统计接口有真实值
    oee = client.get('/api/analytics/oee').get_json()['data']
    assert oee['has_data'] is True
    assert oee['oee'] is not None
    dash = client.get('/api/dashboard/charts').get_json()['data']
    assert dash['has_data'] is True
    assert dash['pass_rate'] is not None


def test_demo_seed_status_endpoint(client):
    d = client.get('/api/sys/demo-seed/status').get_json()['data']
    for key in ('workshops', 'products', 'processes', 'routes', 'equipments', 'workorders', 'reports'):
        assert key in d
    client.post('/api/sys/demo-seed')
    d2 = client.get('/api/sys/demo-seed/status').get_json()['data']
    assert d2['workorders'] >= 1


def test_demo_seed_creates_ng_quality_disposition(client):
    """演示数据里应有一条待审核的 NG 质量处置单，让质量闭环/返工报废页有数据。"""
    body = client.post('/api/sys/demo-seed').get_json()
    assert 'ng_disposition' in body['data']['created']
    rework = client.get('/api/site/rework/list?size=10').get_json()['data']
    assert rework['total'] >= 1
    first = rework['list'][0]
    assert first['status'] == 'pending_review'
    assert first['disposition_no'] == 'DEMO-QD-001'
    assert first['sn'] == 'DEMO-SN-001'

def test_demo_seed_clear_removes_demo_data_and_reseed_works(client):
    """DELETE /api/sys/demo-seed 清理演示数据后，状态归零、可重新初始化。"""
    client.post('/api/sys/demo-seed')
    before = client.get('/api/sys/demo-seed/status').get_json()['data']
    assert before['workorders'] >= 1
    cleared = client.delete('/api/sys/demo-seed').get_json()
    assert cleared['code'] == 0
    assert cleared['data']['total'] > 0
    after = client.get('/api/sys/demo-seed/status').get_json()['data']
    assert after == {'equipments': 0, 'processes': 0, 'products': 0, 'reports': 0,
                     'routes': 0, 'workorders': 0, 'workshops': 0}
    reseed = client.post('/api/sys/demo-seed').get_json()
    assert 'ng_disposition' in reseed['data']['created']


def test_demo_seed_creates_maintenance_plan_for_check_page(client):
    """演示数据应含一条设备维护计划，让采集端「设备点检」页有数据可操作。"""
    body = client.post('/api/sys/demo-seed').get_json()
    assert 'maintenance_plan' in body['data']['created']
    plans = client.get('/api/eqp/maintenance/list?size=10').get_json()['data']
    assert plans['total'] >= 1
    plan = plans['list'][0]
    assert plan['plan_name'] == 'DEMO-日常点检'
    # 点检提交：合法结果 -> 200，next_date 推进
    r = client.post('/api/eqp/check/add', json={'plan_id': plan['id'], 'check_result': '正常'})
    assert r.status_code == 200, r.get_json()
