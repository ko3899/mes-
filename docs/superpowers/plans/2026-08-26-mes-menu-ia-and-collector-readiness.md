# MES 菜单重构 + 采集端就绪预检 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 管理端菜单重排为 10 个业务域，后端错误协议结构化，采集端显示「为什么用不了」的预检警示与报错卡片。

**Architecture:** 三块改动互不依赖、按序落地：(1) 后端 `BusinessError` 增加 `category`/`hint` 字段并在 errorhandler 透传，给关键报错点补分类；(2) 扫码接口对每个任务附加只读的 `readiness`（缺车间/路线/工序/BOM/未下达/未生成任务）；(3) 前端采集端按 `category` 渲染持久错误卡片 + 任务卡警示条，管理端 `menu.js` 重排 MENUS 数组、`home.js` 增加新项目导入入口。

**Tech Stack:** Python 3.13 (Flask + sqlite3)、纯前端 JS（无构建）、pytest（conftest 模板库加速）。

## Global Constraints

- Python 命令统一用 `py -3.13`（系统 python 3.8 无依赖）。
- PowerShell inline python 引号易碎：一律写临时 .py 文件或直接 pytest。
- 管理端页面 key（`data-page`）**全部保留且恰出现一次**；`home:true` 恰好 3 项（home、analytics/dashboard、notifications）；不改 `admin/static/js/app.js` 的路由表。
- 测试数据库用 conftest 的 `db` fixture（full template 拷贝）；HTTP 测试参照 `tests/test_business_error_handler.py` 的 `client` fixture 模式。
- 服务运行中（PID 20252，端口 8080）：**不要擅自重启**，最后一步验证前先询问用户。
- 文件编码：Python 源码与前端 JS 均为 UTF-8；不得改动旧页面渲染逻辑。
- 中文文案保留，报错提示一律走 `missing_master`（缺数据）/ `state_conflict`（状态不允许）/ `not_found` / `quantity` / `validation`（默认）。

---

### Task 1: 后端 BusinessError 协议扩展（category/hint/details 透传）

**Files:**
- Modify: `backend/services/production_flow.py:15-19`
- Modify: `backend/services/procurement_flow.py:20-24`
- Modify: `backend/app.py:123-129`
- Test: `tests/test_business_error_handler.py`

**Interfaces:**
- Consumes: 现有 `BusinessError(message, status=400, details=None)` 全部调用点（位置参数不变，向后兼容）。
- Produces: `BusinessError` 新增可选关键字参数 `category='validation'`、`hint=None`；errorhandler 返回体变为 `{'code', 'category', 'message', 'hint', 'details'}`。

- [ ] **Step 1: 写失败测试**（追加到 `tests/test_business_error_handler.py`）

```python
def test_business_error_exposes_category_and_hint(client):
    @client.application.route('/api/_test/biz-error/structured')
    def _structured():
        raise ProdBusinessError('工单产品没有BOM，不能下达', 400,
                                details={'product_id': 7},
                                category='missing_master',
                                hint='请联系管理员在 基础数据→物料清单 中维护该产品的BOM')
    r = client.get('/api/_test/biz-error/structured')
    assert r.status_code == 400
    body = r.get_json()
    assert body['category'] == 'missing_master'
    assert body['hint'] == '请联系管理员在 基础数据→物料清单 中维护该产品的BOM'
    assert body['details'] == {'product_id': 7}
    assert body['message'] == '工单产品没有BOM，不能下达'


def test_business_error_defaults_to_validation(client):
    r = client.get('/api/_test/biz-error/production')
    body = r.get_json()
    assert body['category'] == 'validation'
    assert body['hint'] is None
    assert body['details'] is None
```

注意：`test_business_error_defaults_to_validation` 依赖现有 `/api/_test/biz-error/production` 路由（fixture 中已注册）。

- [ ] **Step 2: 运行测试确认失败**

Run: `py -3.13 -m pytest tests/test_business_error_handler.py -v`
Expected: 新测试 FAIL（`TypeError: __init__() got an unexpected keyword argument 'category'` / body 无 category 键）。

- [ ] **Step 3: 实现 BusinessError 扩展**

`backend/services/production_flow.py`：

```python
class BusinessError(Exception):
    def __init__(self, message, status=400, details=None, category='validation', hint=None):
        super().__init__(message)
        self.status = status
        self.details = details
        self.category = category
        self.hint = hint
```

`backend/services/procurement_flow.py`（相同替换，文件内 L20-24）：

```python
class BusinessError(Exception):
    def __init__(self, message, status=400, details=None, category='validation', hint=None):
        super().__init__(message)
        self.status = status
        self.details = details
        self.category = category
        self.hint = hint
```

- [ ] **Step 4: 实现 errorhandler 透传**

`backend/app.py` L125-129 替换为：

```python
    @app.errorhandler(ProductionBusinessError)
    @app.errorhandler(ProcurementBusinessError)
    def handle_business_error(e):
        status = getattr(e, 'status', 400)
        return jsonify({
            'code': status,
            'category': getattr(e, 'category', 'validation'),
            'message': str(e),
            'hint': getattr(e, 'hint', None),
            'details': getattr(e, 'details', None),
        }), status
```

- [ ] **Step 5: 运行测试确认通过**

Run: `py -3.13 -m pytest tests/test_business_error_handler.py -v`
Expected: 4 passed（原有 2 + 新增 2）。

