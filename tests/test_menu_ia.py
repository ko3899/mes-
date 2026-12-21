# -*- coding: utf-8 -*-
"""菜单 IA 重排校验：key 全集不变、无重复、home:true 恰好 3 项。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HOME_TRUE = {'home', 'analytics/dashboard', 'notifications'}

EXPECTED_PAGE_KEYS = {
    # 工作台（home:true）
    'home', 'analytics/dashboard', 'notifications',
    # 基础数据
    'base/workshop', 'base/process', 'base/product', 'base/bom', 'base/defect',
    'base/unit', 'base/route', 'base/supplier', 'base/customer', 'stage/code',
    # 生产管理
    'prod/sales', 'prod/plan', 'prod/plan-control', 'prod/batch', 'prod/workorder',
    'prod/task', 'prod/report', 'prod/transfer', 'prod/material', 'prod/outsource',
    'prod/serial', 'prod/labor', 'prod/packing', 'trace/batch', 'trace/query',
    # 制程现场
    'process/station-config', 'process/flow', 'process/record', 'process/box',
    'process/lock', 'process/defect', 'process/material', 'process/exception',
    'process/statistics', 'site/workstation', 'site/andon', 'site/rework',
    'stage/record', 'stage/statistics',
    # 质量管理
    'qm/incoming', 'qm/process', 'qm/outgoing', 'qm/first', 'qm/defect', 'qm/8d',
    'qm/supplier-eval', 'qm/statistics', 'qm/capa', 'qm/control-plan', 'qm/eco',
    'qm/fmea', 'qm/template',
    # 库存仓储
    'inv/inbound', 'inv/outbound', 'inv/balance', 'warehouse/list', 'warehouse/area',
    'warehouse/location', 'warehouse/arrival', 'warehouse/transaction',
    'tool/ledger', 'tool/borrow',
    'scm/purchase', 'scm/arrival', 'scm/receipt',
    # 设备管理
    'eqp/ledger', 'eqp/machine-iot', 'eqp/repair', 'eqp/maintenance', 'eqp/check',
    'eqp/check-project', 'eqp/mold', 'eqp/fixture', 'util/energy', 'util/environment',
    'eqp/aps', 'eqp/routing-card', 'eqp/iot-data', 'eqp/barcode',
    # 数据分析
    'analytics/oee', 'analytics/capacity', 'analytics/delivery', 'analytics/inventory',
    'analytics/yield', 'query/production', 'query/inventory', 'query/quality',
    'query/equipment', 'query/employee', 'query/statistics', 'report/production',
    'report/spc', 'report/cost',
    'trace/5m1e', 'util/carbon',
    # 组织协同
    'hr/training', 'hr/skill-matrix', '5s/audit', 'svc/complaint', 'svc/return',
    'flow/def', 'flow/instance', 'flow/pending', 'sched/team', 'sched/plan',
    'sched/calendar',
    # 系统管理
    'sys/user', 'sys/role', 'sys/dept', 'sys/dict', 'sys/log', 'sys/backup',
    'sys/security', 'sys/login-log', 'sys/config', 'sys/announcement',
    'sys/online', 'sys/monitor', 'sys/ip-whitelist', 'sys/print-template',
    'sys/notify-channel', 'sys/erp-config', 'sys/ai-config', 'sys/update',
    'sys/tenant', 'doc/list', 'doc/sop',
}


def _read_menu():
    return (ROOT / 'admin/static/js/menu.js').read_text(encoding='utf-8')


def test_menu_page_key_set_unchanged_and_unique():
    src = _read_menu()
    keys = re.findall(r"k:'([^']+)'", src)
    keys += re.findall(r'k:"([^"]+)"', src)
    # 顶层分组 key（组名，非页面）
    group_keys = set(re.findall(r"\{k:'([^']+)',\s*t:'[^']*',\s*(?:home:true|sub:\[)", src))
    group_keys -= HOME_TRUE
    page_keys = set(keys) - group_keys
    assert page_keys == EXPECTED_PAGE_KEYS
    # 无重复（含顶层）
    assert len(keys) == len(set(keys))


def test_menu_home_true_exactly_three():
    src = _read_menu()
    assert src.count('home:true') == 3
    for key in HOME_TRUE:
        assert f"k:'{key}'" in src


def test_menu_dashboard_and_notifications_not_duplicated_in_groups():
    src = _read_menu()
    assert src.count("k:'analytics/dashboard'") == 1
    assert src.count("k:'notifications'") == 1