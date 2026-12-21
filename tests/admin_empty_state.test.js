const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const read = (file) => fs.readFileSync(path.join(root, file), 'utf8');

test('analytics pages treat null metrics as no-data instead of rendering 100%', () => {
  const analytics = read('admin/static/js/pages/analytics.js');
  assert.match(analytics, /has_data/);
  assert.match(analytics, /暂无数据/);
  assert.match(analytics, /== null/);
  assert.match(analytics, /暂无设备\/工单\/报工数据/);
  assert.doesNotMatch(analytics, /d\.oee\s*\+\s*'%'/);
});

test('home dashboard shows empty-state guidance and demo seed entry', () => {
  const home = read('admin/static/js/pages/home.js');
  assert.match(home, /demoSeedHint/);
  assert.match(home, /initDemoSeed/);
  assert.match(home, /\/api\/sys\/demo-seed/);
  assert.match(home, /暂无数据，完成报工过账后生成/);
  assert.match(home, /pass_rate == null/);
  assert.match(home, /eqp_rate == null/);
});

test('qm statistics treats null rates as no-data', () => {
  const qm = read('admin/static/js/pages/qm_ext.js');
  assert.match(qm, /rateText/);
  assert.match(qm, /暂无数据/);
  assert.doesNotMatch(qm, /d\.incoming_rate\s*\+\s*'%'/);
});

test('demo seed service is idempotent and prefixed with DEMO-', () => {
  const seed = read('backend/services/demo_seed.py');
  assert.match(seed, /DEMO-/);
  assert.match(seed, /demo_counts/);
  assert.match(seed, /seed_demo_data/);
  // 幂等：先查再插
  assert.match(seed, /_find_code/);
});

test('demo seed includes a pending NG quality disposition for the quality loop page', () => {
  const seed = read('backend/services/demo_seed.py');
  assert.match(seed, /DEMO-QD-001/);
  assert.match(seed, /DEMO-SN-001/);
  assert.match(seed, /pending_review/);
  assert.match(seed, /quality_hold/);
});

test('system config page exposes demo seed panel with status and init action', () => {
  const sys = read('admin/static/js/pages/sys_ext.js');
  assert.match(sys, /demoSeedPanel/);
  assert.match(sys, /demoSeedInitBtn/);
  assert.match(sys, /demoSeedStatus/);
  assert.match(sys, /\/api\/sys\/demo-seed\/status/);
  assert.match(sys, /\/api\/sys\/demo-seed'/);
  assert.match(sys, /initDemoSeedFromConfig/);
});


test('system config page exposes demo seed clear action', () => {
  const sys = read('admin/static/js/pages/sys_ext.js');
  assert.match(sys, /demoSeedClearBtn/);
  assert.match(sys, /clearDemoSeedFromConfig/);
  assert.match(sys, /method:'DELETE'/);
});

test('manual order registry skips non-record aggregate tables', () => {
  const ui = read('admin/static/js/ui_utils.js');
  assert.match(ui, /data-no-manual-order/);
  const f3 = read('admin/static/js/pages/final3.js');
  assert.match(f3, /content_no-manual-order|data-no-manual-order/);
});
