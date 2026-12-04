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

function roundedCell(text, raw, digits, scale = 1) {
  if (raw == null) return assert.equal(text, '—');
  const value = Number(text.replaceAll('.', '').replace(',', '.').replace('%', ''));
  assert.ok(Math.abs(value - raw * scale) <= 0.5 * 10 ** -digits + 1e-10, text + ' vs ' + raw);
}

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
    const owners = result.building_design.support_dispositions;
    const rawByKey = new Map(owners.supports.map(row => [row.key, row]));
    assert.equal(rawByKey.size, byKey.size);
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
      const raw = rawByKey.get(member.key), cells = row.cells;
      assert.equal(cells[0], [raw.label + '/' + raw.column, raw.end, raw.node, raw.mat_label + '/' + raw.mat_id].join(' · '));
      assert.equal(cells[1], raw.case == null ? '—' : [raw.case, raw.step_type, raw.step_number].join(' / '));
      roundedCell(cells[2], raw.force_ratio, 2, 100);
      roundedCell(cells[3], raw.corner_ratio, 2, 100);
      const [dimensions, continuation] = cells[4].split(' mm · ');
      const [available, required] = dimensions.split(' / ');
      roundedCell(available, raw.available_mm, 1);
      roundedCell(required, raw.required_mm, 1);
      assert.equal(continuation, raw.continuation_status);
      assert.deepEqual(cells.slice(5, 7), [raw.local_status, raw.status]);
      if (raw.reasons.length) assert.equal(cells[7], raw.reasons.join(' · '));
      assert.deepEqual(row.linked_joints, raw.linked_joints);
      assert.ok(row.note.includes(raw.clause));
      for (const revision of [raw.column_revision_sha256, raw.mat_revision_sha256]) {
        if (revision) assert.ok(row.note.includes(revision.slice(0, 12)), member.key);
      }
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
    let continuityCells = 0;
    let cornerCells = 0;
    let tableIndex = 0;
    for (const key of ['joint_table', 'end_table', 'continuity_table', 'fabrication_table', 'corner_table']) {
      const table = expected[key];
      if (!table?.rows.length) continue;
      const index = tableIndex++;
      assert.deepEqual(await headings(joints.nth(index)), table.headers);
      assert.deepEqual(await readRows(joints.nth(index)), table.rows);
      assert.deepEqual(await readRows(summary.locator('.' + key)), table.rows);
      if (key === 'corner_table') {
        assert.equal(table.rows.length, owners.column_corners.length);
        for (const [i, col] of owners.column_corners.entries()) {
          const cells = table.rows[i], cut = col.static_governing_cut;
          assert.equal(cells[0], col.member);
          roundedCell(cells[1], col.inset_per_axis_mm, 3);
          if (cut.utilization != null) {
            roundedCell(cells[10], cut.radial_capacity_knm, 3);
            roundedCell(cells[11], 100 * Math.hypot(cut.magnified_m2_design_knm, cut.magnified_m3_design_knm) / cut.radial_capacity_knm, 3);
          }
          cornerCells += cells.length;
        }
      }
      if (key === 'continuity_table') {
        assert.equal(table.rows.length, owners.beam_continuity.length);
        for (const [i, entry] of owners.beam_continuity.entries()) {
          const row = table.rows[i];
          assert.deepEqual(row.slice(0, 2), [entry.joint, entry.member + ' / ' + entry.end]);
          if (entry.selected_diameter_mm != null) {
            assert.equal(row[2], entry.count + 'Ø' + entry.selected_diameter_mm);
            const provided = entry.count * Math.PI * entry.selected_diameter_mm ** 2 / 4;
            const required = Math.max(entry.station_top_mm2.I, entry.station_top_mm2.J) / 4;
            assert.ok(provided >= required);
            for (const [j, station] of ['I', 'span', 'J'].entries()) roundedCell(row[3+j], entry.station_top_mm2[station], 2);
            roundedCell(row[6], required, 2);
            roundedCell(row[7], provided, 2);
          }
          assert.equal(row[8], entry.status);
          continuityCells += row.length;
        }
      }
    }
    fs.writeFileSync(output, JSON.stringify({
      run, report_sha256: printHash, selected_supports: members.length,
      matched_support_cells: supportCells, matched_linked_end_cells: linkedCells,
      checked_joints: expected.joint_table.rows.length, checked_ends: expected.end_table.rows.length,
      verified_beam_continuity_cells: continuityCells, verified_column_corner_cells: cornerCells
    }, null, 2));
  } finally {
    await browser.close();
  }
}
verify().catch(error => {console.error(error); process.exitCode = 1;});
