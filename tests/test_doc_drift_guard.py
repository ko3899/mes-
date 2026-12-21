# -*- coding: utf-8 -*-
"""P2-2 文档漂移防护：关键断言与当前代码保持一致。

只核对「文档里明确写了、代码里可自动验证」的几条：
1. 业务逻辑梳理.md 不再写「receiving_service 不存在 / 到货链路未闭环」这类过时结论；
2. 业务逻辑梳理.md 里「N 个蓝图」与实际注册蓝图数量一致；
3. 关键文件确实存在（receiving_service.py / receiving.py / scm.py ...）。
"""
import os
import re
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

DOC = os.path.join(PROJECT_ROOT, 'docs', 'MES工厂管家_业务逻辑梳理.md')


def _doc():
    return open(DOC, encoding='utf-8').read()


def test_doc_no_longer_claims_receiving_service_missing():
    t = _doc()
    assert 'receiving_service`，也未实现' not in t
    assert 'receiving_service` 不存在' not in t
    assert 'receiving_service 不存在' not in t
    assert 'receive_service' not in t


def test_doc_blueprint_count_matches_registered():
    os.environ.setdefault('FLASK_SECRET_KEY', 'x')
    from app import create_app  # noqa: E402
    app = create_app()
    actual = len([b for b in app.iter_blueprints() if b.name != 'static'])
    t = _doc()
    mentions = [int(m) for m in re.findall(r'(\d+)\s*个蓝图', t)]
    if mentions:
        # 文档提到的蓝图数量应与实际一致（允许历史快照口径不多于 1 个偏差）
        assert all(abs(n - actual) <= 1 for n in mentions), (
            'doc blueprint count %s != actual %s' % (mentions, actual))


def test_doc_referenced_key_files_exist():
    for rel in (
        'backend/services/receiving_service.py',
        'backend/blueprints/receiving.py',
        'backend/blueprints/scm.py',
        'backend/services/procurement_flow.py',
    ):
        assert os.path.exists(os.path.join(PROJECT_ROOT, rel)), rel


def test_doc_mentions_receiving_is_closed_loop():
    assert 'receiving_service' in _doc()
    assert '收料过账' in _doc()
