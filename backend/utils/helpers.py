"""辅助函数模块"""
import datetime
import hashlib
import hmac
import json
import re
import secrets
from functools import wraps
from flask import session, jsonify, request
from .database import get_db
from .db_errors import INTEGRITY_ERRORS, is_unique_violation


def escape_like(keyword):
    """转义 LIKE 通配符，防止 %/_ 被用户输入放大搜索范围。"""
    if keyword is None:
        return ''
    return keyword.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def hash_password(password, salt=None):
    """Hash a password with PBKDF2-SHA256 and a per-password salt."""
    if salt is None:
        salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode(),
        salt.encode(),
        100000,
    )
    return f"{salt}${password_hash.hex()}"


def verify_password(password, stored_hash):
    """Verify PBKDF2 hashes while retaining legacy MD5 compatibility."""
    if '$' not in stored_hash:
        return hmac.compare_digest(
            hashlib.md5(password.encode()).hexdigest(), stored_hash or ''
        )
    salt, _ = stored_hash.split('$', 1)
    return hmac.compare_digest(hash_password(password, salt), stored_hash)


def _validate_column_name(name):
    """验证列名是否安全（只允许字母数字下划线）"""
    return bool(re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', name))


def _get_table_columns(table):
    """获取表的列名列表"""
    db = get_db()
    try:
        cols = db.execute(f"PRAGMA table_info({table})").fetchall()
        return {c[1] for c in cols}
    except:
        return set()


def _legacy_login_required(f):
    # Session claims are only a pointer; authorization uses the live database row.
    """登录验证装饰器"""
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'code': 401, 'message': '请先登录'}), 401
        return f(*args, **kwargs)
    return decorated


def _legacy_admin_required(f):
    """仅允许管理员执行操作。"""
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'code': 401, 'message': '请先登录'}), 401
        if session.get('username') != 'admin':
            return jsonify({'code': 403, 'message': '仅管理员可执行此操作'}), 403
        return f(*args, **kwargs)
    return decorated


def _legacy_permission_required(*perms):
    """权限验证装饰器"""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if 'user_id' not in session:
                return jsonify({'code': 401, 'message': '请先登录'}), 401
            # 管理员拥有所有权限
            if session.get('username') == 'admin':
                return f(*args, **kwargs)
            required = {str(perm).strip() for perm in perms if str(perm).strip()}
            if not required:
                return jsonify({'code': 403, 'message': '无权限'}), 403
            # 检查用户权限
            db = get_db()
            user = db.execute("SELECT role_id FROM sys_user WHERE id=?", (session['user_id'],)).fetchone()
            if not user:
                return jsonify({'code': 403, 'message': '用户不存在'}), 403
            role = db.execute("SELECT menu_ids FROM sys_role WHERE id=?", (user['role_id'],)).fetchone()
            if not role:
                return jsonify({'code': 403, 'message': '无权限'}), 403
            raw_permissions = role['menu_ids']
            if not isinstance(raw_permissions, str) or not raw_permissions.strip():
                return jsonify({'code': 403, 'message': '无权限'}), 403
            raw_permissions = raw_permissions.strip()
            try:
                parsed_permissions = json.loads(raw_permissions)
                if not isinstance(parsed_permissions, list):
                    return jsonify({'code': 403, 'message': '无权限'}), 403
            except (json.JSONDecodeError, TypeError):
                if raw_permissions.startswith(('[', '{')):
                    return jsonify({'code': 403, 'message': '无权限'}), 403
                parsed_permissions = raw_permissions.split(',')
            granted = {
                str(permission).strip()
                for permission in parsed_permissions
                if str(permission).strip()
            }
            if required.isdisjoint(granted):
                return jsonify({'code': 403, 'message': '无权限'}), 403
            return f(*args, **kwargs)
        return decorated
    return decorator


# Authorization is intentionally defined again here to keep all existing imports
# compatible while replacing the old session-only checks.
def _remove_online_user(user_id):
    try:
        from blueprints.sys_ext import remove_online_user
        remove_online_user(user_id)
    except Exception:
        pass


