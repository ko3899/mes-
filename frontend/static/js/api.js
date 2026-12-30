(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.MESCollector = Object.assign(root.MESCollector || {}, api);
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function createCollectorApi(client) {
    return {
      login: function (body) { return client.post('/api/login', body); },
      logout: function () { return client.post('/api/logout', {}); },
      userInfo: function () { return client.get('/api/user/info'); },
      summary: function () { return client.get('/api/collector/summary'); },
      tasks: function () { return client.get('/api/prod/task/list?mine=1&size=50'); },
      reports: function () { return client.get('/api/prod/report/list?mine=1&date=today&size=20'); },
      resolveBarcode: function (code) {
        return client.get('/api/collector/barcode/' + encodeURIComponent(code));
      },
      startTask: function (id) {
        return client.post('/api/prod/task/update', {id: id, status: 1});
      },
      addReport: function (body) { return client.post('/api/prod/report/add', body); },
      inspections: function () { return client.get('/api/qm/incoming/list?status=0&size=20'); },
      addInspection: function (body) { return client.post('/api/qm/incoming/add', body); },
      inventory: function () { return client.get('/api/inv/balance/list'); },
      borrowTool: function (body) { return client.post('/api/tool/borrow/add', body); },
      transfers: function (workorder_id) { return client.get('/api/prod/transfer/list?size=50&workorder_id=' + encodeURIComponent(workorder_id || '')); },
      addTransfer: function (body) { return client.post('/api/prod/transfer/add', body); },
      materialReqs: function () { return client.get('/api/prod/material/list?size=50'); },
      requestMaterial: function (id, quantity) { return client.post('/api/prod/material/' + id + '/request', {quantity: quantity}); },
      receiveMaterial: function (id, quantity) { return client.post('/api/prod/material/' + id + '/receive', {quantity: quantity}); },
      returnMaterial: function (id, quantity) { return client.post('/api/prod/material/' + id + '/return', {quantity: quantity}); },
      exceptions: function () { return client.get('/api/process/exception/list?size=50'); },
      addException: function (body) { return client.post('/api/process/exception/add', body); },
      checkPlans: function () { return client.get('/api/eqp/maintenance/list?size=50'); },
      addCheck: function (body) { return client.post('/api/eqp/check/add', body); },
    };
  }

  return {createCollectorApi: createCollectorApi};
}));
