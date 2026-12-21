/* 已实现无入口模块的页面：FMEA / 电子SOP / 线边仓 / 5M1E追溯 / 碳排放 / 工序流转卡 / APS排程 / IoT数据 / 条码 / 多租户 */

/**
 * 统一「未启用」提示：500/501/503 且带 capability 标识时，明确告知是「可选能力未接入」而非操作失败。
 * 返回 null 表示不是未启用类错误（走普通失败提示）。
 */
function capabilityNotice(r) {
    if (!r || !r.capability) return null;
    if (r.code === 501 || r.code === 503) {
        return '该能力尚未接入（可选扩展，当前不可用）：' + (r.message || '');
    }
    return null;
}

/**
 * 提示一次 API 失败：未启用类走能力提示，其余走普通失败提示。
 */
function notifyApiError(r, fallback) {
    var notice = capabilityNotice(r);
    alert(notice || (r && r.message) || fallback || '操作失败');
}

// ==================== FMEA ====================
function renderFMEA(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>FMEA 失效模式分析</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="fmeaAddBtn">+ 新增 FMEA</button>'
        + '<button class="btn btn-gray" id="fmeaRefreshBtn">刷新</button></div></div>'
        + '<div id="fmeaStats" class="page-note">加载统计中...</div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>编号</th><th>产品</th><th>工序</th><th>失效模式</th><th>S</th><th>O</th><th>D</th><th>RPN</th><th>状态</th><th>操作</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="11" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('fmeaAddBtn').onclick = function() { fmeaEdit(null); };
    document.getElementById('fmeaRefreshBtn').onclick = function() { fmeaLoad(); };
    fmeaLoad();
}

function fmeaLoad() {
    api('/api/fmea/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="11" class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</td></tr>'; return; }
        var list = (r.data && r.data.list) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="11" class="empty">暂无 FMEA 记录</td></tr>'; return; }
        tb.innerHTML = list.map(function(x) {
            var rpn = Number(x.rpn || 0);
            var rpnCls = rpn > 100 ? 'tag-no' : (rpn > 50 ? 'tag-wait' : 'tag-ok');
            return '<tr><td>' + x.id + '</td><td>' + MESUI.escapeHtml(x.fmea_no || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.product_name || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.process_name || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.failure_mode || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.severity) + '</td><td>' + MESUI.escapeHtml(x.occurrence) + '</td>'
                + '<td>' + MESUI.escapeHtml(x.detection) + '</td>'
                + '<td><span class="tag ' + rpnCls + '">' + rpn + '</span></td>'
                + '<td>' + MESUI.escapeHtml(x.status != null ? x.status : '-') + '</td>'
                + '<td class="actions"><button class="btn btn-blue btn-sm" onclick="fmeaEdit(' + x.id + ')">编辑</button> '
                + '<button class="btn btn-red btn-sm" onclick="fmeaDel(' + x.id + ')">删除</button></td></tr>';
        }).join('');
    });
    api('/api/fmea/statistics').then(function(r) {
        if (!r || r.code !== 0) return;
        var d = r.data || {};
        var box = document.getElementById('fmeaStats');
        if (!box) return;
        var by = (d.by_process || []).map(function(p) {
            return MESUI.escapeHtml(p.process_name || '-') + '：' + p.count + ' 条，平均RPN ' + Number(p.avg_rpn || 0).toFixed(1);
        }).join('；');
        box.innerHTML = '高风险项(RPN&gt;100)：<b>' + MESUI.escapeHtml(d.high_risk == null ? 0 : d.high_risk) + '</b>'
            + (by ? '　按工序：' + by : '');
    });
}