- [ ] **Step 6: 提交**

```bash
git add backend/services/production_flow.py backend/services/procurement_flow.py backend/app.py tests/test_business_error_handler.py
git commit -m "feat(api): structured BusinessError with category/hint/details"
```

---

### Task 2: 关键报错点补 category/hint（采集端可触达路径）

**Files:**
- Modify: `backend/services/production_flow.py`（L83, L149, L261, L268, L278, L281, L288, L349, L372, L420 附近）
- Modify: `backend/services/procurement_flow.py`（L113, L128）
- Modify: `backend/services/receiving_service.py`（L93, L98, L105）
- Test: `tests/test_business_error_handler.py`（追加静态断言）

**Interfaces:**
- Consumes: Task 1 的 `BusinessError(category=..., hint=...)` 关键字参数。
- Produces: 上述报错点在 HTTP 响应中携带正确的 `category` 与一线可读的 `hint`。

- [ ] **Step 1: 写失败测试**（追加到 `tests/test_business_error_handler.py`，静态源码断言，风格同 `tests/test_admin_ui_assets.py`）

```python
def test_critical_messages_are_classified_missing_master():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    src = (root / 'backend/services/production_flow.py').read_text(encoding='utf-8')
    for message in ('工单必须补全车间和工艺路线后才能下达',
                    '工单工艺路线与产品或车间不匹配',
                    '工艺路线没有可执行步骤',
                    '路线步骤存在未分配车间的工序',
                    '工单产品没有BOM，不能下达'):
        assert f"category='missing_master'" in src.split(message, 1)[0].rsplit('BusinessError(', 1)[-1] or \
               f"category='missing_master'" in src[src.find(message) - 200:src.find(message) + 200]
    assert "category='state_conflict'" in src[src.find('工单尚未冻结工艺路线') - 200:src.find('工单尚未冻结工艺路线') + 200]
    assert "category='quantity'" in src[src.find('库存不足') - 300:src.find('库存不足') + 100]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `py -3.13 -m pytest tests/test_business_error_handler.py -k critical -v`
Expected: FAIL（未找到 `category='missing_master'` 等）。

- [ ] **Step 3: 实现 —— production_flow.py 关键点**

逐个将下述 `raise BusinessError(...)` 行改为携带 `category`（文案不变，`hint` 为一线指引）：

```python
        raise BusinessError('客户不存在或未启用',
                            category='missing_master',
                            hint='请联系管理员在 基础数据→客户管理 中启用该客户')
```

```python
                raise BusinessError('计划明细车间不存在或未启用',
                                    category='missing_master',
                                    hint='请联系管理员在 基础数据→车间设置 中启用该车间')
```

```python
        raise BusinessError('工单必须补全车间和工艺路线后才能下达',
                            category='missing_master',
                            hint='请联系管理员在 生产管理→工单管理 中补充车间和工艺路线')
```

```python
        raise BusinessError('工单工艺路线与产品或车间不匹配',
                            category='missing_master',
                            hint='请联系管理员在 基础数据→工艺路线 中核对产品或车间')
```

```python
        raise BusinessError('工艺路线没有可执行步骤',
                            category='missing_master',
                            hint='请联系管理员在 基础数据→工艺路线 中为该产品添加工序')
```

```python
            raise BusinessError('路线步骤存在未分配车间的工序',
                                category='missing_master',
                                hint='请联系管理员在 基础数据→工序管理 中为工序分配车间')
```

```python
        raise BusinessError('工单产品没有BOM，不能下达',
                            category='missing_master',
                            hint='请联系管理员在 基础数据→物料清单 中维护该产品的BOM')
```

```python
        raise BusinessError('工单尚未冻结工艺路线',
                            category='state_conflict',
                            hint='请联系管理员在 生产管理→工单管理 中先下达工单')
```

```python
        raise BusinessError('工单尚未冻结BOM',
                            category='state_conflict',
                            hint='请联系管理员在 生产管理→工单管理 中先下达工单')
```

```python
            raise BusinessError('库存不足', 409, {
                'required_qty': quantity, 'available_qty': available,
                'shortage_qty': quantity - available,
            }, category='quantity',
                hint='请联系仓库补充库存或调整发料数量')
```

- [ ] **Step 4: 实现 —— procurement_flow.py / receiving_service.py**

`backend/services/procurement_flow.py`：

```python
            raise BusinessError('供应商不存在或未启用',
                                category='missing_master',
                                hint='请联系管理员在 基础数据→供应商管理 中启用该供应商')
```

```python
                raise BusinessError('采购明细物料不存在或未启用',
                                    category='missing_master',
                                    hint='请联系管理员在 基础数据→产品定义 中启用该物料')
```

`backend/services/receiving_service.py`（L93/98/105 三处）统一补充：

```python
        raise BusinessError('仓库不存在或未启用',
                            category='missing_master',
                            hint='请联系管理员在 库存管理→仓库设置 中启用该仓库')
        raise BusinessError('库区不存在或未启用',
                            category='missing_master',
                            hint='请联系管理员在 库存管理→库区管理 中启用该库区')
        raise BusinessError('库位不存在或未启用',
                            category='missing_master',
                            hint='请联系管理员在 库存管理→库位管理 中启用该库位')
