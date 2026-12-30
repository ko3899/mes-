const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const read = (file) => fs.readFileSync(path.join(root, file), 'utf8');

test('collector exposes material request, exception report and equipment check pages', () => {
  const pages = read('frontend/static/js/pages.js');
  assert.match(pages, /renderMaterialReq/);
  assert.match(pages, /renderException/);
  assert.match(pages, /renderCheck/);
  // 分发注册
  assert.match(pages, /page === 'materialreq'/);
  assert.match(pages, /page === 'exception'/);
  assert.match(pages, /page === 'check'/);
  // 首页快捷入口
  assert.match(pages, /'materialreq'/);
  assert.match(pages, /'exception'/);
  assert.match(pages, /'check'/);
});

test('collector api exposes the new endpoints', () => {
  const api = read('frontend/static/js/api.js');
  for (const m of ['materialReqs', 'requestMaterial', 'receiveMaterial', 'returnMaterial',
    'exceptions', 'addException', 'checkPlans', 'addCheck']) {
    assert.match(api, new RegExp(m + '\\s*:'), 'missing api method ' + m);
  }
  assert.match(api, /\/api\/prod\/material\/list/);
  assert.match(api, /\/api\/process\/exception\/add/);
  assert.match(api, /\/api\/eqp\/check\/add/);
});

test('collector page titles include the new pages', () => {
  const app = read('frontend/static/js/app.js');
  assert.match(app, /materialreq:\s*'领料 \/ 退料'/);
  assert.match(app, /exception:\s*'异常上报'/);
  assert.match(app, /check:\s*'设备点检'/);
});

test('collector report records show approval status', () => {
  const pages = read('frontend/static/js/pages.js');
  assert.match(pages, /approval_status/);
  assert.match(pages, /待审核/);
  assert.match(pages, /已过账/);
});

test('operator role carries the field write permissions used by the collector', () => {
  const roles = fs.readFileSync(path.join(root, 'backend', 'init_business_roles.py'), 'utf8');
  // operator 段
  const i = roles.indexOf("'operator'");
  const seg = roles.slice(i, i + 600);
  for (const perm of ['prod:task:write', 'prod:extension:write', 'process:write', 'eqp:write']) {
    assert.match(seg, new RegExp("'" + perm + "'"), 'operator missing ' + perm);
  }
});
