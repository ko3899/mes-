"""一键清空业务数据，让系统回到"新项目上线前"的干净状态。

保留系统基础设施：用户(admin)、角色(含岗位角色模板)、菜单(去重)、标准部门、
数据字典、单号规则(计数清零)、租户、机台运行时状态行。
清除全部业务数据：生产/质量/库存/设备/工具/排班/主数据/供应链/审批流、
日志、条码、IoT 事件与机台会话、测试期录入的端点与IP白名单配置。

清理后会把保留表的 ID 压缩为 1..N 连续编号（修复"清库后新记录 ID 跳到几百"的
问题），并把所有表的自增序列归位到 MAX(id)，保证新数据从连续 ID 开始。

用法:
    python scripts/reset_business_data.py              # 预演，只打印将执行的操作
    python scripts/reset_business_data.py --yes        # 实际执行(自动先备份)
    python scripts/reset_business_data.py --yes --ids-only   # 只修 ID/序列，不清业务数据
"""
import os
import sqlite3
import sys
import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, 'database', 'mes.db')

# 这些表保留(或特殊处理)，其余全部清空
KEEP_TABLES = {
    'sys_user', 'sys_role', 'sys_tenant', 'sys_dict', 'sys_config',
    'sys_numbering',          # 保留但 current_no 清零
    'sys_menu',               # 保留但去重到每个 path 一行
    'sys_dept',               # 保留但去重到标准5部门
    'base_unit',              # 保留但去重到标准8单位
    'iot_machine_runtime',    # 运行中心跳状态行，归运行中进程所有
    'sqlite_sequence',
}

# sys_dept / base_unit 中属于种子的标准行，其余(如 test、质量部、单位 u)视为测试数据删除
STD_DEPTS = {'总经办', '生产部', '品质部', '仓库部', '设备部'}
STD_UNITS = {'个', '件', '台', '套', '米', '千克', '升', '箱'}

# 需要压缩为 1..N 连续 ID 的保留表（按依赖顺序；小表，逐行改 id 开销可忽略）
COMPACT_TABLES = ['sys_role', 'sys_dept', 'base_unit', 'sys_menu', 'sys_user']

# 压缩后需要同步改写的外键引用: (子表.列) -> 父表
ID_REFERENCES = {
    'sys_user.role_id': 'sys_role',
    'sys_user.dept_id': 'sys_dept',
    'sys_user.tenant_id': 'sys_tenant',
    'sys_menu.parent_id': 'sys_menu',
    # 业务表里可能存在的引用（仅在非空时才需要改写，--ids-only 模式下可能遇到）
    'base_product.unit_id': 'base_unit',
    'base_process.workshop_id': 'sys_dept',
}

# 列名 -> 引用的保留表（用于动态扫描业务表中的遗留引用）
COLUMN_REF_MAP = {
    'role_id': 'sys_role',
    'dept_id': 'sys_dept',
    'tenant_id': 'sys_tenant',
    'unit_id': 'base_unit',
    'user_id': 'sys_user',
    'menu_id': 'sys_menu',
}


def compact_ids(db, log):
    """把保留表 ID 压缩为 1..N，同步改写引用，并把所有表自增序列归位到 MAX(id)。"""
    maps = {}
    for table in COMPACT_TABLES:
        try:
            rows = [r[0] for r in db.execute(f'SELECT id FROM "{table}" ORDER BY id')]
        except sqlite3.OperationalError:
            continue
        if not rows:
            continue
        if rows == list(range(1, len(rows) + 1)):
            maps[table] = {i: i for i in rows}
            continue
        mapping = {old: new for new, old in enumerate(rows, 1)}
        maps[table] = mapping
        # 两阶段改写避免过程中的主键冲突
        db.execute(f'UPDATE "{table}" SET id = -id WHERE id > 0')
        for old, new in mapping.items():
            db.execute(f'UPDATE "{table}" SET id = ? WHERE id = -?', (new, old))
        log.append(f'{table}: ID 压缩 {min(mapping)}..{max(mapping)} -> 1..{len(mapping)}')

    # 同步改写引用（含业务表中的遗留引用；值为空或不在映射内的保持不变）
    ref_targets = set(COMPACT_TABLES) | {'sys_tenant'}
    for table in [r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]:
        try:
            if db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == 0:
                continue
            cols = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
        except sqlite3.OperationalError:
            continue
        for col in cols:
            parent = COLUMN_REF_MAP.get(col)
            if parent not in maps or table == parent:
                continue
            mapping = maps[parent]
            updated = 0
            for (val,) in db.execute(f'SELECT DISTINCT "{col}" FROM "{table}" WHERE "{col}" IS NOT NULL'):
                if val in mapping and mapping[val] != val:
                    db.execute(f'UPDATE "{table}" SET "{col}"=? WHERE "{col}"=?', (mapping[val], val))
                    updated += 1
            if updated:
                log.append(f'{table}.{col}: {updated} 个引用值改写 -> {parent}')

    # 所有表的自增序列归位：空表删除序列（下次插入从 1 开始），非空表设为 MAX(id)
    tables = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    fixed = []
    for table in tables:
        cols = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
        if 'id' not in cols:
            continue  # 无自增主键的表（如 iot_machine_runtime）不参与序列管理
        count = db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        if count == 0:
            db.execute('DELETE FROM sqlite_sequence WHERE name=?', (table,))
        else:
            max_id = db.execute(f'SELECT MAX(id) FROM "{table}"').fetchone()[0]
            db.execute('UPDATE sqlite_sequence SET seq=? WHERE name=?', (max_id, table))
            if not db.execute('SELECT 1 FROM sqlite_sequence WHERE name=?', (table,)).fetchone():
                db.execute('INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)', (table, max_id))
            next_id = max_id + 1
            if table in maps and any(k != v for k, v in maps[table].items()):
                fixed.append(f'{table}: 下一个 ID = {next_id}')
    return fixed


