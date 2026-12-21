"""数据备份蓝图"""
import os
import sqlite3
import datetime
from flask import Blueprint, request, jsonify, send_file
from utils.database import get_db, DB_PATH, BASE_DIR
from utils.helpers import admin_required

backup_bp = Blueprint('backup', __name__)

BACKUP_DIR = os.path.join(BASE_DIR, 'backups')
os.makedirs(BACKUP_DIR, exist_ok=True)


@backup_bp.route('/api/backup/list')
@admin_required
def backup_list():
    db = get_db()
    rows = db.execute("SELECT * FROM sys_backup ORDER BY id DESC").fetchall()
    return jsonify({'code': 0, 'data': [dict(r) for r in rows]})


@backup_bp.route('/api/backup/create', methods=['POST'])
@admin_required
def backup_create():
    timestamp = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
    backup_name = f"mes_backup_{timestamp}.db"
    backup_path = os.path.join(BACKUP_DIR, backup_name)

    # sqlite3 backup API 在线备份：包含 WAL 中已提交事务，且与运行中的服务并发安全
    # （直接 copy2 主库文件会漏掉两次 checkpoint 之间的事务）
    src = sqlite3.connect(DB_PATH)
    try:
        dst = sqlite3.connect(backup_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    file_size = os.path.getsize(backup_path)

    db = get_db()
    db.execute("INSERT INTO sys_backup (backup_name, file_path, file_size) VALUES (?,?,?)",
               (backup_name, backup_path, file_size))
    db.commit()
    return jsonify({'code': 0, 'message': '备份成功', 'data': {'name': backup_name}})


@backup_bp.route('/api/backup/restore', methods=['POST'])
@admin_required
def backup_restore():
    d = request.get_json(silent=True) or {}
    backup_id = d.get('id')
    db = get_db()
    backup = db.execute("SELECT * FROM sys_backup WHERE id=?", (backup_id,)).fetchone()
    if not backup:
        return jsonify({'code': 404, 'message': '备份不存在'})

    if not os.path.exists(backup['file_path']):
        return jsonify({'code': 404, 'message': '备份文件不存在'})

    # 通过 backup API 把备份内容逐页写回运行库，避免直接覆盖文件
    # （运行中连接持有文件句柄时 copy2 会失败，且残留 -wal/-shm 可能损坏库）
    src = sqlite3.connect(backup['file_path'])
    try:
        dst = sqlite3.connect(DB_PATH)
        try:
            src.backup(dst)
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()
    return jsonify({'code': 0, 'message': '恢复成功，建议重启服务并核验数据'})


@backup_bp.route('/api/backup/download/<int:backup_id>')
@admin_required
def backup_download(backup_id):
    db = get_db()
    backup = db.execute("SELECT * FROM sys_backup WHERE id=?", (backup_id,)).fetchone()
    if not backup:
        return jsonify({'code': 404, 'message': '备份不存在'})
    return send_file(backup['file_path'], as_attachment=True, download_name=backup['backup_name'])


@backup_bp.route('/api/backup/delete', methods=['POST'])
@admin_required
def backup_delete():
    d = request.get_json(silent=True) or {}
    backup_id = d.get('id')
    if backup_id is None:
        return jsonify({'code': 400, 'message': '缺少备份ID'}), 400
    db = get_db()
    backup = db.execute("SELECT * FROM sys_backup WHERE id=?", (backup_id,)).fetchone()
    if backup and os.path.exists(backup['file_path']):
        os.remove(backup['file_path'])
    db.execute("DELETE FROM sys_backup WHERE id=?", (backup_id,))
    db.commit()
    return jsonify({'code': 0, 'message': '删除成功'})
