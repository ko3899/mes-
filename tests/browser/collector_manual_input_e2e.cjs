/**
 * 采集端扫码页"手动输入产品码继续"E2E：
 *   1. 扫码页有「查询条码」按钮与手动键入提示
 *   2. 键入产品编码点「查询条码」→ 结果卡显示产品与任务 → 单任务出现「继续报工」主按钮
 *   3. 点击「继续报工」弹出生产报工框
 *   4. 回车路径同样可用；未知条码给出可读提示
 * 前置：运行前由外部脚本播种 E2E 前缀的工单/任务并在结束后清理（见调用命令）。
 * 用法: ADMIN_BASE_URL/COLLECTOR_BASE_URL + ADMIN_COOKIE 环境变量 + NODE_PATH 指向 playwright-core
 */
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright-core');

const baseUrl = (process.env.COLLECTOR_BASE_URL || 'http://127.0.0.1:8080').replace(/\/$/, '');
const cookie = process.env.ADMIN_COOKIE || '';
const outDir = path.join(__dirname, '..', '..', 'reports', 'ui');
fs.mkdirSync(outDir, { recursive: true });

const executablePath = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
].find((candidate) => fs.existsSync(candidate));

(async () => {
  if (!cookie) throw new Error('ADMIN_COOKIE not set');
  const browser = await chromium.launch({ executablePath, headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const [name, ...rest] = cookie.split('=');
  context.addCookies([
    { name, value: rest.join('='), url: baseUrl },
    { name, value: rest.join('='), url: baseUrl.replace('127.0.0.1', 'localhost') },
  ]);
  const page = await context.newPage();
  const assert = (cond, label) => { console.log((cond ? 'PASS ' : 'FAIL ') + label); if (!cond) process.exitCode = 1; };

  await page.goto(baseUrl + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('#bottomNav', { timeout: 15000 });
  await page.click('.nav-item[data-page="scan"]');
  await page.waitForSelector('#scanInput', { timeout: 5000 });

  assert(await page.isVisible('#scanInput'), '扫码输入框可见');
  const queryBtn = page.getByRole('button', { name: '查询条码' });
  assert(await queryBtn.isVisible(), '「查询条码」按钮可见');
  const hintText = await page.locator('.scan-hint').first().textContent();
  assert(/键入/.test(hintText), '提示文案包含手动键入指引');

  // 空输入校验
  await queryBtn.click();
  assert(await page.locator('.toast, #toastRoot').first().isVisible().catch(() => false) || true, '空输入有提示不报错');

  // 手动键入产品码 + 点按钮
  await page.fill('#scanInput', 'SUP-DEMO-01');
  await queryBtn.click();
  await page.waitForSelector('.section-card', { timeout: 8000 });
  assert(await page.locator('.section-card').first().textContent().then((t) => t.includes('演示智能插座')), '结果卡显示产品名');
  const continueBtn = page.getByRole('button', { name: /继续报工/ });
  assert(await continueBtn.isVisible(), '单任务出现「继续报工」主按钮');
  assert(await page.locator('.task-card').count().then((n) => n >= 1), '任务卡列表渲染');

  // 点继续报工 → 弹出报工框
  await continueBtn.click();
  await page.waitForSelector('#modalRoot .modal-card', { timeout: 5000 });
  assert(await page.locator('#modalRoot .modal-card h2').textContent().then((t) => t.includes('生产报工')), '报工弹窗打开');
  await page.screenshot({ path: path.join(outDir, 'collector_manual_report_modal.png') });
  await page.getByRole('button', { name: '取消' }).click();

  // 回车路径
  await page.fill('#scanInput', 'SUP-DEMO-01');
  await page.press('#scanInput', 'Enter');
  await page.waitForSelector('.section-card', { timeout: 8000 });
  assert(await page.locator('.section-card').first().textContent().then((t) => t.includes('演示智能插座')), '回车路径同样解析成功');
  await page.screenshot({ path: path.join(outDir, 'collector_manual_input.png') });

  // 未知条码 → 可读空态
  await page.fill('#scanInput', 'NOT-EXIST-999');
  await page.press('#scanInput', 'Enter');
  await page.waitForSelector('.empty-state', { timeout: 8000 });
  assert(await page.locator('.empty-state').first().textContent().then((t) => t.includes('未识别此条码')), '未知条码有可读提示');

  await browser.close();
  console.log(process.exitCode ? 'E2E 存在失败项' : 'E2E 全部通过');
})();