def _load_session_user():
    """Load the live user and role so stale sessions cannot bypass status changes."""
    user_id = session.get('user_id')
    if not user_id:
        return None, (jsonify({'code': 401, 'message': '请先登录'}), 401)
    db = get_db()
    user = db.execute(
        """SELECT u.*, r.role_key, r.menu_ids,
                  COALESCE(r.status, 0) AS role_status
           FROM sys_user u LEFT JOIN sys_role r ON r.id=u.role_id
           WHERE u.id=?""",
        (user_id,),
    ).fetchone()
    if not user:
        session.clear()
        _remove_online_user(user_id)
        return None, (jsonify({'code': 401, 'message': '用户不存在'}), 401)
    if not user['status']:
        session.clear()
        _remove_online_user(user_id)
        return None, (jsonify({'code': 403, 'message': '账号已停用'}), 403)
    if session.get('username') is None:
        session['username'] = user['username']
    try:
        from blueprints.sys_ext import touch_online_user
        touch_online_user(user['id'], user['username'], request.remote_addr)
    except Exception:
        pass
    return user, None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        _, error = _load_session_user()
        if error:
            return error
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user, error = _load_session_user()
        if error:
            return error
        # A tampered/stale username claim must not gain an administrative view.
        if session.get('username') not in (None, user['username']):
            return jsonify({'code': 403, 'message': '会话用户信息已失效，请重新登录'}), 403
        if user['role_key'] != 'admin' or not user['role_status']:
            return jsonify({'code': 403, 'message': '仅管理员可执行此操作'}), 403
        return f(*args, **kwargs)
    return decorated


def permission_required(*perms):
    def _legacy_read_aliases(required):
        """Translate legacy menu list permissions to read-only access."""
        aliases = set()
        for perm in required:
            if perm == 'base:read':
                aliases.update({
                    'base:route:list', 'base:product:list', 'base:bom:list',
                    'base:process:list', 'base:defect:list', 'base:unit:list',
                    'base:workshop:list',
                })
            elif perm == 'inv:read':
                aliases.update({'inv:inbound:list', 'inv:outbound:list', 'inv:balance:list'})
            elif perm.startswith('prod:') and perm.endswith(':read'):
                resource = perm[len('prod:'):-len(':read')]
                aliases.add(f'prod:{resource}:list')
        return aliases

    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            user, error = _load_session_user()
            if error:
                return error
            required = {str(perm).strip() for perm in perms if str(perm).strip()}
            if not required:
                return jsonify({'code': 403, 'message': '无权限'}), 403
            if user['role_key'] == 'admin' and user['role_status']:
                return f(*args, **kwargs)
            if not user['role_id'] or not user['role_status']:
                return jsonify({'code': 403, 'message': '无权限'}), 403
            raw_permissions = user['menu_ids']
            if not isinstance(raw_permissions, str) or not raw_permissions.strip():
                return jsonify({'code': 403, 'message': '无权限'}), 403
            raw_permissions = raw_permissions.strip()
            try:
                parsed_permissions = json.loads(raw_permissions)
                if not isinstance(parsed_permissions, list):
                    return jsonify({'code': 403, 'message': '无权限'}), 403
            except (json.JSONDecodeError, TypeError):
                if raw_permissions.startswith(('[', '{')):
                    return jsonify({'code': 403, 'message': '无权限'}), 403
                parsed_permissions = raw_permissions.split(',')
            granted = {str(p).strip() for p in parsed_permissions if str(p).strip()}
            if required.isdisjoint(granted) and _legacy_read_aliases(required).isdisjoint(granted):
                return jsonify({'code': 403, 'message': '无权限'}), 403
            return f(*args, **kwargs)
        return decorated
    return decorator


def gen_no_in_transaction(db, prefix):
    """在调用方已经开启的事务中生成编号，不自行提交。"""
    from .database import DB_TYPE
    # PostgreSQL 下必须锁定计数行，否则并发取号读到同一 current_no 导致单号重复
    lock_clause = ' FOR UPDATE' if DB_TYPE == 'postgresql' else ''
    row = db.execute(
        f"SELECT * FROM sys_numbering WHERE entity_type=?{lock_clause}",
        (prefix,),
    ).fetchone()
    if not row:
        db.execute(
            """INSERT INTO sys_numbering
               (prefix, entity_type, current_no, digit_count)
               VALUES (?,?,1,6)""",
            (prefix, prefix),
        )
        no = 1
        digits = 6
    else:
        no = row['current_no'] + 1
        digits = row['digit_count']
        db.execute(
            "UPDATE sys_numbering SET current_no=? WHERE entity_type=?",
            (no, prefix),
        )
    today = datetime.datetime.now().strftime('%Y%m%d')
    return f"{prefix}{today}{str(no).zfill(digits)}"


