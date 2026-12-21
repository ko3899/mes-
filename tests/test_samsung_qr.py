"""三星中框二维码（15 位）编码规则测试。

规则来源：三星项目二维码编码规则.xlsx（年/月/日编码表在该文件嵌入图片中）。
"""
import os
import sqlite3
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(__file__))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from services.samsung_qr import (  # noqa: E402
    DAY_ENCODE,
    MONTH_ENCODE,
    SamsungQrError,
    YEAR_ENCODE,
    decode,
    encode,
    is_valid,
)


# ==================== 编码表本身 ====================

def test_year_code_table_matches_spec():
    assert YEAR_ENCODE == {
        2020: 'N', 2021: 'P', 2022: 'R', 2023: 'S',
        2024: 'T', 2025: 'V', 2026: 'W',
    }


def test_month_code_table_matches_spec():
    assert MONTH_ENCODE[1] == '1'
    assert MONTH_ENCODE[9] == '9'
    assert MONTH_ENCODE[10] == 'A'
    assert MONTH_ENCODE[11] == 'B'
    assert MONTH_ENCODE[12] == 'C'


def test_day_code_table_skips_i_o_u():
    assert DAY_ENCODE[9] == '9'
    assert DAY_ENCODE[17] == 'H'
    assert DAY_ENCODE[18] == 'J'   # 跳过 I
    assert DAY_ENCODE[22] == 'N'
    assert DAY_ENCODE[23] == 'P'   # 跳过 O
    assert DAY_ENCODE[27] == 'T'
    assert DAY_ENCODE[28] == 'V'   # 跳过 U
    assert DAY_ENCODE[31] == 'Y'
    assert 'I' not in DAY_ENCODE.values()
    assert 'O' not in DAY_ENCODE.values()
    assert 'U' not in DAY_ENCODE.values()


# ==================== 编码 ====================

def test_encode_known_example():
    code = encode(
        supplier_code='E', production_place='2', device_code='V0005',
        shift=1, on_date='2026-09-10', shipping_no=1,
    )
    # E + 2 + V0005 + 1 + W(2026) + 9(月) + A(10日) + 0001
    assert code == 'E2V00051W9A0001'
    assert len(code) == 15


def test_encode_uses_last_five_chars_of_device_code():
    code = encode(supplier_code='B', production_place='V', device_code='LASER-V0008',
                  shift=2, on_date='2025-12-31', shipping_no=1000)
    # B + V + V0008 + 2 + V(2025) + C(12月) + Y(31日) + 1000
    assert code == 'BVV00082VCY1000'


def test_encode_shipping_no_zero_padding():
    base = dict(supplier_code='E', production_place='2', device_code='V0005',
                shift=1, on_date='2026-01-01')
    assert encode(shipping_no=1, **base).endswith('0001')
    assert encode(shipping_no=100, **base).endswith('0100')
    assert encode(shipping_no=1000, **base).endswith('1000')
    assert encode(shipping_no=9999, **base).endswith('9999')


@pytest.mark.parametrize('overrides,message', [
    (dict(supplier_code='X'), '供应商CODE'),
    (dict(production_place='9'), '生产地'),
    (dict(device_code='1234'), '至少需要 5 位'),
    (dict(device_code='V00-5'), '后 5 位'),
    (dict(shift=3), '班次'),
    (dict(on_date='2027-01-01'), '年份'),
    (dict(on_date='not-a-date'), 'YYYY-MM-DD'),
    (dict(shipping_no=0), '出货码'),
    (dict(shipping_no=10000), '出货码'),
    (dict(shipping_no='abc'), '出货码'),
])
def test_encode_rejects_invalid_input(overrides, message):
    payload = dict(supplier_code='E', production_place='2', device_code='V0005',
                   shift=1, on_date='2026-09-10', shipping_no=1)
    payload.update(overrides)
    with pytest.raises(SamsungQrError, match=message):
        encode(**payload)


# ==================== 解码与校验 ====================