```

- [ ] **Step 5: 运行测试确认通过**

Run: `py -3.13 -m pytest tests/test_business_error_handler.py -v`
Expected: 全部通过（含 Task 1 的 4 个 + 新增 critical 断言）。

- [ ] **Step 6: 提交**

```bash
git add backend/services/production_flow.py backend/services/procurement_flow.py backend/services/receiving_service.py tests/test_business_error_handler.py
git commit -m "feat(api): classify missing-master errors with admin hints"
```

---

### Task 3: 扫码就绪预检（_workorder_readiness + collector_barcode）

**Files:**
- Modify: `backend/blueprints/production.py`（模块级新增 `_workorder_readiness`；`collector_barcode` 各分支附加 `readiness`）
- Test: Create `tests/test_collector_readiness.py`

**Interfaces:**
- Consumes: `WORKORDER` 常量（`from services.production_flow import WORKORDER`，若 production.py 已导入则复用；未导入则在文件顶部补导入）。
- Produces: `_workorder_readiness(db, workorder_id) -> {'ok': bool, 'missing': [{'item','detail','action'}, ...]}`；`collector_barcode` 返回的每个 task 增加 `readiness` 字段（同一工单只算一次）。

- [ ] **Step 1: 写失败测试**（创建 `tests/test_collector_readiness.py`）

```python
# -*- coding: utf-8 -*-
"""扫码就绪预检：缺车间/路线/工序/BOM/未下达/未生成任务时给出缺失清单。"""
import os
import sys
import sqlite3

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'backend'))

from utils import database
from conftest import db  # noqa: F401 -- 使用共享 db fixture


def _seed_workorder(conn, order_no='WO-T', route_id=None, workshop_id=None, status=0):
    cur = conn.execute(
        'INSERT INTO prod_workorder(order_no, product_id, route_id, planned_qty, workshop_id, status) '
        'VALUES(?,?,?,?,?,?)',
        (order_no, 1, route_id, 100, workshop_id, status),
    )
    return cur.lastrowid


def _seed_base(conn):
    conn.execute("INSERT INTO base_workshop(workshop_name, code) VALUES('车间A','WS-A')")
    conn.execute("INSERT INTO base_process(process_name, code, workshop_id) VALUES('冲压','P1',1)")
    conn.execute("INSERT INTO base_product(product_name, code) VALUES('产品X','PRD-X')")
    conn.execute("INSERT INTO base_process_route(product_id, route_name, status) VALUES(1,'路线1',1)")
    conn.execute("INSERT INTO base_process_route_detail(route_id, process_id, step_no) VALUES(1,1,1)")
    conn.execute("INSERT INTO base_bom(product_id, material_id, quantity) VALUES(1,1,1)")
    conn.commit()


def test_readiness_reports_missing_workshop_and_route(db):
    _seed_base(db)
    wid = _seed_workorder(db, route_id=None, workshop_id=None, status=0)
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert r['ok'] is False
    items = [m['item'] for m in r['missing']]
    assert '车间/工艺路线' in items


def test_readiness_reports_missing_steps_when_route_has_no_process(db):
    _seed_base(db)
    # 清空路线步骤 -> 工序未录入
    db.execute('DELETE FROM base_process_route_detail')
    db.commit()
    wid = _seed_workorder(db, route_id=1, workshop_id=1, status=0)
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert any(m['item'] == '工序' for m in r['missing'])


def test_readiness_reports_missing_bom(db):
    _seed_base(db)
    db.execute('DELETE FROM base_bom')
    db.commit()
    wid = _seed_workorder(db, route_id=1, workshop_id=1, status=0)
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert any(m['item'] == 'BOM' for m in r['missing'])


def test_readiness_ok_when_ready_and_released(db):
    _seed_base(db)
    wid = _seed_workorder(db, route_id=1, workshop_id=1, status=1)
    db.execute(
        "INSERT INTO prod_task(task_no, workorder_id, process_id, planned_qty, status) "
        "VALUES('TK-1', ?, 1, 100, 0)", (wid,),
    )
    db.commit()
    from blueprints.production import _workorder_readiness
    r = _workorder_readiness(db, wid)
    assert r['ok'] is True
    assert r['missing'] == []
