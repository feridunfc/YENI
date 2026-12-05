/* Verify Slabs 8.2 against a saved run. Usage: node <script> SERVER RUN OUTPUT.json */
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const fs = require('node:fs');
const {chromium} = require('playwright');

async function verify(base, run, output) {
  const browser = await chromium.launch({headless: true, executablePath: process.env.BROWSER_EXECUTABLE});
  try {
    const context = await browser.newContext();
    await context.route('**/*', route => route.request().url().startsWith(base + '/') &&
      route.request().method() === 'GET' ? route.continue() : route.abort());
    const screen = await context.newPage(), print = await context.newPage();
    const navigation = {waitUntil: 'domcontentloaded', timeout: 300000};
    const [, response] = await Promise.all([
      screen.goto(base + '/workspace?run=' + run + '&check=8.2', navigation),
      print.goto(base + '/report/print?run_id=' + run, navigation)
    ]);
    assert.equal(response.status(), 200);
    const paper = print.locator('#slab-minimum-thickness table');
    const live = screen.locator('#deskResultTable table');
    const selector = screen.locator('#deskInputs select');
    await selector.waitFor({timeout: 300000});
    assert.equal(await screen.locator('#deskInputs label:has(select) span').textContent(), 'Slab panel');
    const cells = table => table.locator('tbody tr').evaluateAll(rows =>
      rows.map(row => Array.from(row.cells, cell => cell.textContent)));
    const headers = await paper.locator('thead th').allTextContents();
    const rows = await cells(paper);
    assert.ok(rows.length && headers.length);
    assert.deepEqual(await live.locator('thead th').allTextContents(), headers);
    assert.deepEqual(await cells(live), rows);
    const keys = rows.map(row => row[1]);
    assert.equal(new Set(keys).size, rows.length);
    assert.deepEqual(await selector.locator('option').evaluateAll(items => items.map(i => i.value)), ['', ...keys]);
    for (const row of rows) {
      await selector.selectOption(row[1]);
      assert.deepEqual(await cells(live), [row], row[1]);
    }
    await selector.selectOption('');
    assert.deepEqual(await cells(live), rows);
    fs.writeFileSync(output, JSON.stringify({run, rows, headers, selected_panels: rows.length,
      matched_cells: rows.reduce((sum, row) => sum + row.length, 0),
      report_sha256: createHash('sha256').update(await response.body()).digest('hex')}, null, 2));
  } finally {
    await browser.close();
  }
}

verify(...process.argv.slice(2)).catch(error => {console.error(error); process.exitCode = 1;});
