"""验证限流器在生产环境始终生效,并且 flask-limiter 不可用时自动降级到内置实现。"""
import os
import sys
import time

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'backend'))

import pytest

from app import create_app
from utils import database


import app as app_module
from utils.rate_limiter import SimpleRateLimiter


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # 强制走内置内存限流路径,不依赖 flask-limiter 是否安装
    monkeypatch.setattr(app_module, '_HAS_LIMITER', False)
    monkeypatch.setattr(database, 'DB_PATH', str(tmp_path / 'test.db'))
    database.init_db()
    database._init_extra_tables()
    app = create_app()
    app.config.update(TESTING=True, SECRET_KEY='rate-limit-test')
    # 生产阈值(2000/day + 600/hour,见 backend/app.py)不适合在测试里逐次打满,
    # 这里收紧到 3/minute,仅加速测试;限流与按 IP 隔离的语义完全不变。
    limiter = _find_limiter(app)
    assert limiter is not None, '未找到 SimpleRateLimiter 实例'
    limiter.default_limits = [(3, 60)]
    return app.test_client()


def _find_limiter(app):
    """从 before_request 钩子里反查 SimpleRateLimiter 实例。"""
    for funcs in app.before_request_funcs.values():
        for f in funcs:
            self_ = getattr(f, '__self__', None)
            if isinstance(self_, SimpleRateLimiter):
                return self_
    return None


def test_default_rate_limit_blocks_after_threshold(client):
    """默认限流:同一 IP 连续请求超过阈值(测试用 3/minute)后应被 429 拒绝。"""
    for i in range(3):
        resp = client.get('/api/captcha', environ_overrides={'REMOTE_ADDR': '1.2.3.4'})
        assert resp.status_code == 200, f'第 {i+1} 次请求失败'

    resp = client.get('/api/captcha', environ_overrides={'REMOTE_ADDR': '1.2.3.4'})
    assert resp.status_code == 429
    data = resp.get_json()
    assert data['error'] == 'Too many requests'
    assert 'retry_after' in data


def test_rate_limit_is_per_ip(client):
    """不同 IP 的计数器应独立。"""
    for i in range(4):
        resp = client.get('/api/captcha', environ_overrides={'REMOTE_ADDR': '1.2.3.5'})
    assert resp.status_code == 429

    # 换一个 IP 应被允许
    resp = client.get('/api/captcha', environ_overrides={'REMOTE_ADDR': '1.2.3.6'})
    assert resp.status_code == 200


def test_rate_limiter_window_expires(monkeypatch):
    """窗口过期后同一 IP 可以继续访问(使用短窗口验证)。"""
    from utils import rate_limiter

    # 用 1 per second 的短窗口,避免测试太慢
    class FakeLimiter(rate_limiter.SimpleRateLimiter):
        def __init__(self, **kwargs):
            super().__init__(default_limits=['1 per second'], **kwargs)

    # 临时替换 app 中的 limiter:这里只测单元逻辑
    lim = FakeLimiter(key_func=lambda: 'k')
    lim._storage['k'] = [time.time() - 2.0]  # 2 秒前的请求
    lim._clean_storage(time.time(), 1)
    assert len(lim._storage.get('k', [])) == 0


def test_simple_rate_limiter_cleanup_does_not_crash():
    """清理过期时间戳不应抛异常。"""
    from utils.rate_limiter import SimpleRateLimiter
    limiter = SimpleRateLimiter(default_limits=['1 per hour'])
    # 伪造一些过期数据
    limiter._storage['1.2.3.9'] = [0.0, 1.0, time.time()]
    limiter._clean_storage(time.time(), 3600)
    assert len(limiter._storage.get('1.2.3.9', [])) == 1