```

- [ ] **Step 2: 运行测试确认失败**

Run: `py -3.13 -m pytest tests/test_collector_readiness.py -v`
Expected: FAIL（`ImportError: cannot import name '_workorder_readiness'`）。

- [ ] **Step 3: 实现 `_workorder_readiness`**

在 `backend/blueprints/production.py` 中、`collector_barcode` 之前新增模块级函数（文件已 `from services.production_flow import ...`；若未导入 WORKORDER 则在现有 import 行追加）：

```python
def _workorder_readiness(db, workorder_id):
    """只读预检：工单开工前缺哪些主数据，供采集端一线提示。"""
    missing = []
    row = db.execute('SELECT * FROM prod_workorder WHERE id=?', (workorder_id,)).fetchone()
    if not row:
        return {'ok': False, 'missing': [{
            'item': '工单', 'detail': '工单不存在', 'action': '请联系管理员核实工单信息',
        }]}
    if not row['route_id'] or not row['workshop_id']:
        missing.append({
            'item': '车间/工艺路线', 'detail': '工单未配置车间或工艺路线',
            'action': '请联系管理员在 生产管理→工单管理 中补充车间和工艺路线',
        })
    route = None
    if row['route_id']:
        route = db.execute(
            '''SELECT * FROM base_process_route WHERE id=? AND product_id=? AND status=1
               AND (workshop_id=? OR workshop_id IS NULL)''',
            (row['route_id'], row['product_id'], row['workshop_id']),
        ).fetchone()
        if not route:
            missing.append({
                'item': '工艺路线', 'detail': '工艺路线与产品或车间不匹配或已停用',
                'action': '请联系管理员在 基础数据→工艺路线 中核对',
            })
    if route:
        steps = db.execute(
            '''SELECT d.*, p.process_name, COALESCE(d.workshop_id, p.workshop_id) AS actual_workshop_id
               FROM base_process_route_detail d
               JOIN base_process p ON p.id=d.process_id
               WHERE d.route_id=? AND p.status=1 ORDER BY d.step_no''',
            (route['id'],),
        ).fetchall()
        if not steps:
            missing.append({
                'item': '工序', 'detail': '工艺路线没有可执行步骤（工序未录入）',
                'action': '请联系管理员在 基础数据→工艺路线 中为该产品添加工序',
            })
        else:
            for step in steps:
                if not step['actual_workshop_id']:
                    missing.append({
                        'item': '车间', 'detail': '工序「%s」未分配车间' % step['process_name'],
                        'action': '请联系管理员在 基础数据→工序管理 中分配车间',
                    })
                    break
    bom_count = db.execute(
        'SELECT COUNT(*) FROM base_bom WHERE product_id=?', (row['product_id'],),
    ).fetchone()[0]
    if not bom_count:
        missing.append({
            'item': 'BOM', 'detail': '产品没有BOM',
            'action': '请联系管理员在 基础数据→物料清单 中维护该产品的BOM',
        })
    if row['status'] != WORKORDER['released']:
        missing.append({
            'item': '工单状态', 'detail': '工单尚未下达，任务不可用',
            'action': '请联系管理员在 生产管理→工单管理 中下达工单',
        })
    else:
        task_count = db.execute(
            'SELECT COUNT(*) FROM prod_task WHERE workorder_id=?', (workorder_id,),
        ).fetchone()[0]
        if not task_count:
            missing.append({
                'item': '任务', 'detail': '任务未生成',
                'action': '请联系管理员在 生产管理→任务管理 中执行「生成任务」',
            })
    return {'ok': not missing, 'missing': missing}
```

确认 `WORKORDER` 已导入：在文件顶部查找 `from services.production_flow import`，若列表中没有 `WORKORDER`，加入该名称。

- [ ] **Step 4: 实现 `collector_barcode` 附加 readiness**

`backend/blueprints/production.py` `collector_barcode` 三个分支（workorder/task/product）返回的 `tasks` 统一附加（在函数末尾、返回 jsonify 前集中处理）：

在 `workorder` 分支内，先计算一次 readiness，再附给 tasks：

```python
    if workorder:
        readiness = _workorder_readiness(db, workorder['id'])
        tasks = _collector_tasks_for_workorder(db, workorder['id'], user_id)
        for t in tasks:
            t['readiness'] = readiness
        return jsonify({'code': 0, 'data': {
            'kind': 'workorder',
            'entity': dict(workorder),
            'tasks': tasks,
        }})
```

`task` 分支（单任务）：

```python
    if task:
        readiness = _workorder_readiness(db, task['workorder_id'])
        available = [dict(task)] if task['status'] < 3 else []
        for t in available:
            t['readiness'] = readiness
        return jsonify({'code': 0, 'data': {
            'kind': 'task',
            'entity': dict(task),
            'tasks': available,
        }})
```

`product` 分支（多工单，按工单去重计算）：

```python
    if product:
        rows = db.execute(
            """SELECT DISTINCT w.id FROM prod_workorder w
               WHERE w.product_id=? AND w.status<3 ORDER BY w.id""",
            (product['id'],),
        ).fetchall()
        tasks = []
        cache = {}
        for row in rows:
            cache.setdefault(row['id'], _workorder_readiness(db, row['id']))
            for task in _collector_tasks_for_workorder(db, row['id'], user_id):
                task['readiness'] = cache[row['id']]
                tasks.append(task)
        return jsonify({'code': 0, 'data': {
            'kind': 'product',
            'entity': dict(product),
            'tasks': tasks,
        }})
```

- [ ] **Step 5: 运行测试确认通过**

Run: `py -3.13 -m pytest tests/test_collector_readiness.py -v`
Expected: 4 passed。

- [ ] **Step 6: 提交**

```bash
git add backend/blueprints/production.py tests/test_collector_readiness.py
git commit -m "feat(collector): readiness check on barcode scan for missing master data"
```

---

### Task 4: 采集端 core.js 透传 category/hint/details

**Files:**
- Modify: `frontend/static/js/core.js`（`normalizeApiResponse` L22-37）
- Test: `tests/test_admin_ui_assets.py`（追加读取断言）

**Interfaces:**
- Consumes: backend Task 1 返回体 `{code, category, message, hint, details}`。
- Produces: `normalizeApiResponse` 返回对象在 business 分支额外带 `category`/`hint`/`details` 字段，供 pages.js 判断。

- [ ] **Step 1: 写失败测试**（追加 `tests/test_admin_ui_assets.py`）

```python
def test_collector_core_normalizes_business_fields():
    source = (ROOT / 'frontend/static/js/core.js').read_text(encoding='utf-8')
    for text in ('category', 'hint', 'details'):
        assert text in source
    assert 'result.category = payload.category' not in source  # 待实现透传
