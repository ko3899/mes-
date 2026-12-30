(function () {
  'use strict';
  var kit = window.MESCollector;
  var doc = document;
  var apiClient = kit.createApiClient(window.fetch.bind(window));
  var api = kit.createCollectorApi(apiClient);
  var scanner = kit.createScanner({
    navigator: navigator,
    BarcodeDetector: window.BarcodeDetector,
    requestFrame: window.requestAnimationFrame.bind(window),
    cancelFrame: window.cancelAnimationFrame.bind(window),
  });
  var currentUser = null;
  var queue = null;
  var pages = null;
  var currentPage = 'home';
  var toastTimer = null;

  function byId(id) { return doc.getElementById(id); }
  function setAuthenticatedView(authenticated) {
    byId('loginView').classList.toggle('is-hidden', authenticated);
    byId('appView').classList.toggle('is-hidden', !authenticated);
  }
  function toast(message) {
    var target = byId('toastRoot'); target.textContent = message || '操作未完成'; target.classList.add('is-visible');
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { target.classList.remove('is-visible'); }, 2400);
  }
  function setNetworkState() {
    var online = navigator.onLine !== false; var state = byId('networkState');
    state.classList.toggle('is-offline', !online); state.querySelector('span').textContent = online ? '在线' : '离线';
    byId('offlineBanner').classList.toggle('is-hidden', online);
    updateSyncCount();
  }
  function updateSyncCount() {
    var counts = queue ? queue.counts() : {total: 0}; byId('syncCount').textContent = String(counts.total || 0);
  }
  async function syncOfflineQueue() {
    if (!queue) return; if (navigator.onLine === false) { toast('网络尚未恢复'); return; }
    var counts = await queue.sync(); updateSyncCount();
    if (counts.needsAttention) toast('有 ' + counts.needsAttention + ' 条记录需要处理');
    else if (!counts.total) toast('离线记录已同步');
  }
  function closeModal() { byId('modalRoot').classList.add('is-hidden'); byId('modalRoot').replaceChildren(); }
  function formField(label, input) { var wrap = doc.createElement('label'); wrap.className = 'field'; var span = doc.createElement('span'); span.textContent = label; wrap.append(span, input); return wrap; }
  function makeInput(type, placeholder) { var input = doc.createElement('input'); input.className = 'form-control'; input.type = type; input.placeholder = placeholder; return input; }
  function clientOperationId() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') return window.crypto.randomUUID();
    return 'mobile-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
  }
  function openReport(task, onSuccess) {
    var root = byId('modalRoot'); root.replaceChildren(); root.classList.remove('is-hidden');
    var card = doc.createElement('form'); card.className = 'modal-card';
    var title = doc.createElement('h2'); title.textContent = '生产报工'; var detail = doc.createElement('p'); detail.textContent = (task.task_no || '') + ' · ' + (task.process_name || '未命名工序');
    var qualified = makeInput('number', '本次合格数量'); qualified.min = '0.000001'; qualified.step = 'any';
    var defect = makeInput('number', '本次不良数量'); defect.min = '0'; defect.step = 'any'; defect.value = '0';
    var remark = doc.createElement('textarea'); remark.className = 'form-control'; remark.placeholder = '备注（可选）';
    var actions = doc.createElement('div'); actions.className = 'action-row';
    var cancel = doc.createElement('button'); cancel.type = 'button'; cancel.className = 'button button-secondary'; cancel.textContent = '取消'; cancel.addEventListener('click', closeModal);
    var submit = doc.createElement('button'); submit.type = 'submit'; submit.className = 'button button-primary'; submit.textContent = '确认报工'; actions.append(cancel, submit);
    card.append(title, detail, formField('合格数量', qualified), formField('不良数量', defect), formField('备注', remark), actions); root.append(card);
    card.addEventListener('submit', async function (event) {
      event.preventDefault(); var good = Number(qualified.value); var bad = Number(defect.value || 0);
      if (!(good > 0) || bad < 0) { toast('请输入正确的报工数量'); return; }
      var body = {task_id: task.id, workorder_id: task.workorder_id, process_id: task.process_id, qualified_qty: good, defect_qty: bad, controlled: true, client_operation_id: clientOperationId(), remark: remark.value.trim()};
      submit.disabled = true;
      if (navigator.onLine === false) {
        try { queue.enqueue({url: '/api/prod/report/add', body: body}); updateSyncCount(); closeModal(); toast('已离线暂存，联网后自动同步'); }
        catch (queueError) { toast(queueError && queueError.message || '离线暂存失败'); }
        return;
      }
      var result = await api.addReport(body); submit.disabled = false;
      if (!result.ok && (result.type === 'network' || result.type === 'server')) {
        try { queue.enqueue({url: '/api/prod/report/add', body: body}); updateSyncCount(); closeModal(); toast('网络异常，报工已暂存'); }
        catch (queueError) { toast(queueError && queueError.message || '离线暂存失败，请重试'); }
        return;
      }
      if (!result.ok) { toast(result.message); return; }
      closeModal(); toast('报工成功'); if (onSuccess) onSuccess();
    });
  }
  var titles = {home: '现场工作台', scan: '扫码采集', task: '我的任务', report: '生产报工', quality: '来料检验', material: '库存 / 工具', materialreq: '领料 / 退料', exception: '异常上报', check: '设备点检'};
  function navigate(page) {
    currentPage = titles[page] ? page : 'home'; localStorage.setItem('mes.collector.page', currentPage); byId('pageTitle').textContent = titles[currentPage];
    doc.querySelectorAll('.nav-item').forEach(function (item) { var active = item.dataset.page === currentPage; item.classList.toggle('is-active', active); if (active) item.setAttribute('aria-current', 'page'); else item.removeAttribute('aria-current'); });
    pages.render(currentPage);
  }
  function activate(user) {
    currentUser = user; byId('userName').textContent = user.real_name || user.username; byId('userAvatar').textContent = (user.real_name || user.username || '操').charAt(0);
    queue = kit.createOfflineQueue({storage: localStorage, userId: user.id, api: function (item) { return apiClient.request(item.url, {method: item.method, body: item.body}); }});
    pages = kit.createCollectorPages({document: doc, api: api, scanner: scanner, container: byId('pageContent'), ui: {toast: toast, navigate: navigate, openReport: openReport, openTransfer: openTransfer}});
    setAuthenticatedView(true); setNetworkState(); navigate(localStorage.getItem('mes.collector.page') || 'home'); if (navigator.onLine !== false) syncOfflineQueue();
  }
    async function login(event) {
      event.preventDefault(); var username = byId('usernameInput').value.trim(); var password = byId('passwordInput').value; var error = byId('loginError');
      if (!username || !password) { error.textContent = '请输入工号和密码'; return; }
      var body = {username: username, password: password};
      var button = byId('loginButton'); button.disabled = true; button.textContent = '正在验证…'; error.textContent = '';
      var result = await api.login(body); button.disabled = false; button.textContent = '进入工作台';
      if (!result.ok) {
        error.textContent = result.message;
        return;
      }
      byId('passwordInput').value = ''; activate(result.data);
    }
  function openTransfer(task, onSuccess) {
    // 需要下道工序：先拉该工单的执行步骤
    apiClient.request('/api/prod/workorder/' + encodeURIComponent(task.workorder_id) + '/executable-steps').then(function (res) {
      var steps = res && res.ok && res.data ? (res.data.steps || res.data || []) : [];
      if (!Array.isArray(steps)) steps = [];
      if (!steps.length) { toast('该工单没有可转移的下道工序（可能未下达或已全部完成）'); return; }
      var curIdx = steps.findIndex(function (s) { return Number(s.process_id) === Number(task.process_id); });
      var target = curIdx >= 0 ? steps[curIdx + 1] : null;
      if (!target) { toast('这是最后一道工序，无需转移'); return; }
      var root = byId('modalRoot'); root.replaceChildren(); root.classList.remove('is-hidden');
      var card = doc.createElement('form'); card.className = 'modal-card';
      var title = doc.createElement('h2'); title.textContent = '工序转移';
      var detail = doc.createElement('p'); detail.textContent = (task.task_no || '') + ' → ' + (target.process_name || ('工序 #' + target.process_id));
      var qty = makeInput('number', '转移数量'); qty.min = '0.000001'; qty.step = 'any';
      var actions = doc.createElement('div'); actions.className = 'action-row';
      var cancel = doc.createElement('button'); cancel.type = 'button'; cancel.className = 'button button-secondary'; cancel.textContent = '取消'; cancel.addEventListener('click', closeModal);
      var submit = doc.createElement('button'); submit.type = 'submit'; submit.className = 'button button-primary'; submit.textContent = '确认转移';
      actions.append(cancel, submit);
      card.append(title, detail, formField('转移数量', qty), actions); root.append(card);
      card.addEventListener('submit', async function (event) {
        event.preventDefault();
        var q = Number(qty.value); if (!(q > 0)) { toast('请输入正确的转移数量'); return; }
        submit.disabled = true;
        var r = await apiClient.request('/api/prod/transfer/add', {method: 'POST', body: {workorder_id: task.workorder_id, from_process_id: task.process_id, to_process_id: target.process_id, quantity: q}});
        submit.disabled = false;
        if (r && r.ok) { closeModal(); toast('转移成功'); if (onSuccess) onSuccess(); }
        else toast((r && r.message) || '转移失败');
      });
    });
  }

  async function logout() { if (pages) pages.destroy(); await api.logout(); currentUser = null; queue = null; pages = null; closeModal(); setAuthenticatedView(false); byId('passwordInput').value = ''; }

  function openSettings() {
    var root = byId('modalRoot'); root.replaceChildren(); root.classList.remove('is-hidden');
    var card = doc.createElement('form'); card.className = 'modal-card';
    var title = doc.createElement('h2'); title.textContent = '账号设置';
    var who = doc.createElement('p');
    who.textContent = (currentUser && (currentUser.real_name || currentUser.username) || '') + (currentUser && currentUser.username ? '（' + currentUser.username + '）' : '');
    var oldPwd = makeInput('password', '原密码');
    var newPwd = makeInput('password', '新密码（至少 6 位）');
    var actions = doc.createElement('div'); actions.className = 'action-row';
    var cancel = doc.createElement('button'); cancel.type = 'button'; cancel.className = 'button button-secondary'; cancel.textContent = '取消'; cancel.addEventListener('click', closeModal);
    var save = doc.createElement('button'); save.type = 'submit'; save.className = 'button button-primary'; save.textContent = '修改密码';
    var out = doc.createElement('button'); out.type = 'button'; out.className = 'button button-secondary'; out.textContent = '退出登录'; out.addEventListener('click', function () { closeModal(); logout(); });
    actions.append(cancel, out, save);
    card.append(title, who, formField('原密码', oldPwd), formField('新密码', newPwd), actions);
    root.append(card);
    card.addEventListener('submit', async function (event) {
      event.preventDefault();
      var o = (oldPwd.value || '').trim(); var n = (newPwd.value || '').trim();
      if (!o || !n) { toast('请填写原密码和新密码'); return; }
      if (n.length < 6) { toast('新密码至少 6 位'); return; }
      save.disabled = true;
      var res = await apiClient.request('/api/sys/user/change-password', {method: 'POST', body: {old_password: o, new_password: n}});
      save.disabled = false;
      if (res && res.ok) { toast('密码已修改'); closeModal(); }
      else toast((res && res.message) || '修改失败');
    });
  }

  doc.addEventListener('DOMContentLoaded', async function () {
    setAuthenticatedView(false); byId('loginForm').addEventListener('submit', login); byId('userButton').addEventListener('click', openSettings); byId('networkState').addEventListener('click', syncOfflineQueue); byId('syncButton').addEventListener('click', syncOfflineQueue);
    byId('bottomNav').addEventListener('click', function (event) { var item = event.target.closest('[data-page]'); if (item) navigate(item.dataset.page); });
    window.addEventListener('online', function () { setNetworkState(); syncOfflineQueue(); }); window.addEventListener('offline', setNetworkState);
    var session = await api.userInfo(); if (session.ok) activate(session.data);
  });
}());