def gen_no(prefix):
    """生成编号（原子操作，防止竞态条件）"""
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        number = gen_no_in_transaction(db, prefix)
        db.commit()
        return number
    except Exception:
        db.rollback()
        raise


def crud_list(table, params):
    """通用列表查询（带列名验证）"""
    db = get_db()
    try:
        page = max(1, int(params.get('page', 1)))
        size = min(500, max(1, int(params.get('size', 20))))
    except (TypeError, ValueError):
        return {'code': 400, 'message': '分页参数必须是整数'}
    offset = (page - 1) * size

    # 获取表的列名
    valid_columns = _get_table_columns(table)

    where = " WHERE 1=1"
    args = []
    keyword = params.get('keyword', '')
    for key, val in params.items():
        if key in ('page', 'size', 'sort', 'order', 'keyword'):
            continue
        if val is not None and val != '':
            # 验证列名
            if not _validate_column_name(key) or key not in valid_columns:
                continue
            where += f" AND {key}=?"
            args.append(val)

    if keyword:
        try:
            cols_info = db.execute(f"PRAGMA table_info({table})").fetchall()
            text_cols = [c[1] for c in cols_info if c[2] == 'TEXT']
            if text_cols:
                like_parts = [f"{col} LIKE ? ESCAPE '\\'" for col in text_cols[:5]]
                where += f" AND ({' OR '.join(like_parts)})"
                like_val = f"%{escape_like(keyword)}%"
                args.extend([like_val] * len(like_parts))
        except:
            pass

    total = db.execute(f"SELECT COUNT(*) as cnt FROM {table}{where}", args).fetchone()['cnt']

    requested_sort = params.get('sort')
    sort = requested_sort or 'id'
    order = str(params.get('order', 'DESC')).upper()
    # 验证排序列名
    if not _validate_column_name(sort) or sort not in valid_columns:
        sort = 'id'
    if order not in ('ASC', 'DESC'):
        order = 'DESC'

    if not requested_sort:
        from utils.table_order import ORDERABLE_TABLES
        table_key = next((key for key, value in ORDERABLE_TABLES.items() if value == table), None)
    else:
        table_key = None

    if table_key:
        rows = db.execute(
            f'''SELECT * FROM {table}{where}
                ORDER BY CASE WHEN (
                    SELECT position FROM sys_table_order
                    WHERE table_key=? AND record_id={table}.id
                ) IS NULL THEN 1 ELSE 0 END,
                (SELECT position FROM sys_table_order
                 WHERE table_key=? AND record_id={table}.id) ASC,
                id DESC LIMIT ? OFFSET ?''',
            args + [table_key, table_key, size, offset],
        ).fetchall()
    else:
        rows = db.execute(
            f"SELECT * FROM {table}{where} ORDER BY {sort} {order} LIMIT ? OFFSET ?",
            args + [size, offset],
        ).fetchall()

    return {'code': 0, 'data': {'list': [dict(r) for r in rows], 'total': total, 'page': page, 'size': size}}


def crud_add(table, data):
    """通用添加（带列名验证）"""
    if not isinstance(data, dict):
        return {'code': 400, 'message': '请求数据必须是JSON对象'}
    db = get_db()
    valid_columns = _get_table_columns(table)
    
    # 只允许表中存在的列
    keys = [k for k in data.keys() if k != 'id' and _validate_column_name(k) and k in valid_columns]
    if not keys:
        return {'code': 400, 'message': '无有效字段'}
    
    vals = [data[k] for k in keys]
    placeholders = ','.join(['?'] * len(keys))
    columns = ','.join(keys)

    try:
        cursor = db.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", vals)
        db.commit()
        return {'code': 0, 'data': {'id': cursor.lastrowid}, 'message': '添加成功'}
    except INTEGRITY_ERRORS as e:
        if is_unique_violation(e):
            return {'code': 400, 'message': f'数据重复: {str(e).split(":")[-1].strip()}'}
        return {'code': 400, 'message': f'数据约束错误: {str(e)}'}
    except Exception as e:
        return {'code': 500, 'message': '添加失败，请检查数据格式'}