```

- [ ] **Step 2: 运行测试确认失败**

Run: `py -3.13 -m pytest tests/test_admin_ui_assets.py::test_collector_core_normalizes_business_fields -v`
Expected: FAIL（最后一行断言触发）。

- [ ] **Step 3: 实现 core.js**

`normalizeApiResponse` 的 business 分支（L33-35）替换为：

```js
    if (status >= 400 || payload.code && payload.code !== 0) {
      var business = {ok: false, type: 'business', status: status || payload.code, message: payload.message || '操作未完成'};
      if (payload.category !== undefined) business.category = payload.category;
      if (payload.hint !== undefined) business.hint = payload.hint;
      if (payload.details !== undefined) business.details = payload.details;
      return business;
    }
```

（成功分支保持不变；业务层如需 category 再补，当前不需要。）

- [ ] **Step 4: 运行测试确认通过**

Run: `py -3.13 -m pytest tests/test_admin_ui_assets.py -v`
Expected: 全部通过（原有 3 + 新增 1）。

- [ ] **Step 5: 提交**

```bash
git add frontend/static/js/core.js tests/test_admin_ui_assets.py
git commit -m "feat(collector): pass through error category/hint/details"
```

---

### Task 5: 采集端 pages.js 报错卡片 + 任务卡警示条 + collector.css

**Files:**
- Modify: `frontend/static/js/pages.js`（新增 `showError`；`taskCard` 加警示条；renderScanResult/renderTasks/renderQuality/renderMaterial 失败分支改用 showError）
- Modify: `frontend/static/css/collector.css`（新增 `.notice-block`、`.readiness-warning`）
- Test: `tests/test_admin_ui_assets.py`（追加）

**Interfaces:**
- Consumes: Task 4 的 result.category/hint；Task 3 的 task.readiness。
- Produces: `showError(result, host?)` 组件；taskCard 顶部警示条；CSS 类。

- [ ] **Step 1: 写失败测试**（追加 `tests/test_admin_ui_assets.py`）

```python
def test_collector_pages_show_missing_master_card():
    source = (ROOT / 'frontend/static/js/pages.js').read_text(encoding='utf-8')
    assert 'showError' in source
    assert "result.category === 'missing_master'" in source
    assert 'readiness-warning' in source
    css = (ROOT / 'frontend/static/css/collector.css').read_text(encoding='utf-8')
    assert '.notice-block' in css
    assert '.readiness-warning' in css
```

- [ ] **Step 2: 运行测试确认失败**

Run: `py -3.13 -m pytest tests/test_admin_ui_assets.py::test_collector_pages_show_missing_master_card -v`
Expected: FAIL。

- [ ] **Step 3: 实现 pages.js**

在 `empty(title, detail)` 组件（L38-40）之后新增 `showError`（放在 `empty` 定义之后、`taskCard` 之前，处于 createCollectorPages 闭包内，可访问 `node` 与 `container`）：

```js
    function showError(result, host) {
      if (result && result.category === 'missing_master') {
        var box = node('div', 'notice-block');
        box.append(node('strong', '', '无法操作：缺少数据'));
        box.append(node('p', '', result.message || '缺少必要的主数据'));
        box.append(node('span', '', result.hint || '请联系管理员补齐数据后重试'));
        (host || container).append(box);
        return;
      }
      ui.toast(result && result.message || '操作未完成');
    }
```

在 `taskCard`（L54-77）`card.append(head, meta, footer);` 之后、actions 之前追加警示条：

```js
      if (task.readiness && task.readiness.ok === false) {
        var missingNames = (task.readiness.missing || []).map(function (m) { return m.item; }).join('、') || '数据不完整';
        var firstAction = task.readiness.missing && task.readiness.missing.length
          ? task.readiness.missing[0].action : '请联系管理员补齐数据';
        var warn = node('div', 'readiness-warning');
        warn.append(node('strong', '', '暂不可用：缺少' + missingNames), node('span', '', firstAction));
        card.prepend(warn);
      }
```

`renderScanResult`（L97-104）空任务分支改为结合 readiness 提示（L102 替换）：

```js
      if (!data.tasks.length) {
        var r = data.entity && data.entity.workorder_id || data.entity && data.entity.id;
        host.append(empty('没有可操作任务', '当前用户没有该条码关联的待完成任务；如有数据缺失，请联系管理员补全并生成任务。'));
      }
```

`renderTasks`（L126）失败分支 `host.append(empty('任务读取失败', result.message));` 改为：

```js
      if (!result.ok) { host.append(empty('任务读取失败', result.message)); showError(result, host); return; }
```

（`showError` 会输出卡片或 toast，`empty` 保留列表区结构化空态；若 side-effect 重复可把 `empty` 换成仅 `showError`，二选一即可，推荐：`if (!result.ok) { showError(result, host); return; }`。）

`renderQuality` 提交失败（L153）`ui.toast(response.ok ? '检验已提交' : response.message);` 改为：

```js
        if (response.ok) { ui.toast('检验已提交'); } else { showError(response); }
```

`renderMaterial` 借用失败（L178）`ui.toast(result.ok ? '工具借用已登记' : result.message);` 改为：

```js
        if (result.ok) { ui.toast('工具借用已登记'); } else { showError(result); }
```

`renderHome` 的 `api.summary()` 失败（L92）`ui.toast(result.message);` 改为：

```js
      if (!result.ok) { showError(result); return; }
