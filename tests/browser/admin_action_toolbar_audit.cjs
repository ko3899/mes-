const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const baseUrl = process.env.ADMIN_BASE_URL || 'http://127.0.0.1:8080/admin';
const reportsDir = path.resolve(__dirname, '../../reports/ui');
fs.mkdirSync(reportsDir, { recursive: true });
const executablePath = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
].find((candidate) => fs.existsSync(candidate));

const scenarios = [
  { page: 'base/supplier', label: 'supplier' },
  { page: 'base/customer', label: 'customer' },
  { page: 'base/unit', label: 'unit' },
  { page: 'prod/report', label: 'report' },
  { page: 'prod/material', label: 'material' },
];

async function inspectCard(page, pageKey, label) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate((key) => goPage(key), pageKey);
  await page.waitForTimeout(350);

  const result = await page.evaluate(() => {
    const card = document.querySelector('#pageContent .card');
    if (!card) return { found: false };
    const rect = card.getBoundingClientRect();
    const offenders = [...card.querySelectorAll('*')]
      .filter((element) => {
        const style = getComputedStyle(element);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        const childRect = element.getBoundingClientRect();
        return childRect.width > 0
          && (childRect.left < rect.left - 1 || childRect.right > rect.right + 1);
      })
      .slice(0, 12)
      .map((element) => ({
        selector: element.tagName.toLowerCase()
          + (element.className && typeof element.className === 'string'
            ? `.${element.className.trim().split(/\s+/).join('.')}`
            : ''),
        text: (element.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 45),
        left: element.getBoundingClientRect().left,
        right: element.getBoundingClientRect().right,
        containerRight: rect.right,
        minWidth: getComputedStyle(element).minWidth,
      }));

    const titleBar = card.querySelector('.card-title');
    const duplicateLabels = titleBar
      ? [...titleBar.querySelectorAll('button')]
        .map((button) => (button.textContent || '').trim())
        .filter((labelText, index, labels) => labels.indexOf(labelText) !== index)
      : [];

    const actionCell = card.querySelector('tbody tr td.actions');
    const businessButtons = actionCell
      ? [...actionCell.children].filter((element) => element.tagName === 'BUTTON')
      : [];
    const orderControls = actionCell ? actionCell.querySelector('.manual-order-actions') : null;
    const orderAfterBusiness = !!(actionCell && orderControls
      && (!businessButtons.length
        || businessButtons[businessButtons.length - 1].compareDocumentPosition(orderControls)
          & Node.DOCUMENT_POSITION_FOLLOWING));

    return {
      found: true,
      overflow: card.scrollWidth - card.clientWidth,
      offenders,
      duplicateLabels,
      hasOrderControls: !!orderControls,
      orderAfterBusiness,
      actionCellClass: actionCell ? actionCell.className : '',
    };
  });

  assert.equal(result.found, true, `${pageKey}: page card missing`);
  assert.equal(result.overflow <= 1, true, `${pageKey}: card overflow ${result.overflow}px ${JSON.stringify(result.offenders)}`);
  assert.deepEqual(result.duplicateLabels, [], `${pageKey}: duplicate title buttons ${result.duplicateLabels.join(', ')}`);
  if (result.hasOrderControls) {
    assert.equal(result.actionCellClass.includes('actions'), true, `${pageKey}: action cell is not normalized`);
    assert.equal(result.orderAfterBusiness, true, `${pageKey}: order controls are before business actions`);
  }
  await page.screenshot({ path: path.join(reportsDir, `action-toolbar-${label}.png`), fullPage: false });
  return result;
}

(async () => {
  assert.ok(executablePath, 'Chrome or Edge executable is required');
  const browser = await chromium.launch({ headless: true, executablePath });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const pageErrors = [];
  let currentPage = '';
  page.on('pageerror', (error) => pageErrors.push({ page: currentPage, message: error.message }));

  try {
    await page.goto(baseUrl, { waitUntil: 'domcontentloaded' });
    await page.locator('#lu').fill('admin');
    await page.locator('#lp').fill('admin123');
    await page.locator('#loginBtn').click();
    await page.locator('#pageContent .dashboard-hero').waitFor({ state: 'visible' });

    const results = {};
    for (const scenario of scenarios) {
      currentPage = scenario.page;
      results[scenario.page] = await inspectCard(page, scenario.page, scenario.label);
    }

    assert.deepEqual(pageErrors, []);
    process.stdout.write(JSON.stringify(results, null, 2));
    process.stdout.write('\naction/toolbar acceptance passed\n');

    await page.setViewportSize({ width: 1920, height: 1000 });
    await page.evaluate(() => goPage('prod/material'));
    await page.waitForTimeout(500);
    const desktop = await page.evaluate(() => {
      const wrap = document.querySelector('#pageContent .table-wrap');
      const actionCell = document.querySelector('#pageContent tbody tr td.actions');
      const actionControls = actionCell ? [...actionCell.children] : [];
      const tag = document.querySelector('#pageContent tbody tr .tag');
      const note = document.querySelector('#pageContent .card-title > .muted');
      const actions = document.querySelector('#pageContent .card-title > .toolbar-actions');
      const tops = actionControls.map((control) => control.getBoundingClientRect().top);
      const centers = actionControls.map((control) => {
        const rect = control.getBoundingClientRect();
        return rect.top + rect.height / 2;
      });
      return {
        wrapVerticalOverflow: wrap ? wrap.scrollHeight - wrap.clientHeight : 0,
        wrapHorizontalOverflow: wrap ? wrap.scrollWidth - wrap.clientWidth : 0,
        wrapMaxHeight: wrap ? getComputedStyle(wrap).maxHeight : '',
        actionControls: actionControls.length,
        actionControlRows: centers.length ? new Set(centers.map((center) => Math.round(center))).size : 0,
        actionOverflow: actionCell ? actionCell.scrollWidth - actionCell.clientWidth : 0,
        tagHeight: tag ? tag.getBoundingClientRect().height : 0,
        noteSize: note ? note.getBoundingClientRect().height : 0,
        noteBeforeActions: !!(note && actions && note.getBoundingClientRect().right <= actions.getBoundingClientRect().left + 1),
      };
    });
    assert.equal(desktop.wrapMaxHeight, 'none', 'table wrap should not impose an inner vertical scrollbar');
    assert.equal(desktop.wrapVerticalOverflow <= 1, true, `table wrap has vertical overflow: ${desktop.wrapVerticalOverflow}`);
    assert.equal(desktop.wrapHorizontalOverflow <= 1, true, `table wrap has horizontal overflow: ${desktop.wrapHorizontalOverflow}`);
    assert.equal(desktop.actionOverflow <= 1, true, `action cell overflows: ${desktop.actionOverflow}`);
    assert.equal(desktop.actionControlRows, 1, `action controls split across rows: ${JSON.stringify(desktop)}`);
    assert.equal(desktop.tagHeight <= 32, true, `status tag wraps: ${desktop.tagHeight}`);
    assert.equal(desktop.noteSize <= 24, true, `title note wraps: ${desktop.noteSize}`);
    assert.equal(desktop.noteBeforeActions, true, 'title note should sit left of toolbar actions');
    await page.screenshot({ path: path.join(reportsDir, 'action-toolbar-material-desktop.png'), fullPage: false });
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
