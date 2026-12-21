# -*- coding: utf-8 -*-
"""通知渠道测试发送：支持 email(SMTP) 与 webhook(钉钉/企业微信/通用)。

配置来自 sys_notify_channel.config（JSON 字符串）：
- email: {"smtp_host": "...", "smtp_port": 465|587, "username": "...", "password": "...", "to": "..."}
- dingtalk: {"webhook": "https://oapi.dingtalk.com/robot/send?access_token=..."}
- wechat: {"webhook": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."}
- 通用 webhook: {"webhook": "http://...", "type": "webhook"}（POST JSON {"text": "..."}）

返回 (ok: bool, message: str)；不抛异常。
"""
import json
import smtplib
from email.mime.text import MIMEText
from email.header import Header
from urllib import request as _urlreq


def _parse_config(raw):
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or '{}') or {}
    except Exception:
        return None


def send_test_message(channel_type, config, title='MES 工厂管家 - 通知渠道测试'):
    """发送一条测试消息。返回 (ok, message)。"""
    cfg = _parse_config(config)
    if cfg is None:
        return False, '渠道配置不是合法 JSON'

    ctype = str(channel_type or '').strip().lower()
    if ctype == 'email':
        host = str(cfg.get('smtp_host') or '').strip()
        to_addr = str(cfg.get('to') or cfg.get('receiver') or '').strip()
        if not host or not to_addr:
            return False, 'email 渠道需要 smtp_host 与 to'
        try:
            port = int(cfg.get('smtp_port') or 465)
        except Exception:
            port = 465
        user = str(cfg.get('username') or '').strip()
        pwd = str(cfg.get('password') or '').strip()
        body = '这是一条来自 MES 工厂管家的测试消息，收到说明渠道配置可用。'
        msg = MIMEText(body, 'plain', 'utf-8')
        msg['Subject'] = Header(title, 'utf-8')
        msg['From'] = user or 'mes@localhost'
        msg['To'] = to_addr
        try:
            if port == 465:
                server = smtplib.SMTP_SSL(host, port, timeout=8)
            else:
                server = smtplib.SMTP(host, port, timeout=8)
                server.starttls()
            try:
                if user and pwd:
                    server.login(user, pwd)
                server.sendmail(msg['From'], [to_addr], msg.as_string())
            finally:
                try:
                    server.quit()
                except Exception:
                    pass
            return True, '测试邮件已发送到 %s' % to_addr
        except Exception as exc:
            return False, '发送邮件失败: %s' % exc

    webhook = str(cfg.get('webhook') or cfg.get('url') or '').strip()
    if not webhook:
        return False, '%s 渠道需要 webhook 地址' % (ctype or 'webhook')
    body = json.dumps({
        'msgtype': 'text',
        'text': {'content': title + '：这是一条来自 MES 工厂管家的测试消息'},
    }).encode('utf-8')
    try:
        req = _urlreq.Request(webhook, data=body, headers={'Content-Type': 'application/json'})
        with _urlreq.urlopen(req, timeout=8) as resp:
            status = getattr(resp, 'status', None) or resp.getcode()
            text = resp.read().decode('utf-8', 'ignore')[:200]
        return True, 'Webhook 已调用（HTTP %s）：%s' % (status, text[:80])
    except Exception as exc:
        return False, '调用 Webhook 失败: %s' % exc
