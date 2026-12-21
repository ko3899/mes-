/* AIM机台通讯中心 */
var machineIotTab = 'endpoints';
var machineIotEquipment = [];
var machineIotProcesses = [];

function machineEscape(value) {
    return MESUI.escapeHtml(value === null || value === undefined || value === '' ? '-' : String(value));
}

function renderMachineIot(el) {
    el.innerHTML = '<div class="card"><div class="card-title"><span>机台通讯中心</span>'
        + '<button class="btn btn-blue" id="machineAdd">+ 新增端点</button>'
        + '<button class="btn btn-gray" id="machineWizardBtn">配置向导</button></div>'
        + '<div class="toolbar" id="machineHealth">正在读取通讯状态...</div>'
        + '<div class="toolbar"><button class="btn btn-blue btn-sm machine-tab" data-tab="endpoints">通讯端点</button>'
        + '<button class="btn btn-gray btn-sm machine-tab" data-tab="sessions">在线会话</button>'
        + '<button class="btn btn-gray btn-sm machine-tab" data-tab="requests">准入日志 L1/L3</button>'
        + '<button class="btn btn-gray btn-sm machine-tab" data-tab="reports">检测报告</button>'
        + '<button class="btn btn-gray btn-sm machine-tab" data-tab="samsung">三星二维码规则</button></div>'
        + '<div id="machineIotBody"></div></div>';
    document.getElementById('machineAdd').onclick = function(){ machineEndpointEdit(null); };
    document.getElementById('machineWizardBtn').onclick = function(){ machineWizardOpen(); };
    document.querySelectorAll('.machine-tab').forEach(function(button) {
        button.onclick = function() {
            machineIotTab = button.getAttribute('data-tab');
            document.querySelectorAll('.machine-tab').forEach(function(item) {
                item.className = 'btn btn-gray btn-sm machine-tab';
            });
            button.className = 'btn btn-blue btn-sm machine-tab';
            machineIotLoad();
        };
    });
    machineIotHealth();
    machineIotLoad();
}

function machineIotHealth() {
    api('/api/iot/machine/health').then(function(response) {
        if(!response || response.code !== 0) {
            var box = document.getElementById('machineHealth');
            if(box) box.textContent = '通讯状态读取失败：' + ((response && response.message) || '接口不可用');
            return;
        }
        var data = response.data;
        var healthEl = document.getElementById('machineHealth');
        if(!healthEl) return;
        var failed = Number(data.failed_reports || 0);
        var listenerErrors = Number(data.listener_errors || 0);
        var missing = Number(data.missing_directories || 0);
        var pending = Number(data.pending_reports || 0);
        var warn = [];
        if(listenerErrors > 0) warn.push('监听异常 ' + listenerErrors);
        if(failed > 0) warn.push('失败报告 ' + failed);
        if(missing > 0) warn.push('采集目录缺失 ' + missing);
        if(pending > 0) warn.push('待报告 ' + pending);
        var level = warn.length ? 'tag-no' : 'tag-ok';
        var head = '<span class="tag ' + level + '">' + (warn.length ? '⚠ ' + machineEscape(warn.join(' / ')) : '✓ 通讯正常') + '</span>　';
        healthEl.innerHTML = head + '启用端点 <b>' + machineEscape(data.enabled_endpoints)
            + '</b>　监听在线 <b>' + machineEscape(data.listening_endpoints) + '</b>　监听异常 <b>'
            + machineEscape(data.listener_errors) + '</b>　机台会话 <b>' + machineEscape(data.online_sessions) + '</b>　待报告 <b>'
            + machineEscape(data.pending_reports) + '</b>　失败报告 <b>' + machineEscape(data.failed_reports) + '</b>';
        healthEl.innerHTML += '　CSV采集 <b>' + machineEscape(data.collector_status)
            + '</b>　采集目录 <b>' + machineEscape(data.collector_directories)
            + '</b>　目录缺失 <b>' + machineEscape(data.missing_directories) + '</b>　待稳定文件 <b>'
            + machineEscape(data.unstable_files) + '</b>　最后扫描 <b>' + machineEscape(data.last_collection_at) + '</b>';
    });
}

