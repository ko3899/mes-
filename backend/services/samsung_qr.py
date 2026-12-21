"""三星中框二维码（15 位）编码规则。

规则来源：《三星项目二维码编码规则.xlsx》（年份、月份、日期的编码表在该文件的
嵌入图片中，已解码固化到本模块）。

15 位结构（从左到右）::

    供应商CODE(1) 生产地(1) 镭雕机台后5位(5) 班次(1) 年(1) 月(1) 日(1) 出货码(4)

编码表：

* 供应商CODE：B=BYD / E=Everwin
* 生产地：2=BYD惠州·Everwin东莞 / V=BYD西安
* 班次：1=白班 / 2=晚班
* 年：2020=N 2021=P 2022=R 2023=S 2024=T 2025=V 2026=W（可在后台维护）
* 月：1-9 用数字，10=A 11=B 12=C
* 日：1-9 用数字，10=A…17=H，18=J（跳过 I），19=K…22=N，23=P（跳过 O），
  24=Q…27=T，28=V（跳过 U），29=W 30=X 31=Y
* 出货码：4 位数字，1 个=0001、100 个=0100、1000 个=1000，2000 以上由长盈内部定义
"""
import json
from datetime import date as _date
from datetime import datetime as _datetime

CODE_LENGTH = 15

SUPPLIER_CODES = {'B': 'BYD', 'E': 'Everwin'}
PLACE_CODES = {'2': 'BYD惠州/Everwin东莞', 'V': 'BYD西安'}
SHIFT_CODES = {1: '白班', 2: '晚班'}

YEAR_ENCODE = {
    2020: 'N', 2021: 'P', 2022: 'R', 2023: 'S',
    2024: 'T', 2025: 'V', 2026: 'W',
}
YEAR_DECODE = {code: year for year, code in YEAR_ENCODE.items()}

MONTH_ENCODE = {**{month: str(month) for month in range(1, 10)},
                10: 'A', 11: 'B', 12: 'C'}
MONTH_DECODE = {code: month for month, code in MONTH_ENCODE.items()}

DAY_ENCODE = {
    **{day: str(day) for day in range(1, 10)},
    10: 'A', 11: 'B', 12: 'C', 13: 'D', 14: 'E', 15: 'F', 16: 'G', 17: 'H',
    18: 'J', 19: 'K', 20: 'L', 21: 'M', 22: 'N', 23: 'P', 24: 'Q', 25: 'R',
    26: 'S', 27: 'T', 28: 'V', 29: 'W', 30: 'X', 31: 'Y',
}
DAY_DECODE = {code: day for day, code in DAY_ENCODE.items()}


class SamsungQrError(ValueError):
    """三星二维码编码/解码参数不合法。"""


def _require(condition, message):
    if not condition:
        raise SamsungQrError(message)


def encode(supplier_code, production_place, device_code, shift, on_date, shipping_no,
           year_codes=None):
    """按三星规则生成 15 位二维码内容。

    :param supplier_code: 'B'（BYD）或 'E'（Everwin）
    :param production_place: '2'（惠州/东莞）或 'V'（西安）
    :param device_code: 镭雕机台编号，取后 5 位（如 'V0005' → 'V0005'）
    :param shift: 1=白班 / 2=晚班
    :param on_date: datetime.date 或 'YYYY-MM-DD'
    :param shipping_no: 出货码序号 1-9999，输出为 4 位数字
    :param year_codes: 可选自定义年份编码表 {年份: 字母}，默认用内置表
    """
    year_table = year_codes or YEAR_ENCODE
    supplier = str(supplier_code or '').strip().upper()
    _require(supplier in SUPPLIER_CODES,
             '供应商CODE只能是 B（BYD）或 E（Everwin）')
    place = str(production_place or '').strip().upper()
    _require(place in PLACE_CODES, '生产地只能是 2（惠州/东莞）或 V（西安）')

    device = str(device_code or '').strip().upper()
    _require(len(device) >= 5, '镭雕机台编号至少需要 5 位')
    device = device[-5:]
    _require(device.isalnum(), '镭雕机台后 5 位必须是字母或数字')

    try:
        shift_value = int(shift)
    except (TypeError, ValueError):
        raise SamsungQrError('班次只能是 1（白班）或 2（晚班）')
    _require(shift_value in SHIFT_CODES, '班次只能是 1（白班）或 2（晚班）')

    if isinstance(on_date, str):
        try:
            on_date = _datetime.strptime(on_date.strip(), '%Y-%m-%d').date()
        except ValueError:
            raise SamsungQrError('日期格式应为 YYYY-MM-DD')
    _require(isinstance(on_date, _date), '日期不合法')

    year_code = year_table.get(on_date.year)
    _require(year_code is not None,
             '年份 %s 不在编码表内（请在后台三星二维码规则中补充）' % on_date.year)
    month_code = MONTH_ENCODE.get(on_date.month)
    day_code = DAY_ENCODE.get(on_date.day)
    _require(month_code is not None and day_code is not None, '日期不合法')

    try:
        shipping_value = int(shipping_no)
    except (TypeError, ValueError):
        raise SamsungQrError('出货码必须是整数')
    _require(1 <= shipping_value <= 9999, '出货码必须在 1-9999 之间')

    code = '%s%s%s%d%s%s%s%04d' % (
        supplier, place, device, shift_value,
        year_code, month_code, day_code, shipping_value,
    )
    _require(len(code) == CODE_LENGTH, '生成的二维码长度异常')
    return code


