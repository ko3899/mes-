"""HTTPS 启动入口（由 start_https.bat 调用）。

原 start_https.bat 把多行 Python 塞进 `py -c "..."`，批处理不支持跨行引号字符串，
导致整个 HTTPS 启动脚本不可用；逻辑迁移到这里，并用 waitress 的编程接口直接
挂证书，不再依赖 waitress-serve 子进程（子进程没有 backend 的 sys.path）。
"""
import logging
import os
import subprocess
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_ROOT = os.path.join(PROJECT_ROOT, 'backend')
for _path in (PROJECT_ROOT, BACKEND_ROOT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

CERT_PATH = os.path.join(PROJECT_ROOT, 'certs', 'server.crt')
KEY_PATH = os.path.join(PROJECT_ROOT, 'certs', 'server.key')


def ensure_certificate():
    if os.path.exists(CERT_PATH) and os.path.exists(KEY_PATH):
        return True
    os.makedirs(os.path.dirname(CERT_PATH), exist_ok=True)
    try:
        subprocess.run([
            'openssl', 'req', '-x509', '-newkey', 'rsa:2048',
            '-keyout', KEY_PATH, '-out', CERT_PATH,
            '-days', '365', '-nodes', '-subj', '/CN=localhost',
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f'自签名证书已生成: {CERT_PATH}')
        return True
    except (OSError, subprocess.CalledProcessError):
        print('[错误] 未安装 OpenSSL 且未提供证书，无法启动 HTTPS', file=sys.stderr)
        return False


def main():
    if not os.environ.get('SECRET_KEY'):
        print('[错误] 生产环境必须设置 SECRET_KEY 环境变量', file=sys.stderr)
        return 1
    if not ensure_certificate():
        return 1

    os.environ.setdefault('MES_ENV', 'production')
    from app import app, init_db, _init_extra_tables
    from utils.database import _create_indexes

    init_db()
    _init_extra_tables()
    _create_indexes()

    from waitress import serve
    logging.basicConfig(level=logging.INFO)
    logging.getLogger(__name__).info('MES工厂管家 HTTPS 模式启动: https://localhost:8443')
    serve(app, host='0.0.0.0', port=8443, threads=8,
          certfile=CERT_PATH, keyfile=KEY_PATH)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