// 机台接入配置向导：按 设备 → 工序 → 工站/穴位 → 模板 → 连接参数 分步填写，提交到 /api/iot/machine/endpoints/save
function machineWizardOpen() {
    Promise.all([
        api('/api/iot/machine/health'),
        api('/api/eqp/ledger/list'),
        api('/api/base/process/list?size=1000')
    ]).then(function(results) {
        machineIotEquipment = results[1] && results[1].data ? (results[1].data.list || results[1].data) : [];
        machineIotProcesses = results[2] && results[2].data ? (results[2].data.list || results[2].data) : [];
        var health = results[0] && results[0].code === 0 ? results[0].data : {};
        var equip = '<option value="">请选择设备</option>' + machineIotEquipment.map(function(e) {
            return '<option value="' + machineEscape(e.id) + '">' + machineEscape(e.equipment_name || ('设备#' + e.id)) + '</option>';
        }).join('');
        var proc = '<option value="">请选择工序</option>' + machineIotProcesses.map(function(p) {
            return '<option value="' + machineEscape(p.id) + '">' + machineEscape(p.process_name) + '</option>';
        }).join('');
        document.getElementById('mTitle').textContent = '机台接入配置向导（1/1）';
        document.getElementById('mBody').innerHTML =
            '<div class="page-note">已有端点 <b>' + machineEscape(health.enabled_endpoints)
            + '</b> 个启用；按步骤填写后保存，端点创建后即可监听（V1 纯 SN / V2 带 HMAC）。</div>'
            + '<div class="form-row"><div class="form-item"><label>① 机台类型</label><select id="mwType" onchange="machineWizardType()">'
            + '<option value="aim">AIM检测机台（V2 需 镭雕+检测 双模板）</option><option value="laser">镭雕机台（只需镭雕模板）</option></select></div>'
            + '<div class="form-item"><label>② 设备 *</label><select id="mwEquipment">' + equip + '</select></div></div>'
            + '<div class="form-row"><div class="form-item"><label>③ 工序 *</label><select id="mwProcess">' + proc + '</select></div>'
            + '<div class="form-item"><label>④ 工站 *</label><input id="mwStation" placeholder="如 SMT01"></div>'
            + '<div class="form-item"><label>⑤ 穴位 *</label><input id="mwCavity" value="C1"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>⑥ 通讯方式</label><select id="mwTransport">'
            + '<option value="server">MES 做服务端（机台连 MES）</option><option value="reader_client">海康读码器直连</option></select></div>'
            + '<div class="form-item"><label>⑦ 监听地址</label><input id="mwIp" value="0.0.0.0"></div>'
            + '<div class="form-item"><label>⑧ 监听端口</label><input id="mwPort" type="number" value="9100"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>⑨ 协议版本</label><select id="mwProtocol"><option value="1">V1（纯 SN）</option><option value="2" selected>V2（HMAC）</option></select></div>'
            + '<div class="form-item"><label>⑩ 编码</label><select id="mwEncoding"><option value="utf-8">utf-8</option><option value="gbk">gbk</option></select></div>'
            + '<div class="form-item"><label>⑪ 超时(ms)</label><input id="mwTimeout" type="number" value="5000"></div></div>'
            + '<div class="form-row"><div class="form-item" id="mwLaserRow"><label>⑫ 镭雕模板</label><input id="mwLaserTemplate" placeholder="V2 需配置"></div>'
            + '<div class="form-item" id="mwInspectRow"><label>⑬ 检测模板</label><input id="mwInspectionTemplate" placeholder="AIM 检测机台需配置"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>⑭ CSV 输入目录</label><input id="mwCsvDir" placeholder="例如 D:\\AIM\\Result（CSV 采集用）"></div>'
            + '<div class="form-item"><label>⑮ CSV 稳定秒数</label><input id="mwStable" type="number" value="2"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>⑯ 共享密钥</label><input id="mwSecret" placeholder="V2 HMAC 密钥"></div>'
            + '<div class="form-item"><label>⑰ 生命周期ID</label><input id="mwLifecycle" placeholder="可选"></div></div>';
        machineWizardType();
        modalSaveHandler = function() {
            var payload = {
                machine_type: document.getElementById('mwType').value,
                equipment_id: document.getElementById('mwEquipment').value,
                process_id: document.getElementById('mwProcess').value,
                station_code: document.getElementById('mwStation').value,
                cavity_code: document.getElementById('mwCavity').value,
                transport_mode: document.getElementById('mwTransport').value,
                bind_ip: document.getElementById('mwIp').value,
                listen_port: Number(document.getElementById('mwPort').value || 0),
                protocol_version: Number(document.getElementById('mwProtocol').value || 1),
                encoding: document.getElementById('mwEncoding').value,
                timeout_ms: Number(document.getElementById('mwTimeout').value || 5000),
                heartbeat_seconds: 30,
                laser_template: document.getElementById('mwLaserTemplate').value,
                inspection_template: document.getElementById('mwInspectionTemplate').value,
                csv_input_dir: document.getElementById('mwCsvDir').value,
                csv_stable_seconds: Number(document.getElementById('mwStable').value || 2),
                shared_secret: document.getElementById('mwSecret').value,
                lifecycle_id: document.getElementById('mwLifecycle').value,
                enabled: 1,
                machine_type: document.getElementById('mwType').value
            };
            if (!payload.equipment_id || !payload.process_id || !payload.station_code) {
                alert('请填写设备、工序、工站（必填）'); return;
            }
            api('/api/iot/machine/endpoints/save', {method:'POST', body:payload}).then(function(r) {
                if (r && r.code === 0) { closeModal(); machineIotHealth(); machineIotLoad(); }
                else alert((r && r.message) || '保存失败');
            });
        };
        document.getElementById('modal').classList.add('show');
    });
}

