/* Verify an existing sealed report in headless Chromium.
 * node tools/verify_support_surfaces.cjs http://127.0.0.1:PORT RUN-ID output.json
 * Set NODE_PATH when Playwright is installed separately. BROWSER_EXECUTABLE is optional.
 */
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const fs = require('node:fs');
const {chromium} = require('playwright');

const [root, run, output] = process.argv.slice(2);
const readRows = locator => locator.locator('tbody tr').evaluateAll(lines =>
  lines.map(line => Array.from(line.cells, cell => cell.textContent)));
const headings = locator => locator.locator('thead th').allTextContents();

async function verify() {
  const browser = await chromium.launch({headless: true, executablePath: process.env.BROWSER_EXECUTABLE});
  try {
    const context = await browser.newContext();
    await context.route('**/*', route => {
      const request = route.request();
      return request.url().startsWith(root + '/') && request.method() === 'GET' ? route.continue() : route.abort();
    });
    const response = await context.request.get(root + '/api/export-checks?run_id=' + run, {timeout: 300000});
    assert.equal(response.status(), 200);
    const result = await response.json();
    const expected = result.support_decision_report;
    const members = result.raft_column_report.rows;
    const byKey = new Map(expected.rows.map(row => [row.key, row]));
    const screen = await context.newPage();
    const paper = await context.newPage();
    const [, printed] = await Promise.all([
      screen.goto(root + '/workspace?run=' + run + '&check=8.1', {timeout: 300000, waitUntil: 'domcontentloaded'}),
      paper.goto(root + '/report/print?run_id=' + run, {timeout: 300000, waitUntil: 'domcontentloaded'})
    ]);
    assert.equal(printed.status(), 200);
    const printHash = createHash('sha256').update(await printed.body()).digest('hex');
    const selector = screen.locator('#deskRaftColumn');
    await selector.waitFor({timeout: 300000});
    assert.deepEqual(await selector.locator('option').evaluateAll(opts => opts.map(o => o.value)), members.map(m => m.key));
    assert.equal(await screen.locator('.support-summary').textContent(), expected.summary);
    const summary = paper.locator('#support-disposition-summary');
    assert.equal(await summary.locator('p').first().textContent(), expected.summary);
    const summaryTable = summary.locator('.support-summary-rows');
    assert.deepEqual(await headings(summaryTable), expected.headers);
    assert.deepEqual(await readRows(summaryTable), expected.rows.map(r => r.cells));
    let supportCells = 0, linkedCells = 0;
    for (const member of members) {
      const row = byKey.get(member.key);
      assert.ok(row, member.key);
      await selector.selectOption(member.key);
      const shown = screen.locator('.raft-detail'), saved = paper.locator('#' + member.anchor);
      assert.equal(await shown.getAttribute('id'), member.anchor);
      for (const section of [shown, saved]) {
        const table = section.locator('.support-checks');
        assert.equal(await section.locator('h3').textContent(), member.title);
        assert.deepEqual(await headings(table), expected.headers);
        assert.deepEqual(await readRows(table), [row.cells]);
        assert.equal(await section.locator('.support-layout').textContent(), row.note);
        const ends = section.locator('.support-ends');
        const linked = expected.end_table.rows.filter(end => row.linked_joints.includes(end[0]));
        if (row.linked_joints.length) assert.deepEqual(await readRows(ends), linked);
        else assert.equal(await ends.count(), 0);
      }
      supportCells += row.cells.length;
      linkedCells += (member.physical.dependencies?.rows || []).reduce((n, end) => n + end.length, 0);
    }
    const joints = screen.locator('.joint-dependencies table');
    for (const [index, key] of ['joint_table', 'end_table'].entries()) {
      const table = expected[key];
      if (!table.rows.length) continue;
      assert.deepEqual(await headings(joints.nth(index)), table.headers);
      assert.deepEqual(await readRows(joints.nth(index)), table.rows);
      assert.deepEqual(await readRows(summary.locator('.' + key)), table.rows);
    }
    fs.writeFileSync(output, JSON.stringify({
      run, report_sha256: printHash, selected_supports: members.length,
      matched_support_cells: supportCells, matched_linked_end_cells: linkedCells,
      checked_joints: expected.joint_table.rows.length, checked_ends: expected.end_table.rows.length
    }, null, 2));
  } finally {
    await browser.close();
  }
}
verify().catch(error => {console.error(error); process.exitCode = 1;});
