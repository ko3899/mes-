# -*- coding: utf-8 -*-
"""P2-1 历史重复部门/菜单去重脚本：去重、引用改写、幂等、预演不写盘。"""
import os
import sqlite3
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
if os.path.join(PROJECT_ROOT, 'scripts') not in sys.path:
    sys.path.insert(0, os.path.join(PROJECT_ROOT, 'scripts'))

import dedup_sys_dept_menu as dedup  # noqa: E402


def _make_db(tmp_path):
    path = str(tmp_path / 'dedup.db')
    conn = sqlite3.connect(path)
    conn.executescript(
        '''
        CREATE TABLE sys_dept (
            id INTEGER PRIMARY KEY, dept_name TEXT, parent_id INTEGER,
            sort_order INTEGER, status INTEGER DEFAULT 1
        );
        CREATE TABLE sys_menu (
            id INTEGER PRIMARY KEY, menu_name TEXT, parent_id INTEGER, path TEXT
        );
        CREATE TABLE sys_user (id INTEGER PRIMARY KEY, username TEXT, dept_id INTEGER);
        '''
    )
    conn.commit()
    conn.close()
    return path


def test_dedup_removes_duplicate_depts_and_rewrites_user_refs(tmp_path):
    path = _make_db(tmp_path)
    conn = sqlite3.connect(path)
    conn.executemany(
        'INSERT INTO sys_dept(id, dept_name, parent_id) VALUES (?,?,?)',
        [(1, '装配车间', 0), (2, '装配车间', 0), (3, '装配车间', 0), (4, '质检组', 0)],
    )
    conn.executemany(
        'INSERT INTO sys_user(id, username, dept_id) VALUES (?,?,?)',
        [(1, 'admin', 1), (2, 'op1', 2), (3, 'op2', 3)],
    )
    conn.commit()
    removed = dedup.apply_dedup(conn)
    conn.commit()
    assert removed['sys_dept'] == 2
    assert removed['user_refs'] == 2
    depts = conn.execute('SELECT id, dept_name FROM sys_dept ORDER BY id').fetchall()
    assert depts == [(1, '装配车间'), (4, '质检组')]
    # 用户引用都改写到保留的 id=1
    refs = [r[0] for r in conn.execute('SELECT dept_id FROM sys_user ORDER BY id')]
    assert refs == [1, 1, 1]
    conn.close()


def test_dedup_removes_duplicate_menus_and_rewrites_parent_refs(tmp_path):
    path = _make_db(tmp_path)
    conn = sqlite3.connect(path)
    conn.executemany(
        'INSERT INTO sys_menu(id, menu_name, parent_id, path) VALUES (?,?,?,?)',
        [(1, '基础数据', 0, '/base'), (2, '基础数据', 0, '/base'),
         (3, '产品定义', 2, '/base/product')],  # 挂在重复父级下
    )
    conn.commit()
    removed = dedup.apply_dedup(conn)
    conn.commit()
    assert removed['sys_menu'] == 1
    menus = conn.execute('SELECT id, menu_name, parent_id FROM sys_menu ORDER BY id').fetchall()
    # 基础数据保留 id=1；产品定义 parent_id 被改写到 1
    assert menus == [(1, '基础数据', 0), (3, '产品定义', 1)]
    conn.close()


def test_dedup_is_idempotent(tmp_path):
    path = _make_db(tmp_path)
    conn = sqlite3.connect(path)
    conn.executemany('INSERT INTO sys_dept(id, dept_name, parent_id) VALUES (?,?,?)',
                     [(1, 'A', 0), (2, 'A', 0)])
    conn.commit()
    first = dedup.apply_dedup(conn)
    conn.commit()
    second = dedup.apply_dedup(conn)
    conn.commit()
    assert first['sys_dept'] == 1
    assert second['sys_dept'] == 0
    assert conn.execute('SELECT COUNT(*) FROM sys_dept').fetchone()[0] == 1
    conn.close()


def test_plan_dedup_is_read_only(tmp_path):
    path = _make_db(tmp_path)
    conn = sqlite3.connect(path)
    conn.executemany('INSERT INTO sys_dept(id, dept_name, parent_id) VALUES (?,?,?)',
                     [(1, 'X', 0), (2, 'X', 0)])
    conn.commit()
    plan = dedup.plan_dedup(conn)
    assert plan['sys_dept'][0]['keep'] == 1
    assert plan['sys_dept'][0]['drop'] == [2]
    # plan 不写盘
    assert conn.execute('SELECT COUNT(*) FROM sys_dept').fetchone()[0] == 2
    conn.close()


def test_same_name_different_parent_not_merged(tmp_path):
    path = _make_db(tmp_path)
    conn = sqlite3.connect(path)
    conn.executemany('INSERT INTO sys_dept(id, dept_name, parent_id) VALUES (?,?,?)',
                     [(1, '同名', 0), (2, '同名', 1)])  # 不同 parent_id，不是重复
    conn.commit()
    plan = dedup.plan_dedup(conn)
    assert plan['sys_dept'] == []
    conn.close()