function machineWizardType() {
    var typeEl = document.getElementById('mwType');
    if (!typeEl) return;
    var laser = typeEl.value === 'laser';
    var laserRow = document.getElementById('mwLaserRow');
    var inspectRow = document.getElementById('mwInspectRow');
    if (laserRow) laserRow.style.display = laser ? '' : 'none';
    if (inspectRow) inspectRow.style.display = laser ? 'none' : '';
}

function machineIotLoad() {
    var body = document.getElementById('machineIotBody');
    if(!body) return;
    body.innerHTML = '<div class="empty">加载中...</div>';
    if(machineIotTab === 'endpoints') return machineEndpointLoad(body);
    if(machineIotTab === 'sessions') return machineSessionLoad(body);
    if(machineIotTab === 'requests') return machineRequestLoad(body);
    if(machineIotTab === 'samsung') return samsungQrLoad(body);
    return machineReportLoad(body);
}

function machineTable(headers, rows) {
    var head = headers.map(function(value){ return '<th>' + value + '</th>'; }).join('');
    return '<div style="overflow:auto"><table><thead><tr>' + head + '</tr></thead><tbody>'
        + (rows.length ? rows.join('') : '<tr><td colspan="' + headers.length + '" class="empty">暂无数据</td></tr>')
        + '</tbody></table></div>';
}

function machineEndpointLoad(body) {
    api('/api/iot/machine/endpoints').then(function(response) {
        var list = response && response.data ? response.data.list || [] : [];
        var rows = list.map(function(row) {
            var encoded = encodeURIComponent(JSON.stringify(row));
            var typeTag = row.machine_type === 'laser'
                ? '<span class="tag tag-wait">镭雕机台</span>'
                : '<span class="tag">AIM检测机台</span>';
            return '<tr><td>' + machineEscape(row.id) + '</td><td>' + machineEscape(row.device_code)
                + '</td><td>' + typeTag + '</td><td>' + machineEscape(row.station_code) + '</td><td>' + machineEscape(row.process_name)
                + '</td><td>' + machineEscape(row.cavity_code) + '</td><td>'
                + machineEscape(row.transport_mode === 'reader_client' ? (row.reader_ip + ':' + row.reader_port) : (row.bind_ip + ':' + row.listen_port))
                + '</td><td>' + machineEscape(row.transport_mode === 'reader_client' ? '海康直连' : ('V' + row.protocol_version)) + '</td><td>'
                + (row.enabled ? '<span class="tag tag-ok">启用</span>' : '<span class="tag tag-draft">停用</span>')
                + '</td><td>' + machineEscape(row.listener_status)
                + (row.last_error ? '<br><span class="tag tag-no">' + machineEscape(row.last_error) + '</span>' : '')
                + '</td><td><button class="btn btn-blue btn-sm machine-endpoint-edit" data-endpoint="' + machineEscape(encoded) + '">编辑</button> '
                + '<button class="btn btn-gray btn-sm machine-endpoint-toggle" data-id="' + Number(row.id) + '" data-enabled="' + (row.enabled ? 0 : 1) + '">'
                + (row.enabled ? '停用' : '启用') + '</button></td></tr>';
        });
        body.innerHTML = machineTable(['ID','设备','类型','工站','工序','穴位','监听地址','协议','配置','运行','操作'], rows);
        body.querySelectorAll('.machine-endpoint-edit').forEach(function(button) {
            button.onclick = function() { machineEndpointEditJson(button.getAttribute('data-endpoint')); };
        });
        body.querySelectorAll('.machine-endpoint-toggle').forEach(function(button) {
            button.onclick = function() {
                machineEndpointToggle(Number(button.getAttribute('data-id')), Number(button.getAttribute('data-enabled')));
            };
        });
    });
}

