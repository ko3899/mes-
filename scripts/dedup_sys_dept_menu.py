# -*- coding: utf-8 -*-
"""历史重复部门/菜单去重迁移脚本。

背景：早期数据导入曾重复生成大量 sys_dept / sys_menu 记录（评估文档提到 562 部门 / 4480 菜单），
导致部门树与菜单树重复。本脚本按「可判定重复」的键把重复组收敛为一条，并**改写引用**。

判定口径（保守，仅合并真正重复的组）：
- sys_dept：按 `(dept_name, parent_id)` 分组，重复组保留 id 最小的一条（最早创建的），
  其余删除；并把 sys_user.dept_id 指向被删 id 的引用改写到保留 id。
- sys_menu：按 `(menu_name, parent_id)` 分组（菜单名称+父级唯一），重复组保留 id 最小的一条，
  其余删除；并把 sys_menu.parent_id 中被删 id 的引用改写到保留 id。

安全约定：
- 默认 **预演（dry-run）**，只打印「将删除多少行、改写多少引用」，不写盘；
- `--yes` 才真正执行，执行前自动把数据库备份到 backups/；
- 幂等：重复执行时已无重复组，则什么都不做；
- 有「同名不同父」或无法判定的记录不动（只做精确分组）；
- 提供 `--db <path>` 指定数据库（默认 database/mes.db）。

用法：
    python scripts/dedup_sys_dept_menu.py                # 预演
    python scripts/dedup_sys_dept_menu.py --yes          # 实跑（自动备份）
    python scripts/dedup_sys_dept_menu.py --yes --db path/to/mes.db
"""
import argparse
import datetime
import os
import shutil
import sqlite3
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(BASE_DIR, 'database', 'mes.db')
BACKUP_DIR = os.path.join(BASE_DIR, 'backups')


def _table_exists(conn, table):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def _column_exists(conn, table, column):
    return column in {row[1] for row in conn.execute('PRAGMA table_info(%s)' % table)}


def find_duplicate_groups(conn, table, key_columns):
    """返回 [(key_values, [ids...])]，ids 按 id 升序（保留第一个）。"""
    cols = ', '.join(key_columns)
    where = ' AND '.join('%s IS NOT NULL' % c for c in key_columns)
    rows = conn.execute(
        f'SELECT {cols}, COUNT(*) AS n, GROUP_CONCAT(id) AS ids FROM {table} '
        f'WHERE {where} GROUP BY {cols} HAVING COUNT(*) > 1 ORDER BY n DESC'
    ).fetchall()
    groups = []
    for row in rows:
        key = tuple(row[i] for i in range(len(key_columns)))
        ids = sorted(int(x) for x in str(row[-1]).split(','))
        groups.append((key, ids))
    return groups


def plan_dedup(conn):
    """只读分析：返回计划（不写盘）。"""
    plan = {'sys_dept': [], 'sys_menu': [], 'user_refs': 0, 'menu_parent_refs': 0}
    if _table_exists(conn, 'sys_dept'):
        for key, ids in find_duplicate_groups(conn, 'sys_dept', ['dept_name', 'parent_id']):
            plan['sys_dept'].append({'key': key, 'keep': ids[0], 'drop': ids[1:]})
    if _table_exists(conn, 'sys_menu'):
        for key, ids in find_duplicate_groups(conn, 'sys_menu', ['menu_name', 'parent_id']):
            plan['sys_menu'].append({'key': key, 'keep': ids[0], 'drop': ids[1:]})
    if plan['sys_dept'] and _table_exists(conn, 'sys_user') and _column_exists(conn, 'sys_user', 'dept_id'):
        drop_ids = [i for g in plan['sys_dept'] for i in g['drop']]
        if drop_ids:
            q = ','.join('?' * len(drop_ids))
            plan['user_refs'] = conn.execute(
                f'SELECT COUNT(*) FROM sys_user WHERE dept_id IN ({q})', drop_ids
            ).fetchone()[0]
    plan['menu_parent_refs'] = sum(len(g['drop']) for g in plan['sys_menu'])
    return plan


def apply_dedup(conn):
    """执行去重（调用方负责事务/提交）。返回实际删除数。"""
    removed = {'sys_dept': 0, 'sys_menu': 0, 'user_refs': 0, 'menu_parent_refs': 0}
    # 部门：先把引用改到保留项，再删重复
    if _table_exists(conn, 'sys_dept'):
        for key, ids in find_duplicate_groups(conn, 'sys_dept', ['dept_name', 'parent_id']):
            keep, drop = ids[0], ids[1:]
            q = ','.join('?' * len(drop))
            if _table_exists(conn, 'sys_user') and _column_exists(conn, 'sys_user', 'dept_id'):
                cur = conn.execute(
                    f'UPDATE sys_user SET dept_id=? WHERE dept_id IN ({q})', [keep] + drop
                )
                removed['user_refs'] += cur.rowcount or 0
            cur = conn.execute(f'DELETE FROM sys_dept WHERE id IN ({q})', drop)
            removed['sys_dept'] += cur.rowcount or 0
    # 菜单：先把 parent_id 引用改到保留项，再删重复
    if _table_exists(conn, 'sys_menu'):
        for key, ids in find_duplicate_groups(conn, 'sys_menu', ['menu_name', 'parent_id']):
            keep, drop = ids[0], ids[1:]
            q = ','.join('?' * len(drop))
            cur = conn.execute(
                f'UPDATE sys_menu SET parent_id=? WHERE parent_id IN ({q})', [keep] + drop
            )
            removed['menu_parent_refs'] += cur.rowcount or 0
            cur = conn.execute(f'DELETE FROM sys_menu WHERE id IN ({q})', drop)
            removed['sys_menu'] += cur.rowcount or 0
    return removed


def _backup(db_path):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    name = 'mes_backup_before_dedup_%s.db' % datetime.datetime.now().strftime('%Y%m%d%H%M%S')
    target = os.path.join(BACKUP_DIR, name)
    shutil.copy2(db_path, target)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description='历史重复部门/菜单去重迁移（默认预演）')
    parser.add_argument('--yes', action='store_true', help='真正执行（默认只预演）')
    parser.add_argument('--db', default=DEFAULT_DB, help='数据库路径（默认 database/mes.db）')
    args = parser.parse_args(argv)

    if not os.path.exists(args.db):
        print('数据库不存在: %s' % args.db)
        return 1
    conn = sqlite3.connect(args.db)
    try:
        plan = plan_dedup(conn)
        dept_groups = plan['sys_dept']
        menu_groups = plan['sys_menu']
        dept_drop = sum(len(g['drop']) for g in dept_groups)
        menu_drop = sum(len(g['drop']) for g in menu_groups)
        print('数据库: %s' % args.db)
        print('重复部门组: %d（将删除 %d 条；引用改写 %d 条）'
              % (len(dept_groups), dept_drop, plan['user_refs']))
        print('重复菜单组: %d（将删除 %d 条；父级引用改写 %d 条）'
              % (len(menu_groups), menu_drop, plan['menu_parent_refs']))
        if not dept_groups and not menu_groups:
            print('没有重复数据，无需处理。')
            return 0
        if not args.yes:
            print('（预演模式，未写盘。加 --yes 执行，会自动备份）')
            return 0
        backup = _backup(args.db)
        print('已备份到: %s' % backup)
        removed = apply_dedup(conn)
        conn.commit()
        print('去重完成: %s' % removed)
        return 0
    finally:
        conn.close()


if __name__ == '__main__':
    sys.exit(main())
