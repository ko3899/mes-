/* 采购订单 + 收料闭环页面（后端已实现：scm.py / receiving.py / procurement_flow / receiving_service） */

var scmPurchaseStatusMap = {
    0: '草稿', 1: '已提交', 2: '已审核', 3: '部分到货',
    4: '全部到货', 5: '已关闭', 6: '已驳回', 7: '已取消'
};

function scmEscape(v) {
    return MESUI.escapeHtml(v == null ? '' : v);
}

function scmTag(text, cls) {
    return '<span class="tag ' + (cls || 'tag-draft') + '">' + scmEscape(text) + '</span>';
}

function scmErr(r) {
    return (r && (r.message || r.error)) || '操作失败';
}

// ==================== 采购订单 ====================
function renderPurchaseOrder(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>采购订单</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="poAddBtn">+ 新建采购单</button>'
        + '<button class="btn btn-gray" id="poRefreshBtn">刷新</button></div></div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>订单号</th><th>供应商</th><th>状态</th><th>预计到货</th><th>备注</th><th>操作</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="7" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('poAddBtn').onclick = function() { purchaseOrderEdit(null); };
    document.getElementById('poRefreshBtn').onclick = function() { purchaseOrderLoad(); };
    purchaseOrderLoad();
}

function purchaseOrderLoad() {
    api('/api/scm/purchase/order/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="7" class="empty">' + scmEscape(scmErr(r)) + '</td></tr>'; return; }
        var list = (r.data && r.data.list) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="7" class="empty">暂无采购订单</td></tr>'; return; }
        tb.innerHTML = list.map(function(o) {
            var st = Number(o.status);
            return '<tr><td>' + o.id + '</td><td>' + scmEscape(o.order_no) + '</td>'
                + '<td>' + scmEscape(o.supplier_name || '-') + '</td>'
                + '<td>' + scmTag(scmPurchaseStatusMap[st] || st) + '</td>'
                + '<td>' + scmEscape(o.expected_date || '-') + '</td>'
                + '<td>' + scmEscape(o.remark || '-') + '</td>'
                + '<td class="actions">' + purchaseOrderActions(o) + '</td></tr>';
        }).join('');
    });
}

function purchaseOrderActions(o) {
    var st = Number(o.status);
    var h = '<button class="btn btn-gray btn-sm" onclick="purchaseOrderDetail(' + o.id + ')">详情</button> ';
    if (st === 0 || st === 6) {
        h += '<button class="btn btn-blue btn-sm" onclick="purchaseOrderEdit(' + o.id + ')">编辑</button> ';
        h += '<button class="btn btn-green btn-sm" onclick="purchaseOrderSubmit(' + o.id + ')">提交</button> ';
    }
    if (st === 1) {
        h += '<button class="btn btn-green btn-sm" onclick="purchaseOrderReview(' + o.id + ',true)">审核通过</button> ';
        h += '<button class="btn btn-red btn-sm" onclick="purchaseOrderReview(' + o.id + ',false)">驳回</button> ';
    }
    if (st === 0 || st === 1 || st === 2 || st === 6) {
        h += '<button class="btn btn-orange btn-sm" onclick="purchaseOrderCancel(' + o.id + ')">取消</button> ';
    }
    if (st === 2 || st === 3 || st === 4) {
        h += '<button class="btn btn-blue btn-sm" onclick="purchaseOrderArrival(' + o.id + ')">登记到货</button> ';
        h += '<button class="btn btn-gray btn-sm" onclick="purchaseOrderClose(' + o.id + ')">关闭</button> ';
    }
    return h;
}