function machineSessionLoad(body) {
    api('/api/iot/machine/sessions?size=100').then(function(response) {
        var list = response && response.data ? response.data.list || [] : [];
        body.innerHTML = machineTable(['设备','工站/穴位','远端地址','状态','连接时间','最后心跳','请求数'], list.map(function(row) {
            return '<tr><td>' + machineEscape(row.device_code) + '</td><td>' + machineEscape(row.station_code + '/' + row.cavity_code)
                + '</td><td>' + machineEscape(row.remote_address) + '</td><td>' + machineEscape(row.status)
                + '</td><td>' + machineEscape(row.connected_at) + '</td><td>' + machineEscape(row.last_heartbeat_at)
                + '</td><td>' + machineEscape(row.request_count) + '</td></tr>';
        }));
    });
}

function machineRequestLoad(body) {
    api('/api/iot/machine/requests?size=100').then(function(response) {
        var list = response && response.data ? response.data.list || [] : [];
        body.innerHTML = machineTable(['时间','设备','SN','判定','原因','耗时','报告'], list.map(function(row) {
            var tag = row.decision === 'L1' ? 'tag-ok' : 'tag-no';
            return '<tr><td>' + machineEscape(row.requested_at) + '</td><td>' + machineEscape(row.device_code)
                + '</td><td>' + machineEscape(row.sn) + '</td><td><span class="tag ' + tag + '">' + machineEscape(row.decision)
                + '</span></td><td>' + machineEscape(row.reason_code + ' ' + (row.reason_message || ''))
                + '</td><td>' + machineEscape(row.elapsed_ms) + 'ms</td><td>' + machineEscape(row.report_status) + '</td></tr>';
        }));
    });
}

function machineReportLoad(body) {
    api('/api/iot/machine/reports?size=100').then(function(response) {
        var list = response && response.data ? response.data.list || [] : [];
        body.innerHTML = '<div class="toolbar"><input type="number" id="machineUploadEndpoint" placeholder="端点ID">'
            + '<input type="file" id="machineUploadFile" accept=".csv"><button class="btn btn-blue btn-sm" onclick="machineReportUpload()">上传CSV</button></div>'
            + machineTable(['时间','设备','SN','结果','文件','导入状态','处置单','失败原因','操作'], list.map(function(row) {
                return '<tr><td>' + machineEscape(row.inspected_at) + '</td><td>' + machineEscape(row.device_code)
                    + '</td><td>' + machineEscape(row.sn) + '</td><td>' + machineEscape(row.result)
                    + '</td><td>' + machineEscape(row.original_filename) + '</td><td>' + machineEscape(row.import_status)
                    + '</td><td>' + machineEscape(row.disposition_no || '-') + ' ' + machineEscape(row.disposition_status || '')
                    + '</td><td>' + machineEscape(row.failure_reason) + '</td><td>'
                    + (row.import_status === 'failed' ? '<button class="btn btn-blue btn-sm machine-report-retry" data-id="' + Number(row.id) + '">重试</button>' : '-')
                    + '</td></tr>';
            }));
        body.querySelectorAll('.machine-report-retry').forEach(function(button) {
            button.onclick = function() { machineReportRetry(Number(button.getAttribute('data-id'))); };
        });
    });
}

function machineEndpointEditJson(encoded) { machineEndpointEdit(JSON.parse(decodeURIComponent(encoded))); }

