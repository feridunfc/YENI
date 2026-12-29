/* Slice F2: Read-only top Project Basis strip & basement sync contract tests.
   Run: node tests/test_workspace_project_basis_strip.cjs. All payloads are synthetic. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const staticDir = path.join(__dirname, '..', 'src', 'tbdy_next', 'static');
const html = fs.readFileSync(path.join(staticDir, 'workspace.html'), 'utf8');
const script = fs.readFileSync(path.join(staticDir, 'workspace.js'), 'utf8');

// 1. Required DOM hooks in workspace.html (and intact release-state disclosures).
for (const id of [
  'deskProjectBasisStrip',
  'deskBasisStripStatus',
  'deskBasisStripItems',
  'deskEditProjectBasisBtn',
  'deskBasementBasisSync',
  'pbDdLevel',
]) {
  assert.ok(html.includes(`id="${id}"`), `workspace.html must contain #${id}`);
}
assert.ok(html.includes('aria-label="Sealed Project Basis"'));
assert.ok(html.includes('NOT_PROVEN'), 'Formal compliance NOT_PROVEN must remain visible');
assert.ok(html.includes('NOT_READY'), 'Engineering release NOT_READY must remain visible');
assert.ok(html.indexOf('id="deskProjectBasisStrip"') > html.indexOf('id="deskRunStatus"'),
  'Project Basis strip must appear below #deskRunStatus');
assert.ok(html.indexOf('id="deskProjectBasisStrip"') < html.indexOf('id="deskWorkspaceShell"'),
  'Project Basis strip must appear above .workspace-shell');

// Minimal DOM double to execute workspace.js safely without network or browser globals.
class Element {
  constructor(tag = 'div') {
    this.tagName = tag;
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.events = {};
    this.className = '';
    this.hidden = false;
    this.text = '';
    this.value = '';
    this.checked = false;
    this.disabled = false;
    this.options = [];
    this.selectedOptions = [];
    this.classList = {
      toggle: (name, force) => {
        const set = new Set(String(this.className).split(/\s+/).filter(Boolean));
        const active = force === undefined ? !set.has(name) : Boolean(force);
        if (active) set.add(name);
        else set.delete(name);
        this.className = [...set].join(' ');
      },
      contains: name => String(this.className).split(/\s+/).includes(name),
    };
  }
  set textContent(v) { this.text = String(v); this.children = []; }
  get textContent() { return this.text + this.children.map(c => c.textContent).join(''); }
  append(...nodes) { this.children.push(...nodes); }
  after(..._nodes) {}
  replaceChildren(...nodes) { this.text = ''; this.children = nodes; }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k]; }
  hasAttribute(k) { return Object.hasOwn(this.attributes, k); }
  removeAttribute(k) { delete this.attributes[k]; }
  toggleAttribute(k, force) {
    const active = force === undefined ? !this.hasAttribute(k) : Boolean(force);
    if (active) this.attributes[k] = '';
    else delete this.attributes[k];
    return active;
  }
  addEventListener(name, fn) { this.events[name] = fn; }
  closest() { return new Element('div'); }
  querySelector() { return new Element('span'); }
  querySelectorAll() { return []; }
  scrollIntoView() { this.scrolled = true; }
  focus() { this.focused = true; }
}

const elements = new Map();
const getEl = id => {
  if (!elements.has(id)) elements.set(id, new Element('div'));
  return elements.get(id);
};

const windowObj = {
  dispatchEvent() {},
  addEventListener() {},
  engineConsole: {log() {}},
};
const documentObj = {
  getElementById: getEl,
  createElement: tag => new Element(tag),
  createElementNS: (_ns, tag) => new Element(tag),
  addEventListener() {},
  querySelectorAll() { return []; },
};

vm.runInNewContext(script, {
  window: windowObj,
  document: documentObj,
  CustomEvent: class CustomEvent { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
  URLSearchParams,
  console,
  structuredClone,
  fetch: undefined,
  localStorage: {getItem() { return null; }, setItem() {}},
});

const api = windowObj.TBDYWorkspace;
assert.equal(typeof api.buildProjectBasisStripModel, 'function');
assert.equal(typeof api.describeBasementSync, 'function');

// 2. Empty / unverified hints must emit HOLD on every missing engineering parameter (zero fabricated defaults).
const emptyModel = api.buildProjectBasisStripModel({
  hints: {fields: {}},
  verified_basis: null,
});
assert.equal(emptyModel.verified, false);
assert.equal(emptyModel.statusText, 'UNVERIFIED / HOLD');
assert.equal(emptyModel.basementDeclared, null);
assert.equal(emptyModel.items.length, 8);
for (const item of emptyModel.items) {
  assert.equal(item.value, 'HOLD', `Missing parameter ${item.label} must show HOLD`);
  assert.equal(item.held, true, `Missing parameter ${item.label} must have held=true`);
}

// 3. Sealed ENGINEER_VERIFIED_INPUT populates all 8 items cleanly (both Rigid: Yes and Rigid: No).
const makeSealed = hasRigidBasement => ({
  hints: {fields: {}},
  verified_basis: {
    schema: 'tbdy_next.project_basis.v1',
    basis_status: 'ENGINEER_VERIFIED_INPUT',
    verified_by: 'Test Engineer',
    result_sha256: 'a'.repeat(64),
    derived: {i_factor: 1.5, n_live: 0.3, dts: '1', bys: '4'},
    project_parameters: {
      I: 1.5,
      BKS: 1,
      H_N: 24.5,
      SDS: 1.15,
      SD1: 0.42,
      DD: 'DD-2',
      site_class: 'ZD',
      R_X: 7,
      R_Y: 6.5,
      D_X: 2.5,
      D_Y: 2.5,
      lambda_drift: 0.45,
      occupancy_class: 'residential_office',
      n_live: 0.3,
      has_rigid_basement: hasRigidBasement,
      bearing_limit_kpa: 250,
    },
  },
});

const sealedYes = api.buildProjectBasisStripModel(makeSealed(true));
assert.equal(sealedYes.verified, true);
assert.equal(sealedYes.statusText, 'ENGINEER_VERIFIED_INPUT');
assert.equal(sealedYes.verifiedBy, 'Test Engineer');
assert.equal(sealedYes.basementDeclared, true);
assert.equal(sealedYes.items.length, 8);

const byKey = model => Object.fromEntries(model.items.map(it => [it.key, it]));
const yesMap = byKey(sealedYes);
for (const item of sealedYes.items) {
  assert.equal(item.held, false, `Sealed parameter ${item.label} must not be held`);
}
assert.equal(yesMap.r.value, '7 / 6.5');
assert.equal(yesMap.i_bks.value, 'I=1.50 (BKS 1)');
assert.equal(yesMap.d.value, '2.5 / 2.5');
assert.equal(yesMap.n.value, 'n=0.30 (residential_office)');
assert.equal(yesMap.dd_soil.value, 'DD-2 · ZD');
assert.equal(yesMap.dd_soil.held, false);
assert.equal(yesMap.basement.value, 'Rigid: Yes');
assert.equal(yesMap.lambda.value, '0.4500');
assert.equal(yesMap.q_allow.value, '250 kPa');

const sealedNo = api.buildProjectBasisStripModel(makeSealed(false));
assert.equal(sealedNo.basementDeclared, false);
assert.equal(byKey(sealedNo).basement.value, 'Rigid: No');

// 3b. Fail-closed DD / Soil: missing DD or missing site_class MUST hold (ZERO silent DD-2 invention).
const missingDd = makeSealed(true);
delete missingDd.verified_basis.project_parameters.DD;
const missingDdChip = byKey(api.buildProjectBasisStripModel(missingDd)).dd_soil;
assert.equal(missingDdChip.value, 'HOLD · ZD');
assert.equal(missingDdChip.held, true);

const missingSoil = makeSealed(true);
delete missingSoil.verified_basis.project_parameters.site_class;
const missingSoilChip = byKey(api.buildProjectBasisStripModel(missingSoil)).dd_soil;
assert.equal(missingSoilChip.value, 'DD-2 · HOLD');
assert.equal(missingSoilChip.held, true);

const altDdKey = makeSealed(true);
delete altDdKey.verified_basis.project_parameters.DD;
altDdKey.verified_basis.project_parameters.dd_level = 'DD-1';
altDdKey.verified_basis.project_parameters.site_class = 'ZC';
const altDdChip = byKey(api.buildProjectBasisStripModel(altDdKey)).dd_soil;
assert.equal(altDdChip.value, 'DD-1 · ZC');
assert.equal(altDdChip.held, false);

// 4. Unsealed payload missing result_sha256 must NOT claim ENGINEER_VERIFIED_INPUT.
const unsealed = makeSealed(true);
delete unsealed.verified_basis.result_sha256;
assert.equal(api.buildProjectBasisStripModel(unsealed).verified, false);
assert.equal(api.buildProjectBasisStripModel(unsealed).statusText, 'UNVERIFIED / HOLD');

// 5. describeBasementSync covers undeclared (hold), synced (ok), and mismatch (warn).
const plain = obj => ({status: obj.status, text: obj.text, mismatch: obj.mismatch});
assert.deepEqual(plain(api.describeBasementSync(false, null)), {
  status: 'hold',
  text: 'Project Basis: Rigid basement UNDECLARED (HOLD)',
  mismatch: false,
});
assert.deepEqual(plain(api.describeBasementSync(true, undefined)), {
  status: 'hold',
  text: 'Project Basis: Rigid basement UNDECLARED (HOLD)',
  mismatch: false,
});
assert.deepEqual(plain(api.describeBasementSync(true, true)), {
  status: 'ok',
  text: 'Synced with Project Basis (Rigid basement: Yes)',
  mismatch: false,
});
assert.deepEqual(plain(api.describeBasementSync(false, false)), {
  status: 'ok',
  text: 'Synced with Project Basis (Rigid basement: No)',
  mismatch: false,
});
assert.deepEqual(plain(api.describeBasementSync(false, true)), {
  status: 'warn',
  text: 'MISMATCH with Project Basis (sealed Rigid basement=Yes; update combination toggle or Project Basis)',
  mismatch: true,
});
assert.deepEqual(plain(api.describeBasementSync(true, false)), {
  status: 'warn',
  text: 'MISMATCH with Project Basis (sealed Rigid basement=No; update combination toggle or Project Basis)',
  mismatch: true,
});

// 6. Edit Project Basis button routes to the gates tab and scrolls #deskProjectBasisCard into view.
getEl('deskEditProjectBasisBtn').events.click();
assert.equal(api.getState().view, 'settings');
assert.equal(api.getState().settingsSection, 'gates');
assert.equal(getEl('deskProjectBasisCard').scrolled, true);

// 7. Zero medical/clinical labels in the strip output.
const stripSerialized = JSON.stringify([emptyModel, sealedYes, sealedNo]);
for (const forbidden of ['Biomarker', 'biomarker', 'Patient ID', 'Hemoglobin', 'hemoglobin', 'Blood Panel']) {
  assert.ok(!stripSerialized.includes(forbidden), `Strip output must not contain "${forbidden}"`);
}
const stripHtml = html.slice(html.indexOf('id="deskProjectBasisStrip"'), html.indexOf('</section>', html.indexOf('id="deskProjectBasisStrip"')));
for (const forbidden of ['Biomarker', 'Patient ID', 'Hemoglobin', 'Blood Panel']) {
  assert.ok(!stripHtml.includes(forbidden), `Strip HTML must not contain "${forbidden}"`);
}

console.log('Slice F2 Project Basis strip & basement sync contracts: PASS');