var fmeaLists = {products: [], processes: []};
function fmeaEdit(id) {
    Promise.all([api('/api/base/product/list?size=1000'), api('/api/base/process/list?size=1000'), api('/api/fmea/list?size=500')]).then(function(res) {
        fmeaLists.products = (res[0] && res[0].data && res[0].data.list) || [];
        fmeaLists.processes = (res[1] && res[1].data && (res[1].data.list || res[1].data)) || [];
        var row = null;
        if (id) {
            var list = (res[2] && res[2].data && res[2].data.list) || [];
            row = list.filter(function(x) { return Number(x.id) === Number(id); })[0] || null;
        }
        var pOpts = '<option value="">请选择产品</option>' + fmeaLists.products.map(function(p) {
            return '<option value="' + p.id + '"' + (row && String(row.product_id) === String(p.id) ? ' selected' : '') + '>' + MESUI.escapeHtml(p.product_name) + '</option>';
        }).join('');
        var prOpts = '<option value="">请选择工序</option>' + fmeaLists.processes.map(function(p) {
            return '<option value="' + p.id + '"' + (row && String(row.process_id) === String(p.id) ? ' selected' : '') + '>' + MESUI.escapeHtml(p.process_name) + '</option>';
        }).join('');
        document.getElementById('mTitle').textContent = id ? '编辑 FMEA' : '新增 FMEA';
        document.getElementById('mBody').innerHTML =
            '<div class="form-row"><div class="form-item"><label>产品</label><select id="fmea_prod">' + pOpts + '</select></div>'
            + '<div class="form-item"><label>工序</label><select id="fmea_proc">' + prOpts + '</select></div></div>'
            + '<div class="form-row"><div class="form-item"><label>失效模式</label><input id="fmea_mode" value="' + MESUI.escapeHtml(row && row.failure_mode || '') + '"></div>'
            + '<div class="form-item"><label>失效后果</label><input id="fmea_effect" value="' + MESUI.escapeHtml(row && row.failure_effect || '') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>失效原因</label><input id="fmea_cause" value="' + MESUI.escapeHtml(row && row.failure_cause || '') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>严重度 S</label><input id="fmea_sev" type="number" min="1" max="10" value="' + MESUI.escapeHtml(row && row.severity || 1) + '"></div>'
            + '<div class="form-item"><label>频度 O</label><input id="fmea_occ" type="number" min="1" max="10" value="' + MESUI.escapeHtml(row && row.occurrence || 1) + '"></div>'
            + '<div class="form-item"><label>探测度 D</label><input id="fmea_det" type="number" min="1" max="10" value="' + MESUI.escapeHtml(row && row.detection || 1) + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>现行控制</label><input id="fmea_ctrl" value="' + MESUI.escapeHtml(row && row.current_control || '') + '"></div>'
            + '<div class="form-item"><label>建议措施</label><input id="fmea_act" value="' + MESUI.escapeHtml(row && row.recommended_action || '') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>负责人</label><input id="fmea_owner" value="' + MESUI.escapeHtml(row && row.responsible || '') + '"></div>'
            + '<div class="form-item"><label>状态</label><input id="fmea_status" value="' + MESUI.escapeHtml(row && row.status || '') + '"></div></div>';
        modalSaveHandler = function() {
            var payload = {
                product_id: document.getElementById('fmea_prod').value || null,
                process_id: document.getElementById('fmea_proc').value || null,
                failure_mode: document.getElementById('fmea_mode').value,
                failure_effect: document.getElementById('fmea_effect').value,
                failure_cause: document.getElementById('fmea_cause').value,
                severity: Number(document.getElementById('fmea_sev').value || 1),
                occurrence: Number(document.getElementById('fmea_occ').value || 1),
                detection: Number(document.getElementById('fmea_det').value || 1),
                current_control: document.getElementById('fmea_ctrl').value,
                recommended_action: document.getElementById('fmea_act').value,
                responsible: document.getElementById('fmea_owner').value,
                status: document.getElementById('fmea_status').value
            };
            if (!payload.failure_mode) { alert('请填写失效模式'); return; }
            var url = id ? '/api/fmea/update' : '/api/fmea/add';
            if (id) payload.id = Number(id);
            api(url, {method:'POST', body:payload}).then(function(r) {
                if (r && r.code === 0) { closeModal(); fmeaLoad(); } else alert((r && r.message) || '保存失败');
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}
function fmeaDel(id) {
    if (!confirm('确定删除该 FMEA 记录？')) return;
    api('/api/fmea/delete', {method:'POST', body:{id:id}}).then(function(r) {
        if (r && r.code === 0) fmeaLoad(); else alert((r && r.message) || '删除失败');
    });
}

// ==================== 电子 SOP ====================
function renderSopList(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>电子 SOP 作业指导书</span>'
        + '<div class="toolbar-actions"><button class="btn btn-gray" id="sopRefreshBtn">刷新</button></div></div>'
        + '<div class="page-note">SOP 来自文档管理（doc_type=SOP），可上传到「文档列表」。</div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>文档名称</th><th>类型</th><th>版本</th><th>分类(工序)</th><th>上传人</th><th>操作</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="7" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('sopRefreshBtn').onclick = function() { sopLoad(); };
    sopLoad();
}
function sopLoad() {
    api('/api/sop/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="7" class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</td></tr>'; return; }
        var list = (r.data && r.data.list) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="7" class="empty">暂无 SOP 文档</td></tr>'; return; }
        tb.innerHTML = list.map(function(d) {
            return '<tr><td>' + d.id + '</td><td>' + MESUI.escapeHtml(d.doc_name || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(d.doc_type || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(d.version || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(d.category || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(d.uploader_name || '-') + '</td>'
                + '<td class="actions"><a class="btn btn-blue btn-sm" href="/api/document/download/' + d.id + '">下载</a></td></tr>';
        }).join('');
    });
}

// ==================== 线边仓 ====================
function renderLineWarehouse(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>线边仓</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="lwAddBtn">+ 新增库存</button>'
        + '<button class="btn btn-green" id="lwReplenishBtn">+ 补货请求</button>'
        + '<button class="btn btn-gray" id="lwRefreshBtn">刷新</button></div></div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>产品</th><th>车间</th><th>数量</th><th>最小库存</th><th>创建时间</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="6" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('lwAddBtn').onclick = function() { lineWarehouseEdit(); };
    document.getElementById('lwReplenishBtn').onclick = function() { lineWarehouseReplenish(); };
    document.getElementById('lwRefreshBtn').onclick = function() { lineWarehouseLoad(); };
    lineWarehouseLoad();
}
function lineWarehouseLoad() {
    api('/api/line-warehouse/list').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="6" class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</td></tr>'; return; }
        var list = (r.data && (Array.isArray(r.data) ? r.data : r.data.list)) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="6" class="empty">暂无线边仓库存</td></tr>'; return; }
        tb.innerHTML = list.map(function(x) {
            return '<tr><td>' + x.id + '</td><td>' + MESUI.escapeHtml(x.product_name || x.product_id || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.workshop_name || x.workshop_id || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.quantity) + '</td>'
                + '<td>' + MESUI.escapeHtml(x.min_quantity) + '</td>'
                + '<td>' + MESUI.escapeHtml(x.created_at || '-') + '</td></tr>';
        }).join('');
    });
}
function lineWarehouseEdit() {
    Promise.all([api('/api/base/product/list?size=1000'), api('/api/base/workshop/list?size=1000')]).then(function(res) {
        var products = (res[0] && res[0].data && res[0].data.list) || [];
        var workshops = (res[1] && res[1].data && res[1].data.list) || [];
        var pOpts = '<option value="">请选择产品</option>' + products.map(function(p) { return '<option value="' + p.id + '">' + MESUI.escapeHtml(p.product_name) + '</option>'; }).join('');
        var wOpts = '<option value="">请选择车间</option>' + workshops.map(function(w) { return '<option value="' + w.id + '">' + MESUI.escapeHtml(w.workshop_name) + '</option>'; }).join('');
        document.getElementById('mTitle').textContent = '新增线边仓库存';
        document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>产品</label><select id="lw_prod">' + pOpts + '</select></div>'
            + '<div class="form-item"><label>车间</label><select id="lw_ws">' + wOpts + '</select></div></div>'
            + '<div class="form-row"><div class="form-item"><label>数量</label><input id="lw_qty" type="number" step="any" value="0"></div>'
            + '<div class="form-item"><label>最小库存</label><input id="lw_min" type="number" step="any" value="10"></div></div>';
        modalSaveHandler = function() {
            var payload = {
                product_id: document.getElementById('lw_prod').value || null,
                workshop_id: document.getElementById('lw_ws').value || null,
                quantity: parseFloat(document.getElementById('lw_qty').value || 0),
                min_quantity: parseFloat(document.getElementById('lw_min').value || 10)
            };
            if (!payload.product_id || !payload.workshop_id) { alert('请选择产品和车间'); return; }
            api('/api/line-warehouse/add', {method:'POST', body:payload}).then(function(r) {
                if (r && r.code === 0) { closeModal(); lineWarehouseLoad(); } else alert((r && r.message) || '保存失败');
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}
function lineWarehouseReplenish() {
    Promise.all([api('/api/base/product/list?size=1000'), api('/api/base/workshop/list?size=1000')]).then(function(res) {
        var products = (res[0] && res[0].data && res[0].data.list) || [];
        var workshops = (res[1] && res[1].data && res[1].data.list) || [];
        var pOpts = '<option value="">请选择产品</option>' + products.map(function(p) { return '<option value="' + p.id + '">' + MESUI.escapeHtml(p.product_name) + '</option>'; }).join('');
        var wOpts = '<option value="">请选择车间</option>' + workshops.map(function(w) { return '<option value="' + w.id + '">' + MESUI.escapeHtml(w.workshop_name) + '</option>'; }).join('');
        document.getElementById('mTitle').textContent = '补货请求';
        document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>产品</label><select id="lw_prod">' + pOpts + '</select></div>'
            + '<div class="form-item"><label>车间</label><select id="lw_ws">' + wOpts + '</select></div></div>'
            + '<div class="form-row"><div class="form-item"><label>补货数量</label><input id="lw_qty" type="number" step="any" value="0"></div>'
            + '<div class="form-item"><label>最小库存</label><input id="lw_min" type="number" step="any" value="10"></div></div>';
        modalSaveHandler = function() {
            var payload = {
                product_id: document.getElementById('lw_prod').value || null,
                workshop_id: document.getElementById('lw_ws').value || null,
                quantity: parseFloat(document.getElementById('lw_qty').value || 0),
                min_quantity: parseFloat(document.getElementById('lw_min').value || 10)
            };
            if (!payload.product_id || !payload.workshop_id) { alert('请选择产品和车间'); return; }
            api('/api/line-warehouse/replenish', {method:'POST', body:payload}).then(function(r) {
                if (r && r.code === 0) { closeModal(); lineWarehouseLoad(); } else alert((r && r.message) || '补货请求失败');
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}

// ==================== 5M1E 追溯 ====================
function renderTrace5m1e(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>5M1E 追溯</span></div>'
        + '<div class="toolbar"><input id="trace5m1eSn" placeholder="输入 SN">'
        + '<button class="btn btn-blue btn-sm" id="trace5m1eQuery">查询</button></div>'
        + '<div id="trace5m1eResult" class="empty">输入 SN 后查询人/机/料/法/环关联记录</div></div>';
    document.getElementById('trace5m1eQuery').onclick = function() {
        var sn = (document.getElementById('trace5m1eSn').value || '').trim();
        if (!sn) { alert('请输入 SN'); return; }
        api('/api/trace/5m1e/' + encodeURIComponent(sn)).then(function(r) {
            var box = document.getElementById('trace5m1eResult');
            if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '查询失败') + '</div>'; return; }
            var d = r.data || {};
            function sec(title, list, fields) {
                if (!list || !list.length) return '<div class="page-note">' + title + '：无数据</div>';
                return '<div class="page-note"><b>' + title + '</b><table><thead><tr>' + fields.map(function(f){ return '<th>' + f + '</th>'; }).join('') + '</tr></thead><tbody>'
                    + list.map(function(x) { return '<tr>' + fields.map(function(f){ return '<td>' + MESUI.escapeHtml(x[f] == null ? '-' : x[f]) + '</td>'; }).join('') + '</tr>'; }).join('')
                    + '</tbody></table></div>';
            }
            box.className = '';
            box.innerHTML = sec('人(Man)', d.man, ['real_name','station','created_at'])
                + sec('机(Machine)', d.machine, ['equipment_name','code'])
                + sec('料(Material)', d.material, ['material_name','material_no'])
                + sec('法(Method)', d.method, ['process_name','station'])
                + sec('环(Environment)', d.environment, ['workshop_name','temperature','humidity']);
        });
    };
}

// ==================== 碳排放 ====================
function renderCarbonEmission(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>碳排放核算</span>'
        + '<div class="toolbar-actions"><button class="btn btn-gray" id="carbonRefreshBtn">刷新</button></div></div>'
        + '<div id="carbonResult" class="empty">加载中...</div></div>';
    document.getElementById('carbonRefreshBtn').onclick = function() { carbonLoad(); };
    carbonLoad();
}
function carbonLoad() {
    api('/api/carbon/emission').then(function(r) {
        var box = document.getElementById('carbonResult');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</div>'; return; }
        var d = r.data || {};
        box.className = '';
        box.innerHTML = '<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:16px">'
            + '<div class="stat"><div class="label">总碳排放 (kg)</div><div class="val">' + MESUI.escapeHtml(d.total_carbon_kg) + '</div></div>'
            + '<div class="stat"><div class="label">总碳排放 (吨)</div><div class="val">' + MESUI.escapeHtml(d.total_carbon_ton) + '</div></div>'
            + '<div class="stat"><div class="label">电 (kWh)</div><div class="val">' + MESUI.escapeHtml(d.electricity_kwh) + '</div></div>'
            + '<div class="stat"><div class="label">电碳排放 (kg)</div><div class="val">' + MESUI.escapeHtml(d.electricity_carbon_kg) + '</div></div>'
            + '<div class="stat"><div class="label">气 (m³)</div><div class="val">' + MESUI.escapeHtml(d.gas_m3) + '</div></div>'
            + '<div class="stat"><div class="label">气碳排放 (kg)</div><div class="val">' + MESUI.escapeHtml(d.gas_carbon_kg) + '</div></div></div>';
    });
}

// ==================== 工序流转卡 ====================
function renderRoutingCard(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>工序流转卡</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="rcGenBtn">+ 生成流转卡</button>'
        + '<button class="btn btn-gray" id="rcRefreshBtn">刷新</button></div></div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>流转卡号</th><th>工单</th><th>产品</th><th>工序数</th><th>状态</th><th>创建时间</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="7" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('rcGenBtn').onclick = function() { routingCardGenerate(); };
    document.getElementById('rcRefreshBtn').onclick = function() { routingCardLoad(); };
    routingCardLoad();
}
function routingCardLoad() {
    api('/api/routing-card/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="7" class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</td></tr>'; return; }
        var list = (r.data && r.data.list) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="7" class="empty">暂无流转卡</td></tr>'; return; }
        tb.innerHTML = list.map(function(x) {
            return '<tr><td>' + x.id + '</td><td>' + MESUI.escapeHtml(x.card_no || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.workorder_no || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.product_name || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.total_steps) + '</td>'
                + '<td>' + MESUI.escapeHtml(x.status) + '</td>'
                + '<td>' + MESUI.escapeHtml(x.created_at || '-') + '</td></tr>';
        }).join('');
    });
}
function routingCardGenerate() {
    api('/api/prod/workorder/list?size=200').then(function(r) {
        var list = (r && r.data && (r.data.list || r.data)) || [];
        var opts = '<option value="">请选择工单</option>' + list.map(function(w) {
            return '<option value="' + w.id + '">' + MESUI.escapeHtml(w.order_no) + '</option>';
        }).join('');
        document.getElementById('mTitle').textContent = '生成流转卡';
        document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>工单</label><select id="rc_wo">' + opts + '</select></div></div>';
        modalSaveHandler = function() {
            var woId = document.getElementById('rc_wo').value;
            if (!woId) { alert('请选择工单'); return; }
            api('/api/routing-card/generate', {method:'POST', body:{workorder_id:Number(woId)}}).then(function(r2) {
                if (r2 && r2.code === 0) { closeModal(); routingCardLoad(); } else alert((r2 && r2.message) || '生成失败');
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}

// ==================== APS 排程 ====================
function renderApsSchedule(el) {
    var today = new Date();
    var d1 = new Date(today.getTime() - 86400000);
    var d2 = new Date(today.getTime() + 14 * 86400000);
    function iso(d) { return d.toISOString().slice(0,10); }
    el.innerHTML = '<div class="card"><div class="card-title"><span>APS 排程（预览）</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="apsRunBtn">排程预览</button>'
        + '<button class="btn btn-gray" id="apsRefreshBtn">刷新</button></div></div>'
        + '<div class="page-note">返回待排程工单候选（预览模式，不修改工单状态、不落库）。</div>'
        + '<div class="toolbar"><label>开始 <input id="aps_start" type="date" value="' + iso(d1) + '"></label>'
        + '<label>结束 <input id="aps_end" type="date" value="' + iso(d2) + '"></label></div>'
        + '<div id="apsResult" class="empty">点击「排程预览」查看候选工单</div></div>'
        + '<div class="card"><div class="card-title"><span>资源负荷</span></div><div id="apsResource" class="empty">加载中...</div></div>'
        + '<div class="card"><div class="card-title"><span>甘特图数据（在制工单）</span></div><div id="apsGantt" class="empty">加载中...</div></div>';
    document.getElementById('apsRunBtn').onclick = function() {
        api('/api/aps/schedule', {method:'POST', body:{start_date:document.getElementById('aps_start').value, end_date:document.getElementById('aps_end').value}}).then(function(r) {
            var box = document.getElementById('apsResult');
            if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '排程失败') + '</div>'; return; }
            var d = r.data || {};
            box.className = '';
            if (!d.candidates) { box.innerHTML = '<div class="empty">没有待排程工单</div>'; return; }
            box.innerHTML = '<div class="page-note">模式：' + MESUI.escapeHtml(d.mode) + '　候选：' + MESUI.escapeHtml(d.candidates) + '</div>'
                + '<table><thead><tr><th>工单</th><th>产品</th><th>优先级</th><th>计划数量</th><th>状态</th></tr></thead><tbody>'
                + (d.details || []).map(function(x) {
                    return '<tr><td>' + MESUI.escapeHtml(x.workorder) + '</td><td>' + MESUI.escapeHtml(x.product || '-') + '</td>'
                        + '<td>' + MESUI.escapeHtml(x.priority) + '</td><td>' + MESUI.escapeHtml(x.planned_qty) + '</td><td>' + MESUI.escapeHtml(x.status) + '</td></tr>';
                }).join('') + '</tbody></table>';
        });
    };
    document.getElementById('apsRefreshBtn').onclick = function() { apsLoadResource(); apsLoadGantt(); };
    apsLoadResource();
    apsLoadGantt();
}
function apsLoadResource() {
    api('/api/aps/resource').then(function(r) {
        var box = document.getElementById('apsResource');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</div>'; return; }
        var d = r.data || {};
        var procs = d.process_load || [];
        var eqp = d.eqp_load || [];
        box.className = '';
        box.innerHTML = '<div class="page-note">工序负荷</div>'
            + (procs.length ? '<table><thead><tr><th>工序</th><th>任务数</th><th>计划量</th><th>已完成</th></tr></thead><tbody>' + procs.map(function(p) {
                return '<tr><td>' + MESUI.escapeHtml(p.process_name) + '</td><td>' + MESUI.escapeHtml(p.task_count) + '</td><td>' + MESUI.escapeHtml(p.total_qty) + '</td><td>' + MESUI.escapeHtml(p.completed_qty) + '</td></tr>';
            }).join('') + '</tbody></table>' : '<div class="empty">暂无工序负荷</div>')
            + '<div class="page-note">设备负荷</div>'
            + (eqp.length ? '<table><thead><tr><th>设备</th><th>任务数</th></tr></thead><tbody>' + eqp.map(function(e) {
                return '<tr><td>' + MESUI.escapeHtml(e.equipment_name) + '</td><td>' + MESUI.escapeHtml(e.task_count) + '</td></tr>';
            }).join('') + '</tbody></table>' : '<div class="empty">暂无设备负荷</div>');
    });
}
function apsLoadGantt() {
    api('/api/aps/gantt').then(function(r) {
        var box = document.getElementById('apsGantt');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</div>'; return; }
        var list = r.data || [];
        box.className = '';
        if (!list.length) { box.innerHTML = '<div class="empty">暂无在制工单</div>'; return; }
        box.innerHTML = '<table><thead><tr><th>工单号</th><th>产品</th><th>计划</th><th>完成</th><th>开始</th><th>结束</th><th>状态</th></tr></thead><tbody>'
            + list.map(function(w) {
                return '<tr><td>' + MESUI.escapeHtml(w.order_no) + '</td><td>' + MESUI.escapeHtml(w.product_name || '-') + '</td>'
                    + '<td>' + MESUI.escapeHtml(w.planned_qty) + '</td><td>' + MESUI.escapeHtml(w.completed_qty) + '</td>'
                    + '<td>' + MESUI.escapeHtml(w.start_date || '-') + '</td><td>' + MESUI.escapeHtml(w.end_date || '-') + '</td>'
                    + '<td>' + MESUI.escapeHtml(w.status) + '</td></tr>';
            }).join('') + '</tbody></table>';
    });
}

// ==================== IoT 数据 ====================
function renderIotData(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>IoT 数据采集</span>'
        + '<div class="toolbar-actions"><button class="btn btn-gray" id="iotRefreshBtn">刷新</button></div></div>'
        + '<div class="page-note">设备侧通过 <code>POST /api/iot/data/push</code> 上报指标（写入 spc_data）；本节展示设备列表与最新数据。</div>'
        + '<div class="page-note">IoT 设备（启用中的设备台账）</div>'
        + '<div id="iotDevices" class="empty">加载中...</div>'
        + '<div class="page-note">最新 IoT 数据（最近 100 条）</div>'
        + '<div id="iotLatest" class="empty">加载中...</div></div>';
    document.getElementById('iotRefreshBtn').onclick = function() { iotLoadDevices(); iotLoadLatest(); };
    iotLoadDevices();
    iotLoadLatest();
}
function iotLoadDevices() {
    api('/api/iot/device/list').then(function(r) {
        var box = document.getElementById('iotDevices');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</div>'; return; }
        var list = (r.data && (Array.isArray(r.data) ? r.data : r.data.list)) || [];
        box.className = '';
        if (!list.length) { box.innerHTML = '<div class="empty">暂无启用设备</div>'; return; }
        box.innerHTML = '<table><thead><tr><th>ID</th><th>设备名称</th><th>编码</th><th>状态</th></tr></thead><tbody>'
            + list.map(function(e) {
                return '<tr><td>' + e.id + '</td><td>' + MESUI.escapeHtml(e.equipment_name || '-') + '</td><td>' + MESUI.escapeHtml(e.code || '-') + '</td><td>' + MESUI.escapeHtml(e.status) + '</td></tr>';
            }).join('') + '</tbody></table>';
    });
}
function iotLoadLatest() {
    api('/api/iot/data/latest').then(function(r) {
        var box = document.getElementById('iotLatest');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</div>'; return; }
        var list = (r.data && (Array.isArray(r.data) ? r.data : r.data.list)) || [];
        box.className = '';
        if (!list.length) { box.innerHTML = '<div class="empty">暂无 IoT 数据</div>'; return; }
        box.innerHTML = '<table><thead><tr><th>ID</th><th>设备</th><th>工序</th><th>指标</th><th>值</th><th>单位</th><th>时间</th></tr></thead><tbody>'
            + list.map(function(x) {
                return '<tr><td>' + x.id + '</td><td>' + MESUI.escapeHtml(x.equipment_id) + '</td><td>' + MESUI.escapeHtml(x.process_name || '-') + '</td>'
                    + '<td>' + MESUI.escapeHtml(x.item_name) + '</td><td>' + MESUI.escapeHtml(x.value) + '</td><td>' + MESUI.escapeHtml(x.unit || '') + '</td>'
                    + '<td>' + MESUI.escapeHtml(x.created_at || '') + '</td></tr>';
            }).join('') + '</tbody></table>';
    });
}

// ==================== 条码管理 ====================
function renderBarcodeManage(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>条码管理</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="bcGenBtn">+ 生成条码</button>'
        + '<button class="btn btn-green" id="bcBatchBtn">批量生成</button>'
        + '<button class="btn btn-gray" id="bcScanBtn">扫码查询</button>'
        + '<button class="btn btn-gray" id="bcRefreshBtn">刷新</button></div></div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>条码</th><th>业务类型</th><th>业务ID</th><th>创建时间</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="5" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('bcGenBtn').onclick = function() { barcodeGenerate(); };
    document.getElementById('bcBatchBtn').onclick = function() { barcodeBatchGenerate(); };
    document.getElementById('bcScanBtn').onclick = function() { barcodeScan(); };
    document.getElementById('bcRefreshBtn').onclick = function() { barcodeLoad(); };
    barcodeLoad();
}
function barcodeLoad() {
    api('/api/barcode/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="5" class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</td></tr>'; return; }
        var list = (r.data && (Array.isArray(r.data) ? r.data : r.data.list)) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="5" class="empty">暂无条码</td></tr>'; return; }
        tb.innerHTML = list.map(function(b) {
            return '<tr><td>' + b.id + '</td><td>' + MESUI.escapeHtml(b.barcode) + '</td><td>' + MESUI.escapeHtml(b.biz_type || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(b.biz_id) + '</td><td>' + MESUI.escapeHtml(b.created_at || '') + '</td></tr>';
        }).join('');
    });
}
function barcodeBizTypeSelect(id) {
    return '<select id="' + id + '"><option value="WO">工单</option><option value="TK">任务</option><option value="PR">产品</option><option value="EQ">设备</option><option value="MT">模具</option><option value="BC">其他</option></select>';
}
function barcodeGenerate() {
    document.getElementById('mTitle').textContent = '生成条码';
    document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>业务类型</label>' + barcodeBizTypeSelect('bc_type') + '</div>'
        + '<div class="form-item"><label>业务ID</label><input id="bc_id" type="number" value="0"></div></div>';
    modalSaveHandler = function() {
        api('/api/barcode/generate', {method:'POST', body:{biz_type:document.getElementById('bc_type').value, biz_id:Number(document.getElementById('bc_id').value || 0)}}).then(function(r) {
            if (r && r.code === 0) { closeModal(); barcodeLoad(); alert('条码已生成'); } else alert((r && r.message) || '生成失败');
        });
    };
    document.getElementById('modal').classList.add('show');
}
function barcodeBatchGenerate() {
    document.getElementById('mTitle').textContent = '批量生成条码';
    document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>业务类型</label>' + barcodeBizTypeSelect('bc_type') + '</div>'
        + '<div class="form-item"><label>数量</label><input id="bc_count" type="number" min="1" value="10"></div></div>';
    modalSaveHandler = function() {
        api('/api/barcode/batch-generate', {method:'POST', body:{biz_type:document.getElementById('bc_type').value, count:Number(document.getElementById('bc_count').value || 10)}}).then(function(r) {
            if (r && r.code === 0) { closeModal(); barcodeLoad(); } else alert((r && r.message) || '生成失败');
        });
    };
    document.getElementById('modal').classList.add('show');
}
function barcodeScan() {
    document.getElementById('mTitle').textContent = '扫码查询';
    document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>条码</label><input id="bc_code"></div></div>'
        + '<div id="bc_scan_result" class="empty">输入条码后查询</div>';
    modalSaveHandler = function() {
        var code = (document.getElementById('bc_code').value || '').trim();
        if (!code) { alert('请输入条码'); return; }
        api('/api/barcode/scan?barcode=' + encodeURIComponent(code)).then(function(r) {
            var box = document.getElementById('bc_scan_result');
            if (!box) return;
            if (!r || r.code !== 0) { box.innerHTML = MESUI.escapeHtml((r && r.message) || '条码不存在'); return; }
            box.innerHTML = '业务类型：' + MESUI.escapeHtml(r.data && r.data.biz_type || '-') + '<br>业务ID：' + MESUI.escapeHtml(r.data && r.data.biz_id || '-');
        });
    };
    document.getElementById('modal').classList.add('show');
}

// ==================== 多租户 ====================
function renderTenantManage(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>多租户管理</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="tenantAddBtn">+ 新增租户</button>'
        + '<button class="btn btn-gray" id="tenantRefreshBtn">刷新</button></div></div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>租户名称</th><th>租户编码</th><th>联系人</th><th>电话</th><th>最大用户数</th><th>状态</th><th>操作</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="8" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('tenantAddBtn').onclick = function() { tenantEdit(null); };
    document.getElementById('tenantRefreshBtn').onclick = function() { tenantLoad(); };
    tenantLoad();
}
function tenantLoad() {
    api('/api/tenant/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="8" class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</td></tr>'; return; }
        var list = (r.data && r.data.list) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="8" class="empty">暂无租户</td></tr>'; return; }
        tb.innerHTML = list.map(function(x) {
            return '<tr><td>' + x.id + '</td><td>' + MESUI.escapeHtml(x.tenant_name) + '</td>'
                + '<td>' + MESUI.escapeHtml(x.tenant_code) + '</td>'
                + '<td>' + MESUI.escapeHtml(x.contact || '-') + '</td><td>' + MESUI.escapeHtml(x.phone || '-') + '</td>'
                + '<td>' + MESUI.escapeHtml(x.max_users) + '</td>'
                + '<td><span class="tag ' + (Number(x.status) === 1 ? 'tag-ok' : 'tag-draft') + '">' + (Number(x.status) === 1 ? '启用' : '禁用') + '</span></td>'
                + '<td class="actions"><button class="btn btn-blue btn-sm" onclick="tenantEdit(' + x.id + ')">编辑</button> '
                + '<button class="btn btn-red btn-sm" onclick="tenantDel(' + x.id + ')">删除</button></td></tr>';
        }).join('');
    });
}
function tenantEdit(id) {
    api('/api/tenant/list?size=500').then(function(r) {
        var list = (r && r.data && r.data.list) || [];
        var row = id ? list.filter(function(x) { return Number(x.id) === Number(id); })[0] : null;
        document.getElementById('mTitle').textContent = id ? '编辑租户' : '新增租户';
        document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>租户名称</label><input id="tenant_name" value="' + MESUI.escapeHtml(row && row.tenant_name || '') + '"></div>'
            + '<div class="form-item"><label>租户编码</label><input id="tenant_code" value="' + MESUI.escapeHtml(row && row.tenant_code || '') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>联系人</label><input id="tenant_contact" value="' + MESUI.escapeHtml(row && row.contact || '') + '"></div>'
            + '<div class="form-item"><label>电话</label><input id="tenant_phone" value="' + MESUI.escapeHtml(row && row.phone || '') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>最大用户数</label><input id="tenant_max" type="number" value="' + MESUI.escapeHtml(row && row.max_users || 100) + '"></div>'
            + '<div class="form-item"><label>状态</label><select id="tenant_status"><option value="1"' + (row && Number(row.status) === 1 ? ' selected' : '') + '>启用</option><option value="0"' + (row && Number(row.status) === 0 ? ' selected' : '') + '>禁用</option></select></div></div>';
        modalSaveHandler = function() {
            var payload = {
                tenant_name: document.getElementById('tenant_name').value,
                tenant_code: document.getElementById('tenant_code').value,
                contact: document.getElementById('tenant_contact').value,
                phone: document.getElementById('tenant_phone').value,
                max_users: Number(document.getElementById('tenant_max').value || 100),
                status: Number(document.getElementById('tenant_status').value)
            };
            if (!payload.tenant_name || !payload.tenant_code) { alert('请填写租户名称和编码'); return; }
            if (id) payload.id = Number(id);
            api(id ? '/api/tenant/update' : '/api/tenant/add', {method:'POST', body:payload}).then(function(r2) {
                if (r2 && r2.code === 0) { closeModal(); tenantLoad(); } else alert((r2 && r2.message) || '保存失败');
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}
function tenantDel(id) {
    if (!confirm('确定删除该租户？')) return;
    api('/api/tenant/delete', {method:'POST', body:{id:id}}).then(function(r) {
        if (r && r.code === 0) tenantLoad(); else alert((r && r.message) || '删除失败');
    });
}

// ==================== 系统扩展：ERP 配置 / AI 配置 / 自动更新 ====================
function renderErpConfig(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>ERP 配置</span><span class="tag tag-draft" title="同步接口返回 501，当前仅可保存配置">未接入</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="erpSaveBtn">保存配置</button>'
        + '<button class="btn btn-gray" id="erpRefreshBtn">刷新</button></div></div>'
        + '<div class="page-note">ERP 同步接口当前未实现（返回 501），此处仅保存对接配置。深度集成（用友/金蝶/SAP）也未实现。</div>'
        + '<div id="erpForm" class="empty">加载中...</div></div>';
    document.getElementById('erpSaveBtn').onclick = function() { erpSaveConfig(); };
    document.getElementById('erpRefreshBtn').onclick = function() { erpLoadConfig(); };
    erpLoadConfig();
}
function erpLoadConfig() {
    api('/api/erp/config').then(function(r) {
        var box = document.getElementById('erpForm');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</div>'; return; }
        var d = r.data || {};
        box.className = '';
        box.innerHTML = '<div class="form-row"><div class="form-item"><label>ERP 类型</label><select id="erp_type">'
            + ['', 'yonyou', 'kingdee', 'sap', 'other'].map(function(v) { return '<option value="' + v + '"' + (d.erp_type === v ? ' selected' : '') + '>' + (v || '未选择') + '</option>'; }).join('')
            + '</select></div><div class="form-item"><label>ERP 地址</label><input id="erp_url" value="' + MESUI.escapeHtml(d.erp_url || '') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>API Key</label><input id="erp_key" type="password" placeholder="' + (d.erp_api_key_configured ? '已配置（留空不改）' : '未配置') + '"></div>'
            + '<div class="form-item"><label>同步开关</label><select id="erp_enabled"><option value="1"' + (String(d.erp_sync_enabled) === '1' ? ' selected' : '') + '>启用</option><option value="0"' + (String(d.erp_sync_enabled) === '0' ? ' selected' : '') + '>禁用</option></select></div></div>';
    });
}
function erpSaveConfig() {
    var payload = {
        erp_type: document.getElementById('erp_type').value,
        erp_url: document.getElementById('erp_url').value,
        erp_sync_enabled: document.getElementById('erp_enabled').value
    };
    var key = document.getElementById('erp_key').value;
    if (String(key).trim()) payload.erp_api_key = key;
    api('/api/erp/config/save', {method:'POST', body:payload}).then(function(r) {
        if (r && r.code === 0) { alert('ERP 配置已保存（注：ERP 同步本身未接入，保存配置不代表同步可用）'); erpLoadConfig(); } else notifyApiError(r, '保存失败');
    });
}

function renderAiConfig(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>AI 质检配置</span><span class="tag tag-draft" title="未启用/未配置 API Key 时返回 503">可选</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="aiSaveBtn">保存配置</button>'
        + '<button class="btn btn-gray" id="aiRefreshBtn">刷新</button></div></div>'
        + '<div class="page-note">配置后可在下方输入文本调用 AI 质检分析（未开启或无 API Key 时返回 503）。</div>'
        + '<div id="aiForm" class="empty">加载中...</div>'
        + '<div class="form-row"><div class="form-item" style="flex:1"><label>分析内容</label><textarea id="ai_text" placeholder="输入生产/质检描述"></textarea></div></div>'
        + '<button class="btn btn-blue" id="aiInspectBtn">AI 分析</button>'
        + '<div id="aiResult" class="page-note"></div></div>';
    document.getElementById('aiSaveBtn').onclick = function() { aiSaveConfig(); };
    document.getElementById('aiRefreshBtn').onclick = function() { aiLoadConfig(); };
    document.getElementById('aiInspectBtn').onclick = function() { aiInspectRun(); };
    aiLoadConfig();
}
function aiLoadConfig() {
    api('/api/ai/config').then(function(r) {
        var box = document.getElementById('aiForm');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '加载失败') + '</div>'; return; }
        var d = r.data || {};
        box.className = '';
        box.innerHTML = '<div class="form-row"><div class="form-item"><label>启用</label><select id="ai_enabled"><option value="1"' + (d.ai_enabled ? ' selected' : '') + '>启用</option><option value="0"' + (!d.ai_enabled ? ' selected' : '') + '>禁用</option></select></div>'
            + '<div class="form-item"><label>提供方</label><select id="ai_provider"><option value="deepseek"' + (d.ai_provider === 'deepseek' ? ' selected' : '') + '>DeepSeek</option><option value="openai"' + (d.ai_provider === 'openai' ? ' selected' : '') + '>OpenAI</option></select></div>'
            + '<div class="form-item"><label>模型</label><input id="ai_model" value="' + MESUI.escapeHtml(d.ai_model || 'deepseek-chat') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>API Key</label><input id="ai_key" type="password" placeholder="' + (d.ai_api_key_configured ? '已配置（留空不改）' : '未配置') + '"></div></div>';
    });
}
function aiSaveConfig() {
    var payload = {
        ai_enabled: document.getElementById('ai_enabled').value,
        ai_provider: document.getElementById('ai_provider').value,
        ai_model: document.getElementById('ai_model').value
    };
    var key = document.getElementById('ai_key').value;
    if (String(key).trim()) payload.ai_api_key = key;
    api('/api/ai/config/save', {method:'POST', body:payload}).then(function(r) {
        if (r && r.code === 0) { alert('AI 配置已保存'); aiLoadConfig(); } else notifyApiError(r, '保存失败');
    });
}
function aiInspectRun() {
    var text = (document.getElementById('ai_text').value || '').trim();
    if (!text) { alert('请输入分析内容'); return; }
    var box = document.getElementById('aiResult');
    box.textContent = '分析中...';
    api('/api/ai/inspect', {method:'POST', body:{text:text}}).then(function(r) {
        if (r && r.code === 0) box.textContent = (r.data && r.data.reply) || '（无返回内容）';
        else {
            var notice = capabilityNotice(r);
            box.textContent = notice || (r && r.message) || 'AI 分析失败';
            if (notice) box.className = 'page-note tag-wait';
        }
    });
}

function renderUpdateCheck(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>版本与更新</span><span class="tag tag-draft" title="自动下载返回 501">未接入</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="updCheckBtn">检查更新</button></div></div>'
        + '<div id="updResult" class="empty">加载中...</div>'
        + '<div class="page-note">自动下载更新未实现（返回 501），请前往项目仓库手动下载。</div></div>';
    document.getElementById('updCheckBtn').onclick = function() { updateLoad(); };
    updateLoad();
}
function updateLoad() {
    api('/api/update/check').then(function(r) {
        var box = document.getElementById('updResult');
        if (!box) return;
        if (!r || r.code !== 0) { box.innerHTML = '<div class="empty">' + MESUI.escapeHtml((r && r.message) || '检查失败') + '</div>'; return; }
        var d = r.data || {};
        box.className = '';
        box.innerHTML = '<div class="page-note">当前版本：<b>' + MESUI.escapeHtml(d.version || '-') + '</b>　构建：' + MESUI.escapeHtml(d.build || '-') + '　更新：' + MESUI.escapeHtml(d.updated_at || '-') + '</div>';
    });
}
