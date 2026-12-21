/**
 * 全页面能力审计：遍历管理后台所有菜单页面，检查
 *   1) 手动排序（上移/下移）控件是否按 manualOrderRegistry 注入
 *   2) 行操作列是否具备 编辑/删除 按钮（找出缺删除的页面）
 *   3) 工具栏按钮（新增/导入/导出/刷新）齐备情况
 * 仅对有数据的页面判定控件注入；空数据页面标记 skipped-empty。
 *
 * 用法:
 *   ADMIN_BASE_URL=http://127.0.0.1:8080 ADMIN_COOKIE='mes_main_session=xxx' \
 *   NODE_PATH=<playwright-core 所在 node_modules> node tests/browser/admin_page_capability_audit.cjs
 * 结果输出 reports/ui/page_capability_audit.json 与关键页面截图。
 */
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright-core');

const baseUrl = process.env.ADMIN_BASE_URL || 'http://127.0.0.1:8080';
const cookie = process.env.ADMIN_COOKIE || '';
const outDir = path.join(__dirname, '..', '..', 'reports', 'ui');
fs.mkdirSync(outDir, { recursive: true });

const executablePath = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
].find((candidate) => fs.existsSync(candidate));

const AUDIT_SNIPPET = () => {
  const root = document.getElementById('pageContent');
  if (!root) return { error: 'no #pageContent' };
  const tables = [...root.querySelectorAll('table')].filter((t) => t.getAttribute('data-no-manual-order') !== '1');
  const rows = tables.flatMap((t) => [...t.querySelectorAll('tbody > tr')])
    .filter((tr) => !tr.querySelector('td.empty'));
  const btnText = (b) => (b.textContent || '').trim();
  return {
    curPage: window.curPage || '',
    tables: tables.length,
    rows: rows.length,
    manualOrderButtons: root.querySelectorAll('.manual-order-step').length,
    moveButtonsDisabled: [...root.querySelectorAll('.manual-order-step')].filter((b) => b.disabled).length,
    rowsWithEdit: rows.filter((tr) => tr.textContent.includes('编辑')).length,
    rowsWithDelete: rows.filter((tr) => tr.textContent.includes('删除')).length,
    // 用户管理：内置管理员(id=1) 按权限保护不提供删除按钮，审计不应把它算作「有编辑无删除」
    rowsWithoutDelete: rows.filter((tr) => tr.textContent.includes('编辑') && !tr.textContent.includes('删除')).map((tr) => (tr.cells[0] ? tr.cells[0].textContent.trim() : '')),
    toolbar: [...root.querySelectorAll('.card-title button')].map(btnText).slice(0, 12),
    inRegistry: !!(window.MESUI && MESUI.manualOrderRegistry && MESUI.manualOrderRegistry[window.curPage]),
  };
};

const MENU_SNIPPET = () => {
  const keys = [];
  (window.MENUS || []).forEach((m) => {
    if (m.sub) m.sub.forEach((s) => keys.push({ key: s.k, title: m.t + '/' + s.t }));
    else keys.push({ key: m.k, title: m.t });
  });
  return keys;
};

(async () => {
  if (!executablePath) throw new Error('Chrome/Edge not found');
  const browser = await chromium.launch({ executablePath, headless: true });
  const context = await browser.newContext({ viewport: { width: 1500, height: 900 } });
  if (cookie) {
    const [name, ...rest] = cookie.split('=');
    const value = rest.join('=');
    context.addCookies([
      { name, value, url: baseUrl },
      { name, value, url: baseUrl.replace('127.0.0.1', 'localhost') },
    ]);
  }
  const page = await context.newPage();
  page.on('pageerror', (err) => console.error('[pageerror]', String(err).slice(0, 200)));

  await page.goto(baseUrl + '/admin', { waitUntil: 'networkidle' });
  await page.waitForSelector('#appPage .menu-title', { timeout: 15000 });
  await page.waitForTimeout(600);

  const pages = await page.evaluate(MENU_SNIPPET);
  console.log(`共 ${pages.length} 个页面待审计`);
  const report = [];
  for (const { key, title } of pages) {
    try {
      await page.evaluate((k) => goPage(k), key);
      await page.waitForTimeout(1000);
      const info = await page.evaluate(AUDIT_SNIPPET);
      info.key = key;
      info.title = title;
      if (info.rows === 0) info.verdict = 'skipped-empty';
      else if (info.inRegistry && info.manualOrderButtons === 0) info.verdict = 'MISSING-MANUAL-ORDER';
      else info.verdict = 'ok';
      report.push(info);
      const short = `${key.padEnd(24)} rows=${String(info.rows).padStart(3)} move=${String(info.manualOrderButtons).padStart(3)} edit=${String(info.rowsWithEdit).padStart(3)} del=${String(info.rowsWithDelete).padStart(3)} ${info.verdict}`;
      console.log(short);
    } catch (err) {
      report.push({ key, title, error: String(err).slice(0, 300), verdict: 'render-error' });
      console.log(`${key}  render-error: ${String(err).slice(0, 120)}`);
    }
  }

  // 关键页面截图留证
  for (const key of ['sys/dept', 'sys/user', 'sys/role', 'base/route']) {
    try {
      await page.evaluate((k) => goPage(k), key);
      await page.waitForTimeout(1200);
      await page.screenshot({ path: path.join(outDir, `audit_${key.replace('/', '_')}.png`) });
    } catch (err) {
      console.error(`screenshot ${key} failed:`, String(err).slice(0, 120));
    }
  }

  fs.writeFileSync(path.join(outDir, 'page_capability_audit.json'), JSON.stringify(report, null, 2));
  const missing = report.filter((r) => r.verdict === 'MISSING-MANUAL-ORDER');
  const errors = report.filter((r) => r.verdict === 'render-error');
  const noDelete = report.filter((r) => r.rows > 0 && r.rowsWithEdit > 0 && r.rowsWithDelete === 0
    && !(r.rowsWithoutDelete && r.rowsWithoutDelete.length > 0 && r.rowsWithoutDelete.every((id) => id === '1')));
  console.log('\n===== 汇总 =====');
  console.log(`页面总数: ${report.length}, 有数据页面: ${report.filter((r) => r.rows > 0).length}`);
  console.log(`缺上下移(注册但有数据无控件): ${missing.map((r) => r.key).join(', ') || '无'}`);
  console.log(`有编辑无删除的页面: ${noDelete.map((r) => r.key).join(', ') || '无'}`);
  console.log(`渲染报错页面: ${errors.map((r) => r.key).join(', ') || '无'}`);
  await browser.close();
})();
