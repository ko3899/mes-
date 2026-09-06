const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const baseUrl = process.env.ADMIN_BASE_URL || 'http://127.0.0.1:8080/admin';
const executablePath = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
].find((candidate) => fs.existsSync(candidate));

async function overflowReport(page, scope) {
  return page.evaluate((scope) => {
    const visible = (element) => {
      const style = getComputedStyle(element);
      if (style.display === 'none' || style.visibility === 'hidden') return false;
      const rect = element.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };
    const source = scope === 'modal' ? '#modal .modal-bd' : '#pageContent';
    const root = document.querySelector(source);
    if (!root) return { contentOverflow: 0, items: [] };

    const items = [...root.querySelectorAll('.card, .modal-bd, .form-row')]
      .filter((element) => visible(element))
      .map((element) => ({
        selector: element.tagName.toLowerCase()
          + (element.id ? `#${element.id}` : '')
          + (element.className && typeof element.className === 'string' ? `.${element.className.trim().split(/\s+/).join('.')}` : ''),
        text: (element.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60),
        overflow: element.scrollWidth - element.clientWidth,
        overflowX: getComputedStyle(element).overflowX,
      }))
      .filter((item) => item.overflow > 1);

    return {
      contentOverflow: root.scrollWidth - root.clientWidth,
      items,
    };
  }, scope);
}

(async () => {
  assert.ok(executablePath, 'Chrome or Edge executable is required');
  const browser = await chromium.launch({ headless: true, executablePath });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const findings = [];

  try {
    await page.goto(baseUrl, { waitUntil: 'domcontentloaded' });
    await page.locator('#lu').fill('admin');
    await page.locator('#lp').fill('admin123');
    await page.locator('#loginBtn').click();
    await page.locator('#pageContent .dashboard-hero').waitFor({ state: 'visible' });
    const pageKeys = await page.evaluate(() => {
      const keys = [];
      MENUS.forEach((menu) => {
        if (menu.home) keys.push(menu.k);
        else (menu.sub || []).forEach((item) => keys.push(item.k));
      });
      return keys;
    });

    for (const pageKey of pageKeys) {
      for (const [width, height, label] of [[1440, 900, 'desktop'], [390, 844, 'mobile']]) {
        await page.setViewportSize({ width, height });
        await page.evaluate((key) => goPage(key), pageKey);
        await page.waitForTimeout(250);
        const report = await overflowReport(page, 'page');
        if (report.contentOverflow > 1 || report.items.length) {
          findings.push({ page: pageKey, viewport: label, ...report });
        }
      }

      await page.setViewportSize({ width: 1440, height: 900 });
      await page.evaluate((key) => goPage(key), pageKey);
      await page.waitForTimeout(250);
      const addButton = page.locator('#pageContent button').filter({ hasText: /[+＋]/ }).first();
      if (!(await addButton.count())) continue;
      await addButton.click();
      const modalVisible = await page.locator('#modal.show').waitFor({ state: 'visible', timeout: 1500 }).then(() => true).catch(() => false);
      if (!modalVisible) continue;
      await page.waitForTimeout(300);
      const addDetail = page.locator('#modal button').filter({ hasText: /[+＋]\s*(添加|新增)/ }).first();
      if (await addDetail.count()) {
        await addDetail.click();
        await page.waitForTimeout(200);
      }
      const report = await overflowReport(page, 'modal');
      if (report.contentOverflow > 1 || report.items.length) {
        findings.push({ page: `${pageKey} / modal`, viewport: 'desktop', ...report });
      }
      await page.evaluate(() => closeModal());
      await page.locator('#modal.show').waitFor({ state: 'hidden' });
    }

    process.stdout.write(JSON.stringify(findings, null, 2));
    process.stdout.write(`\naudit complete: ${pageKeys.length} pages, ${findings.length} findings\n`);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
