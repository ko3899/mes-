const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const baseUrl = process.env.ADMIN_BASE_URL || 'http://127.0.0.1:8080/admin';
const reportsDir = path.resolve(__dirname, '../../reports/ui');
fs.mkdirSync(reportsDir, { recursive: true });
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
].find((candidate) => fs.existsSync(candidate));

async function assertNoHorizontalOverflow(page, label, stepsSelector) {
  const metrics = await page.evaluate((stepsSelector) => {
    const modal = document.querySelector('#modal .modal');
    const mask = document.getElementById('modal');
    const body = document.querySelector('#mBody');
    const steps = document.querySelector(stepsSelector);
    const modalRect = modal.getBoundingClientRect();
    return {
      modalOverflow: modal.scrollWidth - modal.clientWidth,
      maskCoversViewport: Math.abs(mask.getBoundingClientRect().width - window.innerWidth) <= 1,
      bodyOverflow: body.scrollWidth - body.clientWidth,
      stepsOverflow: steps.scrollWidth - steps.clientWidth,
      outsideModal: [...steps.querySelectorAll('input, select')].filter((input) => {
        const rect = input.getBoundingClientRect();
        return rect.left < modalRect.left - 1 || rect.right > modalRect.right + 1;
      }).length,
    };
  }, stepsSelector);

  assert.equal(metrics.modalOverflow <= 1, true, `${label}: modal has horizontal overflow`);
  assert.equal(metrics.maskCoversViewport, true, `${label}: modal mask does not cover viewport`);
  assert.equal(metrics.bodyOverflow <= 1, true, `${label}: modal body has horizontal overflow`);
  assert.equal(metrics.stepsOverflow <= 1, true, `${label}: detail list has horizontal overflow`);
  assert.equal(metrics.outsideModal, 0, `${label}: detail controls leave the modal`);
  await page.screenshot({
    path: path.join(reportsDir, `modal-${label}.png`),
    fullPage: false,
  });
}

(async () => {
  assert.ok(executablePath, 'Chrome or Edge executable is required for browser acceptance');
  const browser = await chromium.launch({ headless: true, executablePath });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const pageErrors = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));

  try {
    await page.goto(baseUrl, { waitUntil: 'domcontentloaded' });
    await page.locator('#lu').fill('admin');
    await page.locator('#lp').fill('admin123');
    await page.locator('#loginBtn').click();
    await page.locator('#pageContent .dashboard-hero').waitFor({ state: 'visible' });
    const scenarios = [
      { menu: 'base', page: 'base/route', button: '#routeAddBtn', selector: '#routeStepBody', name: 'route' },
      { menu: 'prod', page: 'prod/sales', button: '#salesAddBtn', selector: '#salesLineBody', name: 'sales-lines' },
      { menu: 'prod', page: 'prod/plan', button: '#planAddBtn', selector: '#planLineBody', name: 'plan-lines' },
      { menu: 'org', page: 'flow/def', button: '#flowDefAddBtn', selector: '#flowSteps', name: 'flow-steps' },
    ];

    for (const scenario of scenarios) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.waitForTimeout(100);
      await page.evaluate(() => {
        if (typeof closeModal === 'function') closeModal();
      });
      await page.locator('#modal.show').waitFor({ state: 'hidden' });
      await page.evaluate((pageKey) => goPage(pageKey), scenario.page);
      await page.locator(scenario.button).click();
      await page.locator('#modal.show').waitFor({ state: 'visible' });
      await page.locator(scenario.selector).waitFor({ state: 'visible' });

      for (const [width, height, label] of [
        [1440, 900, 'desktop'],
        [1024, 820, 'tablet'],
        [390, 844, 'mobile'],
      ]) {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(100);
        await assertNoHorizontalOverflow(page, `${scenario.name}-${label}`, scenario.selector);
      }
    }

    assert.deepEqual(pageErrors, []);
    process.stdout.write('modal responsive acceptance passed\n');
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