def decode(code, year_codes=None):
    """解析并校验 15 位三星二维码，返回各字段。不合法时抛 SamsungQrError。"""
    if year_codes:
        year_decode = {letter: year for year, letter in year_codes.items()}
    else:
        year_decode = YEAR_DECODE
    text = str(code or '').strip().upper()
    _require(len(text) == CODE_LENGTH,
             '二维码长度必须为 %d 位，当前 %d 位' % (CODE_LENGTH, len(text)))

    supplier = text[0]
    place = text[1]
    device = text[2:7]
    shift_ch = text[7]
    year_ch = text[8]
    month_ch = text[9]
    day_ch = text[10]
    shipping = text[11:15]

    _require(supplier in SUPPLIER_CODES, '供应商CODE不合法: %s' % supplier)
    _require(place in PLACE_CODES, '生产地不合法: %s' % place)
    _require(device.isalnum(), '镭雕机台后5位不合法: %s' % device)
    _require(shift_ch in ('1', '2'), '班次不合法: %s' % shift_ch)
    _require(year_ch in year_decode, '年份编码不合法: %s' % year_ch)
    _require(month_ch in MONTH_DECODE, '月份编码不合法: %s' % month_ch)
    _require(day_ch in DAY_DECODE, '日期编码不合法: %s' % day_ch)
    _require(shipping.isdigit(), '出货码必须是4位数字: %s' % shipping)

    year = year_decode[year_ch]
    month = MONTH_DECODE[month_ch]
    day = DAY_DECODE[day_ch]
    shift_value = int(shift_ch)
    return {
        'code': text,
        'supplier_code': supplier,
        'supplier': SUPPLIER_CODES[supplier],
        'production_place': place,
        'place_name': PLACE_CODES[place],
        'device_code': device,
        'shift': shift_value,
        'shift_name': SHIFT_CODES[shift_value],
        'year': year,
        'month': month,
        'day': day,
        'date': '%04d-%02d-%02d' % (year, month, day),
        'shipping_no': int(shipping),
    }


def is_valid(code):
    """校验二维码，返回 (是否合法, 错误信息)。"""
    try:
        decode(code)
        return True, None
    except SamsungQrError as exc:
        return False, str(exc)


# ==================== 后台配置（sys_config 键值 + sys_numbering 计数器） ====================

SETTING_KEYS = {
    'supplier_code': 'samsung_qr.supplier_code',
    'production_place': 'samsung_qr.production_place',
    'device_endpoint_id': 'samsung_qr.device_endpoint_id',
    'default_shift': 'samsung_qr.default_shift',
    'year_codes': 'samsung_qr.year_codes',
}
SHIPPING_ENTITY = 'SAMSUNG_SHIPPING'
SHIPPING_PREFIX = 'SHIP'
SHIPPING_DIGITS = 4


def _read_config_rows(db):
    keys = tuple(SETTING_KEYS.values())
    placeholders = ','.join(['?'] * len(keys))
    rows = db.execute(
        'SELECT config_key, config_value FROM sys_config WHERE config_key IN (%s)'
        % placeholders,
        keys,
    ).fetchall()
    return {row['config_key']: row['config_value'] for row in rows}


def _parse_year_codes(raw):
    """解析年份编码表 JSON，非法时抛 SamsungQrError。空值回退内置表。"""
    if raw is None or str(raw).strip() == '':
        return dict(YEAR_ENCODE)
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        raise SamsungQrError('年份编码表必须是合法 JSON')
    _require(isinstance(data, dict) and data, '年份编码表必须是非空 JSON 对象')
    result, used = {}, {}
    for key, value in data.items():
        try:
            year = int(str(key).strip())
        except (TypeError, ValueError):
            raise SamsungQrError('年份编码表的键必须是四位年份: %s' % key)
        _require(2000 <= year <= 2999, '年份超出范围: %s' % key)
        letter = str(value or '').strip().upper()
        _require(len(letter) == 1 and letter.isalpha(),
                 '年份 %s 的编码必须是单个字母' % key)
        _require(letter not in used,
                 '字母 %s 被年份 %s 和 %s 重复使用' % (letter, used.get(letter), year))
        used[letter] = year
        result[year] = letter
    return result