def test_decode_roundtrip():
    code = encode(supplier_code='E', production_place='2', device_code='V0005',
                  shift=2, on_date='2026-09-10', shipping_no=42)
    fields = decode(code)
    assert fields['supplier_code'] == 'E'
    assert fields['supplier'] == 'Everwin'
    assert fields['production_place'] == '2'
    assert fields['place_name'] == 'BYD惠州/Everwin东莞'
    assert fields['device_code'] == 'V0005'
    assert fields['shift'] == 2
    assert fields['shift_name'] == '晚班'
    assert fields['year'] == 2026
    assert fields['month'] == 9
    assert fields['day'] == 10
    assert fields['date'] == '2026-09-10'
    assert fields['shipping_no'] == 42


def test_decode_is_case_insensitive_and_trims():
    fields = decode('  e2v00051w9a0001  ')
    assert fields['supplier_code'] == 'E'
    assert fields['code'] == 'E2V00051W9A0001'


@pytest.mark.parametrize('code,message', [
    ('E2V00051W9A001', '长度必须为 15 位'),
    ('E2V00051W9A00011', '长度必须为 15 位'),
    ('X2V00051W9A0001', '供应商CODE不合法'),
    ('E9V00051W9A0001', '生产地不合法'),
    ('E2V00-51W9A0001', '后5位不合法'),
    ('E2V00053W9A0001', '班次不合法'),
    ('E2V00051Z9A0001', '年份编码不合法'),
    ('E2V00051WXA0001', '月份编码不合法'),
    ('E2V00051W9I0001', '日期编码不合法'),   # I 不在日期表
    ('E2V00051W9A00A1', '出货码必须是4位数字'),
])
def test_decode_rejects_invalid_codes(code, message):
    with pytest.raises(SamsungQrError, match=message):
        decode(code)


def test_is_valid_returns_flag_and_reason():
    ok, reason = is_valid('E2V00051W9A0001')
    assert ok is True and reason is None
    ok, reason = is_valid('E2V00051W9I0001')
    assert ok is False and '日期编码不合法' in reason


# ==================== HTTP 接口 ====================

@pytest.fixture()
def client(tmp_path, monkeypatch):
    from utils import database
    from app import create_app

    path = tmp_path / 'samsung-qr.db'
    monkeypatch.setattr(database, 'DB_PATH', str(path))
    database.init_db()
    database._init_extra_tables()
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='samsung-qr-test')
    test_client = app.test_client()
    with test_client.session_transaction() as session:
        session['user_id'] = 1
        session['username'] = 'admin'
    return test_client


def test_encode_endpoint_returns_code_and_fields(client):
    response = client.post('/api/prod/serial/samsung-qr/encode', json={
        'supplier_code': 'E', 'production_place': '2', 'device_code': 'V0005',
        'shift': 1, 'date': '2026-09-10', 'shipping_no': 1,
    })
    assert response.status_code == 200
    body = response.get_json()
    assert body['code'] == 0
    assert body['data']['code'] == 'E2V00051W9A0001'
    assert body['data']['fields']['day'] == 10


def test_encode_endpoint_rejects_bad_params(client):
    response = client.post('/api/prod/serial/samsung-qr/encode', json={
        'supplier_code': 'E', 'production_place': '2', 'device_code': 'V0005',
        'shift': 9, 'date': '2026-09-10', 'shipping_no': 1,
    })
    assert response.status_code == 400
    assert '班次' in response.get_json()['message']


def test_parse_endpoint_accepts_valid_code(client):
    response = client.get('/api/prod/serial/samsung-qr/parse?code=E2V00051W9A0001')
    assert response.status_code == 200
    body = response.get_json()['data']
    assert body['valid'] is True
    assert body['fields']['year'] == 2026
    assert body['fields']['shipping_no'] == 1


def test_parse_endpoint_rejects_invalid_code(client):
    response = client.get('/api/prod/serial/samsung-qr/parse?code=E2V00051W9I0001')
    assert response.status_code == 400
    assert response.get_json()['data']['valid'] is False


def test_parse_endpoint_requires_code(client):
    assert client.get('/api/prod/serial/samsung-qr/parse').status_code == 400