function purchaseOrderDetail(id) {
    api('/api/scm/purchase/order/list?size=500').then(function(r) {
        var list = (r && r.data && r.data.list) || [];
        var o = list.filter(function(x) { return Number(x.id) === Number(id); })[0];
        if (!o) { alert('采购订单不存在'); return; }
        document.getElementById('mTitle').textContent = '采购订单详情 #' + o.id;
        document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>订单号</label><div>' + scmEscape(o.order_no) + '</div></div>'
            + '<div class="form-item"><label>状态</label><div>' + scmTag(scmPurchaseStatusMap[Number(o.status)] || o.status) + '</div></div></div>'
            + '<div class="form-row"><div class="form-item"><label>供应商</label><div>' + scmEscape(o.supplier_name || '-') + '</div></div>'
            + '<div class="form-item"><label>预计到货</label><div>' + scmEscape(o.expected_date || '-') + '</div></div></div>'
            + '<div class="form-row"><div class="form-item"><label>备注</label><div>' + scmEscape(o.remark || '-') + '</div></div></div>'
            + '<div class="form-row"><div class="form-item"><label>驳回原因</label><div>' + scmEscape(o.rejected_reason || '-') + '</div></div>'
            + '<div class="form-item"><label>关闭原因</label><div>' + scmEscape(o.closed_reason || '-') + '</div></div></div>';
        var saveBtn = document.getElementById('mSave');
        if (saveBtn) saveBtn.style.display = 'none';
        document.getElementById('modal').classList.add('show');
    });
}