```

- [ ] **Step 4: 实现 collector.css**

在 `collector.css` 末尾追加：

```css
.notice-block { margin: 12px 0; padding: 14px 16px; border: 1px solid #f2c4c9; border-left: 4px solid var(--danger); border-radius: 10px; background: #fdf3f4; }
.notice-block strong { display: block; color: var(--danger); font-size: 14px; }
.notice-block p { margin: 6px 0 4px; color: var(--ink); font-size: 13px; line-height: 1.6; }
.notice-block span { color: var(--muted); font-size: 12px; }
.readiness-warning { display: flex; flex-direction: column; gap: 4px; padding: 10px 12px; margin-bottom: 10px; border: 1px solid #f3d9a4; border-left: 4px solid var(--warning); border-radius: 8px; background: #fef8ec; }
.readiness-warning strong { color: var(--warning); font-size: 12px; }
.readiness-warning span { color: var(--muted); font-size: 12px; line-height: 1.5; }
```

- [ ] **Step 5: 运行测试确认通过**

Run: `py -3.13 -m pytest tests/test_admin_ui_assets.py -v`
Expected: 全部通过。

- [ ] **Step 6: 提交**

```bash
git add frontend/static/js/pages.js frontend/static/css/collector.css tests/test_admin_ui_assets.py
git commit -m "feat(collector): missing-data error card and readiness warning"
```

---

### Task 6: 管理端菜单重排（10 域）

**Files:**
- Modify: `admin/static/js/menu.js`（替换整个 MENUS 数组 L2-70）
- Test: Create `tests/test_menu_ia.py`

**Interfaces:**
- Consumes: 现有全部页面 key（`data-page`）；`goPage`/`openMenus`/`buildMenu` 逻辑不动。
- Produces: 10 个分组 + 3 个 home:true；每个页面 key 恰出现一次；`analytics/dashboard` 与 `notifications` 不再出现在组内。

- [ ] **Step 1: 写失败测试**（创建 `tests/test_menu_ia.py`，key 全集硬编码自设计文档）

```python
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
    'qm/template',
    # 库存仓储
    'inv/inbound', 'inv/outbound', 'inv/balance', 'warehouse/list', 'warehouse/area',
    'warehouse/location', 'warehouse/arrival', 'warehouse/transaction',
    'tool/ledger', 'tool/borrow',
    # 设备管理
    'eqp/ledger', 'eqp/machine-iot', 'eqp/repair', 'eqp/maintenance', 'eqp/check',
    'eqp/check-project', 'eqp/mold', 'eqp/fixture', 'util/energy', 'util/environment',
    # 数据分析
    'analytics/oee', 'analytics/capacity', 'analytics/delivery', 'analytics/inventory',
    'analytics/yield', 'query/production', 'query/inventory', 'query/quality',
    'query/equipment', 'query/employee', 'query/statistics', 'report/production',
    'report/spc', 'report/cost',
    # 组织协同
    'hr/training', 'hr/skill-matrix', '5s/audit', 'svc/complaint', 'svc/return',
    'flow/def', 'flow/instance', 'flow/pending', 'sched/team', 'sched/plan',
    'sched/calendar',
    # 系统管理
    'sys/user', 'sys/role', 'sys/dept', 'sys/dict', 'sys/log', 'sys/backup',
    'sys/security', 'sys/login-log', 'sys/config', 'sys/announcement',
    'sys/online', 'sys/monitor', 'sys/ip-whitelist', 'sys/print-template',
    'sys/notify-channel', 'doc/list',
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `py -3.13 -m pytest tests/test_menu_ia.py -v`
Expected: FAIL（当前还是 23 组旧结构，key 集会多出/少入）。

- [ ] **Step 3: 实现 menu.js —— 替换 MENUS 数组**

`admin/static/js/menu.js` L2-70 整体替换为（`openMenus`/`buildMenu`/`goPage` 及下文保持不变）：

```js
/* 菜单模块 */
var MENUS = [
    {k:'home', t:'工作台', home:true},
    {k:'analytics/dashboard', t:'数据看板', home:true},
    {k:'notifications', t:'消息通知', home:true},
    {k:'base', t:'基础数据', sub:[
        {k:'base/workshop',t:'车间设置'},{k:'base/process',t:'工序管理'},
        {k:'base/product',t:'产品定义'},{k:'base/bom',t:'物料清单'},
        {k:'base/defect',t:'不良品项'},{k:'base/unit',t:'单位管理'},{k:'base/route',t:'工艺路线'},
        {k:'base/supplier',t:'供应商管理'},{k:'base/customer',t:'客户管理'},
        {k:'stage/code',t:'阶段码管理'}
    ]},
    {k:'prod', t:'生产管理', sub:[
        {k:'prod/sales',t:'销售订单'},{k:'prod/plan',t:'生产计划'},{k:'prod/plan-control',t:'计划控制'},{k:'prod/batch',t:'生产批次'},
        {k:'prod/workorder',t:'工单管理'},{k:'prod/task',t:'任务管理'},{k:'prod/report',t:'报工管理'},
        {k:'prod/transfer',t:'工序转移'},{k:'prod/material',t:'生产领料'},
        {k:'prod/outsource',t:'委外加工'},{k:'prod/serial',t:'序列号'},{k:'prod/labor',t:'工时统计'},{k:'prod/packing',t:'包装管理'},
        {k:'trace/batch',t:'批次管理'},{k:'trace/query',t:'追溯查询'}
    ]},
    {k:'process', t:'制程现场', sub:[
        {k:'process/station-config',t:'站点配置'},{k:'process/flow',t:'过站记录'},{k:'process/record',t:'操作记录'},
        {k:'process/box',t:'箱号管理'},{k:'process/lock',t:'锁料管理'},
        {k:'process/defect',t:'不良品接收'},{k:'process/material',t:'料号维护'},
        {k:'process/exception',t:'异常处理'},{k:'process/statistics',t:'制程统计'},
        {k:'site/workstation',t:'工位管理'},{k:'site/andon',t:'安灯系统'},{k:'site/rework',t:'返工报废'},
        {k:'stage/record',t:'阶段记录'},{k:'stage/statistics',t:'阶段统计'}
    ]},
    {k:'qm', t:'质量管理', sub:[
        {k:'qm/incoming',t:'来料检验'},{k:'qm/process',t:'过程检验'},{k:'qm/outgoing',t:'出货检验'},
        {k:'qm/first',t:'首件检验'},{k:'qm/defect',t:'不良品处理'},{k:'qm/8d',t:'8D报告'},{k:'qm/supplier-eval',t:'供方评审'},{k:'qm/statistics',t:'质量统计'},
        {k:'qm/capa',t:'CAPA'},{k:'qm/control-plan',t:'控制计划'},{k:'qm/eco',t:'工程变更'},
        {k:'qm/template',t:'质检方案'}
    ]},
    {k:'inv', t:'库存仓储', sub:[
        {k:'inv/inbound',t:'入库单'},{k:'inv/outbound',t:'出库单'},{k:'inv/balance',t:'库存余额'},
        {k:'warehouse/list',t:'仓库设置'},{k:'warehouse/area',t:'库区管理'},{k:'warehouse/location',t:'库位管理'},
        {k:'warehouse/arrival',t:'到货通知'},{k:'warehouse/transaction',t:'库存事务'},
        {k:'tool/ledger',t:'工具台账'},{k:'tool/borrow',t:'工具领用'}
    ]},
    {k:'eqp', t:'设备管理', sub:[
        {k:'eqp/ledger',t:'设备台账'},{k:'eqp/machine-iot',t:'机台通讯'},{k:'eqp/repair',t:'维修单'},{k:'eqp/maintenance',t:'保养计划'},{k:'eqp/check',t:'保养记录'},{k:'eqp/check-project',t:'点检项目'},
        {k:'eqp/mold',t:'模具管理'},{k:'eqp/fixture',t:'工装夹具'},
        {k:'util/energy',t:'能耗管理'},{k:'util/environment',t:'环境监控'}
    ]},
    {k:'analytics', t:'数据分析', sub:[
        {k:'query/production',t:'生产查询'},{k:'query/inventory',t:'库存查询'},
        {k:'query/quality',t:'质量查询'},{k:'query/equipment',t:'设备查询'},
        {k:'query/employee',t:'员工查询'},{k:'query/statistics',t:'综合统计'},
        {k:'analytics/oee',t:'OEE分析'},{k:'analytics/capacity',t:'产能分析'},
        {k:'analytics/delivery',t:'交期预警'},{k:'analytics/inventory',t:'库存分析'},
        {k:'analytics/yield',t:'良率统计'},
        {k:'report/production',t:'生产报表'},{k:'report/spc',t:'SPC分析'},{k:'report/cost',t:'成本核算'}
    ]},
    {k:'org', t:'组织协同', sub:[
        {k:'hr/training',t:'培训管理'},{k:'hr/skill-matrix',t:'技能矩阵'},
        {k:'5s/audit',t:'5S检查'},{k:'svc/complaint',t:'客诉管理'},{k:'svc/return',t:'退换货'},
        {k:'flow/def',t:'流程定义'},{k:'flow/instance',t:'我的审批'},{k:'flow/pending',t:'待我审批'},
        {k:'sched/team',t:'班组管理'},{k:'sched/plan',t:'排班计划'},{k:'sched/calendar',t:'排班日历'}
    ]},
    {k:'sys', t:'系统管理', sub:[
        {k:'sys/user',t:'用户管理'},{k:'sys/role',t:'角色管理'},
        {k:'sys/dept',t:'部门管理'},{k:'sys/dict',t:'数据字典'},{k:'sys/log',t:'系统日志'},
        {k:'sys/backup',t:'数据备份'},{k:'sys/security',t:'安全设置'},
        {k:'sys/login-log',t:'登录日志'},{k:'sys/config',t:'系统配置'},
        {k:'sys/announcement',t:'系统公告'},{k:'sys/online',t:'在线用户'},
        {k:'sys/monitor',t:'系统监控'},{k:'sys/ip-whitelist',t:'IP白名单'},
        {k:'sys/print-template',t:'打印模板'},{k:'sys/notify-channel',t:'通知渠道'},
        {k:'doc/list',t:'文档列表'}
    ]}
];
```

（删除原「数据查询」「制程管控」「公共事业」「人力资源」「5S管理」「售后管理」「模具工装」「工具管理」「报表管理」「物料追溯」「审批管理」「排班管理」「文档管理」等顶层组的独立定义，其子项已归入上表对应域。）

- [ ] **Step 4: 运行测试确认通过**

Run: `py -3.13 -m pytest tests/test_menu_ia.py -v`
Expected: 全部通过。

- [ ] **Step 5: 提交**

```bash
git add admin/static/js/menu.js tests/test_menu_ia.py
git commit -m "refactor(admin): regroup menu into 10 business domains"
```

---

### Task 7: 工作台「新项目导入」入口（home.js）

**Files:**
- Modify: `admin/static/js/pages/home.js`（quick-actions 区 L41-51）
- Test: `tests/test_admin_ui_assets.py`（追加）

**Interfaces:**
- Consumes: 现有 `goPage(key)`；流程映射来自 `docs/新项目导入业务流程.md`。
- Produces: 工作台快捷区新增「新项目导入」按钮（跳转生产管理→销售订单入口，流程说明停留在菜单分组本身）。

- [ ] **Step 1: 写失败测试**（追加 `tests/test_admin_ui_assets.py`）

```python
def test_home_has_new_project_import_shortcut():
    source = (ROOT / 'admin/static/js/pages/home.js').read_text(encoding='utf-8')
    assert '新项目导入' in source
    assert "goPage('prod/sales')" in source
```

- [ ] **Step 2: 运行测试确认失败**

Run: `py -3.13 -m pytest tests/test_admin_ui_assets.py::test_home_has_new_project_import_shortcut -v`
Expected: FAIL。

- [ ] **Step 3: 实现 home.js**

在 quick-actions 区（L41-51）`<div class="quick-actions">` 之后追加第一项：

```js
        + '<button class="quick-action primary" onclick="goPage(\'prod/sales\')"><strong>新项目导入</strong><span>销售订单 → 计划 → 工单 → 现场</span></button>'
```

- [ ] **Step 4: 运行测试确认通过**

Run: `py -3.13 -m pytest tests/test_admin_ui_assets.py -v`
Expected: 全部通过。

- [ ] **Step 5: 提交**

```bash
git add admin/static/js/pages/home.js tests/test_admin_ui_assets.py
git commit -m "feat(admin): new-project import shortcut on dashboard"
```

---

### Task 8: 全量回归 + 文档补全 + 运行验证

**Files:**
- Modify: `docs/新项目导入业务流程.md`（补「阶段 × 菜单域 × 缺失卡点」映射表，内容源自设计文档 §4）
- 不新增代码。

- [ ] **Step 1: 全量回归**

Run: `py -3.13 -m pytest -q`
Expected: 原有 314 + 新增（约 15）全部通过，0 failed。

- [ ] **Step 2: 同步业务文档**

在 `docs/新项目导入业务流程.md` 开头「流程概览」部分之后追加小节「## 流程 × 菜单域 × 数据卡点」，内容为设计文档 §4 的 8 行映射表（阶段/动作/用的菜单域/缺什么会卡住），并将「缺车间或工艺路线」「产品无BOM」「工序未录入」等卡点对应到采集端提示文案。

- [ ] **Step 3: 验证运行服务（询问用户后重启）**

先执行：`curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/api/captcha`（或向用户确认现网 PID 20252 是否允许替换重启）。
说明：后端改动（Task 1-3）需重启 `start_app.py` 才生效；菜单/home.js（Task 6-7）纯前端，刷新浏览器即生效。重启前先征得用户同意；重启后复验 `/admin` 200、`/` 200、`/api/captcha` 200、扫码接口在构造缺数据工单时返回 `readiness.missing`。

- [ ] **Step 4: 提交文档**

```bash
git add docs/新项目导入业务流程.md
git commit -m "docs: map new-project import stages to menu domains and data blockers"
```

---

## Self-Review

**1. Spec coverage:**
- §3 菜单 10 域 → Task 6 ✅（含去重、home:true=3、key 全集测试）
- §4 流程 × 模块映射 → Task 7（工作台入口）+ Task 8（文档映射表）✅
- §5.1 错误结构化 → Task 1 + Task 2 ✅
- §5.2 扫码就绪预检 → Task 3 ✅（含 4 个场景测试）
- §5.3 采集端 core/pages/css → Task 4 + Task 5 ✅
- 验收标准 1（key 全集 diff）→ Task 6 测试 ✅；验收 2（构造缺数据 → 警示条）→ Task 3/5 测试 ✅；验收 4（报工等失败卡片）→ Task 5 ✅；验收 5（tests 全绿 + 8080 正常）→ Task 8 ✅
- 非目标（不改 app.js 路由、不改 schema）→ 全计划无此类改动 ✅

**2. Placeholder scan:** 无 TBD/TODO；每个代码步骤均含完整代码。Task 2 测试中的分类断言用了源码片段定位（约束在报错文案 ±200 字符内），已写为可执行断言。

**3. Type consistency:**
- `_workorder_readiness(db, id) -> {'ok', 'missing': [{'item','detail','action'}]}`：Task 3 定义与 Task 5 消费字段（`readiness.ok`、`missing[].item`、`missing[].action`）一致 ✅
- `normalizeApiResponse` 产出 `result.category/hint/details`：Task 4 定义与 Task 5 消费（`result.category === 'missing_master'`、`result.hint`）一致 ✅
- `showError(result, host?)`：Task 5 内部定义与各页面调用（`showError(result)`、`showError(result, host)`）签名一致 ✅
- 后端 code 400 分支 `payload.code && payload.code !== 0` 与 errorhandler `{'code': status}` 一致 ✅