def main():
    apply = '--yes' in sys.argv
    ids_only = '--ids-only' in sys.argv
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=OFF')

    if ids_only:
        if not apply:
            print('[预演] --ids-only 将压缩保留表 ID 并归位所有表自增序列，不清业务数据')
            return
        ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_path = os.path.join(BASE_DIR, 'backups', f'mes_before_idsfix_{ts}.db')
        src = sqlite3.connect(DB_PATH); dst = sqlite3.connect(backup_path)
        src.backup(dst); dst.close(); src.close()
        db.execute('BEGIN')
        try:
            log = []
            fixed = compact_ids(db, log)
            db.execute('COMMIT')
        except Exception as e:
            db.execute('ROLLBACK')
            print(f'ID 修复失败已回滚: {e}')
            sys.exit(1)
        for line in log + fixed:
            print(' ', line)
        print(f'ID 修复完成。备份: {backup_path}')
        db.close()
        return

    tables = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    to_clear = [t for t in tables if t not in KEEP_TABLES]

    counts_before = {t: db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    total_rows = sum(v for t, v in counts_before.items() if t in to_clear)

    print(f"数据库: {DB_PATH}")
    print(f"共 {len(tables)} 张表，将清空 {len(to_clear)} 张(涉及 {total_rows} 行)，"
          f"保留 {len(tables) - len(to_clear)} 张")
    print()

    if not apply:
        print("[预演模式] 以下表将被清空(仅列出有数据的):")
        for t in sorted(to_clear):
            if counts_before[t]:
                print(f"  {counts_before[t]:>6}  {t}")
        print("\n加 --yes 实际执行")
        return

    # 1. 备份
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_path = os.path.join(BASE_DIR, 'backups', f'mes_before_reset_{ts}.db')
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(backup_path)
    src.backup(dst)
    dst.close(); src.close()
    print(f"已备份: {backup_path}")
    print()

    db.execute('BEGIN')
    try:
        # 2. 清空业务表
        for t in to_clear:
            db.execute(f'DELETE FROM "{t}"')

        # 3. 重置自增计数，让新项目数据从 id=1 开始
        seq_tables = ','.join('?' * len(to_clear))
        db.execute(f"DELETE FROM sqlite_sequence WHERE name IN ({seq_tables})", to_clear)

        # 4. 单号规则计数清零(保留规则本身)
        db.execute('UPDATE sys_numbering SET current_no=0')

        # 4.1 删除测试期账号，只留 admin
        db.execute("DELETE FROM sys_user WHERE username!='admin'")

        # 5. sys_menu 去重: 每个 path 保留最小 id 的那一行(最早播种、父子引用自洽)
        db.execute("""DELETE FROM sys_menu WHERE id NOT IN
                      (SELECT MIN(id) FROM sys_menu GROUP BY path)""")

        # 6. sys_dept 去重并剔除测试部门: 先删非标准名称，再按名称保留最小 id
        db.execute("DELETE FROM sys_dept WHERE dept_name NOT IN (%s)" % ','.join('?' * len(STD_DEPTS)),
                   sorted(STD_DEPTS))
        db.execute("""DELETE FROM sys_dept WHERE id NOT IN
                      (SELECT MIN(id) FROM sys_dept GROUP BY dept_name)""")

        # 7. base_unit 去重并剔除测试单位，补 UNIQUE 索引根治重复播种
        db.execute("DELETE FROM base_unit WHERE unit_name NOT IN (%s)" % ','.join('?' * len(STD_UNITS)),
                   sorted(STD_UNITS))
        db.execute("""DELETE FROM base_unit WHERE id NOT IN
                      (SELECT MIN(id) FROM base_unit GROUP BY unit_name)""")
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS ux_base_unit_name ON base_unit(unit_name)')

        # 8. ID 压缩 + 全表序列归位（清库后业务表为空，引用改写只涉及保留表内部）
        compact_ids(db, [])

        db.execute('COMMIT')
    except Exception as e:
        db.execute('ROLLBACK')
        print(f"清理失败已回滚: {e}")
        sys.exit(1)

    # 9. 结果报告
    print("清理完成。保留表现状:")
    for t in sorted(KEEP_TABLES - {'sqlite_sequence'}):
        c = db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        rng = db.execute(f'SELECT MIN(id), MAX(id) FROM "{t}"').fetchone()
        print(f"  {c:>6}  {t}  (ID {rng[0]}..{rng[1]})")
    num = db.execute('SELECT COUNT(*) FROM sys_numbering WHERE current_no!=0').fetchone()[0]
    print(f"\n单号规则未清零数: {num} (应为0)")
    print(f"备份位置: {backup_path}")
    db.close()


if __name__ == '__main__':
    main()
