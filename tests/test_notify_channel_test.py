# -*- coding: utf-8 -*-
"""通知渠道测试发送：真实 SMTP/webhook 服务与 /api/sys/notify-channel/test 接口。"""
import json
import os
import sqlite3
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from services import notify_channel as nc  # noqa: E402


def test_bad_json_config_reports_error():
    ok, msg = nc.send_test_message('email', 'not-json')
    assert ok is False
    assert 'JSON' in msg


def test_email_missing_required_fields():
    ok, msg = nc.send_test_message('email', {'smtp_host': 'smtp.example.com'})
    assert ok is False
    assert 'to' in msg


def test_webhook_missing_url():
    ok, msg = nc.send_test_message('dingtalk', {'foo': 'bar'})
    assert ok is False
    assert 'webhook' in msg


def test_webhook_success_against_local_http(monkeypatch):
    """用假的 urlopen 模拟 webhook 返回 200。"""
    class FakeResp:
        status = 200

        def read(self):
            return b'{"errcode":0}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(nc._urlreq, 'urlopen', lambda req, timeout=8: FakeResp())
    ok, msg = nc.send_test_message('dingtalk', {'webhook': 'https://example.com/hook'})
    assert ok is True
    assert '200' in msg


def _client(tmp_path, monkeypatch):
    from utils import database
    from app import create_app
    monkeypatch.setattr(database, 'DB_PATH', str(tmp_path / 't.db'))
    database.init_db()
    database._init_extra_tables()
    conn = sqlite3.connect(str(tmp_path / 't.db'))
    role = conn.execute("SELECT id FROM sys_role WHERE role_key='admin'").fetchone()
    if role is None:
        conn.execute("INSERT INTO sys_role(role_name,role_key,menu_ids,status) VALUES('管理员','admin','',1)")
        role = conn.execute("SELECT id FROM sys_role WHERE role_key='admin'").fetchone()
    role_id = role[0]
    # 复用 init_db 已建的用户（id=1）或新建；确保 session user_id 指向真实 admin 用户
    existing = conn.execute("SELECT id, username FROM sys_user ORDER BY id LIMIT 1").fetchone()
    if existing:
        uid, uname = existing[0], existing[1]
        conn.execute("UPDATE sys_user SET role_id=?, status=1 WHERE id=?", (role_id, uid))
    else:
        conn.execute("INSERT INTO sys_user(username,password,real_name,status,role_id) VALUES('adm','x','A',1,?)", (role_id,))
        uid = conn.execute("SELECT id FROM sys_user ORDER BY id DESC LIMIT 1").fetchone()[0]
        uname = 'adm'
    conn.commit()
    conn.close()
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='nc-test')
    c = app.test_client()
    with c.session_transaction() as s:
        s['user_id'] = uid
        s['username'] = uname
        s['role_id'] = role_id
    return c


def test_notify_channel_test_route_sends_via_webhook(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    # 建一个渠道
    r = c.post('/api/sys/notify-channel/add', json={
        'channel_name': '测试钉钉', 'channel_type': 'dingtalk',
        'config': json.dumps({'webhook': 'https://example.com/hook'}),
    })
    assert r.status_code == 200
    cid = r.get_json()['data']['id'] if r.get_json().get('data') else None
    if cid is None:
        # crud_add may return different shape; list to find
        lst = c.get('/api/sys/notify-channel/list?size=50').get_json()['data']['list']
        cid = lst[0]['id']

    class FakeResp:
        status = 200

        def read(self):
            return b'{"errcode":0}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(nc._urlreq, 'urlopen', lambda req, timeout=8: FakeResp())
    r2 = c.post('/api/sys/notify-channel/test', json={'id': cid})
    assert r2.status_code == 200
    body = r2.get_json()
    assert body['code'] == 0
    assert body['data']['ok'] is True


def test_notify_channel_test_route_missing_channel(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    r = c.post('/api/sys/notify-channel/test', json={'id': 99999})
    assert r.status_code == 404


def test_notify_channel_test_route_bad_config_returns_400(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    r = c.post('/api/sys/notify-channel/add', json={
        'channel_name': '坏配置', 'channel_type': 'dingtalk', 'config': 'not-json',
    })
    assert r.status_code == 200
    lst = c.get('/api/sys/notify-channel/list?size=50').get_json()['data']['list']
    cid = lst[0]['id']
    r2 = c.post('/api/sys/notify-channel/test', json={'id': cid})
    assert r2.status_code == 400
    assert r2.get_json()['code'] == 400