function machineTypeSwitch() {
    var typeNode = document.getElementById('miMachineType');
    if(!typeNode) return;
    var laser = typeNode.value === 'laser';
    var show = function(id, visible) {
        var node = document.getElementById(id);
        if(node) node.style.display = visible ? '' : 'none';
    };
    show('miLaserOnly', laser);
    show('miLaserHint', laser);
    show('miGradeRow', laser);
    show('miAimCsvRow', !laser);
    show('miAimInspectRow', !laser);
}

function machineEndpointEdit(row) {
    Promise.all([api('/api/eqp/ledger/list'), api('/api/base/process/list?size=1000')]).then(function(results) {
        machineIotEquipment = results[0] && results[0].data ? results[0].data.list || results[0].data : [];
        machineIotProcesses = results[1] && results[1].data ? results[1].data.list || results[1].data : [];
        var option = function(list, valueKey, textKey, current) {
            return list.map(function(item) { return '<option value="' + machineEscape(item[valueKey]) + '"'
                + (String(item[valueKey]) === String(current || '') ? ' selected' : '') + '>' + machineEscape(item[textKey]) + '</option>'; }).join('');
        };
        var machineType = row && row.machine_type === 'laser' ? 'laser' : 'aim';
        document.getElementById('mTitle').textContent = row ? '编辑通讯端点' : '新增通讯端点';
        document.getElementById('mBody').innerHTML = '<div class="form-row"><div class="form-item"><label>机台类型</label><select id="miMachineType" onchange="machineTypeSwitch()">'
            + '<option value="aim"' + (machineType === 'aim' ? ' selected' : '') + '>AIM检测机台</option>'
            + '<option value="laser"' + (machineType === 'laser' ? ' selected' : '') + '>镭雕机台</option></select></div>'
            + '<div class="form-item" id="miLaserOnly"><label>客户码前缀</label><input id="miPrefix" value="' + machineEscape(row && row.customer_code_prefix || '') + '" placeholder="例如 A（当前仅记录，不参与判定）"></div></div>'
            + '<div id="miLaserHint" style="display:none;margin:-4px 0 10px;color:#b45309;font-size:12px">'
            + '镭雕机台接入：镭雕头建一个端点绑「镭雕工序」；等级头（打码后检测条码等级）另建一个端点并绑「工序2」等级检测工序，两者用工站/穴位区分唯一键。V2 只需配置加工（镭雕）模板。</div>'
            + '<div class="form-row"><div class="form-item"><label>设备 *</label><select id="miEquipment"><option value="">请选择</option>'
            + option(machineIotEquipment, 'id', 'equipment_name', row && row.equipment_id) + '</select></div><div class="form-item"><label>工序 *</label><select id="miProcess"><option value="">请选择</option>'
            + option(machineIotProcesses, 'id', 'process_name', row && row.process_id) + '</select></div></div>'
            + '<div class="form-row" id="miGradeRow"><div class="form-item"><label>工序2（等级检测）</label><select id="miGradeProcess"><option value="">不指定</option>'
            + option(machineIotProcesses, 'id', 'process_name', row && row.grade_process_id) + '</select></div>'
            + '<div class="form-item"><label>等级头说明</label><input value="打码后检测条码等级的工序" disabled></div></div>'
            + '<div class="form-row"><div class="form-item"><label>工站 *</label><input id="miStation" value="' + machineEscape(row && row.station_code || '') + '"></div>'
            + '<div class="form-item"><label>穴位 *</label><input id="miCavity" value="' + machineEscape(row && row.cavity_code || 'C1') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>通讯方向</label><select id="miTransport"><option value="server">MES监听机台</option><option value="reader_client"' + (row && row.transport_mode === 'reader_client' ? ' selected' : '') + '>MES直连海康读码器</option></select></div>'
            + '<div class="form-item"><label>MES监听IP *</label><input id="miIp" value="' + machineEscape(row && row.bind_ip || '0.0.0.0') + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>MES监听端口 *</label><input type="number" id="miPort" value="' + machineEscape(row && row.listen_port || 2004) + '"></div>'
            + '<div class="form-item"><label>读码器IP（直连）</label><input id="miReaderIp" value="' + machineEscape(row && row.reader_ip || '') + '" placeholder="例如 192.168.0.23"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>读码器端口</label><input type="number" id="miReaderPort" value="' + machineEscape(row && row.reader_port || 2002) + '"></div>'
            + '<div class="form-item"><label>无结束符切帧空闲(ms)</label><input type="number" min="20" max="2000" id="miReaderIdle" value="' + machineEscape(row && row.reader_frame_idle_ms || 80) + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>机台来源IP</label><input id="miRemoteIp" value="' + machineEscape(row && row.allowed_remote_ip || '') + '" placeholder="V1正式生产建议必填"></div></div>'
            + '<div class="form-row" id="miAimCsvRow"><div class="form-item"><label>CSV输入目录</label><input id="miCsvDir" value="' + machineEscape(row && row.csv_input_dir || '') + '" placeholder="例如 D:\\AIM\\Result"></div>'
            + '<div class="form-item"><label>文件稳定秒数</label><input type="number" min="1" max="60" id="miStableSeconds" value="' + machineEscape(row && row.csv_stable_seconds || 2) + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>协议</label><select id="miProtocol"><option value="1">V1 原协议</option><option value="2"' + (row && Number(row.protocol_version) === 2 ? ' selected' : '') + '>V2 增强协议</option></select></div>'
            + '<div class="form-item"><label>编码</label><select id="miEncoding"><option value="utf-8">UTF-8</option><option value="gbk"' + (row && row.encoding === 'gbk' ? ' selected' : '') + '>GBK</option></select></div></div>'
            + '<div class="form-row"><div class="form-item"><label>请求超时(ms)</label><input type="number" min="500" max="5000" id="miTimeout" value="' + machineEscape(row && row.timeout_ms || 1000) + '"></div>'
            + '<div class="form-item"><label>心跳周期(s)</label><input type="number" min="5" max="3600" id="miHeartbeat" value="' + machineEscape(row && row.heartbeat_seconds || 30) + '"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>V2共享密钥</label><input type="password" id="miSecret" placeholder="' + (row && row.shared_secret_configured ? '已配置，留空保持不变' : '可选') + '"></div>'
            + '<div class="form-item"><label>加工模板</label><input id="miLaserTemplate" value="' + machineEscape(row && row.laser_template || '') + '" placeholder="镭雕/加工模板编号"></div></div>'
            + '<div class="form-row" id="miAimInspectRow"><div class="form-item"><label>检测模板</label><input id="miInspectionTemplate" value="' + machineEscape(row && row.inspection_template || '') + '" placeholder="CCD模板编号（AIM检测机台）"></div></div>'
            + '<div class="form-row"><div class="form-item"><label>设备生命周期ID</label><input id="miLifecycle" value="' + machineEscape(row && row.lifecycle_id || 'legacy') + '" placeholder="设备重启/换机时变更"></div>'
            + '<div class="form-item"><label><input type="checkbox" id="miNonce"' + ((!row || Number(row.require_request_nonce) === 1) ? ' checked' : '') + '> V2启用时间戳/nonce防重放</label></div></div>';
        modalSaveHandler = function(){ machineEndpointSave(row); };
        document.getElementById('modal').classList.add('show');
        machineTypeSwitch();
    });
}

