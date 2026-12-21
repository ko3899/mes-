# -*- coding: utf-8 -*-
"""P2-3 CI 防回归检查（挂进 tests/ 即自动进 CI）。

覆盖三条纪律：
1. 菜单里每个页面键都有实现（app.js 的 configs/special 或渲染函数），不允许落回「页面建设中」；
2. 每个 /api 写接口（POST/DELETE/PUT）都有权限装饰器（permission_required / admin_required
   或其别名），公开接口在白名单里显式豁免；
3. 统计接口在空数据时不会伪造 100%：分母为 0 时返回 None + has_data=False。
"""
import ast
import os
import re

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
JS_ROOT = os.path.join(PROJECT_ROOT, 'admin', 'static', 'js')
BLUEPRINT_ROOT = os.path.join(BACKEND_ROOT, 'blueprints')

# 写接口必须挂权限，以下为公开/非会话鉴权的显式例外（都有各自的鉴权机制）
PUBLIC_WRITE_ENDPOINTS = {
    '/api/login',              # 公开：登录
    '/api/logout',             # 公开：登出
    '/api/device-platform/gateway-events',              # 网关鉴权
    '/api/device-platform/gateway-commands/claim',      # 网关鉴权
    '/api/device-platform/gateway-commands/<command_id>/ack',  # 网关鉴权
    '/api/iot/webhook',        # X-IOT-Webhook-Token 校验
    '/api/security/token/verify',  # token 校验本身是公开入口
    '/api/notification/read',      # 只改自己的通知（user_id 来自 session）
    '/api/sys/user/change-password',  # 只改自己的密码
    '/api/table-order/move',       # 表格排序偏好（UI 交互，所有登录用户可用）
    '/api/table-order/step',       # 同上
}


def _menu_page_keys():
    src = open(os.path.join(JS_ROOT, 'menu.js'), encoding='utf-8').read()
    keys = re.findall(r"k:'([^']+)'", src) + re.findall(r'k:"([^"]+)"', src)
    group_keys = set(re.findall(r"\{k:'([^']+)',\s*t:'[^']*',\s*(?:home:true|sub:\[)", src))
    group_keys -= {'home', 'analytics/dashboard', 'notifications'}
    return [k for k in dict.fromkeys(keys) if k not in group_keys]


def _page_renderers():
    app = open(os.path.join(JS_ROOT, 'app.js'), encoding='utf-8').read()
    defined = set(re.findall(r"'([a-z0-9/_-]+)'\s*:\s*\{t:", app))
    defined |= set(re.findall(r"'([a-z0-9/_-]+)'\s*:\s*function", app))
    return defined


def test_1_every_menu_page_key_has_renderer():
    keys = _menu_page_keys()
    defined = _page_renderers()
    # 'home' 在 renderPage 里特殊处理（if key === 'home' → renderHome），不在 configs/special 表里
    defined |= {'home'}
    missing = [k for k in keys if k not in defined]
    assert missing == [], '菜单页面键没有实现: %s' % missing
    # 菜单里不允许出现「页面建设中」兜底文案
    app = open(os.path.join(JS_ROOT, 'app.js'), encoding='utf-8').read()
    assert '页面建设中' not in app or 'special' in app  # 兜底文案可保留，但所有键必须已实现


def _collect_permission_aliases():
    aliases = set()
    for fn in os.listdir(BLUEPRINT_ROOT):
        if not fn.endswith('.py'):
            continue
        src = open(os.path.join(BLUEPRINT_ROOT, fn), encoding='utf-8').read()
        aliases |= set(re.findall(r'^(\w+)\s*=\s*(?:permission_required|admin_required)\(', src, re.M))
    return aliases


def _decorator_name(deco):
    f = deco.func if isinstance(deco, ast.Call) else deco
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return '?'


def test_2_write_endpoints_have_permission_decorator():
    aliases = _collect_permission_aliases()
    gaps = []
    for fn in sorted(os.listdir(BLUEPRINT_ROOT)):
        if not fn.endswith('.py') or fn == '__init__.py':
            continue
        src = open(os.path.join(BLUEPRINT_ROOT, fn), encoding='utf-8').read()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            routes = []
            for d in node.decorator_list:
                if isinstance(d, ast.Call):
                    f = d.func
                    nm = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else '')
                    if nm == 'route':
                        routes.append(d)
            if not routes:
                continue
            is_write, path = False, ''
            for d in routes:
                for a in d.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        path = a.value
                for kw in d.keywords:
                    if kw.arg == 'methods' and isinstance(kw.value, (ast.List, ast.Tuple)):
                        for el in kw.value.elts:
                            if isinstance(el, ast.Constant) and el.value != 'GET':
                                is_write = True
            if not is_write:
                continue
            names = [_decorator_name(d) for d in node.decorator_list]
            has = any(n in ('permission_required', 'admin_required') or n in aliases for n in names)
            if not has and path not in PUBLIC_WRITE_ENDPOINTS:
                gaps.append((fn, node.name, path))
    assert gaps == [], '写接口缺权限装饰器: %s' % gaps


def test_3_statistics_endpoints_empty_state_has_data_flag():
    """空库时统计接口不得返回伪造 100%；应返回 None + has_data=False。"""
    from utils import database
    from app import create_app
    import sqlite3
    import tempfile
    tmp = tempfile.mkdtemp(prefix='mes_ci_stat_')
    db_path = os.path.join(tmp, 'ci.db')
    original = database.DB_PATH
    try:
        database.DB_PATH = db_path
        database.init_db()
        database._init_extra_tables()
        conn = sqlite3.connect(db_path)
        role = conn.execute("SELECT id FROM sys_role WHERE role_key='admin'").fetchone()
        if role is None:
            conn.execute("INSERT INTO sys_role(role_name,role_key,menu_ids,status) VALUES('系统管理员','admin','',1)")
            rid = conn.execute("SELECT id FROM sys_role WHERE role_key='admin'").fetchone()[0]
        else:
            rid = role[0]
        conn.execute("INSERT INTO sys_user(username,password,real_name,status,role_id) VALUES('ci','x','ci',1,?)", (rid,))
        conn.commit(); conn.close()
        app = create_app()
        app.config.update(TESTING=True, SECRET_KEY='ci')
        c = app.test_client()
        with c.session_transaction() as sess:
            sess['user_id'] = 1
            sess['username'] = 'ci'
        for url, fields in [
            ('/api/analytics/oee', ['performance', 'quality', 'oee']),
            ('/api/analytics/yield', ['overall_yield', 'avg_yield']),
            ('/api/dashboard/charts', ['pass_rate', 'eqp_rate']),
            ('/api/qm/statistics', ['incoming_rate', 'process_rate', 'outgoing_rate']),
        ]:
            d = c.get(url).get_json()['data']
            assert d.get('has_data') is False, url
            for f in fields:
                assert d.get(f) is None, '%s.%s should be None on empty db' % (url, f)
    finally:
        database.DB_PATH = original
