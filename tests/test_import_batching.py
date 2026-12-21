# -*- coding: utf-8 -*-
"""Excel/CSV 导入接口回归测试：行级容错 + 分批提交 + WAL 启用。"""
import io
import os
import sqlite3
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'backend'))

import pytest

from app import create_app
from utils import database

DEFECT_HEADERS = '缺陷名称,编码,类型,描述,状态'


@pytest.fixture()
def db_path(tmp_path):
    path = str(tmp_path / 'import.db')
    monkey = pytest.MonkeyPatch()
    monkey.setattr(database, 'DB_PATH', path)
    database.init_db()
    database._init_extra_tables()
    yield path
    monkey.undo()


@pytest.fixture()
def client(db_path):
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='import-test')
    return app.test_client()


@pytest.fixture()
def admin_client(client):
    with client.session_transaction() as s:
        s['user_id'] = 1
        s['username'] = 'admin'
    return client


def _connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _defect_csv(rows):
    """rows: [(name, code, type, description, status), ...]"""
    lines = [DEFECT_HEADERS]
    lines += [','.join(str(v) for v in row) for row in rows]
    return ('\n'.join(lines) + '\n').encode('utf-8-sig')


def _import(client, payload, filename='test.csv'):
    return client.post(
        '/api/import/base_defect',
        data={'file': (io.BytesIO(payload), filename)},
        content_type='multipart/form-data',
    )


def test_init_db_enables_wal(db_path):
    conn = _connect(db_path)
    try:
        mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
        assert mode.lower() == 'wal'
    finally:
        conn.close()


def test_import_all_good_rows_across_batches(admin_client, db_path):
    rows = [(f'缺陷{i:04d}', f'DEF{i:06d}', '外观', '批量导入', 1) for i in range(450)]
    resp = _import(admin_client, _defect_csv(rows))
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['code'] == 0
    assert body['data']['success'] == 450
    conn = _connect(db_path)
    try:
        count = conn.execute('SELECT COUNT(*) FROM base_defect').fetchone()[0]
        assert count == 450
    finally:
        conn.close()


def test_import_skips_bad_row_keeps_good_rows(admin_client, db_path):
    rows = [(f'缺陷{i:04d}', f'BAD{i:06d}', '尺寸', '行级容错', 1) for i in range(250)]
    # 第 230 行（数据行）状态列填非数字 -> 解析失败，该行跳过，其余 249 行入库
    rows[229] = ('缺陷坏行', 'BAD002299', '尺寸', '状态不是数字', 'abc')
    resp = _import(admin_client, _defect_csv(rows))
    body = resp.get_json()
    assert body['code'] == 400
    assert body['data']['success'] == 249
    assert len(body['data']['errors']) == 1
    assert '第231行' in body['data']['errors'][0]  # 表头占第1行，数据行230 -> 文件行231
    conn = _connect(db_path)
    try:
        count = conn.execute('SELECT COUNT(*) FROM base_defect').fetchone()[0]
        assert count == 249
    finally:
        conn.close()


def test_reimport_reports_duplicates_and_adds_new_rows(admin_client, db_path):
    first = [( '划伤', 'DUP000001', '外观', '', 1), ('碰伤', 'DUP000002', '外观', '', 1)]
    assert _import(admin_client, _defect_csv(first)).get_json()['code'] == 0
    # 第二次：一行重复（编码冲突跳过）+ 一行新增
    second = [('划伤', 'DUP000001', '外观', '重复行', 1), ('凹陷', 'DUP000003', '外观', '新增行', 1)]
    body = _import(admin_client, _defect_csv(second)).get_json()
    assert body['code'] == 400
    assert body['data']['success'] == 1
    assert len(body['data']['errors']) == 1
    conn = _connect(db_path)
    try:
        codes = {r['code'] for r in conn.execute('SELECT code FROM base_defect')}
        assert codes == {'DUP000001', 'DUP000002', 'DUP000003'}
    finally:
        conn.close()
