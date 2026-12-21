/* 首页仪表盘 */
function dashboardText(value) {
    return MESUI.escapeHtml(value == null ? '' : String(value));
}

function dashboardChartColor(variableName, fallback) {
    if(typeof getComputedStyle === 'undefined') return fallback;
    var value = getComputedStyle(document.documentElement).getPropertyValue(variableName).trim();
    return value || fallback;
}

function renderHome(el) {
    var today = new Date().toLocaleDateString('zh-CN', {
        year: 'numeric', month: 'long', day: 'numeric', weekday: 'long'
    });
    el.innerHTML = '<section class="dashboard-hero">'
        + '<div><p class="eyebrow">PRODUCTION OVERVIEW</p><h1>生产运营工作台</h1>'
        + '<p>聚焦今日产出、质量、设备与库存风险，快速进入关键业务。</p></div>'
        + '<div class="dashboard-date"><span class="status-dot"></span><span>系统运行正常</span><strong>'
        + dashboardText(today) + '</strong></div></section>'
        + '<section class="metrics-grid" aria-label="核心生产指标">'
        + '<article class="metric-card"><div class="metric-head"><span class="metric-code">PR</span><span>产品档案</span></div><strong class="metric-value" id="s1">-</strong><small>已维护产品数量</small></article>'
        + '<article class="metric-card"><div class="metric-head"><span class="metric-code">WO</span><span>进行中工单</span></div><strong class="metric-value" id="s2">-</strong><small>当前生产任务</small></article>'
        + '<article class="metric-card metric-success"><div class="metric-head"><span class="metric-code">FPY</span><span>综合合格率</span></div><strong class="metric-value" id="s5">-</strong><small>质量过程表现</small></article>'
        + '<article class="metric-card metric-primary"><div class="metric-head"><span class="metric-code">OEE</span><span>设备稼动率</span></div><strong class="metric-value" id="s6">-</strong><small>设备运行效率</small></article>'
        + '<article class="metric-card"><div class="metric-head"><span class="metric-code">EQ</span><span>运行设备</span></div><strong class="metric-value" id="s4">-</strong><small>在线设备数量</small></article>'
        + '<article class="metric-card"><div class="metric-head"><span class="metric-code">INV</span><span>库存物料</span></div><strong class="metric-value" id="s3">-</strong><small>库存记录数量</small></article>'
        + '</section>'
        + '<section class="dashboard-grid">'
        + '<article class="card chart-card"><div class="card-title"><div><span class="card-kicker">OUTPUT TREND</span><span>近 7 天产量趋势</span></div><span class="tag tag-blue">实时</span></div><div id="chartOutput" class="chart-frame"></div></article>'
        + '<article class="card chart-card"><div class="card-title"><div><span class="card-kicker">WORK ORDERS</span><span>工单状态分布</span></div><span class="tag tag-gray">全部工单</span></div><div id="chartWO" class="chart-frame"></div></article>'
        + '<article class="card chart-card"><div class="card-title"><div><span class="card-kicker">EQUIPMENT</span><span>设备稼动率</span></div><span class="tag tag-green">运行效率</span></div><div id="chartEqp" class="chart-frame"></div></article>'
        + '<article class="card chart-card"><div class="card-title"><div><span class="card-kicker">WORKSHOPS</span><span>各车间产出</span></div><span class="tag tag-blue">本周期</span></div><div id="chartWS" class="chart-frame"></div></article>'
        + '</section>'
        + '<section class="alert-grid">'
        + '<article class="card alert-card"><div class="card-title"><div><span class="card-kicker">INVENTORY ALERT</span><span>库存预警</span></div><span class="tag tag-red">低于 10 件</span></div>'
        + '<div class="table-wrap"><table><thead><tr><th>物料</th><th>编码</th><th>库存</th></tr></thead><tbody id="lowStock"><tr><td colspan="3" class="empty">加载中...</td></tr></tbody></table></div></article>'
        + '<article class="card alert-card"><div class="card-title"><div><span class="card-kicker">MAINTENANCE</span><span>逾期保养</span></div><span class="tag tag-orange">需要处理</span></div>'
        + '<div class="table-wrap"><table><thead><tr><th>计划</th><th>设备</th><th>到期日</th></tr></thead><tbody id="overdueMaint"><tr><td colspan="3" class="empty">加载中...</td></tr></tbody></table></div></article>'
        + '</section>'
        + '<section class="card quick-section"><div class="card-title"><div><span class="card-kicker">SHORTCUTS</span><span>快捷操作</span></div><small>常用业务入口</small></div>'
        + '<div class="quick-actions">'
        + "<button class=\"quick-action primary\" onclick=\"goPage('prod/sales')\"><strong>新项目导入</strong><span>销售订单 → 计划 → 工单 → 现场</span></button>"
        + '<button class="quick-action primary" onclick="goPage(\'prod/workorder\')"><strong>新建工单</strong><span>创建生产任务</span></button>'
        + '<button class="quick-action" onclick="goPage(\'inv/inbound\')"><strong>入库登记</strong><span>处理物料入库</span></button>'
        + '<button class="quick-action" onclick="goPage(\'qm/incoming\')"><strong>来料检验</strong><span>登记质检结果</span></button>'
        + '<button class="quick-action danger" onclick="goPage(\'eqp/repair\')"><strong>设备报修</strong><span>提交维修请求</span></button>'
        + '<button class="quick-action" onclick="goPage(\'flow/pending\')"><strong>待我审批</strong><span>处理待办流程</span></button>'
        + '<button class="quick-action" onclick="window.open(\'/kanban\',\'_blank\')"><strong>生产看板</strong><span>打开现场大屏</span></button>'
        + '<button class="quick-action" onclick="goPage(\'doc/list\')"><strong>文档管理</strong><span>查阅生产文档</span></button>'
        + '<button class="quick-action" onclick="goPage(\'sys/backup\')"><strong>数据备份</strong><span>管理备份任务</span></button>'
        + '<button class="quick-action" id="demoSeedBtn" onclick="initDemoSeed()"><strong>初始化演示数据</strong><span>一键生成示例车间/产品/工单</span></button>'
        + '</div></section>'
        + '<section id="demoSeedHint" class="card" hidden></section>';

    api('/api/dashboard').then(function(r) {
        if(!r || r.code !== 0) return;
        var d = r.data;
        document.getElementById('s1').textContent = d.products || 0;
        document.getElementById('s2').textContent = d.workorders || 0;
        document.getElementById('s3').textContent = d.inventory || 0;
        document.getElementById('s4').textContent = d.equipment || 0;
        if((d.products || 0) === 0 && (d.workorders || 0) === 0) {
            var hint = document.getElementById('demoSeedHint');
            if(hint) {
                hint.hidden = false;
                hint.innerHTML = '<div class="card-title"><div><span class="card-kicker">GETTING STARTED</span><span>系统还没有业务数据</span></div></div>'
                    + '<p class="page-note">可以点「初始化演示数据」生成一组示例（演示车间/产品/工艺路线/BOM/工单/已过账报工，全部带 <code>DEMO-</code> 前缀），'
                    + '让各数据看板与统计页先有内容可看；正式使用时可在基础数据中按需启用或停用。</p>';
            }
        }
    });

    api('/api/dashboard/charts').then(function(r) {
        if(!r || r.code !== 0) return;
        var d = r.data;
        var passRate = d.pass_rate == null ? '暂无数据' : (d.pass_rate + '%');
        var eqpRate = d.eqp_rate == null ? '暂无数据' : (d.eqp_rate + '%');
        document.getElementById('s5').textContent = passRate;
        document.getElementById('s6').textContent = eqpRate;
        if(d.has_data === false) {
            var emptyEls = ['chartOutput','chartWO','chartEqp','chartWS'];
            emptyEls.forEach(function(id) {
                var node = document.getElementById(id);
                if(node) node.innerHTML = '<div class="empty">暂无数据，完成报工过账后生成</div>';
            });
            var ls0 = document.getElementById('lowStock');
            if(ls0) ls0.innerHTML = '<tr><td colspan="3" class="empty">暂无库存预警</td></tr>';
            var om0 = document.getElementById('overdueMaint');
            if(om0) om0.innerHTML = '<tr><td colspan="3" class="empty">暂无逾期保养</td></tr>';
            return;
        }

        var primary = dashboardChartColor('--primary-600', '#2563eb');
        var success = dashboardChartColor('--success', '#16845b');
        var danger = dashboardChartColor('--danger', '#cf3f4f');
        var muted = dashboardChartColor('--text-muted', '#667085');
        var border = dashboardChartColor('--border-subtle', '#e2e8f0');
        var chartText = {color: muted, fontFamily: 'Microsoft YaHei UI'};
        var axis = {axisLine:{lineStyle:{color:border}},axisTick:{show:false},axisLabel:chartText,splitLine:{lineStyle:{color:border,type:'dashed'}}};

        var c1 = echarts.init(document.getElementById('chartOutput'));
        c1.setOption({
            color:[success,danger], textStyle:chartText, grid:{left:42,right:18,top:42,bottom:28},
            tooltip:{trigger:'axis'}, legend:{data:['合格','不良'],right:0,textStyle:chartText},
            xAxis:Object.assign({type:'category',data:d.daily_output.map(function(i){return i.date.slice(5)})},axis),
            yAxis:Object.assign({type:'value'},axis),
            series:[
                {name:'合格',type:'line',smooth:true,symbolSize:7,data:d.daily_output.map(function(i){return i.qualified}),lineStyle:{width:3},areaStyle:{opacity:.08}},
                {name:'不良',type:'line',smooth:true,symbolSize:7,data:d.daily_output.map(function(i){return i.defect}),lineStyle:{width:2}}
            ]
        });

        var c2 = echarts.init(document.getElementById('chartWO'));
        c2.setOption({
            color:[primary,success,'#7c8da6','#b56a09'],textStyle:chartText,tooltip:{trigger:'item'},
            series:[{type:'pie',radius:['48%','72%'],center:['50%','52%'],data:d.wo_stats,
                itemStyle:{borderColor:dashboardChartColor('--surface','#fff'),borderWidth:3},label:{color:muted,formatter:'{b}  {c}'}}]
        });

        var c3 = echarts.init(document.getElementById('chartEqp'));
        c3.setOption({
            color:[primary],textStyle:chartText,series:[{
                type:'gauge',progress:{show:true,width:12},radius:'84%',axisLine:{lineStyle:{width:12,color:[[1,border]]}},
                axisTick:{show:false},splitLine:{length:8,lineStyle:{color:muted}},pointer:{length:'58%',width:5},
                axisLabel:{fontSize:10,color:muted},detail:{valueAnimation:true,formatter:'{value}%',fontSize:22,color:primary,offsetCenter:[0,'68%']},
                title:{color:muted,offsetCenter:[0,'92%']},data:[{value:d.eqp_rate,name:'综合稼动率'}]
            }]
        });

        var c4 = echarts.init(document.getElementById('chartWS'));
        c4.setOption({
            color:[primary],textStyle:chartText,grid:{left:42,right:18,top:24,bottom:48},tooltip:{trigger:'axis'},
            xAxis:Object.assign({type:'category',data:d.workshop_output.map(function(i){return i.workshop_name}),axisLabel:{color:muted,rotate:22}},axis),
            yAxis:Object.assign({type:'value'},axis),series:[{type:'bar',barMaxWidth:30,data:d.workshop_output.map(function(i){return i.qty}),itemStyle:{borderRadius:[5,5,0,0]}}]
        });

        window.__mesDashboardCharts = [c1,c2,c3,c4];
        if(!window.__mesDashboardResizeBound) {
            window.addEventListener('resize',function(){
                (window.__mesDashboardCharts || []).forEach(function(chart){ chart.resize(); });
            });
            window.__mesDashboardResizeBound = true;
        }

        var ls = document.getElementById('lowStock');
        if(d.low_stock.length) {
            ls.innerHTML = d.low_stock.map(function(i){return '<tr><td>'+dashboardText(i.product_name)+'</td><td>'+dashboardText(i.code)+'</td><td><strong class="text-danger">'+dashboardText(i.quantity)+'</strong></td></tr>'}).join('');
        } else {
            ls.innerHTML = '<tr><td colspan="3" class="empty">暂无库存预警</td></tr>';
        }

        var om = document.getElementById('overdueMaint');
        if(d.overdue_maint.length) {
            om.innerHTML = d.overdue_maint.map(function(i){return '<tr><td>'+dashboardText(i.plan_name)+'</td><td>'+dashboardText(i.equipment_name)+'</td><td><strong class="text-warning">'+dashboardText(i.next_date)+'</strong></td></tr>'}).join('');
        } else {
            om.innerHTML = '<tr><td colspan="3" class="empty">暂无逾期保养</td></tr>';
        }
    });
}

// 初始化演示数据（管理员）：POST /api/sys/demo-seed → 成功后刷新当前页
function initDemoSeed() {
    if(typeof api !== 'function') return;
    if(!confirm('将生成一组演示数据（DEMO- 前缀：车间/工序/产品/BOM/工艺路线/客户/供应商/设备/工单/报工，可重复执行不会重复生成）。继续？')) return;
    var btn = document.getElementById('demoSeedBtn');
    if(btn) btn.disabled = true;
    api('/api/sys/demo-seed', {method:'POST', body:{}}).then(function(r) {
        if(btn) btn.disabled = false;
        if(r && r.code === 0) {
            alert('演示数据初始化完成：' + ((r.data && r.data.created) ? r.data.created.length : 0) + ' 项已创建');
            renderPage(typeof curPage !== 'undefined' ? curPage : 'home');
        } else {
            alert((r && r.message) || '演示数据初始化失败');
        }
    });
}
