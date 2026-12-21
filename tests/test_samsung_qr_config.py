"""三星二维码编码规则后台配置测试。

配置存 sys_config 键值；出货码计数器存 sys_numbering(entity_type='SAMSUNG_SHIPPING')。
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


@pytest.fixture()
def client(tmp_path, monkeypatch):
    path = tmp_path / 'samsung-config.db'
    monkeypatch.setattr(database, 'DB_PATH', str(path))
    database.init_db()
    database._init_extra_tables()
    db = sqlite3.connect(path)
    equipment = db.execute(
        "INSERT INTO eqp_ledger(equipment_name,code,status) VALUES('镭雕机台A','LASER-V0005',1)"
    ).lastrowid
    process = db.execute(
        "INSERT INTO base_process(process_name,code,status) VALUES('镭雕工序','P-LASER',1)"
    ).lastrowid
    aim_equipment = db.execute(
        "INSERT INTO eqp_ledger(equipment_name,code,status) VALUES('AIM检测机','AIM-0001',1)"
    ).lastrowid
    laser_endpoint = db.execute(
        '''INSERT INTO iot_machine_endpoint
           (equipment_id, protocol_version, transport_mode, bind_ip, listen_port,
            station_code, process_id, cavity_code, machine_type)
           VALUES(?,1,'server','127.0.0.1',2101,'ST-L1',?,'C1','laser')''',
        (equipment, process),
    ).lastrowid
    aim_endpoint = db.execute(
        '''INSERT INTO iot_machine_endpoint
           (equipment_id, protocol_version, transport_mode, bind_ip, listen_port,
            station_code, process_id, cavity_code, machine_type)
           VALUES(?,1,'server','127.0.0.1',2102,'ST-A1',?,'C1','aim')''',
        (aim_equipment, process),
    ).lastrowid
    db.commit()
    db.close()

    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='samsung-config-test')
    test_client = app.test_client()
    with test_client.session_transaction() as session:
        session['user_id'] = 1
        session['username'] = 'admin'
    test_client.ids = {'laser_endpoint': laser_endpoint, 'aim_endpoint': aim_endpoint}
    return test_client


def _payload(client, **overrides):
    body = {
        'supplier_code': 'E',
        'production_place': '2',
        'device_endpoint_id': client.ids['laser_endpoint'],
        'default_shift': 1,
        'year_codes': {'2020': 'N', '2025': 'V', '2026': 'W'},
    }
    body.update(overrides)
    return body


# ==================== 读取 ====================

def test_config_get_returns_defaults_and_laser_options(client):
    response = client.get('/api/iot/machine/samsung-qr/config')
    assert response.status_code == 200
    data = response.get_json()['data']
    assert data['settings']['supplier_code'] == 'E'
    assert data['settings']['production_place'] == '2'
    assert data['shipping_counter'] == 0
    # 只列出 laser 端点
    codes = [row['device_code'] for row in data['laser_endpoints']]
    assert codes == ['LASER-V0005']


def test_config_requires_login(client):
    anonymous = create_app().test_client()
    assert anonymous.get('/api/iot/machine/samsung-qr/config').status_code in (401, 302)


# ==================== 保存与校验 ====================

def test_config_save_and_reload(client):
    response = client.post('/api/iot/machine/samsung-qr/config', json=_payload(client))
    assert response.status_code == 200
    body = response.get_json()
    assert body['code'] == 0
    assert body['data']['device_code'] == 'LASER-V0005'

    data = client.get('/api/iot/machine/samsung-qr/config').get_json()['data']
    assert data['settings']['supplier_code'] == 'E'
    assert data['settings']['device_endpoint_id'] == client.ids['laser_endpoint']
    assert data['settings']['device_code'] == 'LASER-V0005'
    assert data['settings']['year_codes']['2026'] == 'W'
    # 预览使用镭雕机台后 5 位
    assert data['next_code_preview'].startswith('E2V00051')


@pytest.mark.parametrize('overrides,message', [
    (dict(supplier_code='X'), '供应商CODE'),
    (dict(production_place='9'), '生产地'),
    (dict(default_shift=9), '默认班次'),
    (dict(device_endpoint_id=''), '请选择镭雕机台'),
    (dict(device_endpoint_id=999999), '不存在'),
    (dict(year_codes='not-json'), '合法 JSON'),
    (dict(year_codes={'2026': 'WW'}), '单个字母'),
    (dict(year_codes={'2025': 'V', '2026': 'V'}), '重复使用'),
    (dict(year_codes={'20X6': 'W'}), '四位年份'),
    (dict(shipping_counter=-1), '0-9999'),
])
def test_config_save_rejects_invalid_input(client, overrides, message):
    response = client.post('/api/iot/machine/samsung-qr/config',
                           json=_payload(client, **overrides))
    assert response.status_code == 400
    assert message in response.get_json()['message']


def test_config_rejects_non_laser_endpoint(client):
    response = client.post('/api/iot/machine/samsung-qr/config',
                           json=_payload(client, device_endpoint_id=client.ids['aim_endpoint']))
    assert response.status_code == 400
    assert '不是镭雕机台' in response.get_json()['message']


def test_config_save_requires_permission(client):
    db = sqlite3.connect(database.DB_PATH)
    role_id = db.execute(
        "INSERT INTO sys_role(role_name,role_key,menu_ids,status) VALUES('操作工','operator','[]',1)"
    ).lastrowid
    user_id = db.execute(
        "INSERT INTO sys_user(username,password,real_name,role_id,tenant_id,status) "
        "VALUES('op1','x','操作工1',?,1,1)",
        (role_id,),
    ).lastrowid
    db.commit()
    db.close()
    with client.session_transaction() as session:
        session['user_id'] = user_id
        session['username'] = 'op1'
    assert client.post('/api/iot/machine/samsung-qr/config',
                       json=_payload(client)).status_code == 403


# ==================== 自定义年份表生效 ====================

def test_custom_year_table_drives_encode(client):
    payload = _payload(client, year_codes={'2027': 'X'})
    assert client.post('/api/iot/machine/samsung-qr/config', json=payload).status_code == 200
    response = client.post('/api/prod/serial/samsung-qr/encode',
                           json={'date': '2027-01-05', 'shipping_no': 3})
    assert response.status_code == 200
    code = response.get_json()['data']['code']
    assert code == 'E2V00051X150003'
    assert response.get_json()['data']['fields']['year'] == 2027


# ==================== 取号 ====================

def test_next_allocates_incrementing_shipping_codes(client):
    assert client.post('/api/iot/machine/samsung-qr/config', json=_payload(client)).status_code == 200
    first = client.post('/api/iot/machine/samsung-qr/next', json={}).get_json()['data']
    second = client.post('/api/iot/machine/samsung-qr/next', json={}).get_json()['data']
    assert first['shipping_no'] == 1
    assert second['shipping_no'] == 2
    assert first['code'].endswith('0001')
    assert second['code'].endswith('0002')
    assert client.get('/api/iot/machine/samsung-qr/config').get_json()['data']['shipping_counter'] == 2


def test_next_requires_configured_laser_machine(client):
    response = client.post('/api/iot/machine/samsung-qr/next', json={})
    assert response.status_code == 400
    assert '镭雕机台' in response.get_json()['message']


def test_config_can_reset_shipping_counter(client):
    client.post('/api/iot/machine/samsung-qr/config', json=_payload(client))
    client.post('/api/iot/machine/samsung-qr/next', json={})
    reset = _payload(client, shipping_counter=500)
    assert client.post('/api/iot/machine/samsung-qr/config', json=reset).status_code == 200
    data = client.get('/api/iot/machine/samsung-qr/config').get_json()['data']
    assert data['shipping_counter'] == 500
    nxt = client.post('/api/iot/machine/samsung-qr/next', json={}).get_json()['data']
    assert nxt['shipping_no'] == 501


# ==================== encode 回退配置 ====================

def test_encode_uses_configured_defaults(client):
    client.post('/api/iot/machine/samsung-qr/config',
                json=_payload(client, default_shift=2, year_codes={'2026': 'W'}))
    response = client.post('/api/prod/serial/samsung-qr/encode',
                           json={'date': '2026-09-10', 'shipping_no': 7})
    assert response.status_code == 200
    data = response.get_json()['data']
    assert data['code'] == 'E2V00052W9A0007'
    assert data['fields']['shift_name'] == '晚班'


def test_encode_reports_missing_laser_machine(client):
    response = client.post('/api/prod/serial/samsung-qr/encode', json={})
    assert response.status_code == 400
    assert '镭雕机台' in response.get_json()['message']