def _resolve_device_code(db, endpoint_id, strict=True):
    """把镭雕端点 id 解析为设备编号（取后 5 位由 encode 负责）。"""
    if not endpoint_id:
        if strict:
            raise SamsungQrError('请先在后台「机台通讯 → 三星二维码规则」配置镭雕机台')
        return None
    row = db.execute(
        '''SELECT q.code AS device_code, e.machine_type
           FROM iot_machine_endpoint e JOIN eqp_ledger q ON q.id=e.equipment_id
           WHERE e.id=?''',
        (int(endpoint_id),),
    ).fetchone()
    if row is None:
        if strict:
            raise SamsungQrError('配置的镭雕机台端点不存在，请重新选择')
        return None
    if str(row['machine_type'] or 'aim') != 'laser':
        if strict:
            raise SamsungQrError('所选端点不是镭雕机台类型')
        return None
    code = str(row['device_code'] or '').strip()
    if len(code) < 5:
        if strict:
            raise SamsungQrError('镭雕机台设备编号至少需要 5 位')
        return None
    return code


def load_settings(db, strict=False):
    """读取三星二维码后台配置。strict=True 时配置缺失/非法直接抛错。"""
    rows = _read_config_rows(db)
    supplier = str(rows.get(SETTING_KEYS['supplier_code']) or 'E').strip().upper()
    place = str(rows.get(SETTING_KEYS['production_place']) or '2').strip().upper()
    if supplier not in SUPPLIER_CODES:
        if strict:
            raise SamsungQrError('配置的供应商CODE不合法: %s' % supplier)
        supplier = 'E'
    if place not in PLACE_CODES:
        if strict:
            raise SamsungQrError('配置的生产地不合法: %s' % place)
        place = '2'
    try:
        shift = int(rows.get(SETTING_KEYS['default_shift']) or 1)
    except (TypeError, ValueError):
        shift = 1
    if shift not in SHIFT_CODES:
        shift = 1
    year_codes = _parse_year_codes(rows.get(SETTING_KEYS['year_codes']))
    endpoint_raw = rows.get(SETTING_KEYS['device_endpoint_id'])
    try:
        endpoint_id = int(endpoint_raw) if endpoint_raw not in (None, '') else None
    except (TypeError, ValueError):
        endpoint_id = None
    device_code = _resolve_device_code(db, endpoint_id, strict=strict)
    return {
        'supplier_code': supplier,
        'production_place': place,
        'device_endpoint_id': endpoint_id,
        'device_code': device_code,
        'default_shift': shift,
        'year_codes': {str(year): letter for year, letter in sorted(year_codes.items())},
    }


def save_settings(db, payload):
    """校验并保存配置到 sys_config；出货码计数器可选重置。"""
    supplier = str(payload.get('supplier_code') or '').strip().upper()
    _require(supplier in SUPPLIER_CODES, '供应商CODE只能是 B（BYD）或 E（Everwin）')
    place = str(payload.get('production_place') or '').strip().upper()
    _require(place in PLACE_CODES, '生产地只能是 2（惠州/东莞）或 V（西安）')
    try:
        shift = int(payload.get('default_shift', 1))
    except (TypeError, ValueError):
        raise SamsungQrError('默认班次只能是 1（白班）或 2（晚班）')
    _require(shift in SHIFT_CODES, '默认班次只能是 1（白班）或 2（晚班）')

    endpoint_raw = payload.get('device_endpoint_id')
    try:
        endpoint_id = int(endpoint_raw) if endpoint_raw not in (None, '') else None
    except (TypeError, ValueError):
        raise SamsungQrError('镭雕机台选择不合法')
    _require(endpoint_id is not None, '请选择镭雕机台')
    _resolve_device_code(db, endpoint_id, strict=True)

    raw_years = payload.get('year_codes')
    if isinstance(raw_years, (dict, list)):
        raw_years = json.dumps(raw_years, ensure_ascii=False)
    year_codes = _parse_year_codes(raw_years)

    reset_value = payload.get('shipping_counter')
    reset_no = None
    if reset_value not in (None, ''):
        try:
            reset_no = int(reset_value)
        except (TypeError, ValueError):
            raise SamsungQrError('出货码计数器必须是非负整数')
        _require(0 <= reset_no <= 9999, '出货码计数器必须在 0-9999 之间')

    entries = [
        (SETTING_KEYS['supplier_code'], supplier, 'string',
         '三星二维码：供应商CODE（B=BYD / E=Everwin）'),
        (SETTING_KEYS['production_place'], place, 'string',
         '三星二维码：生产地（2=惠州/东莞，V=西安）'),
        (SETTING_KEYS['device_endpoint_id'], str(endpoint_id), 'number',
         '三星二维码：镭雕机台端点ID'),
        (SETTING_KEYS['default_shift'], str(shift), 'number',
         '三星二维码：默认班次（1=白班 / 2=晚班）'),
        (SETTING_KEYS['year_codes'],
         json.dumps({str(year): letter for year, letter in sorted(year_codes.items())},
                    ensure_ascii=False), 'json', '三星二维码：年份编码表 JSON'),
    ]
    try:
        for key, value, value_type, description in entries:
            exists = db.execute(
                'SELECT id FROM sys_config WHERE config_key=?', (key,)
            ).fetchone()
            if exists:
                db.execute(
                    '''UPDATE sys_config SET config_value=?, config_type=?, description=?,
                       updated_at=CURRENT_TIMESTAMP WHERE config_key=?''',
                    (value, value_type, description, key),
                )
            else:
                db.execute(
                    '''INSERT INTO sys_config(config_key, config_value, config_type, description)
                       VALUES(?,?,?,?)''',
                    (key, value, value_type, description),
                )
        if reset_no is not None:
            _set_shipping_counter(db, reset_no)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return load_settings(db, strict=False)