function machineEndpointSave(row) {
    var payload = {id:row && row.id, equipment_id:document.getElementById('miEquipment').value,
        process_id:document.getElementById('miProcess').value, station_code:document.getElementById('miStation').value,
        cavity_code:document.getElementById('miCavity').value, bind_ip:document.getElementById('miIp').value,
        transport_mode:document.getElementById('miTransport').value,
        machine_type:document.getElementById('miMachineType').value,
        grade_process_id:document.getElementById('miGradeProcess').value,
        customer_code_prefix:document.getElementById('miPrefix').value,
        reader_ip:document.getElementById('miReaderIp').value,
        reader_port:Number(document.getElementById('miReaderPort').value),
        reader_frame_idle_ms:Number(document.getElementById('miReaderIdle').value),
        allowed_remote_ip:document.getElementById('miRemoteIp').value,
        csv_input_dir:document.getElementById('miCsvDir').value,
        csv_stable_seconds:Number(document.getElementById('miStableSeconds').value),
        listen_port:Number(document.getElementById('miPort').value), protocol_version:Number(document.getElementById('miProtocol').value),
        encoding:document.getElementById('miEncoding').value,
        timeout_ms:Number(document.getElementById('miTimeout').value),
        heartbeat_seconds:Number(document.getElementById('miHeartbeat').value),
        enabled:row ? Number(row.enabled) : 1,
        shared_secret:document.getElementById('miSecret').value,
        laser_template:document.getElementById('miLaserTemplate').value,
         inspection_template:document.getElementById('miInspectionTemplate').value,
         lifecycle_id:document.getElementById('miLifecycle').value,
         require_request_nonce:document.getElementById('miNonce').checked ? 1 : 0};
    api('/api/iot/machine/endpoints/save', {method:'POST', body:payload}).then(function(response) {
        if(response && response.code === 0) { closeModal(); machineIotLoad(); machineIotHealth(); }
        else alert(response ? response.message : '保存失败');
    });
}

