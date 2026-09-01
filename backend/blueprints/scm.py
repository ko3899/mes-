"""供应链管理蓝图"""
from flask import Blueprint, request, jsonify, session
from utils.database import get_db
from utils.helpers import login_required, permission_required, crud_list, crud_add, crud_update, crud_delete, gen_no
from services.procurement_flow import (
    BusinessError,
    save_purchase_order,
    submit_purchase_order,
    review_purchase_order,
    cancel_purchase_order,
    close_purchase_order,
)

scm_bp = Blueprint('scm', __name__)

_scm_write = permission_required('scm:write')


@scm_bp.route('/api/scm/purchase/list')
@login_required
def purchase_list():
    """采购单列表"""
    db = get_db()
    page = int(request.args.get('page', 1))
    size = int(request.args.get('size', 20))
    offset = (page - 1) * size
    total = db.execute("SELECT COUNT(*) as c FROM inv_inbound WHERE inbound_type='采购'").fetchone()['c']
    rows = db.execute('''SELECT i.*, s.supplier_name FROM inv_inbound i
        LEFT JOIN base_supplier s ON i.supplier=s.supplier_name
        WHERE i.inbound_type='采购' ORDER BY i.id DESC LIMIT ? OFFSET ?''', (size, offset)).fetchall()
    return jsonify({'code': 0, 'data': {'list': [dict(r) for r in rows], 'total': total}})


@scm_bp.route('/api/scm/supplier/eval/list')
@login_required
def supplier_eval_list():
    """供应商评估列表"""
    db = get_db()
    rows = db.execute('''SELECT s.supplier_name, 
        COALESCE(AVG(e.total_score), 0) as avg_score,
        COUNT(e.id) as eval_count
        FROM base_supplier s
        LEFT JOIN qm_supplier_eval e ON s.id=e.supplier_id
        GROUP BY s.id ORDER BY avg_score DESC''').fetchall()
    return jsonify({'code': 0, 'data': [dict(r) for r in rows]})


@scm_bp.route('/api/scm/supplier/ranking')
@login_required
def supplier_ranking():
    """供应商排名"""
    db = get_db()
    rows = db.execute('''SELECT s.supplier_name, s.code,
        COALESCE(AVG(e.total_score), 0) as avg_score,
        COUNT(e.id) as eval_count
        FROM base_supplier s
        LEFT JOIN qm_supplier_eval e ON s.id=e.supplier_id
        WHERE s.status=1
        GROUP BY s.id ORDER BY avg_score DESC''').fetchall()
    return jsonify({'code': 0, 'data': [dict(r) for r in rows]})


@scm_bp.route('/api/scm/purchase/order/list')
@login_required
def purchase_order_list():
    """采购订单列表（scm_purchase_order）"""
    db = get_db()
    try:
        page = max(1, int(request.args.get('page', 1)))
        size = min(500, max(1, int(request.args.get('size', 20))))
    except (TypeError, ValueError):
        return jsonify({'code': 400, 'message': '分页参数必须是整数'}), 400
    offset = (page - 1) * size
    keyword = request.args.get('keyword', '').strip()
    like = f'%{keyword}%'
    if keyword:
        total = db.execute(
            '''SELECT COUNT(*) as c FROM scm_purchase_order o
               LEFT JOIN base_supplier s ON o.supplier_id=s.id
               WHERE o.order_no LIKE ? OR s.supplier_name LIKE ?''',
            (like, like),
        ).fetchone()['c']
        rows = db.execute(
            '''SELECT o.*, s.supplier_name FROM scm_purchase_order o
               LEFT JOIN base_supplier s ON o.supplier_id=s.id
               WHERE o.order_no LIKE ? OR s.supplier_name LIKE ?
               ORDER BY o.id DESC LIMIT ? OFFSET ?''',
            (like, like, size, offset),
        ).fetchall()
    else:
        total = db.execute('SELECT COUNT(*) as c FROM scm_purchase_order').fetchone()['c']
        rows = db.execute(
            '''SELECT o.*, s.supplier_name FROM scm_purchase_order o
               LEFT JOIN base_supplier s ON o.supplier_id=s.id
               ORDER BY o.id DESC LIMIT ? OFFSET ?''',
            (size, offset),
        ).fetchall()
    return jsonify({'code': 0, 'data': {'list': [dict(r) for r in rows], 'total': total}})


@scm_bp.route('/api/scm/purchase/save', methods=['POST'])
@_scm_write
def purchase_save():
    """采购订单保存（新建或编辑草稿/驳回单）"""
    db = get_db()
    try:
        result = save_purchase_order(
            db, request.get_json(silent=True) or {}, session.get('user_id'),
        )
    except BusinessError as exc:
        return jsonify({'code': exc.status, 'message': str(exc)}), exc.status
    return jsonify({'code': 0, 'message': '保存成功', 'data': result})


@scm_bp.route('/api/scm/purchase/<int:order_id>/submit', methods=['POST'])
@_scm_write
def purchase_submit(order_id):
    """采购订单提交审核"""
    db = get_db()
    try:
        result = submit_purchase_order(db, order_id, session.get('user_id'))
    except BusinessError as exc:
        return jsonify({'code': exc.status, 'message': str(exc)}), exc.status
    return jsonify({'code': 0, 'message': '提交成功', 'data': result})


@scm_bp.route('/api/scm/purchase/<int:order_id>/review', methods=['POST'])
@_scm_write
def purchase_review(order_id):
    """采购订单审核（通过/驳回）"""
    db = get_db()
    payload = request.get_json(silent=True) or {}
    approved = payload.get('approved')
    if not isinstance(approved, bool):
        return jsonify({'code': 400, 'message': '缺少审核结果 approved（true/false）'}), 400
    try:
        result = review_purchase_order(
            db, order_id, approved, session.get('user_id'), payload.get('reason') or '',
        )
    except BusinessError as exc:
        return jsonify({'code': exc.status, 'message': str(exc)}), exc.status
    return jsonify({'code': 0, 'message': '审核通过' if approved else '已驳回', 'data': result})


@scm_bp.route('/api/scm/purchase/<int:order_id>/cancel', methods=['POST'])
@_scm_write
def purchase_cancel(order_id):
    """采购订单取消"""
    db = get_db()
    payload = request.get_json(silent=True) or {}
    reason = (payload.get('reason') or '').strip()
    if not reason:
        return jsonify({'code': 400, 'message': '取消原因不能为空'}), 400
    try:
        result = cancel_purchase_order(db, order_id, session.get('user_id'), reason)
    except BusinessError as exc:
        return jsonify({'code': exc.status, 'message': str(exc)}), exc.status
    return jsonify({'code': 0, 'message': '已取消', 'data': result})


@scm_bp.route('/api/scm/purchase/<int:order_id>/close', methods=['POST'])
@_scm_write
def purchase_close(order_id):
    """采购订单关闭"""
    db = get_db()
    payload = request.get_json(silent=True) or {}
    reason = (payload.get('reason') or '').strip()
    if not reason:
        return jsonify({'code': 400, 'message': '关闭原因不能为空'}), 400
    try:
        result = close_purchase_order(db, order_id, session.get('user_id'), reason)
    except BusinessError as exc:
        return jsonify({'code': exc.status, 'message': str(exc)}), exc.status
    return jsonify({'code': 0, 'message': '已关闭', 'data': result})