def crud_update(table, data):
    """通用更新（带列名验证）"""
    if not isinstance(data, dict):
        return {'code': 400, 'message': '请求数据必须是JSON对象'}
    db = get_db()
    id = data.get('id')
    if not id:
        return {'code': 400, 'message': '缺少id'}

    valid_columns = _get_table_columns(table)
    
    # 只允许表中存在的列
    keys = [k for k in data.keys() if k != 'id' and _validate_column_name(k) and k in valid_columns]
    if not keys:
        return {'code': 400, 'message': '无有效字段'}
    
    vals = [data[k] for k in keys]
    sets = ','.join([f"{k}=?" for k in keys])

    try:
        cursor = db.execute(f"UPDATE {table} SET {sets} WHERE id=?", vals + [id])
        if cursor.rowcount == 0:
            db.rollback()
            return {'code': 404, 'message': '记录不存在'}
        db.commit()
        return {'code': 0, 'message': '修改成功'}
    except INTEGRITY_ERRORS as e:
        if is_unique_violation(e):
            return {'code': 400, 'message': f'数据重复: {str(e).split(":")[-1].strip()}'}
        return {'code': 400, 'message': f'数据约束错误: {str(e)}'}
    except Exception as e:
        return {'code': 500, 'message': '修改失败，请检查数据格式'}


def crud_delete(table, id):
    """通用删除（带引用检查与友好提示）"""
    if id in (None, ''):
        return {'code': 400, 'message': '缺少id'}
    db = get_db()
    try:
        guards = _REFERENCE_GUARDS.get(table)
        if guards:
            refs = []
            for ref_table, ref_col, label in guards:
                try:
                    cnt = db.execute(
                        f'SELECT COUNT(*) FROM {ref_table} WHERE {ref_col}=?', (id,)
                    ).fetchone()
                except Exception:
                    continue
                n = int(cnt[0]) if cnt else 0
                if n:
                    refs.append('%s %d 条' % (label, n))
            if refs:
                db.rollback()
                return {'code': 400, 'message': '该%s已被引用（%s），无法删除。请先解除引用，或将记录状态改为禁用' % (
                    _TABLE_CN.get(table, '记录'), '、'.join(refs))}
        cursor = db.execute(f"DELETE FROM {table} WHERE id=?", (id,))
        if cursor.rowcount == 0:
            db.rollback()
            return {'code': 404, 'message': '记录不存在'}
        db.commit()
        return {'code': 0, 'message': '删除成功'}
    except Exception as e:
        return {'code': 500, 'message': '删除失败，请检查数据'}


# 通用删除引用检查映射：表 -> [(引用表, 引用列, 业务名称)]
_REFERENCE_GUARDS = {
    'base_workshop': [
        ('base_process', 'workshop_id', '工序'),
        ('base_process_route', 'workshop_id', '工艺路线'),
        ('prod_batch', 'workshop_id', '生产批次'),
        ('prod_workorder', 'workshop_id', '工单'),
        ('base_workstation', 'workshop_id', '工位'),
    ],
    'base_process': [
        ('base_process_route_detail', 'process_id', '工艺路线步骤'),
        ('base_workstation', 'process_id', '工位'),
        ('prod_workorder_route_step', 'process_id', '冻结路线步骤'),
    ],
    'base_product': [
        ('base_bom', 'product_id', 'BOM(作为成品)'),
        ('base_bom', 'material_id', 'BOM(作为物料)'),
        ('prod_sales_order_item', 'product_id', '销售订单明细'),
        ('prod_workorder', 'product_id', '工单'),
        ('inv_balance', 'product_id', '库存余额'),
    ],
    'base_customer': [
        ('prod_sales_order', 'customer_id', '销售订单'),
    ],
    'base_supplier': [
        ('scm_purchase_order', 'supplier_id', '采购订单'),
    ],
    'base_process_route': [
        ('prod_workorder', 'route_id', '工单'),
    ],
    'base_defect': [
        ('prod_report', 'defect_id', '报工记录'),
    ],
}

_TABLE_CN = {
    'base_workshop': '车间',
    'base_process': '工序',
    'base_product': '产品',
    'base_customer': '客户',
    'base_supplier': '供应商',
    'base_process_route': '工艺路线',
    'base_defect': '不良品项',
}


def sanitize_filename(filename):
    """安全处理文件名，防止路径穿越"""
    from werkzeug.utils import secure_filename
    return secure_filename(filename)