function machineEndpointToggle(id, enabled) {
    api('/api/iot/machine/endpoints/' + id + '/toggle', {method:'POST', body:{enabled:enabled}}).then(function(){ machineIotLoad(); machineIotHealth(); });
}

function machineReportUpload() {
    var endpoint = document.getElementById('machineUploadEndpoint').value;
    var file = document.getElementById('machineUploadFile').files[0];
    if(!endpoint || !file) { alert('请填写端点ID并选择CSV'); return; }
    var form = new FormData(); form.append('endpoint_id', endpoint); form.append('file', file);
    fetch('/api/iot/machine/reports/upload', {method:'POST', body:form}).then(function(response){ return response.json(); }).then(function(result) {
        if(result.code === 0) { alert('检测报告导入成功'); machineIotLoad(); machineIotHealth(); }
        else alert(result.message || '上传失败');
    });
}

function machineReportRetry(id) {
    api('/api/iot/machine/reports/' + id + '/retry', {method:'POST', body:{}}).then(function(result) {
        if(result && result.code === 0) { alert('失败报告重试成功'); machineIotLoad(); machineIotHealth(); }
        else alert(result ? result.message : '重试失败');
    });
}


/* ==================== 三星中框二维码规则配置 ==================== */

function samsungQrLoad(body) {
    api('/api/iot/machine/samsung-qr/config').then(function(response) {
        if(!response || response.code !== 0) {
            body.innerHTML = '<div class="empty">' + machineEscape(response && response.message || '读取配置失败') + '</div>';
            return;
        }
        var data = response.data || {};
        var settings = data.settings || {};
        var yearCodes = settings.year_codes || {};
        var supplierOptions = [['E', 'Everwin（E）'], ['B', 'BYD（B）']].map(function(item) {
            return '<option value="' + item[0] + '"' + (String(settings.supplier_code) === item[0] ? ' selected' : '') + '>' + item[1] + '</option>';
        }).join('');
        var placeOptions = [['2', '惠州 / 东莞（2）'], ['V', '西安（V）']].map(function(item) {
            return '<option value="' + item[0] + '"' + (String(settings.production_place) === item[0] ? ' selected' : '') + '>' + item[1] + '</option>';
        }).join('');
        var shiftOptions = [[1, '白班（1）'], [2, '晚班（2）']].map(function(item) {
            return '<option value="' + item[0] + '"' + (Number(settings.default_shift) === item[0] ? ' selected' : '') + '>' + item[1] + '</option>';
        }).join('');
        var endpoints = data.laser_endpoints || [];
        var endpointOptions = '<option value="">请选择镭雕机台</option>' + endpoints.map(function(e) {
            return '<option value="' + Number(e.id) + '"'
                + (String(e.id) === String(settings.device_endpoint_id) ? ' selected' : '') + '>'
                + machineEscape(e.device_code + ' · ' + (e.equipment_name || '') + ' · ' + (e.station_code || '')) + '</option>';
        }).join('');
        var yearRows = Object.keys(yearCodes).sort().map(function(year) {
            return '<div class="sq-year-row" style="display:flex;gap:6px;margin-bottom:6px">'
                + '<input class="sq-year" value="' + machineEscape(year) + '" style="width:100px" placeholder="年份">'
                + '<input class="sq-letter" value="' + machineEscape(yearCodes[year]) + '" maxlength="1" style="width:60px" placeholder="字母">'
                + '<button class="btn btn-red btn-sm" onclick="this.parentNode.remove()">删除</button></div>';
        }).join('');
        var previewHtml = data.next_code_preview
            ? '<b style="color:#2563eb;font-size:16px;letter-spacing:1px">' + machineEscape(data.next_code_preview) + '</b>'
            : '<span class="tag tag-wait">' + machineEscape(data.preview_error || '暂无预览') + '</span>';

        body.innerHTML = '<div class="card"><div class="card-title"><span>三星中框二维码规则（15 位）</span></div>'
            + '<div class="form-row">'
            + '<div class="form-item"><label>供应商CODE</label><select id="sqSupplier">' + supplierOptions + '</select></div>'
            + '<div class="form-item"><label>生产地</label><select id="sqPlace">' + placeOptions + '</select></div></div>'
            + '<div class="form-row">'
            + '<div class="form-item"><label>镭雕机台</label><select id="sqEndpoint">' + endpointOptions + '</select></div>'
            + '<div class="form-item"><label>默认班次</label><select id="sqShift">' + shiftOptions + '</select></div></div>'
            + '<div class="form-row"><div class="form-item" style="flex:1"><label>年份编码表（每年新增字母，无需改代码）</label>'
            + '<div id="sqYearRows">' + (yearRows || '<div class="empty">暂无年份编码</div>') + '</div>'
            + '<button class="btn btn-gray btn-sm" onclick="samsungQrAddYear()">+ 添加年份</button></div></div>'
            + '<div class="form-row">'
            + '<div class="form-item"><label>出货码计数器（当前值，下一个 = 当前值 + 1）</label>'
            + '<input type="number" id="sqCounter" min="0" max="9999" value="' + Number(data.shipping_counter || 0) + '"></div>'
            + '<div class="form-item"><label>下一个二维码预览</label><div style="padding-top:6px">' + previewHtml + '</div></div></div>'
            + '<div class="toolbar"><button class="btn btn-blue" onclick="samsungQrSave()">保存配置</button>'
            + '<button class="btn btn-green" onclick="samsungQrTakeNext()">取下一个出货码</button>'
            + '<span style="margin-left:12px;color:#64748b">规则：供应商 + 生产地 + 镭雕机台后5位 + 班次 + 年 + 月 + 日 + 出货码</span></div></div>';
    });
}

