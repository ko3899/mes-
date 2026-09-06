"""生成《新项目基础数据导入模板.xlsx》。

从 backend/app.py 的 TABLE_CONFIG 提取全部可导入表的列配置，
每张表一个 Sheet，表头与导入接口要求的列顺序完全一致。

用法:
    python scripts/generate_import_templates.py [输出路径]
输出默认为项目根目录 新项目基础数据导入模板.xlsx
"""
import ast
import os
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(BASE_DIR, '新项目基础数据导入模板.xlsx')

TYPE_HINT = {'str': '文本', 'int': '整数', 'float': '数字'}


def load_table_config():
    """用 AST 从 create_app() 里提取 TABLE_CONFIG 字面量，避免触发 Flask 应用创建。"""
    with open(os.path.join(BASE_DIR, 'backend', 'app.py'), encoding='utf-8') as f:
        tree = ast.parse(f.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == 'create_app':
            for stmt in ast.walk(node):
                if (isinstance(stmt, ast.Assign)
                        and getattr(stmt.targets[0], 'id', '') == 'TABLE_CONFIG'):
                    return ast.literal_eval(stmt.value)
    raise RuntimeError('TABLE_CONFIG not found in backend/app.py')


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    config = load_table_config()

    wb = Workbook()
    ws = wb.active
    ws.title = '说明'
    header_fill = PatternFill('solid', fgColor='1F4E79')
    header_font = Font(color='FFFFFF', bold=True)

    lines = [
        ('新项目基础数据导入模板', 14, True),
        ('', 11, False),
        ('使用方法:', 11, True),
        ('1. 本工作簿每个 Sheet 对应系统一张表，表头顺序 = 导入接口要求的列顺序，请勿增删列、勿改列顺序', 11, False),
        ('2. 第2行为示例行(灰色)，填写时请删除或直接在其下另起行', 11, False),
        ('3. 在管理后台对应页面的工具栏点"导入"上传本文件，或整簿按 Sheet 分别导入', 11, False),
        ('4. 带※的 Sheet 为系统管理表，仅 admin 账号可导入', 11, False),
        ('5. 导入为行级容错：坏行跳过并逐行提示，好行正常入库；修正坏行后重新导入即可补录', 11, False),
        ('6. 单条数据也可以直接在页面点"新增"录入；本模板适合批量初始化', 11, False),
        ('', 11, False),
        ('推荐导入顺序(有依赖关系):', 11, True),
        ('车间 → 产品 → 工序 → 工艺路线 → BOM(依赖产品) → 不良品项 → 客户/供应商', 11, False),
        ('→ 仓库/库区/库位 → 设备台账 → 工具类型/工具台账 → 班组 → 排班计划 → 用户/部门', 11, False),
        ('', 11, False),
        ('Sheet 清单:', 11, True),
    ]
    for i, (text, size, bold) in enumerate(lines, start=1):
        c = ws.cell(row=i, column=1, value=text)
        c.font = Font(size=size, bold=bold)
    row = len(lines) + 1
    for name, cfg in config.items():
        if cfg.get('importable') is False:
            continue
        mark = '※' if name.startswith('sys_') else '  '
        ws.cell(row=row, column=1, value=f"{mark}{cfg['name']}  ->  Sheet[{name}]  ({len(cfg['columns'])}列)")
        row += 1
    ws.column_dimensions['A'].width = 80

    for table, cfg in config.items():
        if cfg.get('importable') is False:
            continue
        ws = wb.create_sheet(title=table)
        for col, head in enumerate(cfg['headers'], start=1):
            c = ws.cell(row=1, column=col, value=head)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal='center')
        example = []
        for t in cfg['types']:
            if t == 'int':
                example.append(1)
            elif t == 'float':
                example.append(100.0)
            else:
                example.append('示例')
        for col, val in enumerate(example, start=1):
            c = ws.cell(row=2, column=col, value=val)
            c.font = Font(color='808080', italic=True)
        # 列宽按表头长度粗调
        for col, head in enumerate(cfg['headers'], start=1):
            ws.column_dimensions[get_column_letter(col)].width = max(10, len(head) * 2.4)
        ws.freeze_panes = 'A2'

    wb.save(out)
    n = sum(1 for cfg in config.values() if cfg.get('importable') is not False)
    print(f'生成完成: {out} (共 {n} 张表)')


if __name__ == '__main__':
    main()