def _shipping_row(db, lock=False):
    from utils.database import DB_TYPE
    suffix = ' FOR UPDATE' if (lock and DB_TYPE == 'postgresql') else ''
    return db.execute(
        'SELECT id, current_no FROM sys_numbering WHERE entity_type=?%s' % suffix,
        (SHIPPING_ENTITY,),
    ).fetchone()


def shipping_counter(db):
    """当前出货码计数器值（下一个 = 值 + 1）。"""
    row = _shipping_row(db)
    return int(row['current_no'] or 0) if row else 0


def _set_shipping_counter(db, value):
    row = _shipping_row(db, lock=True)
    if row:
        db.execute('UPDATE sys_numbering SET current_no=? WHERE id=?', (int(value), row['id']))
    else:
        db.execute(
            '''INSERT INTO sys_numbering(prefix, entity_type, current_no, digit_count, description)
               VALUES(?,?,?,?,?)''',
            (SHIPPING_PREFIX, SHIPPING_ENTITY, int(value), SHIPPING_DIGITS,
             '三星二维码出货码计数器'),
        )


def allocate_next_code(db, overrides=None):
    """原子取下一个出货码并用后台配置生成 15 位码（取号与编码同事务）。

    返回 (code, shipping_no)；任一步失败整体回滚，不会出现"号用了但码没生成"。
    """
    overrides = overrides or {}
    db.execute('BEGIN IMMEDIATE')
    try:
        settings = load_settings(db, strict=True)
        row = _shipping_row(db, lock=True)
        current = int(row['current_no'] or 0) if row else 0
        value = current + 1
        _require(value <= 9999, '出货码已达 9999 上限，请按长盈内部规则处理')

        device_code = str(overrides.get('device_code') or settings['device_code'] or '').strip()
        _require(bool(device_code), '请先在后台配置镭雕机台')
        shift = overrides.get('shift')
        if shift in (None, ''):
            shift = settings['default_shift']
        code = encode(
            supplier_code=overrides.get('supplier_code') or settings['supplier_code'],
            production_place=overrides.get('production_place') or settings['production_place'],
            device_code=device_code,
            shift=shift,
            on_date=overrides.get('date') or _date.today(),
            shipping_no=value,
            year_codes={int(year): letter for year, letter in settings['year_codes'].items()},
        )
        if row:
            db.execute('UPDATE sys_numbering SET current_no=? WHERE id=?', (value, row['id']))
        else:
            db.execute(
                '''INSERT INTO sys_numbering(prefix, entity_type, current_no, digit_count, description)
                   VALUES(?,?,?,?,?)''',
                (SHIPPING_PREFIX, SHIPPING_ENTITY, value, SHIPPING_DIGITS,
                 '三星二维码出货码计数器'),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return code, value


def build_code(db, shipping_no, overrides=None):
    """用后台配置 + 显式出货码生成 15 位码（不消耗计数器）。"""
    overrides = overrides or {}
    settings = load_settings(db, strict=True)
    device_code = str(overrides.get('device_code') or settings['device_code'] or '').strip()
    _require(bool(device_code), '请先在后台配置镭雕机台')
    shift = overrides.get('shift')
    if shift in (None, ''):
        shift = settings['default_shift']
    return encode(
        supplier_code=overrides.get('supplier_code') or settings['supplier_code'],
        production_place=overrides.get('production_place') or settings['production_place'],
        device_code=device_code,
        shift=shift,
        on_date=overrides.get('date') or _date.today(),
        shipping_no=shipping_no,
        year_codes={int(year): letter for year, letter in settings['year_codes'].items()},
    )
