"""机台类型（AIM检测机台/镭雕机台）端点配置与准入回归测试。

覆盖 2026-09-09 需求：
- 端点支持 machine_type（aim/laser），非法值拒绝
- 镭雕机台 V2 只要求加工（镭雕）模板；AIM 检测机台仍要求双模板
- 工序2（等级检测工序）校验存在性并随列表带出名称
- laser 端点缺少检测模板时 V2 准入正常放行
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
from app import create_app  # noqa: E402
from services.machine_access import evaluate_access  # noqa: E402
from services.machine_protocol import MachineRequest  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    path = tmp_path / 'machine-type.db'
    monkeypatch.setattr(database, 'DB_PATH', str(path))
    monkeypatch.setenv('MES_MACHINE_ARCHIVE_DIR', str(tmp_path / 'archive'))
    database.init_db()
    database._init_extra_tables()
    db = sqlite3.connect(path)
    equipment = db.execute("INSERT INTO eqp_ledger(equipment_name,code,status) VALUES('镭雕测试机','LASER001',1)").lastrowid
    process = db.execute("INSERT INTO base_process(process_name,code,status) VALUES('镭雕工序','P-LASER',1)").lastrowid
    grade_process = db.execute("INSERT INTO base_process(process_name,code,status) VALUES('等级检测','P-GRADE',1)").lastrowid
    product = db.execute("INSERT INTO base_product(product_name,code,unit) VALUES('测试产品','PD001','个')").lastrowid
    workorder = db.execute("INSERT INTO prod_workorder(order_no,product_id,planned_qty,status) VALUES('WO001',?,5,1)", (product,)).lastrowid
    snapshot = db.execute("INSERT INTO prod_workorder_route_snapshot(workorder_id,route_name,product_id,workshop_id) VALUES(?,'测试路线',?,1)", (workorder, product)).lastrowid
    step = db.execute("INSERT INTO prod_workorder_route_step(snapshot_id,process_id,process_name,workshop_id,step_no) VALUES(?,?,'镭雕工序',1,1)", (snapshot, process)).lastrowid
    db.execute("INSERT INTO prod_task(task_no,workorder_id,process_id,route_step_id,planned_qty,status) VALUES('TK001',?,?,?,?,1)", (workorder, process, step, 5)).lastrowid
    db.execute("INSERT INTO prod_serial(serial_no,product_id,workorder_id,status) VALUES('SN001',?,?,0)", (product, workorder))
    db.commit()
    db.close()
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='machine-type-test')
    test_client = app.test_client()
    with test_client.session_transaction() as session:
        session['user_id'] = 1
        session['username'] = 'admin'
    test_client.ids = {'equipment': equipment, 'process': process, 'grade_process': grade_process}
    return test_client


def save_endpoint(client, **overrides):
    body = {'equipment_id': client.ids['equipment'], 'protocol_version': 2,
            'bind_ip': '127.0.0.1', 'listen_port': 2004, 'station_code': 'ST01',
            'allowed_remote_ip': '127.0.0.1',
            'process_id': client.ids['process'], 'cavity_code': 'C1',
            'encoding': 'utf-8', 'timeout_ms': 1000, 'heartbeat_seconds': 30,
            'enabled': 1, 'shared_secret': 'test-secret',
            'laser_template': 'LASER-T1', 'inspection_template': 'CCD-T1'}
    body.update(overrides)
    return client.post('/api/iot/machine/endpoints/save', json=body)


def _endpoint_row(endpoint_id):
    db = sqlite3.connect(database.DB_PATH)
    db.row_factory = sqlite3.Row
    row = dict(db.execute(
        '''SELECT e.*,q.code AS device_code,q.status AS equipment_status
           FROM iot_machine_endpoint e JOIN eqp_ledger q ON q.id=e.equipment_id
           WHERE e.id=?''', (endpoint_id,)).fetchone())
    db.close()
    return row


def test_default_machine_type_is_aim(client):
    saved = save_endpoint(client)
    assert saved.status_code == 200
    listing = client.get('/api/iot/machine/endpoints').get_json()['data']['list']
    assert listing[0]['machine_type'] == 'aim'


def test_laser_v2_requires_only_laser_template(client):
    saved = save_endpoint(client, machine_type='laser', inspection_template=None)
    assert saved.status_code == 200
    endpoint_id = saved.get_json()['data']['id']
    assert saved.get_json()['data']['machine_type'] == 'laser'
    # 启停往返：镭雕端点无需检测模板即可再次启用
    off = client.post(f'/api/iot/machine/endpoints/{endpoint_id}/toggle', json={'enabled': 0})
    assert off.get_json()['data']['enabled'] == 0
    on = client.post(f'/api/iot/machine/endpoints/{endpoint_id}/toggle', json={'enabled': 1})
    assert on.get_json()['data']['enabled'] == 1


def test_aim_v2_still_requires_inspection_template(client):
    response = save_endpoint(client, machine_type='aim', inspection_template=None)
    assert response.status_code == 400
    assert '检测模板' in response.get_json()['message']


def test_invalid_machine_type_rejected(client):
    response = save_endpoint(client, machine_type='cnc')
    assert response.status_code == 400
    assert '机台类型' in response.get_json()['message']


def test_grade_process_validated_and_listed(client):
    missing = save_endpoint(client, machine_type='laser', grade_process_id=99999)
    assert missing.status_code == 400
    saved = save_endpoint(client, machine_type='laser', grade_process_id=client.ids['grade_process'])
    assert saved.status_code == 200
    listing = client.get('/api/iot/machine/endpoints').get_json()['data']['list']
    assert listing[0]['grade_process_name'] == '等级检测'


def test_laser_v2_access_allows_missing_inspection_template(client):
    saved = save_endpoint(client, machine_type='laser', inspection_template=None)
    endpoint = _endpoint_row(saved.get_json()['data']['id'])
    db = sqlite3.connect(database.DB_PATH)
    db.row_factory = sqlite3.Row
    decision = evaluate_access(db, endpoint, MachineRequest(2, 'LASER001', 'ST01', 'C1', 'R1', 'SN001'))
    assert decision.decision == 'L1'
    db.close()


def test_aim_v2_access_still_rejects_missing_inspection_template(client):
    saved = save_endpoint(client)  # aim，双模板齐全
    endpoint_id = saved.get_json()['data']['id']
    db = sqlite3.connect(database.DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute('UPDATE iot_machine_endpoint SET inspection_template=NULL WHERE id=?', (endpoint_id,))
    db.commit()
    endpoint = dict(db.execute(
        '''SELECT e.*,q.code AS device_code,q.status AS equipment_status
           FROM iot_machine_endpoint e JOIN eqp_ledger q ON q.id=e.equipment_id
           WHERE e.id=?''', (endpoint_id,)).fetchone())
    decision = evaluate_access(db, endpoint, MachineRequest(2, 'LASER001', 'ST01', 'C1', 'R2', 'SN001'))
    assert decision.decision == 'L3'
    assert decision.reason_code == 'TEMPLATE_MISSING'
    db.close()