function samsungQrAddYear() {
    var host = document.getElementById('sqYearRows');
    if(!host) return;
    var row = document.createElement('div');
    row.className = 'sq-year-row';
    row.style.cssText = 'display:flex;gap:6px;margin-bottom:6px';
    row.innerHTML = '<input class="sq-year" placeholder="年份" style="width:100px">'
        + '<input class="sq-letter" placeholder="字母" maxlength="1" style="width:60px">'
        + '<button class="btn btn-red btn-sm">删除</button>';
    row.querySelector('button').onclick = function() { row.remove(); };
    host.appendChild(row);
}

function samsungQrCollect() {
    var yearCodes = {};
    document.querySelectorAll('.sq-year-row').forEach(function(row) {
        var yearNode = row.querySelector('.sq-year');
        var letterNode = row.querySelector('.sq-letter');
        var year = yearNode ? yearNode.value.trim() : '';
        var letter = letterNode ? letterNode.value.trim().toUpperCase() : '';
        if(year || letter) yearCodes[year] = letter;
    });
    return {
        supplier_code: document.getElementById('sqSupplier').value,
        production_place: document.getElementById('sqPlace').value,
        device_endpoint_id: document.getElementById('sqEndpoint').value,
        default_shift: Number(document.getElementById('sqShift').value),
        year_codes: yearCodes,
        shipping_counter: document.getElementById('sqCounter').value,
    };
}

function samsungQrSave() {
    api('/api/iot/machine/samsung-qr/config', {method:'POST', body:samsungQrCollect()}).then(function(response) {
        if(response && response.code === 0) { alert('配置已保存'); machineIotLoad(); }
        else alert(response ? response.message : '保存失败');
    });
}

function samsungQrTakeNext() {
    api('/api/iot/machine/samsung-qr/next', {method:'POST', body:{}}).then(function(response) {
        if(response && response.code === 0) { alert('下一个二维码：' + response.data.code); machineIotLoad(); }
        else alert(response ? response.message : '取号失败');
    });
}