function purchaseOrderEdit(id) {
    Promise.all([
        api('/api/base/supplier/list?size=1000'),
        api('/api/base/product/list?size=1000'),
        id ? api('/api/scm/purchase/order/list?size=500') : Promise.resolve({code:0, data:{list:[]}})
    ]).then(function(res) {
        var suppliers = (res[0] && res[0].data && res[0].data.list) || [];
        var products = (res[1] && res[1].data && res[1].data.list) || [];
        var existing = null;
        if (id) {
            var list = (res[2] && res[2].data && res[2].data.list) || [];
            existing = list.filter(function(x) { return Number(x.id) === Number(id); })[0] || null;
        }
        var supOpts = '<option value="">请选择供应商</option>' + suppliers.map(function(s) {
            return '<option value="' + s.id + '"' + (existing && String(existing.supplier_id) === String(s.id) ? ' selected' : '') + '>' + scmEscape(s.supplier_name) + '</option>';
        }).join('');
        var prodOpts = '<option value="">请选择产品</option>' + products.map(function(p) {
            return '<option value="' + p.id + '">' + scmEscape(p.product_name) + '</option>';
        }).join('');
        document.getElementById('mTitle').textContent = id ? '编辑采购订单' : '新建采购订单';
        document.getElementById('mBody').innerHTML =
            '<div class="form-row"><div class="form-item"><label>供应商<span class="required-mark">*</span></label><select id="po_supplier">' + supOpts + '</select></div>'
            + '<div class="form-item"><label>预计到货</label><input id="po_expected" type="date" value="' + scmEscape(existing && existing.expected_date || '') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>备注</label><input id="po_remark" value="' + scmEscape(existing && existing.remark || '') + '"></div></div>'
            + '<div id="po_items"></div>'
            + '<button type="button" class="btn btn-gray btn-sm" id="po_add_item">+ 添加明细</button>';
        var itemsBox = document.getElementById('po_items');
        function addItemRow() {
            var row = document.createElement('div');
            row.className = 'form-row po-item-row';
            row.innerHTML = '<div class="form-item"><label>产品</label><select class="po-prod">' + prodOpts + '</select></div>'
                + '<div class="form-item"><label>数量</label><input class="po-qty" type="number" step="any" value="1"></div>'
                + '<div class="form-item"><label>单价</label><input class="po-price" type="number" step="any" value="0"></div>'
                + '<div class="form-item"><label>税率</label><input class="po-tax" type="number" step="any" value="0"></div>'
                + '<div class="form-item"><button type="button" class="btn btn-red btn-sm po-remove">删除</button></div>';
            row.querySelector('.po-remove').onclick = function() { row.remove(); };
            itemsBox.appendChild(row);
        }
        document.getElementById('po_add_item').onclick = addItemRow;
        addItemRow();
        modalSaveHandler = function() {
            var supplierId = document.getElementById('po_supplier').value;
            var rows = itemsBox.querySelectorAll('.po-item-row');
            var items = [];
            rows.forEach(function(row) {
                var pid = row.querySelector('.po-prod').value;
                var qty = parseFloat(row.querySelector('.po-qty').value);
                if (!pid || !(qty > 0)) return;
                items.push({
                    product_id: Number(pid), ordered_qty: qty,
                    unit_price: parseFloat(row.querySelector('.po-price').value || 0),
                    tax_rate: parseFloat(row.querySelector('.po-tax').value || 0)
                });
            });
            if (!supplierId) { alert('请选择供应商'); return; }
            if (!items.length) { alert('至少填写一条有效明细'); return; }
            var payload = {
                supplier_id: Number(supplierId),
                expected_date: document.getElementById('po_expected').value || null,
                remark: document.getElementById('po_remark').value || null,
                items: items
            };
            if (id) payload.id = Number(id);
            api('/api/scm/purchase/save', {method:'POST', body:payload}).then(function(r2) {
                if (r2 && r2.code === 0) { closeModal(); purchaseOrderLoad(); }
                else alert(scmErr(r2));
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}

function purchaseOrderSubmit(id) {
    if (!confirm('确定提交该采购订单审核？')) return;
    api('/api/scm/purchase/' + id + '/submit', {method:'POST', body:{}}).then(function(r) {
        if (r && r.code === 0) purchaseOrderLoad(); else alert(scmErr(r));
    });
}

function purchaseOrderReview(id, approved) {
    if (approved) {
        if (!confirm('确定审核通过？')) return;
        api('/api/scm/purchase/' + id + '/review', {method:'POST', body:{approved:true}}).then(function(r) {
            if (r && r.code === 0) purchaseOrderLoad(); else alert(scmErr(r));
        });
        return;
    }
    var reason = prompt('请输入驳回原因：');
    if (reason === null) return;
    api('/api/scm/purchase/' + id + '/review', {method:'POST', body:{approved:false, reason:reason}}).then(function(r) {
        if (r && r.code === 0) purchaseOrderLoad(); else alert(scmErr(r));
    });
}

function purchaseOrderCancel(id) {
    var reason = prompt('请输入取消原因：');
    if (reason === null) return;
    if (!String(reason).trim()) { alert('取消原因不能为空'); return; }
    api('/api/scm/purchase/' + id + '/cancel', {method:'POST', body:{reason:reason}}).then(function(r) {
        if (r && r.code === 0) purchaseOrderLoad(); else alert(scmErr(r));
    });
}

function purchaseOrderClose(id) {
    var reason = prompt('请输入关闭原因：');
    if (reason === null) return;
    if (!String(reason).trim()) { alert('关闭原因不能为空'); return; }
    api('/api/scm/purchase/' + id + '/close', {method:'POST', body:{reason:reason}}).then(function(r) {
        if (r && r.code === 0) purchaseOrderLoad(); else alert(scmErr(r));
    });
}

// 采购单详情编辑入口：跳转到收料/到货页面并预选采购单
function purchaseOrderArrival(id) {
    sessionStorage.setItem('scmArrivalPurchaseOrderId', String(id));
    goPage('scm/arrival');
}

// ==================== 到货登记 ====================
function renderReceivingArrival(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>到货登记</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="raAddBtn">+ 新增到货登记</button>'
        + '<button class="btn btn-gray" id="raRefreshBtn">刷新</button></div></div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>通知单号</th><th>采购单</th><th>供应商</th><th>状态</th><th>到货明细</th><th>操作</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="7" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('raAddBtn').onclick = function() { receivingArrivalAdd(); };
    document.getElementById('raRefreshBtn').onclick = function() { receivingArrivalLoad(); };
    receivingArrivalLoad();
}

function receivingArrivalLoad() {
    api('/api/scm/receiving/arrival/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="7" class="empty">' + scmEscape(scmErr(r)) + '</td></tr>'; return; }
        var list = (r.data && r.data.list) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="7" class="empty">暂无到货通知</td></tr>'; return; }
        var stMap = {0:'待到货',1:'部分到货',2:'已完成'};
        tb.innerHTML = list.map(function(a) {
            return '<tr><td>' + a.id + '</td><td>' + scmEscape(a.notice_no) + '</td>'
                + '<td>' + scmEscape(a.order_no || ('#' + (a.purchase_order_id || '-'))) + '</td>'
                + '<td>' + scmEscape(a.supplier_name || '-') + '</td>'
                + '<td>' + scmTag(stMap[Number(a.status)] || a.status) + '</td>'
                + '<td>' + scmEscape(a.item_count != null ? a.item_count : '-') + '</td>'
                + '<td class="actions"><button class="btn btn-gray btn-sm" onclick="receivingArrivalDetail(' + a.id + ')">详情</button> '
                + '<button class="btn btn-blue btn-sm" onclick="receivingGoPost(' + a.id + ')">收料过账</button></td></tr>';
        }).join('');
    });
}

function receivingArrivalDetail(id) {
    api('/api/scm/receiving/arrival/' + id).then(function(r) {
        if (!r || r.code !== 0) { alert(scmErr(r)); return; }
        var d = r.data || {};
        var items = d.items || [];
        document.getElementById('mTitle').textContent = '到货通知详情 #' + d.id;
        document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>通知单号</label><div>' + scmEscape(d.notice_no) + '</div></div>'
            + '<div class="form-item"><label>采购单</label><div>' + scmEscape(d.order_no || '-') + '</div></div></div>'
            + '<div class="form-row"><div class="form-item"><label>供应商</label><div>' + scmEscape(d.supplier_name || '-') + '</div></div>'
            + '<div class="form-item"><label>状态</label><div>' + scmTag(d.status) + '</div></div></div>'
            + '<div class="table-wrap"><table><thead><tr><th>明细ID</th><th>产品</th><th>到货数</th><th>正常</th><th>超收</th><th>已收</th><th>待收</th></tr></thead><tbody>'
            + items.map(function(i) {
                return '<tr><td>' + i.id + '</td><td>' + scmEscape(i.product_name || i.product_id) + '</td><td>' + scmEscape(i.quantity) + '</td>'
                    + '<td>' + scmEscape(i.normal_qty) + '</td><td>' + scmEscape(i.excess_qty) + '</td><td>' + scmEscape(i.accepted_qty) + '</td>'
                    + '<td>' + scmEscape(i.pending_qty) + '</td></tr>';
            }).join('')
            + '</tbody></table></div>';
        var saveBtn = document.getElementById('mSave');
        if (saveBtn) saveBtn.style.display = 'none';
        document.getElementById('modal').classList.add('show');
    });
}

function receivingGoPost(noticeId) {
    sessionStorage.setItem('scmReceiptArrivalId', String(noticeId));
    goPage('scm/receipt');
}

function receivingArrivalAdd() {
    var presetOrderId = sessionStorage.getItem('scmArrivalPurchaseOrderId');
    sessionStorage.removeItem('scmArrivalPurchaseOrderId');
    api('/api/scm/purchase/order/list?size=500').then(function(r) {
        var orders = (r && r.data && r.data.list) || [];
        var receivable = orders.filter(function(o) { return [2,3,4].indexOf(Number(o.status)) >= 0; });
        var orderOpts = '<option value="">请选择已审核的采购单</option>' + receivable.map(function(o) {
            return '<option value="' + o.id + '"' + (presetOrderId && String(presetOrderId) === String(o.id) ? ' selected' : '') + '>' + scmEscape(o.order_no) + ' · ' + scmEscape(o.supplier_name || '-') + '</option>';
        }).join('');
        document.getElementById('mTitle').textContent = '新建到货登记';
        document.getElementById('mBody').innerHTML =
            '<div class="form-row"><div class="form-item"><label>采购订单<span class="required-mark">*</span></label><select id="ra_order">' + orderOpts + '</select></div>'
            + '<div class="form-item"><label>预计到货</label><input id="ra_expected" type="date"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>送货单号</label><input id="ra_delivery"></div>'
            + '<div class="form-item"><label>备注</label><input id="ra_remark"></div></div>'
            + '<div id="ra_items"></div>'
            + '<button type="button" class="btn btn-gray btn-sm" id="ra_add_item">+ 添加到货明细</button>';
        var itemsBox = document.getElementById('ra_items');
        var curOrderItems = [];
        function renderItemRows() {
            itemsBox.innerHTML = '';
            curOrderItems.forEach(function(it) {
                var row = document.createElement('div');
                row.className = 'form-row ra-item-row';
                row.dataset.itemId = it.id;
                row.innerHTML = '<div class="form-item"><label>产品</label><div>' + scmEscape(it.product_name || it.product_id) + '</div></div>'
                    + '<div class="form-item"><label>订购量</label><div>' + scmEscape(it.ordered_qty) + '</div></div>'
                    + '<div class="form-item"><label>已到货</label><div>' + scmEscape(it.arrived_qty) + '</div></div>'
                    + '<div class="form-item"><label>本次到货数量</label><input class="ra-qty" type="number" step="any" value="0"></div>';
                itemsBox.appendChild(row);
            });
            if (!curOrderItems.length) itemsBox.innerHTML = '<div class="empty">请先选择采购订单</div>';
        }
        function loadOrderItems(orderId) {
            if (!orderId) { curOrderItems = []; renderItemRows(); return; }
            api('/api/scm/purchase/order/list?size=500').then(function(rr) {
                // 采购明细没有单独接口：从订单列表拿不到明细，改调 receiving 的 order summary 取明细
                api('/api/scm/receiving/order/' + encodeURIComponent(orderId) + '/summary').then(function(s) {
                    var rows = (s && s.data && (s.data.items || s.data.order_items)) || [];
                    if (!rows.length) {
                        // 回退：用采购订单 list 无法取明细，展示提示
                        curOrderItems = [];
                    } else {
                        curOrderItems = rows.map(function(x) {
                            return { id: x.id || x.purchase_order_item_id, product_id: x.product_id, product_name: x.product_name, ordered_qty: x.ordered_qty, arrived_qty: x.arrived_qty };
                        });
                    }
                    renderItemRows();
                });
            });
        }
        document.getElementById('ra_order').onchange = function() { loadOrderItems(this.value); };
        if (presetOrderId) loadOrderItems(presetOrderId);
        modalSaveHandler = function() {
            var orderId = document.getElementById('ra_order').value;
            if (!orderId) { alert('请选择采购订单'); return; }
            var rows = itemsBox.querySelectorAll('.ra-item-row');
            var items = [];
            rows.forEach(function(row) {
                var qty = parseFloat(row.querySelector('.ra-qty').value);
                if (!(qty > 0)) return;
                items.push({ purchase_order_item_id: Number(row.dataset.itemId), quantity: qty });
            });
            if (!items.length) { alert('至少填写一条到货明细数量'); return; }
            var payload = {
                purchase_order_id: Number(orderId),
                expected_date: document.getElementById('ra_expected').value || null,
                delivery_note_no: document.getElementById('ra_delivery').value || null,
                remark: document.getElementById('ra_remark').value || null,
                items: items
            };
            api('/api/scm/receiving/arrival/add', {method:'POST', body:payload}).then(function(r2) {
                if (r2 && r2.code === 0) { closeModal(); receivingArrivalLoad(); }
                else alert(scmErr(r2));
            });
        };
        renderItemRows();
        document.getElementById('modal').classList.add('show');
    });
}

// ==================== 收料过账 ====================
function renderReceivingPost(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>收料过账</span>'
        + '<div class="toolbar-actions"><button class="btn btn-blue" id="rpAddBtn">+ 收料过账</button>'
        + '<button class="btn btn-gray" id="rpRefreshBtn">刷新</button></div></div>'
        + '<div class="page-note">选择到货明细 → 指定库位批次 → 过账后自动写入库位库存、产品总账与库存流水，并推进采购单状态。</div></div>'
        + '<div class="card"><div class="table-wrap"><table><thead><tr>'
        + '<th>ID</th><th>过账单号</th><th>产品</th><th>数量</th><th>批次号</th><th>库位</th><th>操作</th>'
        + '</tr></thead><tbody id="tb"><tr><td colspan="7" class="empty">加载中...</td></tr></tbody></table></div></div>';
    document.getElementById('rpAddBtn').onclick = function() { receivingPostCreate(); };
    document.getElementById('rpRefreshBtn').onclick = function() { receivingPostLoad(); };
    receivingPostLoad();
}

function receivingPostLoad() {
    api('/api/scm/receiving/list?size=200').then(function(r) {
        if (!r || r.code !== 0) { var t = document.getElementById('tb'); if (t) t.innerHTML = '<tr><td colspan="7" class="empty">' + scmEscape(scmErr(r)) + '</td></tr>'; return; }
        var list = (r.data && r.data.list) || [];
        var tb = document.getElementById('tb');
        if (!tb) return;
        if (!list.length) { tb.innerHTML = '<tr><td colspan="7" class="empty">暂无收料过账记录</td></tr>'; return; }
        tb.innerHTML = list.map(function(p) {
            return '<tr><td>' + p.id + '</td><td>' + scmEscape(p.posting_no) + '</td>'
                + '<td>' + scmEscape(p.product_name || p.product_id) + '</td>'
                + '<td>' + scmEscape(p.quantity) + '</td>'
                + '<td>' + scmEscape(p.batch_no || '-') + '</td>'
                + '<td>' + scmEscape((p.warehouse_name || '-') + ' / ' + (p.area_name || '-') + ' / ' + (p.location_name || '-')) + '</td>'
                + '<td class="actions">-</td></tr>';
        }).join('');
    });
}

function receivingPostCreate() {
    var presetNoticeId = sessionStorage.getItem('scmReceiptArrivalId');
    sessionStorage.removeItem('scmReceiptArrivalId');
    Promise.all([
        api('/api/scm/receiving/arrival/list?size=500'),
        api('/api/warehouse/list?size=1000'),
        api('/api/base/product/list?size=1000')
    ]).then(function(res) {
        var notices = (res[0] && res[0].data && res[0].data.list) || [];
        var warehouses = (res[1] && res[1].data && res[1].data.list) || [];
        var noticeOpts = '<option value="">请选择到货通知</option>' + notices.map(function(n) {
            return '<option value="' + n.id + '"' + (presetNoticeId && String(presetNoticeId) === String(n.id) ? ' selected' : '') + '>' + scmEscape(n.notice_no) + ' · ' + scmEscape(n.order_no || '') + '</option>';
        }).join('');
        var whOpts = '<option value="">请选择仓库</option>' + warehouses.map(function(w) {
            return '<option value="' + w.id + '">' + scmEscape(w.warehouse_name) + '</option>';
        }).join('');
        document.getElementById('mTitle').textContent = '收料过账';
        document.getElementById('mBody').innerHTML =
            '<div class="form-row"><div class="form-item"><label>到货通知<span class="required-mark">*</span></label><select id="rp_notice">' + noticeOpts + '</select></div>'
            + '<div class="form-item"><label>到货明细<span class="required-mark">*</span></label><select id="rp_item"><option value="">请先选择到货通知</option></select></div></div>'
            + '<div class="form-row"><div class="form-item"><label>仓库<span class="required-mark">*</span></label><select id="rp_wh">' + whOpts + '</select></div>'
            + '<div class="form-item"><label>库区<span class="required-mark">*</span></label><select id="rp_area"><option value="">请选择库区</option></select></div>'
            + '<div class="form-item"><label>库位<span class="required-mark">*</span></label><select id="rp_loc"><option value="">请选择库位</option></select></div></div>'
            + '<div class="form-row"><div class="form-item"><label>数量<span class="required-mark">*</span></label><input id="rp_qty" type="number" step="any"></div>'
            + '<div class="form-item"><label>批次号<span class="required-mark">*</span></label><input id="rp_batch"></div></div>';
        function loadArrivalItems(noticeId) {
            var sel = document.getElementById('rp_item');
            sel.innerHTML = '<option value="">加载中...</option>';
            if (!noticeId) { sel.innerHTML = '<option value="">请先选择到货通知</option>'; return; }
            api('/api/scm/receiving/arrival/' + noticeId).then(function(r) {
                var items = (r && r.data && r.data.items) || [];
                sel.innerHTML = items.length ? items.map(function(i) {
                    return '<option value="' + i.id + '">#' + i.id + ' ' + scmEscape(i.product_name || i.product_id) + ' 待收 ' + scmEscape(i.pending_qty) + '</option>';
                }).join('') : '<option value="">该通知无可收明细</option>';
            });
        }
        document.getElementById('rp_notice').onchange = function() { loadArrivalItems(this.value); };
        document.getElementById('rp_wh').onchange = function() {
            var whId = this.value;
            var areaSel = document.getElementById('rp_area');
            areaSel.innerHTML = '<option value="">请选择库区</option>';
            document.getElementById('rp_loc').innerHTML = '<option value="">请选择库位</option>';
            if (!whId) return;
            api('/api/area/list?size=500&warehouse_id=' + encodeURIComponent(whId)).then(function(r) {
                var list = (r && r.data && (Array.isArray(r.data) ? r.data : r.data.list)) || [];
                areaSel.innerHTML = '<option value="">请选择库区</option>' + list.map(function(a) {
                    return '<option value="' + a.id + '">' + scmEscape(a.area_name) + '</option>';
                }).join('');
            });
        };
        document.getElementById('rp_area').onchange = function() {
            var areaId = this.value;
            var locSel = document.getElementById('rp_loc');
            locSel.innerHTML = '<option value="">请选择库位</option>';
            if (!areaId) return;
            api('/api/location/list?size=500&area_id=' + encodeURIComponent(areaId)).then(function(r) {
                var list = (r && r.data && (Array.isArray(r.data) ? r.data : r.data.list)) || [];
                locSel.innerHTML = '<option value="">请选择库位</option>' + list.map(function(l) {
                    return '<option value="' + l.id + '">' + scmEscape(l.location_name) + '</option>';
                }).join('');
            });
        };
        if (presetNoticeId) loadArrivalItems(presetNoticeId);
        modalSaveHandler = function() {
            var payload = {
                arrival_item_id: Number(document.getElementById('rp_item').value),
                quantity: parseFloat(document.getElementById('rp_qty').value),
                batch_no: document.getElementById('rp_batch').value,
                warehouse_id: Number(document.getElementById('rp_wh').value),
                area_id: Number(document.getElementById('rp_area').value),
                location_id: Number(document.getElementById('rp_loc').value)
            };
            if (!payload.arrival_item_id) { alert('请选择到货明细'); return; }
            if (!(payload.quantity > 0)) { alert('数量必须大于 0'); return; }
            if (!payload.batch_no) { alert('批次号不能为空'); return; }
            if (!payload.warehouse_id || !payload.area_id || !payload.location_id) { alert('请选择仓库、库区、库位'); return; }
            api('/api/scm/receiving/post', {method:'POST', body:payload}).then(function(r2) {
                if (r2 && r2.code === 0) { closeModal(); receivingPostLoad(); }
                else alert(scmErr(r2));
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}
