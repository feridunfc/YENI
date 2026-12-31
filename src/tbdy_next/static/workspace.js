/* Presentation of verified YENI results. Numerical checks are owned by the engine. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  function node(tag, text, cls) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = String(text);
    if (cls) element.className = cls;
    return element;
  }
  const minimumLongitudinalReference = 'TBDY 2018 §7.3.2.1 · Minimum longitudinal reinforcement';
  const groups = [
    ['General and model setup', [
      ['1.0', 'Project information', 'Project and structural system', 'Source identity, materials and member sections', 0],
      ['1.1', 'Project and story geometry', 'CHK-001', 'Model geometry', 0],
      ['1.2', 'Concrete and reinforcing steel', 'Material sources', [
        'TBDY 2018 §7.2.5 · Concrete and reinforcing steel',
        'TBDY 2018 §7.1.3 · Concrete strength scope',
      ], 1],
      ['1.3', 'Sections and dimensions', 'Section sources', 'ETABS section definitions', 2],
      ['1.4', 'Section and material assignments', 'Model assignments', 'Member, section and material links', 3],
      ['1.5', 'Loads and mass source', 'Load and mass basis', 'TBDY 2018 §4.5.9 · Mass modeling', 4],
      ['1.6', 'Analysis cases and P–Δ settings', 'R03 · Analysis setup', [
        'TBDY 2018 §4.4.4 · Seismic load combinations',
        'TBDY 2018 §4.9.2 · Second-order effects',
      ], 5],
      ['1.7', 'Cracked-section stiffness', 'CHK-002', 'TBDY 2018 §4.5.8 and Table 4.2 · Effective section stiffness', 3]]],
    ['Seismic hazard and periods', [
      ['2.1', 'AFAD response spectrum', '§2.3', 'TBDY 2018 §§2.3–2.4 · Site coefficients and elastic design spectra', 6],
      ['2.2', 'Modal mass and periods', '§§4.7–4.8', 'TBDY 2018 §§4.7.3, 4.8.1.2 · Directional period and effective modal mass', 7],
      ['2.3', 'Base shear and β scaling', '§4.8.4', [
        'TBDY 2018 §4.7.1.1 · Eq. (4.19) · Equivalent base-shear lower bound',
        'TBDY 2018 §4.8.4.1 · Modal base-shear scaling',
      ], 8]]],
    ['Drift and irregularities', [
      ['3.1', 'Interstory drift', '§4.9.1', 'TBDY 2018 §4.9.1', 8],
      ['3.2', 'Global second order · θII', '§4.9.2', 'TBDY 2018 §4.9.2', 8],
      ['3.3', 'Irregularities · A1–A3 / B1–B3', '§3.6', 'TBDY 2018 §3.6 and Table 3.6 · Plan and vertical irregularities', 9]]],
    ['Column design', [
      ['4.1', 'Section dimensions', 'CHK-116', 'TBDY 2018 §7.3.1.1 · Minimum column section dimensions', 12],
      ['4.2', 'Longitudinal reinforcement ratio', 'CHK-117 / F03', minimumLongitudinalReference, 12],
      ['4.3', 'Axial compression limit', 'CHK-004 · CHK-005 / F01', [
        'TS 500 §7.4.1 · Eq. (7.7) · Column axial compression limit',
        'TBDY 2018 §7.3.1.2 · Seismic axial compression limit',
      ], 12],
      ['4.4', 'Biaxial PMM and minimum eccentricity', 'CHK-115 · CHK-119 / F02', [
        'TS 500 §6.3.10 · Eq. (6.16) · Minimum eccentricity',
        'TS 500 §7.5 · Axial compression and biaxial bending',
        minimumLongitudinalReference,
      ], 12],
      ['4.5', 'Slenderness and moment magnification', 'CHK-116–119 / β', [
        'TS 500 §§7.6.2.2–7.6.2.6 · Effective length, slenderness and moment magnification',
        'TBDY 2018 §4.9.2 · Global second-order effects',
        minimumLongitudinalReference,
      ], 12],
      ['4.6', 'Confinement, ties and crossties', 'CHK-123 / F07', 'TBDY 2018 §7.3.4.1', 12],
      ['4.7', 'Capacity design shear · Ve', 'CHK-126', 'TBDY 2018 §7.3.7', 12],
      ['4.8', 'Strong column–weak beam · SCWB', 'CHK-120', 'TBDY 2018 §7.3.5', 12]]],
    ['Beam design', [
      ['5.1', 'Section dimensions', '§7.4.1', 'TBDY 2018 §7.4.1.1(a)–(b) · Beam section dimensions', 11],
      ['5.2', 'Flexural reinforcement', '§7.4.2', 'TBDY 2018 §7.4.2', 11],
      ['5.3', 'Confinement ties', '§7.4.4', 'TBDY 2018 §7.4.4', 11],
      ['5.4', 'Capacity design shear · Ve', '§7.4.5', 'TBDY 2018 §7.4.5', 11],
      ['5.5', 'Serviceability · deflection and crack width', 'CHK-138', 'TS 500 §§13.2–13.3 · Eqs. 13.1–13.5, cracked inertia and crack width', 11]]],
    ['Beam–column joints', [
      ['6.1', 'Confined and unconfined joints', '§7.5', 'TBDY 2018 §7.5.1 · Joint confinement classification', 14],
      ['6.2', 'Joint shear · Ve', '§7.5', 'TBDY 2018 §7.5.2.1 · Eq. (7.11) · Joint shear demand', 14],
      ['6.3', 'Joint shear limit · Vmax', '§7.5', 'TBDY 2018 §7.5.2.2 · Eqs. (7.12)–(7.13) · Joint shear limits', 14]]],
    ['Shear walls and boundary elements', [
      ['7.0', 'All wall checks', 'All piers and storeys', 'TBDY 2018 §§4.3.4 and 7.6 · Whole-building wall results', 13],
      ['7.1', 'Wall dimensions · Hw / lw', '§7.6.1', 'TBDY 2018 §7.6.1', 13],
      ['7.2', 'Critical wall height · Hcr', '§7.6.2', 'TBDY 2018 §7.6.2', 13],
      ['7.3', 'Boundary and web reinforcement', '§7.6', 'TBDY 2018 §§7.6.3–7.6.5 · Wall reinforcement', 13],
      ['7.4', 'Wall web shear · Ve', '§7.6', 'TBDY 2018 §§7.6.6.3 and 7.6.7.1 · Wall shear demand and strength', 13],
      ['7.5', 'Wall shear friction', 'Shear friction', 'TBDY 2018 §7.6.7.2 · Shear friction at wall construction joints', 13],
      ['7.6', 'Wall axial capacity', 'Axial capacity', 'TBDY 2018 §7.6.1.1 · Wall axial compression limit', 13],
      ['7.7', 'Directional wall moments', 'X / Y at pier centroids', 'TBDY 2018 §§4.3.4.8 and 4.5.3.7(d) · Wall overturning', 13],
      ['7.8', 'Seismic wall section design · PMM', 'Physical faces', 'TBDY 2018 §7.6.6.1 · Wall design moments', 13],
      ['7.9', 'Wall strong direction · Eq. 7.3', '§7.6.6.2', 'TBDY 2018 §7.6.6.2 · Floor moment strength in the strong direction of the wall', 13],
      ['7.10', 'Gravity wall section design', 'Signed forces', 'TS 500 · Section strength under axial force and bending', 13],
      ['7.11', 'Basement pier end sections', 'Net web P–M', 'TS 500 §§6–7, 12.1 · Section equilibrium and strength', 13],
      ['7.12', 'Basement wall pressure and web reinforcement', 'One-metre strips', 'TS 500 §§7–8, 12.2–12.3 · Wall sections and reinforcement', 13],
      ['7.13', 'Pressure reinforcement at wall ends', 'Development and transfer', 'TS 500 §§8.1.7 and 9.1.2 · Anchorage and joint shear', 13],
      ['7.14', 'Wall results by load combination', 'All pier cuts', 'TBDY 2018 §§7.6.1 and 7.6.7 · Section and joint controls', 13],
      ['7.15', 'Signed wall and storey actions', 'Modal equilibrium and load sharing', 'TBDY 2018 Annex 4B · Periodic CQC and horizontal floor loads', 13],
      ['7.16', 'Wall panel sections by elevation', 'Assigned shell properties', 'ETABS wall objects and physical cut geometry', 13],
      ['7.17', 'Basement periods and design base', 'Dominant modes in X and Y', 'TBDY 2018 §§3.3.1.1–3.3.1.2', 13],
      ['7.18', 'Basement perimeter walls', 'Ground-floor outline by elevation', 'TBDY 2018 §3.3.1.1(a)', 13],
      ['7.19', 'Wall sections at openings', 'Upper and lower section', 'ETABS shell actions and TBDY 2018 §7.6.1.1', 13],
      ['7.20', 'Frame actions at opening jambs', 'One-sided frame forces', 'ETABS frame-element section results', 13],
      ['7.21', 'Opening panel loads and transfer', 'Loads and connection actions', 'Signed panel equilibrium', 13],
      ['7.22', 'Wall shell membrane, bending and shear', 'Element corners', 'Horizontal and vertical plate actions per metre', 13]]],
    ['Slabs and punching shear', [
      ['8.1', 'Column–slab punching shear', 'TS 500', 'TS 500 §8.3 · Punching shear strength and reinforcement', 10],
      ['8.2', 'Two-way slab minimum thickness', 'TS 500', 'TS 500 §11.4.2 · Eq. 11.1, beam-supported slabs', 10],
      ['8.3', 'Slab strip flexural reinforcement', 'CHK-150', 'TS 500 §§7.1, 11.4.2 · DB212 support cage and principal-strip benchmark', 10],
      ['8.4', 'Slab serviceability', 'CHK-152', 'TS 500 §13.3 · Eqs. 13.3, 13.5, deflection and crack width', 10],
      ['8.5', 'Diaphragm-to-wall force transfer', 'CHK-153', 'TBDY 2018 §7.11.5 · Fig. 7.15 transfer resistance', 10]]],
    ['Foundations', [
      ['9.1', 'Raft soil contact pressure', 'CHK-155', 'Signed contact stress and support resultant', 15]]]
  ];
  const codePublications = [
    ['TBDY 2018', 'https://www.afad.gov.tr/kurumlar/afad.gov.tr/2309/files/TBDY_2018.pdf'],
    ['TS 500', 'https://staff.emu.edu.tr/cemalgenes/Documents/courses/INSA471_2019_20_Bahar/TS500.pdf'],
  ];
  const regions = new Map();
  const strengthLabels = {
    ASSIGNED_DESIGN: 'Assigned design combinations', ETABS_STRENGTH: 'ETABS Strength selections',
    SAVED_DEFAULTS: 'Custom column selection',
  };
  const checks = new Map(groups.flatMap(([group, definitions]) => definitions.map(
    ([id, title, code, clause, legacy]) => [id, {id, title, code, references: [clause].flat(), legacy, group}]
  )));
  const irregularities = [
    ['A · Plan irregularities', [
      ['A1', 'Torsional irregularity', 'Story drift ratios in X and Y'],
      ['A2', 'Floor discontinuities', 'Slab openings, diaphragm and load transfer'],
      ['A3', 'Plan projections', 'Plan geometry and projection dimensions'],
    ]],
    ['B · Vertical irregularities', [
      ['B1', 'Weak story', 'Effective shear areas and infill assumptions'],
      ['B2', 'Soft story', 'Drift comparisons between adjacent stories'],
      ['B3', 'Discontinuity of vertical structural elements', 'Column and wall continuity and load transfer'],
    ]],
  ];
  const statusNames = {
    MEETS_SUBCONDITION: 'Meets criterion', DOES_NOT_MEET_SUBCONDITION: 'Outside limit',
    MEETS_NUMERICAL_CRITERION: 'Meets criterion', NOT_APPLICABLE: 'Out of scope',
    NOT_PROVEN: 'Evidence pending', SOURCE_NUMERICAL_CALCULATED: 'Calculated',
  };

  const BEAM_DIAMETERS = [12, 14, 16, 20, 22, 24, 25];
  const COLUMN_LONG_DIAMETERS = [14, 16, 20, 22, 24, 25];
  const TIE_DIAMETERS = [8, 10, 12];
  const defaultBeamSelection = () => ({
    top_continuous: {count: 2, diameter_mm: 12},
    bottom_continuous: {count: 2, diameter_mm: 14},
    allowed_additional_diameters_mm: [16, 20, 22, 24, 25],
    stirrup_confinement: {diameter_mm: 8, spacing_mm: 100, legs: 2},
    stirrup_span: {diameter_mm: 8, spacing_mm: 150, legs: 2},
    strictly_exceed_required: true,
  });
  const defaultColumnSelection = () => ({
    allowed_longitudinal_diameters_mm: [...COLUMN_LONG_DIAMETERS],
    tie_diameter_preference_mm: [...TIE_DIAMETERS],
    stirrup_confinement_spacing_mm: 100,
    stirrup_span_spacing_mm: 150,
    strictly_exceed_required: true,
  });
  const defaultSettings = () => ({
    assignmentVersion: 2, basement: false, level: 0,
    columnStrength: {source: null, defaults: null},
    assignments: {upper: {}, lower: {}},
    beamSelection: defaultBeamSelection(),
    columnSelection: defaultColumnSelection(),
  });
  const state = {
    selected: '1.0', view: 'check', settingsSection: 'general', region: 'gravity', scope: 'upper',
    bundle: null, settings: defaultSettings(), storageKey: null, pending: false, lastTable: null,
    spectrumName: null, liveBusy: false, forceColumn: '', forceCombination: '', pmmMember: '',
    pmmChoice: null, projectBasisHasBasement: null, projectBasisRunId: null, projectBasisPayload: null,
  };
  const check = () => checks.get(state.selected);
  const isColumnForceCheck = id => id === '4.3' || id === '4.4';
  const tableFor = id => id === '1.0' ? state.bundle?.project?.table : state.bundle?.tables?.[id];
  const audit = () => state.bundle?.analysisSetup;
  const names = () => audit()?.defined_combination_names ?? [];
  const design = () => state.bundle?.designAssignments;
  const checkGroups = id => design()?.check_groups[id] ?? [];
  const assigned = (region, scope = state.scope) => state.settings.assignments[scope][region]
    ?? design()?.defaults[scope]?.[region] ?? [];
  const hasOverride = region => Object.hasOwn(state.settings.assignments[state.scope], region);
  const strengthNames = (strength = strengthSelection()) => strength.source === 'ETABS_STRENGTH'
    ? audit()?.strength_design_combinations ?? [] : strength.defaults;
  const emit = (type, detail) => window.dispatchEvent(new CustomEvent(type, {detail: structuredClone(detail)}));
  const fmt = (value, digits = 2) => typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—';
  let loadResult;
  let spectrumObserver;

  function strengthSelection() {
    const roles = checkGroups(isColumnForceCheck(state.selected) ? state.selected : '4.3');
    const groups = Object.fromEntries(roles.map(role => [role, assigned(role, 'upper')]));
    const assignedNames = [...new Set(Object.values(groups).flat())];
    const hasDefaults = roles.some(role => design().defaults.upper[role]?.length);
    const source = state.settings.columnStrength.source ?? (hasDefaults || assignedNames.length
      ? 'ASSIGNED_DESIGN' : 'ETABS_STRENGTH');
    return {
      source, groups,
      defaults: source === 'SAVED_DEFAULTS' ? state.settings.columnStrength.defaults ?? assignedNames : assignedNames,
    };
  }

  function workingSettings() {
    return {...state.settings, columnStrength: strengthSelection(),
      assignments: Object.fromEntries(['upper', 'lower'].map(scope => [scope,
        Object.fromEntries([...regions.keys()].map(region => [region, assigned(region, scope)]))]))};
  }

  function buildNavigation() {
    const tree = byId('deskCheckTree');
    const select = node('select');
    select.id = 'deskMobileCheck';
    for (const [group, definitions] of groups) {
      const detail = node('details', undefined, 'check-group');
      detail.dataset.checkGroup = group;
      detail.append(node('summary', group));
      const items = node('div', undefined, 'desk-check-items');
      const optgroup = node('optgroup');
      optgroup.label = group;
      for (const [id, title, code] of definitions) {
        const button = node('button', undefined, 'desk-check-item');
        button.type = 'button';
        button.dataset.deskCheck = id;
        const label = node('span', title);
        label.append(node('small', code));
        const signal = node('span', undefined, 'check-indicator');
        signal.setAttribute('aria-hidden', 'true');
        button.append(node('span', id), label, signal);
        items.append(button);
        const option = node('option', id + ' · ' + title);
        option.value = id;
        optgroup.append(option);
      }
      detail.append(items);
      tree.append(detail);
      select.append(optgroup);
    }
    const mobile = node('label', undefined, 'desk-mobile-picker');
    mobile.append(node('span', 'Selected check'), select);
    byId('deskRunStatus').after(mobile);
    select.addEventListener('change', () => selectCheck(select.value));
  }

  function selectCheck(id) {
    if (!checks.has(id)) return;
    state.selected = id;
    state.view = 'check';
    document.querySelectorAll('.check-group').forEach(group => {
      group.open = group.dataset.checkGroup === check().group;
    });
    render();
  }

  function openSettings(section = 'general') {
    state.view = 'settings';
    state.settingsSection = ['general', 'combos', 'rebar', 'gates'].includes(section) ? section : 'general';
    render();
    if (state.settingsSection === 'gates' && state.bundle?.runId) {
      loadGatesForRun(state.bundle.runId);
    }
  }

  function inspector(panel) {
    for (const name of ['Console', 'Section', 'Combos']) {
      byId('inspectorTab' + name).setAttribute('aria-selected', String(name === panel));
      byId('inspector' + name).hidden = name !== panel;
    }
  }

  function openSource(tab) {
    emit('tbdy:open-source', {legacyTab: tab, checkId: state.selected, runId: state.bundle?.runId});
  }

  function initSettings() {
    const identity = state.bundle?.modelKey;
    const key = identity ? 'tbdy-workspace-combos-v1:' + identity : null;
    if (key && key === state.storageKey) return;
    state.settings = defaultSettings();
    state.storageKey = key;
    state.scope = 'upper';
    if (!key) return;

    let saved;
    try {
      saved = JSON.parse(localStorage.getItem(key));
    } catch {
      return;
    }
    for (const scope of ['upper', 'lower']) {
      for (const id of regions.keys()) {
        const values = saved?.assignments?.[scope]?.[id];
        // The old UI saved untouched groups as empty arrays. Start them with the current defaults.
        if (Array.isArray(values) && (saved.assignmentVersion === 2 || values.length)) {
          state.settings.assignments[scope][id] = [...new Set(values.filter(name => typeof name === 'string'))].sort();
        }
      }
    }
    state.settings.basement = saved?.basement === true;
    if (Number.isFinite(saved?.level)) state.settings.level = saved.level;
    const strength = saved?.columnStrength;
    if (Array.isArray(strength?.defaults) && (saved.assignmentVersion === 2 || strength.defaults.length)) {
      state.settings.columnStrength.defaults = [...new Set(strength.defaults.filter(name => typeof name === 'string'))];
    }
    if (Object.hasOwn(strengthLabels, strength?.source)) {
      state.settings.columnStrength.source = strength.source === 'SAVED_DEFAULTS' && state.settings.columnStrength.defaults === null
        ? 'ASSIGNED_DESIGN' : strength.source;
    }
    const filterDiams = (raw, allowed, preserveOrder = false) => {
      if (!Array.isArray(raw)) return null;
      const valid = raw.filter(d => Number.isInteger(d) && allowed.includes(d));
      if (!valid.length) return null;
      return preserveOrder ? [...new Set(valid)] : [...new Set(valid)].sort((a, b) => a - b);
    };
    const bs = saved?.beamSelection;
    if (bs && typeof bs === 'object') {
      const defB = state.settings.beamSelection;
      for (const face of ['top_continuous', 'bottom_continuous']) {
        if (Number.isInteger(bs[face]?.count) && bs[face].count >= 2) defB[face].count = bs[face].count;
        if (BEAM_DIAMETERS.includes(bs[face]?.diameter_mm)) defB[face].diameter_mm = bs[face].diameter_mm;
      }
      defB.allowed_additional_diameters_mm = filterDiams(bs.allowed_additional_diameters_mm, BEAM_DIAMETERS)
        ?? defB.allowed_additional_diameters_mm;
      for (const zone of ['stirrup_confinement', 'stirrup_span']) {
        if (TIE_DIAMETERS.includes(bs[zone]?.diameter_mm)) defB[zone].diameter_mm = bs[zone].diameter_mm;
        if (Number.isFinite(bs[zone]?.spacing_mm) && bs[zone].spacing_mm > 0) defB[zone].spacing_mm = bs[zone].spacing_mm;
        if (Number.isInteger(bs[zone]?.legs) && bs[zone].legs >= 2 && bs[zone].legs <= 6) defB[zone].legs = bs[zone].legs;
      }
      if (typeof bs.strictly_exceed_required === 'boolean') defB.strictly_exceed_required = bs.strictly_exceed_required;
    }
    const cs = saved?.columnSelection;
    if (cs && typeof cs === 'object') {
      const defC = state.settings.columnSelection;
      defC.allowed_longitudinal_diameters_mm = filterDiams(cs.allowed_longitudinal_diameters_mm, COLUMN_LONG_DIAMETERS)
        ?? defC.allowed_longitudinal_diameters_mm;
      defC.tie_diameter_preference_mm = filterDiams(cs.tie_diameter_preference_mm, TIE_DIAMETERS, true)
        ?? defC.tie_diameter_preference_mm;
      if (Number.isFinite(cs.stirrup_confinement_spacing_mm) && cs.stirrup_confinement_spacing_mm > 0) {
        defC.stirrup_confinement_spacing_mm = cs.stirrup_confinement_spacing_mm;
      }
      if (Number.isFinite(cs.stirrup_span_spacing_mm) && cs.stirrup_span_spacing_mm > 0) {
        defC.stirrup_span_spacing_mm = cs.stirrup_span_spacing_mm;
      }
    }
  }

  function persistSettings() {
    if (!state.storageKey) return;
    const note = byId('deskAssignmentNote');
    try {
      localStorage.setItem(state.storageKey, JSON.stringify(state.settings));
      note.textContent = 'Project settings saved in this browser.';
    } catch {
      note.textContent = 'Browser storage is unavailable. This draft is available for the current session.';
    }
    emit('tbdy:assignments-change', {modelKey: state.bundle.modelKey, settings: workingSettings()});
  }

  function badge(text, kind = '') {
    return node('span', text, 'desk-badge ' + kind);
  }

  function renderCombos() {
    const active = byId('deskActiveCombos');
    active.replaceChildren();
    if (isColumnForceCheck(check().id) && state.bundle?.columnStrengthAvailable) {
      const strength = strengthSelection();
      const options = strengthNames(strength);
      const basis = strengthLabels[strength.source];
      active.append(badge(basis + ' · ' + options.length + ' combinations'));
      for (const name of options) active.append(badge(name));
    } else {
      const combinations = new Set();
      for (const id of checkGroups(check().id)) {
        const values = assigned(id);
        const tag = badge(regions.get(id) + ' · ' + values.length + ' assigned');
        tag.title = values.join(', ');
        active.append(tag);
        for (const name of values) combinations.add(name);
      }
      for (const name of combinations) active.append(badge(name));
    }
    const summary = byId('deskComboSummary');
    summary.replaceChildren(node('p', state.scope === 'upper' ? 'Superstructure draft' : 'Substructure draft', 'desk-label'));
    for (const [id, title] of regions) {
      const row = node('div', undefined, 'rail-kv');
      row.append(node('span', title), node('strong', assigned(id).length));
      summary.append(row);
    }
  }

  function drawTable(host, table) {
    const t = node('table', undefined, 'desk-table');
    const head = node('thead'), header = node('tr');
    const headers = table.rowDetails ? [...table.headers, 'Calculation'] : table.headers;
    for (const text of headers) {
      const th = node('th', text);
      th.scope = 'col';
      header.append(th);
    }
    head.append(header);
    t.append(head);
    const body = node('tbody');
    for (const row of table.rows) {
      const line = node('tr');
      row.forEach((value, index) => {
        const text = value ?? '—';
        const cell = node('td');
        if (table.headers[index] === 'ETABS Unique IDs by story') cell.className = 'member-list';
        if ((index === row.length - 1 || table.headers[index].startsWith('fck ')) &&
            /^(PASS|FAIL|NOT_PROVEN|UNAVAILABLE|NOT_APPLICABLE|PROPOSED|SOURCE_|MEETS_|DOES_NOT_MEET)/.test(text)) {
          const label = String(text);
          const style = /^(PASS|MEETS_)/.test(label) ? 'success' : /^(FAIL|DOES_NOT_MEET)/.test(label) ? 'danger' : 'warning';
          const tag = badge(statusNames[label] ?? label, style);
          tag.title = label;
          cell.classList.add('status-cell');
          cell.append(tag);
        } else {
          cell.textContent = text;
          if (/^-?\d+(\.\d+)?(?:e[+-]?\d+)?$/i.test(text)) cell.className = 'numeric';
        }
        line.append(cell);
      });
      body.append(line);
      if (table.rowDetails) {
        const actions = node('td');
        line.append(actions);
        const details = table.rowDetails.get(JSON.stringify(row.slice(0, 3)));
        if (!details) continue;
        const detailLine = node('tr', undefined, 'wall-calc-detail');
        const detailCell = node('td');
        detailCell.colSpan = headers.length;
        const toggle = node('button');
        toggle.type = 'button';
        detailLine.id = host.id + '-wall-calculation-' + body.children.length;
        toggle.setAttribute('aria-controls', detailLine.id);
        const setExpanded = expanded => {
          detailLine.hidden = !expanded;
          toggle.setAttribute('aria-expanded', String(expanded));
          toggle.textContent = expanded ? 'Hide calculation' : 'Show calculation';
          toggle.setAttribute('aria-label', toggle.textContent + ' for ' + row[0] + ' at ' + row[1]);
        };
        setExpanded(body.children.length === 1);
        toggle.addEventListener('click', () => setExpanded(detailLine.hidden));
        actions.append(toggle);
        drawTable(detailCell, {headers: table.detailHeaders, rows: details});
        detailLine.append(detailCell);
        body.append(detailLine);
      }
    }
    t.append(body);
    host.replaceChildren(t);
  }

  function renderIrregularities(host) {
    host.replaceChildren();
    const results = state.bundle?.irregularities ?? {};
    for (const [title, items] of irregularities) {
      const section = node('section', undefined, 'irregularity-group');
      section.append(node('h3', title));
      for (const [code, title, description] of items) {
        const row = node('div', undefined, 'irregularity-row'), text = node('div');
        text.append(node('strong', code + ' · ' + title), node('p', description));
        const result = results[code];
        row.append(text, badge(result?.status || 'Evidence pending', 'warning'));
        const action = node('button', 'View source rows', 'desk-button');
        action.type = 'button';
        const showDetail = result?.rows?.length || (code === 'A3' && result?.note);
        action.disabled = !showDetail;
        action.addEventListener('click', () => {
          emit('tbdy:open-irregularity', {code, checkId: '3.3'});
          const expanded = action.getAttribute('aria-expanded') === 'true';
          action.setAttribute('aria-expanded', String(!expanded));
          detail.hidden = expanded;
        });
        action.setAttribute('aria-expanded', 'false');
        const detailId = 'irregularity-' + code;
        action.setAttribute('aria-controls', detailId);
        row.append(action);
        const detail = node('div', undefined, 'desk-table-wrap');
        detail.id = detailId;
        detail.hidden = true;
        if (showDetail) {
          if (result.rows.length) drawTable(detail, result);
          detail.append(node('p', result.note, 'desk-result-note'));
        }
        section.append(row, detail);
      }
      host.append(section);
    }
  }

  function fieldGroups(host, groups) {
    host.replaceChildren();
    for (const [title, fields] of groups) {
      const group = node('section', undefined, 'desk-field-group');
      const values = node('div', undefined, 'desk-fields');
      for (const [name, value] of fields) {
        const label = node('label', undefined, 'desk-field');
        const input = node('input');
        input.readOnly = true;
        input.value = value ?? 'Unavailable';
        input.toggleAttribute('data-unavailable', value == null);
        label.append(node('span', name), input);
        values.append(label);
      }
      group.append(node('h3', title), values);
      host.append(group);
    }
  }

  function referenceCard(host, title) {
    const card = node('section', undefined, 'desk-card');
    card.append(node('h2', title));
    host.append(card);
    return card;
  }

  function renderProjectInformation() {
    const side = byId('deskReferenceFields'), content = byId('deskReferenceContent');
    const project = state.bundle?.project;
    const fallback = [['Project identification', [['ETABS model', state.bundle?.modelName],
      ['Latitude (°)', null], ['Longitude (°)', null]]]];
    fieldGroups(side, project?.groups ?? fallback);
    content.replaceChildren();
    renderProjectParameters(content);
    const card = referenceCard(content, 'Structural system summary');
    if (!project?.table.rows.length) {
      card.append(node('p', 'A verified model capture is required for the structural inventory.'));
      return;
    }
    const summary = node('p', project.facts.map(([label, value]) => label + ' · ' + (value ?? 'Unavailable')).join('   |   '), 'desk-label');
    const frame = node('div', undefined, 'desk-table-wrap');
    drawTable(frame, project.table);
    card.append(summary, frame, node('p', project.table.note, 'desk-result-note'));
  }

  function drawSpectrum(canvas, points) {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (width <= 0 || height <= 0) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext('2d');
    ctx.scale(scale, scale);
    ctx.font = '11px system-ui, sans-serif';
    const left = 43, top = 12, right = width - 12, bottom = height - 36;
    const maxX = points.at(-1)[0];
    const maxY = points.reduce((maximum, point) => Math.max(maximum, point[1]), 0);
    const x = period => left + (right - left) * period / maxX;
    const y = value => bottom - (bottom - top) * value / maxY;
    const tick = value => value.toLocaleString('en-GB', {maximumSignificantDigits: 3, useGrouping: false});
    ctx.strokeStyle = '#dce4ed';
    ctx.fillStyle = '#52687f';
    for (let index = 0; index <= 4; index++) {
      const fraction = index / 4;
      const horizontal = top + (bottom - top) * fraction;
      const vertical = left + (right - left) * fraction;
      ctx.beginPath();
      ctx.moveTo(left, horizontal); ctx.lineTo(right, horizontal);
      ctx.moveTo(vertical, top); ctx.lineTo(vertical, bottom);
      ctx.stroke();
      ctx.textAlign = 'right';
      ctx.fillText(tick(maxY * (1 - fraction)), left - 5, horizontal + 4);
      ctx.textAlign = 'center';
      ctx.fillText(tick(maxX * fraction), vertical, bottom + 15);
    }
    ctx.fillText('Period (s)', (left + right) / 2, height - 4);
    ctx.beginPath();
    points.forEach(([period, value], index) => index ? ctx.lineTo(x(period), y(value)) : ctx.moveTo(x(period), y(value)));
    ctx.strokeStyle = '#25628e';
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = '#25628e';
    for (const [period, value] of points) {
      ctx.beginPath();
      ctx.arc(x(period), y(value), 2, 0, 2 * Math.PI);
      ctx.fill();
    }
  }

  function renderProjectParameters(host) {
    const profile = state.bundle?.seismicProfile;
    if (!profile?.fields) return;
    const card = referenceCard(host, 'Review seismic design inputs');
    const runId = state.bundle.runId;
    const review = profile.review;
    const sealed = state.bundle.seismicProfileOrigin === 'SEALED_RUN_RESULT' && Boolean(review?.sha256);
    const assignments = (profile.assignments ?? []).filter(a => a.horizontal_tsc)
      .map(a => [a.case, a.function].join(' / '));
    const origins = [...new Set(assignments)].join(', ');
    if (origins) card.append(node('p', 'Read from ETABS: ' + origins + '.'));
    const status = {AWAITING_CONFIRMATION: 'Are these the correct inputs for DD-2 strength design?',
      CONFIRMED: 'Project inputs confirmed for this spectrum and building height.',
      INPUTS_REQUIRED: 'Complete the missing inputs, then review the recalculated values.',
      SOURCE_REVIEW_REQUIRED: 'Resolve the source checks before confirming the design inputs.'};
    card.append(node('p', sealed ? status[review.status] : 'Load the current design defaults to review this archived run.'));
    for (const issue of review?.issues ?? []) card.append(node('p', issue, 'desk-result-note'));
    const height = profile.height_basis;
    if (height?.physical) {
      const sum = height.physical.storeys.map(row => row.height_m.toFixed(2)).join(' + ');
      card.append(node('p', 'Physical storeys: ' + sum + ' = ' + height.physical.total_m.toFixed(2) +
        ' m. Profile base ' + (height.profile_base_m?.toFixed(2) ?? 'unresolved') + ' m · Roof ' + height.roof_m.toFixed(2) + ' m.'));
    }
    const labels = {Rx: 'Behaviour factor Rx', Ry: 'Behaviour factor Ry', Dx: 'Overstrength Dx', Dy: 'Overstrength Dy',
      I: 'Importance I', BKS: 'Building use class (BKS)', DTS: 'Seismic design class (DTS)',
      HN: 'Seismic building height HN (m)', BYS: 'Building height class (BYS)', DD: 'Ground-motion level (DD)',
      SiteClass: 'Site class', TL: 'Long-period transition TL (s)', DampRatio: 'Damping ratio'};
    const choices = {DD: ['DD-1', 'DD-2', 'DD-3', 'DD-4'], DTS: ['1','1a','2','2a','3','3a','4','4a'],
      BKS: ['1','2','3'], BYS: ['1','2','3','4','5','6','7','8'], SiteClass: ['ZA','ZB','ZC','ZD','ZE','ZF']};
    const form = node('form'), grid = node('div', undefined, 'desk-fields');
    const editors = [];
    for (const key of ['Rx','Ry','Dx','Dy','I','BKS','DD','DTS','HN','BYS','SiteClass','Ss','S1','Fs','F1','SDS','SD1','TL','DampRatio']) {
      const field = profile.fields[key];
      if (!field) continue;
      const label = node('label', undefined, 'desk-field');
      const editable = ['INPUT_REQUIRED','PROJECT_INPUT','PROJECT_DEFAULT'].includes(field.origin);
      const control = node(editable && choices[key] ? 'select' : 'input');
      if (editable && choices[key]) {
        for (const value of ['', ...choices[key]]) {
          const option = node('option', value || 'Select…'); option.value = value; control.append(option);
        }
      } else if (editable) {
        control.type = 'number'; control.step = 'any'; control.min = '0';
      } else {
        control.readOnly = true;
      }
      control.value = field.value ?? '';
      const note = node('small', field.basis);
      control.setAttribute('name', key);
      label.append(node('span', labels[key] ?? key), control, note);
      grid.append(label);
      if (editable) editors.push([key, control, String(field.value ?? '')]);
    }
    const feedback = node('p', '', 'desk-result-note');
    feedback.setAttribute('role', 'status');
    const busy = state.pending || state.liveBusy;
    const changes = () => Object.fromEntries(editors.filter(([, c, old]) => c.value.trim() && c.value !== old)
      .map(([key, c]) => [key, c.value.trim()]));
    const send = (request, button) => window.dispatchEvent(new CustomEvent('tbdy:project-parameters', {
      detail: {runId, request, button, feedback}}));
    if (!sealed || review.status === 'AWAITING_CONFIRMATION') {
      const action = node('button', sealed ? 'Confirm project inputs' : 'Load current design defaults', 'desk-button');
      action.type = 'button';
      action.disabled = busy;
      action.addEventListener('click', () => {
        if (editors.some(([, c, old]) => c.value !== old)) {
          feedback.textContent = 'Apply your edits and review the recalculated inputs first.';
          return;
        }
        send(sealed ? {confirm_project_profile: review.sha256} : {refresh_project_profile: true}, action);
      });
      form.append(action);
    }
    if (editors.length) {
      const apply = node('button', 'Apply edited inputs', 'desk-button');
      apply.type = 'submit';
      apply.disabled = true;
      form.addEventListener('input', () => { apply.disabled = busy || !Object.keys(changes()).length; });
      form.addEventListener('submit', event => {
        event.preventDefault();
        const values = changes();
        if (Object.keys(values).length) send({project_parameters: values}, apply);
      });
      form.append(apply);
    }
    form.append(feedback, grid);
    card.append(form);
    if (review?.checks?.length) {
      const wrap = node('div', undefined, 'desk-table-wrap');
      drawTable(wrap, {headers: ['Parameter', 'Input', 'Recalculated', 'TBDY 2018', 'Agreement'],
        rows: review.checks.map(r => [r.field, r.value, r.expected, r.basis, r.satisfied ? 'Yes' : 'Review'])});
      card.append(wrap);
    }
    if (profile.height_scenarios?.length) {
      const wrap = node('div', undefined, 'desk-table-wrap');
      drawTable(wrap, {headers: ['Candidate base (m)', 'HN (m)', 'DTS', 'Assumed motion level', 'Conditional BYS'],
        rows: profile.height_scenarios.map(r => [r.base_m, r.height_m, r.DTS, r.assumed_DD, r.BYS])});
      card.append(wrap);
    }
  }

  function renderDriftInputs(host) {
    const bundle = state.bundle;
    if (!bundle?.runId || !bundle.seismicProfile?.fields || !bundle.seismicProfile.assignments?.length) return;
    const card = referenceCard(host, 'DD-3 project inputs for storey drift');
    card.append(node('p', 'Enter the DD-3 map values at the project site. Check 3.1 uses the DD-2 project spectrum and the dominant period in each direction.'));
    const form = node('form'), grid = node('div', undefined, 'desk-fields');
    const inputs = bundle.driftInputs ?? {};
    const fields = {};
    for (const [key, name] of [['latitude', 'Latitude (°)'], ['longitude', 'Longitude (°)'],
        ['dd3_ss', 'DD-3 map Ss (g)'], ['dd3_s1', 'DD-3 map S1 (g)']]) {
      const label = node('label', undefined, 'desk-field'), field = node('input');
      field.type = 'number'; field.step = 'any'; field.name = key;
      field.required = key.startsWith('dd3_');
      if (field.required) field.min = '0';
      field.value = inputs[key] ?? '';
      label.append(node('span', name), field); grid.append(label); fields[key] = field;
    }
    for (const [key, title, choices] of [
      ['wall_type', 'Infill connection', [['BRITTLE', 'Adhered / brittle (default)'], ['FLEXIBLE', 'Flexible connection']]],
      ['material', 'Structural material', [['RC', 'Reinforced concrete'], ['STEEL', 'Steel']]]]) {
      const label = node('label', undefined, 'desk-field'), field = node('select');
      field.name = key;
      for (const [id, text] of choices) {
        const option = node('option', text); option.value = id; field.append(option);
      }
      field.value = inputs[key] ?? choices[0][0];
      label.append(node('span', title), field); grid.append(label); fields[key] = field;
    }
    const button = node('button', 'Calculate storey drift', 'desk-button');
    button.type = 'submit';
    const feedback = node('p', bundle.driftInputError ?? '', 'desk-result-note');
    feedback.setAttribute('role', 'status');
    button.disabled = state.pending || state.liveBusy;
    form.append(grid, button, feedback);
    form.addEventListener('submit', event => {
      event.preventDefault();
      const values = Object.fromEntries(Object.entries(fields).filter(([, field]) => field.value !== '')
        .map(([key, field]) => [key, field.value]));
      feedback.textContent = 'Calculating from the selected source…';
      window.dispatchEvent(new CustomEvent('tbdy:drift-inputs', {detail: {runId: bundle.runId, inputs: values, feedback, button}}));
    });
    card.append(form);
  }

  function renderSeismicInformation() {
    const side = byId('deskReferenceFields'), content = byId('deskReferenceContent');
    const seismic = state.bundle?.seismic;
    const series = seismic?.functions ?? [];
    const item = series.find(functionData => functionData.name === state.spectrumName) ?? series[0];
    const params = item?.parameters ?? {};
    const site = state.bundle?.driftSite;
    const corners = seismic?.cornerPeriods;
    const fieldNumber = value => Number.isFinite(Number(value)) && value != null
      ? Number(value).toLocaleString('en-GB', {maximumFractionDigits: 5, useGrouping: false}) : value;
    fieldGroups(side, [
      ['Site and hazard', [['Latitude (°)', site?.latitude], ['Longitude (°)', site?.longitude], ['Site class', params.SiteClass],
        ['Ground-motion level', state.bundle?.seismicProfile?.fields.DD.value], ['PGA (g)', null], ['PGV (cm/s)', null]]],
      ...(site ? [['DD-3 drift spectrum', [['Ss', site.dd3_ss], ['S1', site.dd3_s1],
        ['SDS', site.dd3_sds], ['SD1', site.dd3_sd1], ['λ X', fieldNumber(site.directions.X.lambda)],
        ['λ Y', fieldNumber(site.directions.Y.lambda)]]]] : []),
      ['ETABS function parameters', [['Function', item?.name], ['Direction', params.Direction],
        ['R', params.R], ['D', params.D], ['Importance factor I', params.I],
        ['Live load mass factor n', null], ['Ss', params.Ss], ['S1', params.S1],
        ['Fs', params.Fs], ['F1', params.F1], ['SDS', params.SDS], ['SD1', params.SD1],
        ['Tₐ (s)', fieldNumber(corners?.T_A)], ['Tᵦ (s)', fieldNumber(corners?.T_B)], ['TL (s)', params.TL],
        ['Damping ratio', params.DampRatio]]],
    ]);
    content.replaceChildren();
    renderProjectParameters(content);
    renderDriftInputs(content);
    const card = referenceCard(content, 'Captured response spectrum');
    if (!item) {
      card.append(node('p', 'The verified source has no captured response spectrum function.'));
      return;
    }
    if (series.length > 1) {
      const label = node('label', undefined, 'desk-field');
      const selector = node('select');
      for (const {name} of series) {
        const option = node('option', name);
        option.value = name;
        selector.append(option);
      }
      selector.value = item.name;
      selector.addEventListener('change', () => {
        spectrumObserver?.disconnect();
        state.spectrumName = selector.value;
        renderSeismicInformation();
        byId('deskExcel').disabled = !state.lastTable || state.pending;
      });
      label.append(node('span', 'Captured function'), selector);
      card.append(label);
    }
    if (item.points.length >= 2 && item.points.at(-1)[0] > 0 && item.points.some(point => point[1] > 0)) {
      const figure = node('figure', undefined, 'desk-spectrum');
      const caption = node('figcaption', item.name + ' · ETABS ordinate (dimensionless)');
      const canvas = node('canvas');
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', 'ETABS response spectrum source points. A table of the values follows.');
      figure.append(caption, canvas);
      card.append(figure);
      drawSpectrum(canvas, item.points);
      spectrumObserver = new ResizeObserver(() => drawSpectrum(canvas, item.points));
      spectrumObserver.observe(canvas);
    }
    if (item.cases.length) {
      const caseTable = node('div', undefined, 'desk-table-wrap');
      drawTable(caseTable, {headers: ['Case', 'Load direction', 'Modal case', 'ETABS scale (m/s²)', 'Eccentricity ratio'],
        rows: item.cases.map(row => [row.Name, row.LoadName, row.ModalCase, row.TransAccSF, row.EccenRatio])});
      card.append(caseTable);
    }
    const raw = tableFor('2.1');
    const exactRows = raw?.rows.filter(row => row[0] === item.name) ?? [];
    state.lastTable = exactRows.length ? {...raw, rows: exactRows} : null;
    if (exactRows.length) {
      const details = node('details');
      const host = node('div', undefined, 'desk-table-wrap');
      drawTable(host, {...raw, rows: exactRows});
      details.append(node('summary', exactRows.length + ' captured spectrum points'), host);
      card.append(details);
    }
    card.append(node('p', 'Source ordinates and load-case settings come from the selected ETABS capture. The ground-motion level and AFAD site input require separate evidence.', 'desk-result-note'));
    if (!series.some(functionData => functionData.parameters.Direction === 'Vertical')) {
      const vertical = referenceCard(content, 'Vertical response spectrum');
      vertical.append(node('p', 'No vertical spectrum function was captured for this source.', 'desk-label'));
    }
  }

  function renderRaftColumns(host, inputs, view, physicalSummary) {
    const run = state.bundle.runId;
    const preferred = state.raftRun === run && view.rows.find(row => row.key === state.raftKey);
    const row = preferred || view.rows.find(item => item.v35) || view.rows[0];
    const count = 'Toplam ' + view.total + ' · Hesaplanan ' + view.calculated + ' · Eksik girdili ' + view.missing;
    host.replaceChildren(node('p', count));
    if (physicalSummary) host.append(node('p', physicalSummary.summary, 'support-summary'));
    if (!row) return;
    const select = node('select');
    select.id = 'deskRaftColumn';
    setOptions(select, view.rows.map(item => [item.key, item.title]), row.key);
    select.addEventListener('change', () => {
      state.raftRun = run;
      state.raftKey = select.value;
      renderResult();
      byId('deskRaftColumn').focus();
    });
    const label = node('label', undefined, 'desk-field');
    label.append(node('span', 'Radye–kolon birleşimi'), select);
    inputs.append(label);
    byId('deskInputCard').hidden = false;
    const detail = node('section', undefined, 'raft-detail');
    detail.id = row.anchor;
    const drawing = node('img');
    drawing.src = row.image;
    drawing.alt = row.title + ' · plan ve kesit';
    const numbers = node('div');
    const table = {headers: view.headers, rows: [row.cells]};
    drawTable(numbers, table);
    state.lastTable = table;
    detail.append(node('h3', row.title), node('p', row.source_note), drawing, numbers);
    if (row.physical) {
      const physical = node('section', undefined, 'support-decision');
      const checks = node('div', undefined, 'support-checks');
      drawTable(checks, row.physical);
      physical.append(node('h4', 'Physical support disposition'), checks,
        node('p', row.physical.note, 'support-layout'));
      if (row.physical.dependencies) {
        const ends = node('div', undefined, 'support-ends');
        drawTable(ends, row.physical.dependencies);
        physical.append(ends);
      }
      detail.append(physical);
    }
    row.formulas.forEach(line => detail.append(node('p', line, 'equation')));
    detail.append(node('p', (row.physical ? 'Gravity punching · ' : '') + (row.missing.join(' · ') || row.status), 'scope'));
    const reportLink = node('a', 'Mühürlü raporda bu kolonu aç');
    reportLink.href = '/report/print?' + new URLSearchParams({run_id: run}) + '#' + row.anchor;
    reportLink.target = '_blank';
    reportLink.rel = 'noopener';
    detail.append(reportLink);
    const list = node('details', undefined, 'raft-list');
    const members = node('div');
    drawTable(members, {headers: ['Kolon', 'Düğüm', 'Radye', 'Durum / eksik alan'],
      rows: view.rows.map(item => [item.member, item.joint, item.mat, item.physical ? item.physical.status + ' · ' + item.physical.reason : item.missing.join(' · ') || item.status])});
    list.append(node('summary', 'Birleşim envanteri (' + view.total + ')'), members);
    const method = node('details', undefined, 'raft-method');
    const figure = node('img');
    figure.alt = view.method_title;
    figure.src = view.method_image;
    method.append(node('summary', view.method_title), node('p', view.method_note), figure);
    host.append(detail, list, method);
    if (physicalSummary?.joint_table.rows.length) {
      const linked = node('details', undefined, 'joint-dependencies');
      linked.append(node('summary', 'Reviewed joints and beam ends'));
      for (const data of [physicalSummary.joint_table, physicalSummary.end_table,
        physicalSummary.continuity_table, physicalSummary.fabrication_table, physicalSummary.corner_table].filter(Boolean)) {
        const part = node('div');
        drawTable(part, data);
        linked.append(part);
      }
      host.append(linked);
    }
  }

  function renderResult() {
    const current = check();
    let table = tableFor(current.id);
    const p0 = state.bundle?.p0_gate_report;
    const host = byId('deskResultTable'), inputs = byId('deskInputs');
    inputs.replaceChildren();
    const reference = current.id === '1.0' || current.id === '2.1';
    const fields = reference ? [] : table?.inputs ?? [];
    byId('deskInputCard').hidden = fields.length === 0;
    for (const [label, value] of fields) {
      const field = node('label', undefined, 'desk-field'), input = node('input');
      input.readOnly = true;
      input.value = value ?? '—';
      input.title = input.value;
      field.append(node('span', label), input);
      inputs.append(field);
    }
    const choice = (name, label, options, initial) => {
      byId('deskInputCard').hidden = false;
      const field = node('label', undefined, 'desk-field'), select = node('select');
      const selected = options.some(([key]) => key === state[name]) ? state[name] : initial;
      setOptions(select, options, selected);
      select.addEventListener('change', () => { state[name] = select.value; render(); });
      field.append(node('span', label), select);
      inputs.append(field);
      return selected;
    };
    if (current.id === '6.1' && table?.rows.length) {
      const choices = table.rows.map(row => [row[1], row[0] + ' · ' + row[1] + ' · joint ' + row[2]]);
      const endKey = choice('jointEndKey', 'Column joint end', [['', 'All joint ends'], ...choices], '');
      if (endKey) table = {...table, rows: table.rows.filter(row => row[1] === endKey)};
    }
    if ((current.id === '6.2' || current.id === '6.3') && table?.rows.length) {
      const keyOf = row => row[1] + ' · ' + row[2];
      const choices = table.rows.map(row => [keyOf(row), row[0] + ' · ' + keyOf(row)]);
      const axisKey = choice('jointAxisKey', 'Column joint · axis', [['', 'All joint axes'], ...choices], '');
      if (axisKey) table = {...table, rows: table.rows.filter(row => keyOf(row) === axisKey)};
    }
    if (current.id === '7.4' && table?.rows.length && table.headers.length >= 14) {
      const piers = [...new Set(table.rows.map(row => row[0]))];
      const pierKey = choice('wallShearPier', 'Pier', [['', 'All piers'], ...piers.map(p => [p, p])], '');
      const scoped = pierKey ? table.rows.filter(row => row[0] === pierKey) : table.rows;
      const keyOf = row => row[0] + ' · ' + row[1] + ' · ' + row[2];
      const cutChoices = scoped.map(row => [keyOf(row), keyOf(row)]);
      const cutKey = choice('wallShearCut', 'Pier cut · combination', [['', 'All pier cuts'], ...cutChoices], '');
      table = {...table, rows: scoped.filter(row => !cutKey || keyOf(row) === cutKey)};
    }
    if (current.id === '8.2' && table?.rows.length) {
      const choices = table.rows.map(row => [row[1], row[0] + ' · ' + row[1]]);
      const slab = choice('thicknessPanel', 'Slab panel', [['', 'All panels'], ...choices], '');
      if (slab) table = {...table, rows: table.rows.filter(row => row[1] === slab)};
    }
    if (current.id === '7.14' && table?.rows.length) {
      const cases = [...new Set(table.rows.map(row => row[3]))];
      const combination = choice('wallCombination', 'Load combination',
        [['', 'All combinations'], ...cases.map(c => [c,c])], cases.includes('Cap_SeisX') ? 'Cap_SeisX' : cases[0]);
      const face = choice('wallFace', 'Pier face', [['Bottom','Bottom'], ['Top','Top'], ['', 'Both faces']], 'Bottom');
      table = {...table, rows: table.rows.filter(row => (!combination || row[3] === combination) && (!face || row[4] === face))};
    }
    state.lastTable = table?.rows?.length ? table : null;
    byId('deskReferenceView').hidden = !reference;
    byId('deskResultsCard').hidden = reference;
    const pmmResults = current.id === '4.4';
    const slendernessResults = current.id === '4.5';
    byId('deskResultsTitle').textContent = current.id === '7.0' ? '7.0 · Wall design results' : pmmResults ? '4.4 · PMM check results' :
      slendernessResults ? '4.5 · Slenderness results' : current.id === '4.2' ? '4.2 · Longitudinal reinforcement results' : 'Check results';
    host.classList.toggle('column-results-table',
      ['4.2', '4.4', '4.5'].includes(current.id) && Boolean(state.bundle?.columnPmmMember));
    renderPmmReinforcement();
    spectrumObserver?.disconnect();
    spectrumObserver = null;
    if (reference) {
      host.replaceChildren();
      if (current.id === '1.0') renderProjectInformation();
      else renderSeismicInformation();
    }
    byId('deskExcel').disabled = !state.lastTable || state.pending;
    const runColumn = byId('deskReadColumnForces');
    const columnForceCheck = isColumnForceCheck(current.id) && !p0;
    const pmm = current.id === '4.4' && !p0;
    byId('deskViewPmmResults').hidden = current.id !== '4.4' || !state.lastTable;
    const pmmPicker = byId('deskPmmPicker'), pmmSelect = byId('deskPmmMember');
    const pmmChoices = state.bundle?.columnCandidates ?? [];
    pmmPicker.hidden = !pmm;
    if (pmm) {
      state.pmmMember = setOptions(pmmSelect, [['', 'Select an ETABS Unique ID'], ...pmmChoices], state.pmmMember);
      pmmSelect.disabled = !state.bundle?.columnStrengthAvailable || !pmmChoices.length || state.liveBusy;
    }
    runColumn.hidden = !columnForceCheck;
    const combos = strengthNames();
    const missingCombos = combos.filter(name => !names().includes(name));
    let forceStatus = '';
    if (state.liveBusy) {
      forceStatus = 'Wait for the current ETABS operation to finish.';
    } else if (state.pending) {
      forceStatus = 'Verifying the saved source…';
    } else if (!state.bundle?.columnStrengthAvailable) {
      forceStatus = 'Select a live ETABS run with verified combination definitions.';
    } else if (pmm && !pmmChoices.length) {
      forceStatus = 'This run has no column Unique IDs available for PMM.';
    } else if (pmm && !state.pmmMember) {
      forceStatus = 'Choose an ETABS Unique ID above to enable Read forces and check.';
    } else if (!combos.length) {
      forceStatus = 'Assign combinations for this check in Edit assignments.';
    } else if (missingCombos.length) {
      forceStatus = 'Update the assignments. Missing from this run: ' + missingCombos.join(', ');
    }
    runColumn.disabled = !columnForceCheck || Boolean(forceStatus);
    const forceStatusLabel = byId('deskColumnForceStatus');
    forceStatusLabel.textContent = columnForceCheck ? forceStatus : '';
    forceStatusLabel.hidden = !columnForceCheck || !forceStatus;
    byId('deskQuickResult').classList.toggle('primary', runColumn.hidden);
    byId('deskQuickResult').disabled = !state.bundle || state.pending;
    byId('deskQuickResult').textContent = state.pending ? 'Verifying saved source…' : 'Replay saved run';
    byId('deskTableScope').textContent = p0 ? p0.member + ' / ' + p0.label :
      state.bundle?.runId ? 'Run ' + state.bundle.runId.slice(-8) : '';
    byId('deskResultNote').textContent = table?.note || '';
    const references = current.references.map(text => [
      text, codePublications.find(([standard]) => text.startsWith(standard))?.[1],
    ]);
    byId('deskCheckReferenceTitle').textContent = references.some(([, href]) => href) ? 'Code references' : 'Source basis';
    byId('deskCheckReferenceList').replaceChildren(...references.map(([text, href]) => {
      const item = node('li');
      if (href) {
        const link = node('a', text);
        link.href = href;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        item.append(link);
      } else {
        item.textContent = text;
      }
      return item;
    }));
    renderNativeForces();
    if (reference) return;
    if (current.id === '3.3') {
      renderIrregularities(host);
    } else if (current.id === '8.1' && table?.raftColumns) {
      renderRaftColumns(host, inputs, table.raftColumns, table.supportDecisions);
      byId('deskResultNote').textContent = '';
    } else if (table?.rows?.length) {
      drawTable(host, table);
      for (const supplement of [table.memberDrift, table.supplement, ...(table.additionalTables ?? [])].filter(Boolean)) {
        const extra = node('div');
        host.append(node('h3', supplement.title), node('p', supplement.note), extra);
        drawTable(extra, supplement);
      }
    } else {
      const box = node('div', undefined, 'desk-empty');
      if (current.id === '4.2' || slendernessResults) {
        const savedPmm = state.bundle?.columnPmmMember;
        const evidence = slendernessResults ? 'column slenderness evidence' : 'longitudinal reinforcement evidence';
        let message = 'Select a saved PMM run to show ' + evidence + '.';
        if (savedPmm) {
          message = slendernessResults || state.bundle.columnPmmReinforcement
            ? 'Restart the local YENI server with the same ETABS PID to display ' + evidence + '.'
            : 'Verified longitudinal reinforcement is unavailable for this PMM run.';
        }
        box.append(node('strong', message));
        if (!savedPmm && state.bundle?.columnStrengthAvailable && state.bundle.runId) {
          const link = node('a', 'Open 4.4 PMM', 'desk-button');
          link.href = '/?' + new URLSearchParams({run: state.bundle.runId, check: '4.4'});
          box.append(link);
        }
        host.replaceChildren(box);
        return;
      }
      const prompt = pmm && state.bundle
        ? 'PMM result unavailable for this run.'
        : columnForceCheck
          ? (state.bundle?.columnStrengthAvailable
              ? 'Read forces for the selected column strength combinations.'
              : 'Select a live run with an ETABS combination catalog.')
          : (state.bundle ? 'Verified result unavailable for this check' : 'Select a verified source run');
      box.append(node('strong', prompt));
      if (state.bundle?.runId && !columnForceCheck) {
        const button = node('button', 'Open legacy source & analysis ↗', 'desk-button');
        button.type = 'button';
        button.addEventListener('click', () => openSource(current.legacy));
        box.append(button);
      }
      host.replaceChildren(box);
    }
  }

  function setOptions(select, choices, selected) {
    select.replaceChildren(...choices.map(([value, label]) => {
      const option = node('option', label);
      option.value = value;
      return option;
    }));
    select.value = choices.some(([value]) => value === selected) ? selected : choices[0]?.[0] ?? '';
    return select.value;
  }

  function renderPmmReinforcement() {
    const panel = byId('deskPmmReinforcement');
    const cage = state.bundle?.columnPmmReinforcement;
    panel.hidden = check().id !== '4.4' || !cage;
    if (panel.hidden) return;

    const size = value => value == null ? '—' : String(Number(value.toFixed(2)));
    const basis = cage.reinforcement_role === 'ETABS_DESIGN_TEMPLATE' ? 'ETABS design template scenario' : 'ETABS check reinforcement';
    byId('deskPmmReinforcementScope').textContent = 'Unique ID ' + state.bundle.columnPmmMember + ' · ' + basis;
    const fields = [
      ['Local 2 × local 3 (mm)', size(cage.t2_mm) + ' × ' + size(cage.t3_mm)],
      ['Longitudinal bars', cage.bar_count + ' × Ø' + size(cage.longitudinal_bar_diameter_mm)],
      ['Bars per face (local 2 / local 3)', cage.bars_per_face_2 + ' / ' + cage.bars_per_face_3],
      ['Recorded area per bar (mm²)', size(cage.longitudinal_bar_area_mm2)],
      ['Longitudinal bar material', cage.steel_material_name],
      ['Cover to outer tie (mm)', size(cage.cover_to_tie_mm)],
      ['Tie diameter (mm)', size(cage.tie_diameter_mm)], ['Tie spacing along local 1 (mm)', size(cage.tie_spacing_mm)],
      ['Tie bars parallel to local 2 / local 3', size(cage.tie_bars_parallel_2) + ' / ' + size(cage.tie_bars_parallel_3)],
      ['Tie material', cage.tie_material_name],
    ];
    byId('deskPmmReinforcementValues').replaceChildren(...fields.map(([label, value]) => {
      const row = node('div');
      row.append(node('dt', label), node('dd', value || '—'));
      return row;
    }));
    drawPmmSection(byId('deskPmmSection'), cage);
  }

  function drawPmmSection(canvas, cage) {
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const scale = Math.min((canvas.width - 76) / cage.t2_mm, (canvas.height - 64) / cage.t3_mm);
    const w = cage.t2_mm * scale, h = cage.t3_mm * scale;
    const cx = canvas.width / 2, cy = (canvas.height - 20) / 2;
    const x = cx - w / 2, y = cy - h / 2;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#f0f4f8';
    ctx.strokeStyle = '#546c84';
    ctx.lineWidth = 1;
    ctx.fillRect(x, y, w, h);
    ctx.strokeRect(x, y, w, h);
    const inset = (cage.cover_to_tie_mm + cage.tie_diameter_mm / 2) * scale;
    ctx.strokeStyle = '#2d779f';
    ctx.lineWidth = cage.tie_diameter_mm * scale;
    ctx.strokeRect(x + inset, y + inset, w - 2 * inset, h - 2 * inset);
    ctx.fillStyle = '#25638b';
    for (const [local2, local3] of cage.bar_positions_mm) {
      ctx.beginPath();
      ctx.arc(cx + local2 * scale, cy - local3 * scale, cage.longitudinal_bar_diameter_mm * scale / 2, 0, 2 * Math.PI);
      ctx.fill();
    }
    ctx.fillStyle = '#50687e';
    ctx.font = '12px system-ui';
    ctx.textAlign = 'center';
    ctx.fillText('Local 2', cx, y + h + 21);
    ctx.save();
    ctx.translate(x - 15, cy);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText('Local 3', 0, 0);
    ctx.restore();
  }

  function renderNativeForces() {
    const panel = byId('deskNativeForces');
    const source = state.bundle?.columnForces;
    const pmm = check().id === '4.4';
    const members = Object.keys(source?.rowsets ?? {}).filter(member => !pmm || member === state.bundle.columnPmmMember);
    panel.hidden = !isColumnForceCheck(check().id) || !members.length;
    if (panel.hidden) return;
    const picker = byId('deskForceColumn');
    const column = setOptions(picker, members.map(member => [member, member]), state.forceColumn);
    picker.disabled = pmm;
    if (!pmm) state.forceColumn = column;
    const data = source.rowsets[column];
    const combos = [...new Set(data.LoadCase)].sort();
    state.forceCombination = setOptions(byId('deskForceCombination'), combos.map(name => [name, name]),
      state.forceCombination);
    const meaning = source.combinations.find(entry => entry.name === state.forceCombination)?.force_semantics;
    const forceTypes = {
      STATIC_SIGNED_VECTOR: 'Signed static rows',
      SCALAR_COMPONENT_ENVELOPE: 'Component envelope',
    };
    byId('deskForceSemantics').textContent = (forceTypes[meaning] ?? 'Native component output') + ' · Local axes';
    const fields = ['Obj', 'ObjSta', 'Elm', 'ElmSta', 'LoadCase', 'StepType', 'StepNum',
      'P', 'V2', 'V3', 'T', 'M2', 'M3'];
    const headers = ['ETABS Unique ID', 'Object station (m)', 'Analysis element ID', 'Element station (m)', 'Combination', 'Step',
      'Step number', 'P (kN)', 'V2 (kN)', 'V3 (kN)', 'T (kN·m)', 'M2 (kN·m)', 'M3 (kN·m)'];
    const rows = data.LoadCase.flatMap((name, index) => name === state.forceCombination
      ? [fields.map(field => typeof data[field][index] === 'number' ? fmt(data[field][index], 4) : data[field][index])]
      : []);
    drawTable(byId('deskForceResult'), {headers, rows});
  }

  function refreshComboButtons() {
    byId('deskAddCombo').disabled = !state.storageKey || !byId('deskAvailable').selectedOptions.length;
    byId('deskRemoveCombo').disabled = !state.storageKey || !byId('deskAssigned').selectedOptions.length;
    byId('deskResetRegion').disabled = !state.storageKey || !hasOverride(state.region);
  }

  function renderSettings() {
    byId('deskGeneralCheck').disabled = state.pending || !state.bundle;
    byId('deskF04Check').disabled = state.pending || !state.bundle;
    byId('deskGeneralAuditStatus').textContent = state.bundle
      ? 'Source evidence for the selected run. Formal compliance is NOT_PROVEN.'
      : 'Select a verified source to inspect model evidence.';
    const general = byId('deskGeneralAuditTable');
    const list = node('div', undefined, 'desk-table');
    for (const current of checks.values()) {
      if (!current.id.startsWith('1.') || current.id === '1.0') continue;
      const row = node('div', undefined, 'rail-kv');
      const button = node('button', current.title + ' ↗', 'desk-matrix-select');
      button.type = 'button';
      button.dataset.deskCheck = current.id;
      const status = tableFor(current.id)?.status ?? 'Evidence pending';
      row.append(button, badge(status, 'warning'));
      list.append(row);
    }
    general.replaceChildren(list);
    const stiffness = byId('deskStiffnessEvidence');
    stiffness.textContent = tableFor('1.7')?.note ||
      'Section definitions, effective object modifiers and analysis use each require source evidence.';

    byId('deskBasement').checked = state.settings.basement;
    byId('deskBasement').disabled = !state.storageKey;
    renderBasementBasisSync();
    byId('deskBasementLevel').value = state.settings.level;
    byId('deskBasementLevel').disabled = !state.storageKey || !state.settings.basement;
    byId('deskComboScope').value = state.scope;
    byId('deskComboScope').disabled = !state.storageKey || !state.settings.basement;
    const strength = strengthSelection();
    const available = Boolean(state.bundle?.columnStrengthAvailable);
    byId('deskStrengthSource').value = strength.source;
    byId('deskStrengthSource').querySelector('[value="ASSIGNED_DESIGN"]').disabled = !design();
    byId('deskStrengthSource').disabled = !available || state.liveBusy;
    byId('deskStrengthDefaultsField').hidden = strength.source !== 'SAVED_DEFAULTS';
    byId('deskResetStrength').hidden = strength.source !== 'SAVED_DEFAULTS' || state.settings.columnStrength.defaults === null;
    byId('deskResetStrength').disabled = !available || state.liveBusy;
    const defaults = byId('deskStrengthDefaults');
    const known = new Set(names());
    defaults.replaceChildren(...[...new Set([...names(), ...strength.defaults])].map(name => {
      const option = node('option', known.has(name) ? name : name + ' (missing from source)');
      option.value = name;
      option.selected = strength.defaults.includes(name);
      return option;
    }));
    defaults.disabled = !available || state.liveBusy;
    const selectedNames = strengthNames(strength);
    const missing = selectedNames.filter(name => !known.has(name));
    let summary = selectedNames.join(' · ') || 'Select model combinations for this check.';
    if (strength.source === 'ASSIGNED_DESIGN') {
      summary = Object.entries(strength.groups).map(([role, combos]) =>
        regions.get(role) + ' (' + combos.length + ') · ' + (combos.join(', ') || 'No assigned combinations')).join('\n');
    }
    byId('deskStrengthSummary').textContent = !available ? 'Select a live run with verified combination definitions.'
      : missing.length ? 'Missing from the selected source: ' + missing.join(', ') : summary;
    byId('deskRegionTitle').textContent = regions.get(state.region) ?? 'Select a design group';
    byId('deskModelComboTitle').textContent = 'Model combinations (' + names().length + ')';
    const matrix = node('div', undefined, 'desk-combo-controls');
    for (const [id, title] of regions) {
      const row = node('div', undefined, 'rail-kv');
      const button = node('button', title, 'desk-matrix-select');
      button.type = 'button';
      button.dataset.comboRegion = id;
      button.setAttribute('aria-pressed', String(state.region === id));
      const count = assigned(id).length;
      row.append(button, badge(count + ' assigned', state.region === id ? 'success' : ''));
      matrix.append(row);
    }
    byId('deskComboMatrix').replaceChildren(matrix);
    const currentAssignments = new Set(assigned(state.region));
    const unassignedNames = regions.has(state.region) ? names().filter(name => !currentAssignments.has(name)) : [];
    for (const [id, choices] of [['deskAvailable', unassignedNames], ['deskAssigned', [...currentAssignments]]]) {
      const select = byId(id);
      select.replaceChildren();
      for (const name of choices) {
        const option = node('option', known.has(name) ? name : name + ' (missing from source)');
        option.value = name;
        select.append(option);
      }
    }
    const references = byId('deskComboReferences');
    references.replaceChildren();
    for (const [label, combinations] of [['ETABS result envelopes', design()?.envelopes],
        ['Combinations without a project default', design()?.unassigned_combinations]]) {
      if (!combinations?.length) continue;
      const details = node('details');
      details.append(node('summary', label + ' (' + combinations.length + ')'), node('p', combinations.join(' · ')));
      references.append(details);
    }
    refreshComboButtons();
  }

  function renderDiameterCheckboxes(hostId, choices, selectedList, disabled, onUpdate) {
    const host = byId(hostId);
    if (!host) return;
    host.replaceChildren(...choices.map(diam => {
      const label = node('label', undefined, 'desk-checkbox');
      const box = node('input');
      box.type = 'checkbox';
      box.value = String(diam);
      box.checked = selectedList.includes(diam);
      box.disabled = disabled || (box.checked && selectedList.length <= 1);
      box.addEventListener('change', () => {
        const next = box.checked
          ? [...new Set([...selectedList, diam])]
          : selectedList.filter(d => d !== diam);
        if (next.length) onUpdate(next);
      });
      label.append(box, ' Φ' + diam);
      return label;
    }));
  }

  function renderRebarSettings() {
    const bs = state.settings.beamSelection;
    const cs = state.settings.columnSelection;
    const disabled = state.liveBusy || state.pending;
    if (!byId('deskBeamTopContDia')) return;
    byId('deskBeamTopContDia').value = String(bs.top_continuous.diameter_mm);
    byId('deskBeamTopContDia').disabled = disabled;
    byId('deskBeamTopContCount').value = bs.top_continuous.count;
    byId('deskBeamTopContCount').disabled = disabled;
    byId('deskBeamBotContDia').value = String(bs.bottom_continuous.diameter_mm);
    byId('deskBeamBotContDia').disabled = disabled;
    byId('deskBeamBotContCount').value = bs.bottom_continuous.count;
    byId('deskBeamBotContCount').disabled = disabled;
    byId('deskBeamConfDia').value = String(bs.stirrup_confinement.diameter_mm);
    byId('deskBeamConfDia').disabled = disabled;
    byId('deskBeamConfSpacing').value = bs.stirrup_confinement.spacing_mm;
    byId('deskBeamConfSpacing').disabled = disabled;
    if (byId('deskBeamConfLegs')) {
      byId('deskBeamConfLegs').value = String(bs.stirrup_confinement.legs ?? 2);
      byId('deskBeamConfLegs').disabled = disabled;
    }
    byId('deskBeamSpanDia').value = String(bs.stirrup_span.diameter_mm);
    byId('deskBeamSpanDia').disabled = disabled;
    byId('deskBeamSpanSpacing').value = bs.stirrup_span.spacing_mm;
    byId('deskBeamSpanSpacing').disabled = disabled;
    if (byId('deskBeamSpanLegs')) {
      byId('deskBeamSpanLegs').value = String(bs.stirrup_span.legs ?? 2);
      byId('deskBeamSpanLegs').disabled = disabled;
    }
    byId('deskBeamStrictOver').checked = Boolean(bs.strictly_exceed_required);
    byId('deskBeamStrictOver').disabled = disabled;
    byId('deskColConfSpacing').value = cs.stirrup_confinement_spacing_mm;
    byId('deskColConfSpacing').disabled = disabled;
    byId('deskColSpanSpacing').value = cs.stirrup_span_spacing_mm;
    byId('deskColSpanSpacing').disabled = disabled;
    if (byId('deskTightenStirrups')) byId('deskTightenStirrups').disabled = disabled;
    byId('deskResetRebar').disabled = disabled;
    byId('deskApplyRebar').disabled = disabled || !state.bundle?.runId || state.bundle?.runId === 'column-127';
    byId('deskRunBuilding').disabled = byId('deskApplyRebar').disabled || state.bundle?.columnPmmMember !== 'ALL';
    byId('deskRunWalls').disabled = byId('deskRunBuilding').disabled;
    byId('deskBuildingHingeStoreys').disabled = byId('deskRunBuilding').disabled;
    renderDiameterCheckboxes('deskBeamAllowedDiams', BEAM_DIAMETERS, bs.allowed_additional_diameters_mm, disabled, next => {
      bs.allowed_additional_diameters_mm = next.sort((a, b) => a - b);
      persistSettings();
      render();
    });
    renderDiameterCheckboxes('deskColLongDiams', COLUMN_LONG_DIAMETERS, cs.allowed_longitudinal_diameters_mm, disabled, next => {
      cs.allowed_longitudinal_diameters_mm = next.sort((a, b) => a - b);
      persistSettings();
      render();
    });
    renderDiameterCheckboxes('deskColTieDiams', TIE_DIAMETERS, cs.tie_diameter_preference_mm, disabled, next => {
      cs.tie_diameter_preference_mm = next.sort((a, b) => a - b);
      persistSettings();
      render();
    });
  }

  function renderAudit() {
    const data = audit();
    byId('f04Badge').textContent = state.bundle?.p0_gate_report ? 'F04' : 'R03';
    const detailText = state.bundle?.p0_gate_report ? 'F04 · Archived column analysis setup' : 'R03 · Analysis and design setup';
    for (const id of ['deskF04Result', 'deskInspectorF04']) {
      const host = byId(id);
      host.replaceChildren(node('strong', detailText));
      if (!data) {
        host.append(node('p', 'Verified analysis setup is unavailable for this source.'));
        continue;
      }
      host.append(node('div', data.defined_combination_names.length + ' combination definitions observed.'),
        node('div', data.design_selection_observed
          ? data.design_selection_count + ' recorded design selections.'
          : 'ETABS design selection table unavailable.'),
        node('div', 'Analysis generation · ' + (data.analysis_generation_proven ? 'Verified' : 'NOT_PROVEN')));
      const strength = data.strength_design_combinations;
      if (strength?.length) {
        const details = node('details');
        details.append(node('summary', 'ETABS Strength selections (' + strength.length + ')'),
          node('div', strength.join(' · '), 'audit-detail'));
        host.append(details);
      }
      if (data.blocker_codes?.length) {
        const details = node('details'), list = node('ul');
        for (const reason of data.blocker_codes) list.append(node('li', reason));
        details.append(node('summary', 'Open evidence'), list);
        host.append(details);
      }
    }
  }

  function renderSection() {
    const host = byId('deskSectionDrawing'), summary = byId('deskRebarSummary');
    const info = state.bundle?.reconciled?.r08?.geometry;
    const p0 = state.bundle?.p0_gate_report;
    host.replaceChildren();
    summary.replaceChildren();
    const source = byId('runSummaryTree');
    source.replaceChildren(...[
      state.bundle?.modelName,
      state.bundle?.runId,
      state.bundle?.sourceSha ? 'SHA-256 ' + state.bundle.sourceSha : null,
      state.bundle?.resultSha ? 'Results SHA-256 ' + state.bundle.resultSha : null,
      state.bundle?.reconciled?.case,
    ].filter(Boolean).map(text => node('li', text)));
    byId('deskSectionTitle').textContent = p0 ? 'Section · ' + p0.member + ' / ' + p0.label : 'Section';
    if (!info || !p0) {
      summary.append(node('p', 'Select the archived column receipt for its section and reinforcement evidence.', 'desk-label'));
      return;
    }
    const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 260 260');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', p0.section_name + ' schematic section and proposed reinforcement');
    svg.classList.add('section-svg');
    const add = (tag, attrs, text) => {
      const element = document.createElementNS(ns, tag);
      for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
      if (text) element.textContent = text;
      svg.append(element);
    };
    const cage = p0.p0b_gates.f03_reinforcement_states.proposed_scenario_16phi24;
    const {local2_extent_mm: width, local3_extent_mm: depth} = p0.local_dims_mm;
    const scale = 170 / Math.max(width, depth), w = width * scale, h = depth * scale;
    const left = (260 - w) / 2, top = (260 - h) / 2;
    add('rect', {x: left, y: top, width: w, height: h, class: 'concrete'});
    const perSide = cage.bar_count / 4, inset = 10;
    for (let i = 0; i < cage.bar_count; i++) {
      const t = (i % perSide) / perSide, side = Math.floor(i / perSide);
      const points = [[t, 0], [1, t], [1 - t, 1], [0, 1 - t]];
      add('circle', {
        cx: left + inset + points[side][0] * (w - 2 * inset),
        cy: top + inset + points[side][1] * (h - 2 * inset), r: 4, class: 'bar',
      });
    }
    add('text', {x: 130, y: 20, 'text-anchor': 'middle'}, fmt(width, 0) + ' × ' + fmt(depth, 0) + ' mm');
    add('text', {x: 130, y: 246, 'text-anchor': 'middle'}, 'Proposed layout · schematic');
    host.append(svg);
    for (const r of Object.values(p0.p0b_gates.f03_reinforcement_states).filter(row => ['TEMPLATE', 'PROPOSED'].includes(row.role))) {
      const box = node('div', undefined, 'reinforcement-role');
      box.append(node('strong', r.role + ' · ' + r.bar_count + 'Φ' + fmt(r.bar_diameter_mm, 0)),
        node('span', 'ρ = ' + fmt(r.rho * 100, 3) + '% · ' +
          (r.would_fail_if_selected ? 'Fails area check if selected' : 'Engineering approval pending')));
      summary.append(box);
    }
  }

  function render() {
    const current = check(), settings = state.view === 'settings';
    const section = state.settingsSection;
    byId('deskWorkspaceShell').classList.toggle('wide-results', !settings &&
      (['4.2', '4.4', '4.5', '4.8'].includes(current.id) || current.id.startsWith('7.')));
    byId('deskCheckView').hidden = settings;
    byId('deskSettingsView').hidden = !settings;
    byId('deskGeneralSettings').hidden = section !== 'general';
    byId('deskComboSettings').hidden = section !== 'combos';
    byId('deskRebarSettings').hidden = section !== 'rebar';
    const gatesPanel = byId('deskGatesSettings');
    if (gatesPanel) gatesPanel.hidden = section !== 'gates';
    byId('settingsGeneralTab').setAttribute('aria-selected', String(section === 'general'));
    byId('settingsCombosTab').setAttribute('aria-selected', String(section === 'combos'));
    byId('settingsRebarTab').setAttribute('aria-selected', String(section === 'rebar'));
    const gatesTab = byId('settingsGatesTab');
    if (gatesTab) gatesTab.setAttribute('aria-selected', String(section === 'gates'));
    byId('deskTitle').textContent = settings ? 'Settings' : current.id + ' · ' + current.title;
    byId('deskCheckState').textContent = settings ? '' : tableFor(current.id)?.status ??
      (state.bundle ? 'Evidence pending' : 'Source pending');
    byId('deskCheckState').hidden = settings;
    byId('deskCheckCode').textContent = settings ? '' : current.code;
    byId('deskBreadcrumb').textContent = settings ? 'Settings' : current.group;
    byId('deskContextFocus').textContent = state.bundle?.p0_gate_report ? 'Archived column' : 'Model scope';
    const hasCombos = checkGroups(current.id).length > 0 || (isColumnForceCheck(current.id) && state.bundle?.columnStrengthAvailable);
    byId('deskActiveCombos').closest('.desk-combo-strip').hidden = settings || !hasCombos || !state.storageKey;
    byId('deskMobileCheck').value = current.id;
    document.querySelectorAll('#deskCheckTree [data-desk-check]').forEach(button => {
      const id = button.dataset.deskCheck;
      button.setAttribute('aria-current', String(!settings && id === state.selected));
      const available = tableFor(id)?.rows?.length;
      button.querySelector('.check-indicator').classList.toggle('review', Boolean(available));
    });
    renderCombos();
    renderResult();
    renderSettings();
    renderRebarSettings();
    renderAudit();
  }

  function setData(input) {
    if (input && (!input.tables || !input.modelName)) throw new TypeError('WORKSPACE_RESULT_REQUIRED');
    if (input?.runId !== state.bundle?.runId) byId('deskBuildingHingeStoreys').value = '';
    state.bundle = input;
    const choice = state.pmmChoice;
    const rememberedMember = choice && input?.modelKey === choice.modelKey
      && input.columnCandidates?.some(([id]) => id === choice.memberId) ? choice.memberId : '';
    state.pmmMember = input?.columnPmmMember ?? rememberedMember;
    regions.clear();
    for (const group of design()?.groups ?? []) regions.set(group.id, group.title);
    if (input && !regions.has(state.region)) state.region = regions.keys().next().value ?? 'gravity';
    if (!input?.seismic?.functions?.some(item => item.name === state.spectrumName)) state.spectrumName = null;
    initSettings();
    byId('deskAssignmentNote').textContent = input && !design()
      ? 'Restart the local YENI server to load the engine design assignments.' : '';
    const p0 = input?.p0_gate_report;
    byId('deskModel').textContent = input?.modelName || 'No model selected';
    byId('deskFocus').textContent = p0 ? 'Unique ID ' + p0.member + ' · ETABS label ' + p0.label + ' · Story ' + p0.story :
      input?.runId ? 'Run ' + input.runId.slice(-8) : '';
    byId('deskSourceState').textContent = input?.sourceLabel ?? 'Source pending';
    for (const [id, url] of [['deskReport', input?.reportUrl], ['deskJson', input?.jsonUrl]]) {
      const link = byId(id);
      link.hidden = !url;
      if (url) link.href = url;
      else link.removeAttribute('href');
    }
    const validRunId = typeof input?.runId === 'string' && /^RUN-[a-f0-9]{32}$/.test(input.runId) ? input.runId : null;
    for (const [id, href] of [
      ['deskPreflightQuickLink', validRunId ? '/report/preflight?run_id=' + encodeURIComponent(validRunId) : null],
      ['deskSummaryQuickLink', validRunId ? '/report/summary?run_id=' + encodeURIComponent(validRunId) + '&lang=en' : null],
      ['deskSummaryTrQuickLink', validRunId ? '/report/summary?run_id=' + encodeURIComponent(validRunId) + '&lang=tr' : null],
      ['deskSummaryBilingualQuickLink', validRunId ? '/report/summary?run_id=' + encodeURIComponent(validRunId) + '&lang=bilingual' : null],
      ['deskPreflightHtml', validRunId ? '/report/preflight?run_id=' + encodeURIComponent(validRunId) : null],
      ['deskSummaryHtml', validRunId ? '/report/summary?run_id=' + encodeURIComponent(validRunId) + '&lang=en' : null],
      ['deskSummaryTrHtml', validRunId ? '/report/summary?run_id=' + encodeURIComponent(validRunId) + '&lang=tr' : null],
      ['deskSummaryBilingualHtml', validRunId ? '/report/summary?run_id=' + encodeURIComponent(validRunId) + '&lang=bilingual' : null],
      ['deskSignoffDraft', validRunId ? '/api/signoff-draft?run_id=' + encodeURIComponent(validRunId) : null],
    ]) {
      const link = byId(id);
      if (!link) continue;
      link.hidden = !href;
      if (href) link.href = href;
      else link.removeAttribute('href');
    }
    if (validRunId && state.view === 'settings' && state.settingsSection === 'gates') {
      loadGatesForRun(validRunId);
    } else if (validRunId && validRunId !== state.projectBasisRunId) {
      loadProjectBasisForRun(validRunId);
    } else if (!validRunId) {
      state.projectBasisRunId = null;
      state.projectBasisHasBasement = null;
      state.projectBasisPayload = null;
      const strip = byId('deskProjectBasisStrip');
      if (strip) strip.hidden = true;
      renderBasementBasisSync();
    } else if (state.projectBasisPayload) {
      renderProjectBasisStrip(state.projectBasisPayload);
    }
    renderSection();
    render();
  }

  async function replay(withAudit = false) {
    if (!loadResult || !state.bundle || state.pending) return;
    const detail = {checkId: state.selected, settings: workingSettings(), audit: withAudit};
    const selected = state.bundle;
    emit(withAudit ? 'tbdy:request-audit' : 'tbdy:request-calculation', detail);
    state.pending = true;
    render();
    const status = byId('deskLoadStatus');
    status.textContent = 'Verifying the saved source…';
    try {
      const next = await loadResult(structuredClone(detail));
      if (state.bundle !== selected) return;
      setData(next);
      status.textContent = 'Saved source and results verified.';
      window.engineConsole.log('info', 'REPLAY', 'Verified ' + next.sourceLabel + '.');
    } catch (error) {
      if (state.bundle !== selected) return;
      setData(null);
      status.textContent = 'Could not verify the saved source. ' + error.message;
      window.engineConsole.log('error', 'REPLAY', error.message);
    } finally {
      state.pending = false;
      render();
    }
  }

  function editCombos(add) {
    const select = byId(add ? 'deskAvailable' : 'deskAssigned');
    const selected = new Set([...select.selectedOptions].map(option => option.value));
    const previous = assigned(state.region);
    state.settings.assignments[state.scope][state.region] = add
      ? [...new Set([...previous, ...selected])].sort()
      : previous.filter(name => !selected.has(name));
    persistSettings();
    render();
  }
  function xlsx(rows) {
    // Minimal OOXML, ZIP STORE, inline strings (never formulas or executable cells).
    const sheet = rows.map((row, r) => '<row r="' + (r + 1) + '">' + row.map((cell, c) =>
      '<c r="' + String.fromCharCode(65 + c) + (r + 1) + '" t="inlineStr"><is><t xml:space="preserve">' + xml(cell) + '</t></is></c>').join('') + '</row>').join('');
    const files = [
      ['[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'],
      ['_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'],
      ['xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Check" sheetId="1" r:id="rId1"/></sheets></workbook>'],
      ['xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'],
      ['xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + sheet + '</sheetData></worksheet>']
    ];
    const encoder = new TextEncoder(), localParts = [], centralParts = [];
    let offset = 0, centralSize = 0;
    for (const [path, value] of files) {
      const name = encoder.encode(path), bytes = encoder.encode('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + value);
      let crc = 0xffffffff;
      for (const byte of bytes) {crc ^= byte; for (let j = 0; j < 8; j++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);}
      crc = (crc ^ 0xffffffff) >>> 0;
      const local = new Uint8Array(30 + name.length), a = new DataView(local.buffer);
      a.setUint32(0, 0x04034b50, true); a.setUint16(4, 20, true); a.setUint16(12, 33, true);
      a.setUint32(14, crc, true); a.setUint32(18, bytes.length, true); a.setUint32(22, bytes.length, true);
      a.setUint16(26, name.length, true); local.set(name, 30);
      const central = new Uint8Array(46 + name.length), b = new DataView(central.buffer);
      b.setUint32(0, 0x02014b50, true); b.setUint16(4, 20, true); b.setUint16(6, 20, true); b.setUint16(14, 33, true);
      b.setUint32(16, crc, true); b.setUint32(20, bytes.length, true); b.setUint32(24, bytes.length, true);
      b.setUint16(28, name.length, true); b.setUint32(42, offset, true); central.set(name, 46);
      localParts.push(local, bytes); centralParts.push(central);
      offset += local.length + bytes.length; centralSize += central.length;
    }
    const end = new Uint8Array(22), e = new DataView(end.buffer);
    e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true);
    e.setUint32(12, centralSize, true); e.setUint32(16, offset, true);
    return new Blob([...localParts, ...centralParts, end], {type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
  }
  function xml(value) {
    return String(value ?? '').replace(/[<>&"']/g, character =>
      ({'<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&apos;'}[character]));
  }

  function exportExcel() {
    if (!state.lastTable || !state.bundle) return;
    const current = check(), table = state.lastTable, bundle = state.bundle;
    const rows = [
      [current.id + ' · ' + current.title],
      ['MODEL', bundle.modelName], ['SOURCE', bundle.runId || bundle.sourceLabel],
      ['FORMAL_COMPLIANCE', 'NOT_PROVEN'], ['ENGINEERING_RELEASE', 'NOT_READY'],
      [], table.headers, ...table.rows.map(row => row.map(value => value ?? '')), [],
      ['SCOPE', table.note], ['SOURCE SHA-256', bundle.sourceSha],
      ...(bundle.resultSha ? [['RESULTS SHA-256', bundle.resultSha]] : []),
    ];
    if (table.rowDetails) {
      rows.push([], ['Governing wall design calculations'], [...table.headers.slice(0, 3), ...table.detailHeaders]);
      for (const summary of table.rows) {
        const identity = summary.slice(0, 3);
        for (const detail of table.rowDetails.get(JSON.stringify(identity)) || []) rows.push([...identity, ...detail]);
      }
    }
    const url = URL.createObjectURL(xlsx(rows));
    const link = node('a');
    link.href = url;
    link.download = 'tbdy-check-' + current.id.replace('.', '-') + '.xlsx';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    window.engineConsole.log('info', 'EXPORT', 'Saved the displayed table with source traceability.');
  }

  document.addEventListener('click', event => {
    const target = event.target.closest('button');
    if (!target) return;
    if (target.dataset.deskCheck) {
      selectCheck(target.dataset.deskCheck);
    } else if (target.dataset.settingsSection) {
      if (state.view !== 'settings' && checkGroups(check().id).length) state.region = checkGroups(check().id)[0];
      openSettings(target.dataset.settingsSection);
    } else if (target.dataset.deskAction === 'settings') {
      openSettings();
    } else if (target.dataset.deskAction === 'source') {
      openSource(check().legacy);
    } else if (target.dataset.comboRegion) {
      state.region = target.dataset.comboRegion;
      renderSettings();
    }
  });
  for (const name of ['Console', 'Section', 'Combos']) {
    byId('inspectorTab' + name).addEventListener('click', () => inspector(name));
  }
  byId('deskQuickResult').addEventListener('click', () => replay());
  byId('deskStrengthSource').addEventListener('change', event => {
    state.settings.columnStrength.source = event.target.value;
    render();
    persistSettings();
  });
  byId('deskStrengthDefaults').addEventListener('change', event => {
    state.settings.columnStrength.defaults = [...event.target.selectedOptions].map(option => option.value);
    render();
    persistSettings();
  });
  byId('deskResetStrength').addEventListener('click', () => {
    state.settings.columnStrength.source = 'ASSIGNED_DESIGN';
    state.settings.columnStrength.defaults = null;
    render();
    persistSettings();
  });
  byId('deskForceColumn').addEventListener('change', event => {
    state.forceColumn = event.target.value;
    renderNativeForces();
  });
  byId('deskPmmMember').addEventListener('change', event => {
    state.pmmMember = event.target.value;
    state.pmmChoice = state.pmmMember && state.bundle?.modelKey
      ? {modelKey: state.bundle.modelKey, memberId: state.pmmMember} : null;
    renderResult();
  });
  byId('deskForceCombination').addEventListener('change', event => {
    state.forceCombination = event.target.value;
    renderNativeForces();
  });
  byId('deskF04Check').addEventListener('click', () => replay(true));
  byId('deskGeneralCheck').addEventListener('click', () => {
    emit('tbdy:request-model-audit', {checks: [...checks.keys()].filter(id => id.startsWith('1.'))});
    replay(true);
  });
  byId('deskExcel').addEventListener('click', exportExcel);
  byId('deskAddCombo').addEventListener('click', () => editCombos(true));
  byId('deskRemoveCombo').addEventListener('click', () => editCombos(false));
  byId('deskResetRegion').addEventListener('click', () => {
    delete state.settings.assignments[state.scope][state.region];
    render();
    persistSettings();
  });
  byId('deskAvailable').addEventListener('change', refreshComboButtons);
  byId('deskAssigned').addEventListener('change', refreshComboButtons);
  byId('deskComboScope').addEventListener('change', event => {
    state.scope = event.target.value;
    renderSettings();
    renderCombos();
  });
  byId('deskBasement').addEventListener('change', event => {
    state.settings.basement = event.target.checked;
    if (!state.settings.basement) state.scope = 'upper';
    persistSettings();
    renderSettings();
    renderCombos();
    renderBasementBasisSync();
  });
  byId('deskBasementLevel').addEventListener('change', event => {
    const value = event.target.valueAsNumber;
    if (Number.isFinite(value)) {
      state.settings.level = value;
      persistSettings();
    } else {
      event.target.value = state.settings.level;
    }
  });

  for (const [id, setter] of [
    ['deskBeamTopContDia', el => { state.settings.beamSelection.top_continuous.diameter_mm = Number(el.value); }],
    ['deskBeamTopContCount', el => { const v = Math.max(2, Math.round(el.valueAsNumber || 2)); el.value = v; state.settings.beamSelection.top_continuous.count = v; }],
    ['deskBeamBotContDia', el => { state.settings.beamSelection.bottom_continuous.diameter_mm = Number(el.value); }],
    ['deskBeamBotContCount', el => { const v = Math.max(2, Math.round(el.valueAsNumber || 2)); el.value = v; state.settings.beamSelection.bottom_continuous.count = v; }],
    ['deskBeamConfDia', el => { state.settings.beamSelection.stirrup_confinement.diameter_mm = Number(el.value); }],
    ['deskBeamConfSpacing', el => { if (el.valueAsNumber > 0) state.settings.beamSelection.stirrup_confinement.spacing_mm = el.valueAsNumber; else el.value = state.settings.beamSelection.stirrup_confinement.spacing_mm; }],
    ['deskBeamConfLegs', el => { state.settings.beamSelection.stirrup_confinement.legs = Number(el.value); }],
    ['deskBeamSpanDia', el => { state.settings.beamSelection.stirrup_span.diameter_mm = Number(el.value); }],
    ['deskBeamSpanSpacing', el => { if (el.valueAsNumber > 0) state.settings.beamSelection.stirrup_span.spacing_mm = el.valueAsNumber; else el.value = state.settings.beamSelection.stirrup_span.spacing_mm; }],
    ['deskBeamSpanLegs', el => { state.settings.beamSelection.stirrup_span.legs = Number(el.value); }],
    ['deskBeamStrictOver', el => { state.settings.beamSelection.strictly_exceed_required = el.checked; }],
    ['deskColConfSpacing', el => { if (el.valueAsNumber > 0) state.settings.columnSelection.stirrup_confinement_spacing_mm = el.valueAsNumber; else el.value = state.settings.columnSelection.stirrup_confinement_spacing_mm; }],
    ['deskColSpanSpacing', el => { if (el.valueAsNumber > 0) state.settings.columnSelection.stirrup_span_spacing_mm = el.valueAsNumber; else el.value = state.settings.columnSelection.stirrup_span_spacing_mm; }],
  ]) {
    const node = byId(id);
    if (!node) continue;
    node.addEventListener('change', event => {
      setter(event.target);
      persistSettings();
      render();
    });
  }
  byId('deskTightenStirrups')?.addEventListener('click', () => {
    state.settings.beamSelection.stirrup_confinement = {diameter_mm: 10, spacing_mm: 90, legs: 4};
    state.settings.beamSelection.stirrup_span = {diameter_mm: 10, spacing_mm: 150, legs: 2};
    state.settings.columnSelection.stirrup_confinement_spacing_mm = 90;
    byId('deskRebarStatus').textContent = 'Applied TBDY stirrup tightening preset (beams Φ10/90 · 4 legs, columns 90 mm). Click "Apply to selected run" to recalculate.';
    persistSettings();
    render();
  });
  byId('deskResetRebar').addEventListener('click', () => {
    state.settings.beamSelection = defaultBeamSelection();
    state.settings.columnSelection = defaultColumnSelection();
    byId('deskRebarStatus').textContent = 'Reset beam and column rebar settings to defaults.';
    persistSettings();
    render();
  });
  function runSelection(wholeBuilding, allWalls = false) {
    const working = workingSettings();
    const storeys = byId('deskBuildingHingeStoreys').value.trim();
    emit('tbdy:apply-rebar-selection', {
      runId: state.bundle?.runId ?? null,
      beamSelection: working.beamSelection,
      columnSelection: working.columnSelection,
      wholeBuilding,
      allWalls,
      wallHingeStoreys: wholeBuilding && storeys ? storeys.split(',').map(name => name.trim()) : undefined,
    });
  }
  byId('deskApplyRebar').addEventListener('click', () => runSelection(false));
  byId('deskRunBuilding').addEventListener('click', () => runSelection(true));
  byId('deskRunWalls').addEventListener('click', () => runSelection(true, true));

  function renderPreflightPanel(audit) {
    const statusEl = byId('deskPreflightStatus');
    const decisionEl = byId('deskPreflightDecision');
    const host = byId('deskPreflightTable');
    if (!statusEl || !host) return;
    if (!audit || !Array.isArray(audit.diagnostic_panel)) {
      statusEl.textContent = 'Pre-flight diagnostic panel unavailable for this run.';
      if (decisionEl) decisionEl.textContent = '';
      host.replaceChildren();
      return;
    }
    const counts = Object.entries(audit.status_counts || {}).sort().map(([k, v]) => k + ': ' + v).join(' · ');
    if (decisionEl) decisionEl.textContent = String(audit.gate_decision || '');
    statusEl.textContent = (audit.profile_id || '—') + ' (' + (audit.mode || '—') + ') · ' + (counts || '—') + ' · Formal compliance: NOT_PROVEN';
    const headers = ['Biomarker', 'TBDY Clause', 'Measured Value', 'Reference Range', 'Status', 'Remediation / Notes'];
    const rows = audit.diagnostic_panel.map(item => [
      item.biomarker || item.check_id || '',
      item.tbdy_clause || 'TBDY 2018',
      item.measured_value || '—',
      item.reference_range || '—',
      item.status || 'HOLD',
      item.remediation_hint || (Array.isArray(item.reasons) ? item.reasons.join(', ') : '') || '—',
    ]);
    drawTable(host, {headers, rows});
  }

  function renderReleaseGatePanel(gate) {
    const statusEl = byId('deskReleaseGateStatus');
    const host = byId('deskReleaseGateTable');
    if (!statusEl || !host) return;
    if (!gate || !Array.isArray(gate.gates)) {
      statusEl.textContent = 'Release gate result unavailable for this run.';
      host.replaceChildren();
      return;
    }
    const sp = gate.spectral_demand_policy_summary;
    const spNote = sp ? ' · Spectral bound review items: ' + String(sp.total_bound_review_items ?? 0) : '';
    statusEl.textContent = 'Decision: ' + String(gate.decision || 'NOT_READY') +
      ' · Passed: ' + String((gate.passed_gates || []).length) +
      ' · Held: ' + String((gate.held_gates || []).length) +
      ' · Failed: ' + String((gate.failed_gates || []).length) + spNote;
    const headers = ['Gate', 'Title', 'Status', 'Reasons'];
    const rows = gate.gates.map(g => [
      g.id || '',
      g.title || '',
      g.status || 'HOLD',
      Array.isArray(g.reasons) && g.reasons.length ? g.reasons.join(', ') : '—',
    ]);
    drawTable(host, {headers, rows});
  }

  function renderClosurePanel(payload) {
    const statusEl = byId('deskClosureStatus');
    const host = byId('deskClosureTable');
    if (!statusEl || !host) return;
    if (!payload || typeof payload !== 'object') {
      statusEl.textContent = 'Closure status unavailable for this run.';
      host.replaceChildren();
      return;
    }
    const wc = payload.walls_closure || {};
    const fc = payload.foundations_closure || {};
    const bc = fc.punching_branch_counts || {};
    const fcont = fc.foundation_continuation || {};
    const basis = wc.capacity_shear_basis_audit || {};
    const sw = basis.strong_wall_summary || {};
    statusEl.textContent = 'Gate decision: ' + String(payload.gate_decision || 'NOT_READY') +
      ' · Open hold reasons: ' + String(payload.total_hold_reasons ?? 0) +
      ' · Fail reasons: ' + String(payload.total_fail_reasons ?? 0) +
      ' · Formal compliance: NOT_PROVEN';
    const holdsSummary = Object.entries(payload.open_holds_by_gate || {})
      .filter(([, arr]) => Array.isArray(arr) && arr.length)
      .map(([k, arr]) => k + ': ' + arr.join(', '))
      .join(' | ');
    const rows = [
      ['Gate Decision / Holds', String(payload.gate_decision || 'NOT_READY'), 'Held: ' + String((payload.held_gates || []).length) + ' · Failed: ' + String((payload.failed_gates || []).length)],
      ['Walls (Capacity Shear / βv)', String(wc.satisfied_capacity_shear ?? 0) + ' / ' + String(wc.evaluated_capacity_shear ?? 0), 'βv: ' + (Array.isArray(basis.beta_v_values) && basis.beta_v_values.length ? basis.beta_v_values.join(', ') : '—')],
      ['Compound Piers (L/U/T)', String(wc.compound_pier_hold_count ?? 0) + ' held', (wc.compound_pier_hold_count ?? 0) > 0 ? 'UNSUPPORTED_COMPOUND_PIER_GEOMETRY' : 'None detected'],
      ['Strong-Wall Connections', String(sw.satisfied ?? 0) + ' / ' + String(sw.expected ?? 0), 'Held: ' + String(sw.held ?? 0)],
      ['Mat Contact & Bearing', String(fc.contact_status || '—'), 'Bearing: ' + String(fc.bearing_status || '—')],
      ['Mat Punching (Int/Edge/Corner)', String(fc.punching_status || '—'), 'Int ' + String(bc.INTERIOR ?? 0) + ' / Edge ' + String(bc.EDGE ?? 0) + ' / Corner ' + String(bc.CORNER ?? 0) + ' · Seismic: ' + String(fc.seismic_punching_status || '—')],
      ['Mat Flexure (Wood–Armer As)', String(fc.flexure_status || '—'), 'Exceedances: ' + String(fc.flexure_exceedance_count ?? 0)],
      ['Foundation Continuation (§7.3.4.1)', String(fcont.sufficient_columns ?? 0) + ' / ' + String(fcont.evaluated_columns ?? 0), 'Failed: ' + String(fcont.failed_columns ?? 0)],
      ['Open Gate Hold Reasons', holdsSummary || 'None', 'engineering_release: NOT_READY'],
    ];
    drawTable(host, {headers: ['Domain', 'Status / Count', 'Details'], rows});
  }

  function buildProjectBasisStripModel(payload) {
    const vb = payload && payload.verified_basis && typeof payload.verified_basis === 'object'
      ? payload.verified_basis : null;
    const verified = Boolean(
      vb && vb.basis_status === 'ENGINEER_VERIFIED_INPUT' &&
      typeof vb.result_sha256 === 'string' && vb.result_sha256.trim().length > 0
    );
    const pp = (vb && vb.project_parameters && typeof vb.project_parameters === 'object')
      ? vb.project_parameters : {};
    const derived = (vb && vb.derived && typeof vb.derived === 'object')
      ? vb.derived : {};
    const fields = (payload && payload.hints && payload.hints.fields && typeof payload.hints.fields === 'object')
      ? payload.hints.fields : {};
    const pick = (hintKey, ppKey, derivedKey) => {
      if (ppKey && pp[ppKey] !== undefined && pp[ppKey] !== null && pp[ppKey] !== '') return pp[ppKey];
      if (derivedKey && derived[derivedKey] !== undefined && derived[derivedKey] !== null && derived[derivedKey] !== '') {
        return derived[derivedKey];
      }
      const hint = fields[hintKey];
      if (hint && hint.value !== undefined && hint.value !== null && hint.value !== '') return hint.value;
      return null;
    };
    const toFiniteNum = v => {
      if (v === null || v === undefined || v === '' || typeof v === 'boolean') return null;
      const n = Number(v);
      return Number.isFinite(n) ? n : null;
    };
    const fmtTrim = n => Number.isInteger(n) ? String(n) : String(Number(n.toFixed(2)));
    const cleanStr = v => (v === null || v === undefined) ? '' : String(v).trim();
    const toTriBool = v => {
      if (v === true || v === false) return v;
      if (v === 'true') return true;
      if (v === 'false') return false;
      return null;
    };

    const rx = toFiniteNum(pick('rx', 'R_X'));
    const ry = toFiniteNum(pick('ry', 'R_Y'));
    const iVal = toFiniteNum(pick('i_factor', 'I', 'i_factor'));
    const bksVal = toFiniteNum(pick('bks', 'BKS'));
    const dx = toFiniteNum(pick('dx', 'D_X'));
    const dy = toFiniteNum(pick('dy', 'D_Y'));
    const nVal = toFiniteNum(pick('n_live', 'n_live', 'n_live'));
    const occ = cleanStr(pick('occupancy_class', 'occupancy_class'));
    const soil = cleanStr(pick('soil_class', 'site_class'));
    const ddLevel = cleanStr(pp.DD || pp.dd_level || (fields.dd_level && fields.dd_level.value));
    const basementDeclared = toTriBool(pick('has_rigid_basement', 'has_rigid_basement'));
    const lam = toFiniteNum(pick('lambda_drift', 'lambda_drift'));
    const qAllow = toFiniteNum(pick('bearing_limit_kpa', 'bearing_limit_kpa'));

    const holdItem = (key, label) => ({key, label, value: 'HOLD', held: true});
    const items = [
      rx !== null && ry !== null
        ? {key: 'r', label: 'R', value: fmtTrim(rx) + ' / ' + fmtTrim(ry), held: false}
        : holdItem('r', 'R'),
      iVal !== null && bksVal !== null
        ? {key: 'i_bks', label: 'I / BKS', value: 'I=' + iVal.toFixed(2) + ' (BKS ' + Math.round(bksVal) + ')', held: false}
        : holdItem('i_bks', 'I / BKS'),
      dx !== null && dy !== null
        ? {key: 'd', label: 'D', value: fmtTrim(dx) + ' / ' + fmtTrim(dy), held: false}
        : holdItem('d', 'D'),
      nVal !== null
        ? {key: 'n', label: 'n', value: 'n=' + nVal.toFixed(2) + (occ ? ' (' + occ + ')' : ''), held: false}
        : holdItem('n', 'n'),
      (ddLevel && soil)
        ? {key: 'dd_soil', label: 'DD / Soil', value: ddLevel + ' · ' + soil, held: false}
        : ddLevel
          ? {key: 'dd_soil', label: 'DD / Soil', value: ddLevel + ' · HOLD', held: true}
          : soil
            ? {key: 'dd_soil', label: 'DD / Soil', value: 'HOLD · ' + soil, held: true}
            : holdItem('dd_soil', 'DD / Soil'),
      basementDeclared !== null
        ? {key: 'basement', label: 'Basement', value: basementDeclared ? 'Rigid: Yes' : 'Rigid: No', held: false}
        : holdItem('basement', 'Basement'),
      lam !== null
        ? {key: 'lambda', label: 'λ (DD-3/DD-2)', value: lam.toFixed(4), held: false}
        : holdItem('lambda', 'λ (DD-3/DD-2)'),
      qAllow !== null
        ? {key: 'q_allow', label: 'q_allow', value: fmtTrim(qAllow) + ' kPa', held: false}
        : holdItem('q_allow', 'q_allow'),
    ];
    return {
      verified,
      statusText: verified ? 'ENGINEER_VERIFIED_INPUT' : 'UNVERIFIED / HOLD',
      verifiedBy: verified && vb.verified_by ? String(vb.verified_by).trim() : '',
      items,
      basementDeclared,
    };
  }

  function describeBasementSync(browserHasBasement, basisHasRigidBasement) {
    if (basisHasRigidBasement === null || basisHasRigidBasement === undefined) {
      return {status: 'hold', text: 'Project Basis: Rigid basement UNDECLARED (HOLD)', mismatch: false};
    }
    if (Boolean(browserHasBasement) === basisHasRigidBasement) {
      return {
        status: 'ok',
        text: basisHasRigidBasement
          ? 'Synced with Project Basis (Rigid basement: Yes)'
          : 'Synced with Project Basis (Rigid basement: No)',
        mismatch: false,
      };
    }
    return {
      status: 'warn',
      text: 'MISMATCH with Project Basis (sealed Rigid basement=' +
        (basisHasRigidBasement ? 'Yes' : 'No') +
        '; update combination toggle or Project Basis)',
      mismatch: true,
    };
  }

  function renderBasementBasisSync() {
    const el = byId('deskBasementBasisSync');
    if (!el) return;
    const sync = describeBasementSync(Boolean(state.settings.basement), state.projectBasisHasBasement);
    el.textContent = sync.text;
    el.classList.toggle('is-ok', sync.status === 'ok');
    el.classList.toggle('is-hold', sync.status === 'hold');
    el.classList.toggle('is-warn', sync.status === 'warn');
    el.classList.toggle('error', sync.mismatch);
    el.setAttribute('data-sync-status', sync.status);
  }

  function renderProjectBasisStrip(payload) {
    const model = buildProjectBasisStripModel(payload);
    state.projectBasisHasBasement = model.basementDeclared;
    state.projectBasisPayload = payload || null;
    const strip = byId('deskProjectBasisStrip');
    const statusEl = byId('deskBasisStripStatus');
    const itemsEl = byId('deskBasisStripItems');
    if (strip) strip.hidden = !state.bundle?.runId;
    if (statusEl) {
      statusEl.textContent = model.statusText;
      statusEl.classList.toggle('success', model.verified);
      statusEl.classList.toggle('warning', !model.verified);
      if (model.verifiedBy) statusEl.setAttribute('title', 'Verified by ' + model.verifiedBy);
      else if (typeof statusEl.removeAttribute === 'function') statusEl.removeAttribute('title');
    }
    if (itemsEl) {
      itemsEl.replaceChildren(...model.items.map(item => {
        const chip = node('span', undefined, 'desk-basis-chip' + (item.held ? ' is-hold' : ''));
        chip.dataset.basisKey = item.key;
        chip.append(node('strong', item.label), node('span', item.value));
        return chip;
      }));
    }
    renderBasementBasisSync();
    return model;
  }

  function renderProjectBasisPanel(payload) {
    renderProjectBasisStrip(payload);
    const statusEl = byId('deskProjectBasisStatus');
    const host = byId('deskProjectBasisHints');
    if (!statusEl || !host) return;
    const hints = (payload && payload.hints) || {};
    const fields = hints.fields || {};
    const vb = payload && payload.verified_basis;
    const setVal = (id, v) => {
      const el = byId(id);
      if (!el || v === undefined || v === null || v === '') return;
      if (el.type === 'checkbox') el.checked = Boolean(v);
      else el.value = String(v);
    };
    const pick = (key, ppKey) => {
      if (vb && vb.project_parameters && vb.project_parameters[ppKey] !== undefined) return vb.project_parameters[ppKey];
      return fields[key] ? fields[key].value : null;
    };
    setVal('pbSs', pick('ss', 'Ss'));
    setVal('pbS1', pick('s1', 'S1'));
    setVal('pbSds', pick('sds', 'SDS'));
    setVal('pbSd1', pick('sd1', 'SD1'));
    setVal('pbTlS', pick('tl_s', 'TL'));
    setVal('pbSoil', pick('soil_class', 'site_class'));
    const ddEl = byId('pbDdLevel');
    if (ddEl) {
      const pp = (vb && vb.project_parameters) || {};
      ddEl.value = String(pp.DD || pp.dd_level || (fields.dd_level && fields.dd_level.value) || '');
    }
    setVal('pbBks', pick('bks', 'BKS'));
    setVal('pbOcc', pick('occupancy_class', 'occupancy_class'));
    setVal('pbHn', pick('hn_m', 'H_N'));
    setVal('pbRx', pick('rx', 'R_X'));
    setVal('pbRy', pick('ry', 'R_Y'));
    setVal('pbDx', pick('dx', 'D_X'));
    setVal('pbDy', pick('dy', 'D_Y'));
    setVal('pbLambda', pick('lambda_drift', 'lambda_drift'));
    setVal('pbDriftClass', pick('drift_limit_class', 'drift_limit_class') || '0.008');
    setVal('pbFlexCert', pick('flexible_infill_certified', 'flexible_infill_certified'));
    setVal('pbBearingKpa', pick('bearing_limit_kpa', 'bearing_limit_kpa'));
    const hb = pick('has_rigid_basement', 'has_rigid_basement');
    if (hb === true || hb === false) setVal('pbHasBasement', String(hb));
    const hc = pick('has_coupling_beams', 'has_coupling_beams');
    if (hc === true || hc === false) setVal('pbHasCoupling', String(hc));
    setVal('pbA2A3Reviewed', pick('a2_a3_reviewed', 'a2_a3_reviewed'));
    setVal('pbA2Present', pick('a2_present', 'a2_present'));
    setVal('pbA3Present', pick('a3_present', 'a3_present'));
    if (vb && vb.verified_by) setVal('pbVerifiedBy', vb.verified_by);
    const lprVal = vb && vb.project_parameters && vb.project_parameters.load_pattern_roles;
    if (lprVal && typeof lprVal === 'object') setVal('pbLoadRoles', JSON.stringify(lprVal));
    if (vb && vb.derived) {
      statusEl.textContent = 'Doğrulandı & Mühürlendi: ' + String(vb.verified_by || '') +
        ' · I=' + String(vb.derived.i_factor ?? '—') +
        ' · DTS=' + String(vb.derived.dts ?? '—') +
        ' · BYS=' + String(vb.derived.bys ?? '—') +
        ' · SHA=' + String(vb.result_sha256 || '').slice(0, 12) + '…';
    } else {
      const miss = Array.isArray(hints.missing_required_fields) ? hints.missing_required_fields.length : 0;
      statusEl.textContent = 'Spektrum: ' + String(hints.spectrum_source || 'UNKNOWN') +
        ' · Eksik zorunlu alan: ' + String(miss) +
        ' · Tahminler doğrulanmamıştır (onaylayın).';
    }
    const rows = Object.entries(fields).map(([k, f]) => [
      k,
      f && f.value !== null && f.value !== undefined && f.value !== '' ? String(f.value) : '—',
      String((f && f.provenance) || '—'),
      vb && vb.basis_status === 'ENGINEER_VERIFIED_INPUT' ? 'VERIFIED' : 'UNVERIFIED',
    ]);
    drawTable(host, {headers: ['Parametre', 'Değer', 'Kaynak', 'Durum'], rows});
  }

  async function saveProjectBasis() {
    const statusEl = byId('deskProjectBasisStatus');
    const body = {
      run_id: (state.bundle && state.bundle.runId) || '',
      ss: byId('pbSs')?.value || null,
      s1: byId('pbS1')?.value || null,
      sds: byId('pbSds')?.value || null,
      sd1: byId('pbSd1')?.value || null,
      tl_s: byId('pbTlS')?.value || null,
      soil_class: byId('pbSoil')?.value || '',
      dd_level: byId('pbDdLevel')?.value || null,
      bks: byId('pbBks')?.value || null,
      occupancy_class: byId('pbOcc')?.value || '',
      hn_m: byId('pbHn')?.value || null,
      rx: byId('pbRx')?.value || null,
      ry: byId('pbRy')?.value || null,
      dx: byId('pbDx')?.value || null,
      dy: byId('pbDy')?.value || null,
      lambda_drift: byId('pbLambda')?.value || null,
      drift_limit_class: byId('pbDriftClass')?.value || '0.008',
      flexible_infill_certified: Boolean(byId('pbFlexCert')?.checked),
      bearing_limit_kpa: byId('pbBearingKpa')?.value || null,
      has_rigid_basement: byId('pbHasBasement')?.value === '' ? null : byId('pbHasBasement')?.value,
      has_coupling_beams: byId('pbHasCoupling')?.value === '' ? null : byId('pbHasCoupling')?.value,
      a2_a3_reviewed: Boolean(byId('pbA2A3Reviewed')?.checked) ? true : null,
      a2_present: Boolean(byId('pbA2Present')?.checked) ? true : null,
      a3_present: Boolean(byId('pbA3Present')?.checked) ? true : null,
      verified_by: byId('pbVerifiedBy')?.value || '',
    };
    const rawRoles = (byId('pbLoadRoles')?.value || '').trim();
    if (rawRoles) {
      try {
        body.load_pattern_roles = JSON.parse(rawRoles);
      } catch (_err) {
        if (statusEl) statusEl.textContent = 'Doğrulama reddedildi: Yük pattern rolleri geçerli JSON nesnesi olmalıdır.';
        return;
      }
    }
    try {
      const res = await fetch('/api/project-basis', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) {
        if (statusEl) statusEl.textContent = 'Doğrulama reddedildi: ' + String(data.error || ('HTTP ' + res.status));
        return;
      }
      state.projectBasisRunId = (state.bundle && state.bundle.runId) || state.projectBasisRunId;
      renderProjectBasisPanel({hints: {fields: {}}, verified_basis: data});
      if (state.bundle?.runId) loadRemediationPlanForRun(state.bundle.runId);
    } catch (err) {
      if (statusEl) statusEl.textContent = 'Kaydetme hatası: ' + err.message;
    }
  }

  async function loadProjectBasisForRun(runId) {
    if (!runId || typeof fetch !== 'function') return;
    try {
      const pbRes = await fetch('/api/project-basis?run_id=' + encodeURIComponent(runId), {cache: 'no-store'});
      if (!pbRes.ok || state.bundle?.runId !== runId) return;
      const pbData = await pbRes.json();
      if (state.bundle?.runId !== runId) return;
      state.projectBasisRunId = runId;
      renderProjectBasisPanel(pbData);
    } catch (_err) {
      // Keep existing basis state on transient fetch errors.
    }
  }

  async function loadGatesForRun(runId) {
    if (!runId || typeof fetch !== 'function') return;
    const pfStatus = byId('deskPreflightStatus');
    const rgStatus = byId('deskReleaseGateStatus');
    const clStatus = byId('deskClosureStatus');
    if (pfStatus) pfStatus.textContent = 'Loading Blood Panel…';
    if (rgStatus) rgStatus.textContent = 'Evaluating G1–G7 release gates…';
    if (clStatus) clStatus.textContent = 'Loading closure status…';
    const q = encodeURIComponent(runId);
    try {
      const pfRes = await fetch('/api/preflight-audit?run_id=' + q, {cache: 'no-store'});
      if (pfRes.ok) renderPreflightPanel(await pfRes.json());
      else if (pfStatus) pfStatus.textContent = 'Pre-flight audit unavailable (HTTP ' + pfRes.status + ').';
    } catch (err) {
      if (pfStatus) pfStatus.textContent = 'Could not load pre-flight audit: ' + err.message;
    }
    try {
      const rgRes = await fetch('/api/release-gate?run_id=' + q, {cache: 'no-store'});
      if (rgRes.ok) renderReleaseGatePanel(await rgRes.json());
      else if (rgStatus) rgStatus.textContent = 'Release gate unavailable (HTTP ' + rgRes.status + ').';
    } catch (err) {
      if (rgStatus) rgStatus.textContent = 'Could not load release gate: ' + err.message;
    }
    try {
      const clRes = await fetch('/api/closure-status?run_id=' + q, {cache: 'no-store'});
      if (clRes.ok) renderClosurePanel(await clRes.json());
      else if (clStatus) clStatus.textContent = 'Closure status unavailable (HTTP ' + clRes.status + ').';
    } catch (err) {
      if (clStatus) clStatus.textContent = 'Could not load closure status: ' + err.message;
    }
    try {
      const pbRes = await fetch('/api/project-basis?run_id=' + q, {cache: 'no-store'});
      if (pbRes.ok) {
        const pbData = await pbRes.json();
        if (state.bundle?.runId === runId) {
          state.projectBasisRunId = runId;
          renderProjectBasisPanel(pbData);
        }
      }
    } catch (_err) {
      // Keep existing form state on transient fetch errors.
    }
    await loadRemediationPlanForRun(runId);
  }

  function renderRemediationPlan(plan) {
    const statusEl = byId('deskRemediationStatus');
    const basisEl = byId('deskRemBasisSummary');
    const mvpHost = byId('deskRemMvpList');
    const p2Host = byId('deskRemPhase2Table');
    const unchHost = byId('deskRemUnchangedBox');
    if (!statusEl || !mvpHost || !p2Host || !unchHost) return;
    state.remediationPlan = plan;
    const gate = (plan && plan.preflight_gate_before) || {};
    statusEl.textContent = 'G1 before: ' + String(gate.gate_decision || 'UNAVAILABLE') +
      ' · ' + String(plan.g1_expectation_note || '') +
      ' · Policy: ' + String(plan.original_edb_policy || 'READ_ONLY_SAVE_AS_COPY_ONLY');
    if (basisEl) {
      const bc = (plan && plan.basis_confirmation) || {};
      const pend = Array.isArray(bc.pending_confirmations) ? bc.pending_confirmations.length : 0;
      basisEl.textContent = 'Basis: ' + String(bc.basis_status || 'UNVERIFIED') +
        ' · DD=' + String(bc.dd_level || 'HOLD_DD_UNDECLARED') +
        ' · n=' + String(bc.n_live ?? '—') +
        ' · TL=' + String(bc.tl_s ?? '—') +
        ' · Pending confirmations: ' + String(pend);
    }
    mvpHost.innerHTML = '';
    const actions = Array.isArray(plan && plan.mvp_actions) ? plan.mvp_actions : [];
    const table = document.createElement('table');
    table.className = 'desk-table';
    table.innerHTML = '<thead><tr><th>Select</th><th>Action</th><th>Targets</th><th>API / Effect</th><th>Safety</th></tr></thead>';
    const tbody = document.createElement('tbody');
    actions.forEach((act) => {
      const tr = document.createElement('tr');
      const tdChk = document.createElement('td');
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.className = 'desk-rem-action-cb';
      cb.dataset.actionId = String(act.id || '');
      cb.checked = Boolean(act.default_selected);
      cb.disabled = !act.eligible;
      tdChk.appendChild(cb);
      tr.appendChild(tdChk);
      [
        String(act.title || act.id || ''),
        String(act.target_count ?? 0),
        String(act.expected_effect || '') + ' [' + String(act.target_api || '') + ']',
        String(act.safety_note || ''),
      ].forEach((txt) => {
        const td = document.createElement('td');
        td.textContent = txt;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    mvpHost.appendChild(table);

    const p2 = Array.isArray(plan && plan.phase2_engineer_decisions) ? plan.phase2_engineer_decisions : [];
    p2Host.innerHTML = '';
    if (p2.length) {
      const p2Table = document.createElement('table');
      p2Table.className = 'desk-table';
      p2Table.innerHTML = '<thead><tr><th>Select</th><th>Decision ID</th><th>Ready</th><th>Missing Prerequisites</th><th>Why Engineer Decision Is Required</th></tr></thead>';
      const p2Body = document.createElement('tbody');
      p2.forEach((d) => {
        const tr = document.createElement('tr');
        const tdChk = document.createElement('td');
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'desk-rem-p2-cb';
        cb.dataset.actionId = String(d.id || '');
        cb.checked = false;
        cb.disabled = !d.ready_for_apply;
        tdChk.appendChild(cb);
        tr.appendChild(tdChk);
        const miss = Array.isArray(d.missing_prerequisites) && d.missing_prerequisites.length ? d.missing_prerequisites.join(', ') : '—';
        [String(d.id || ''), d.ready_for_apply ? 'READY' : 'BLOCKED', miss, String(d.why_not_auto || '')].forEach((txt) => {
          const td = document.createElement('td');
          td.textContent = txt;
          tr.appendChild(td);
        });
        p2Body.appendChild(tr);
      });
      p2Table.appendChild(p2Body);
      p2Host.appendChild(p2Table);
      const wDecision = p2.find((d) => d && d.id === 'wght_mass_source_alignment');
      const dirEl = byId('deskRemMassDir');
      if (wDecision && wDecision.recommended_direction && dirEl) {
        dirEl.value = String(wDecision.recommended_direction);
      }
    } else {
      p2Host.textContent = 'No Phase 2 engineer decisions flagged for this run.';
    }

    const unch = (plan && plan.unchanged_physical_failures) || {};
    const uItems = Array.isArray(unch.items) ? unch.items : [];
    if (uItems.length) {
      drawTable(unchHost, {
        headers: ['Control', 'Status', 'Exceedances', 'Holds', 'Note'],
        rows: uItems.map((u) => [
          String(u.control_id || ''),
          String(u.status || ''),
          String(u.exceedances ?? '—'),
          String(u.holds ?? '—'),
          String(u.note || ''),
        ]),
      });
    } else {
      unchHost.textContent = String(unch.disclaimer || 'Physical failures are never closed by model remediation.');
    }
  }

  async function loadRemediationPlanForRun(runId) {
    if (!runId || typeof fetch !== 'function') return;
    const statusEl = byId('deskRemediationStatus');
    try {
      const res = await fetch('/api/remediation-plan?run_id=' + encodeURIComponent(runId), {cache: 'no-store'});
      if (!res.ok) {
        if (statusEl) statusEl.textContent = 'Remediation plan unavailable (HTTP ' + res.status + ').';
        return;
      }
      const plan = await res.json();
      if (state.bundle?.runId === runId) renderRemediationPlan(plan);
    } catch (err) {
      if (statusEl) statusEl.textContent = 'Could not load remediation plan: ' + err.message;
    }
  }

  async function applyRemediationCopy() {
    const jobEl = byId('deskRemJobStatus');
    const plan = state.remediationPlan;
    const saveAs = (byId('deskRemSaveAs')?.value || '').trim();
    const restoreOrig = Boolean(byId('deskRemRestoreOrig')?.checked ?? true);
    const checked = Array.from(document.querySelectorAll('.desk-rem-action-cb'))
      .filter((el) => el.checked && !el.disabled)
      .map((el) => el.dataset.actionId)
      .filter(Boolean);
    if (!saveAs) {
      if (jobEl) jobEl.textContent = 'Rejected: enter a new Save-As .EDB copy path first (original .EDB is never modified).';
      return;
    }
    if (!checked.length) {
      if (jobEl) jobEl.textContent = 'Rejected: select at least one eligible Phase 1 MVP action.';
      return;
    }
    const actionTargets = {};
    if (plan && Array.isArray(plan.mvp_actions)) {
      plan.mvp_actions.forEach((a) => {
        if (a && a.id) actionTargets[a.id] = a.targets || [];
      });
    }
    try {
      const res = await fetch('/api/remediation-apply', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          run_id: (state.bundle && state.bundle.runId) || '',
          save_as: saveAs,
          selected_actions: checked,
          action_targets: actionTargets,
          run_analysis: false,
          restore_original_open: restoreOrig,
          plan_sha256: plan && plan.result_sha256 ? plan.result_sha256 : null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        if (jobEl) jobEl.textContent = 'Apply rejected (HTTP ' + res.status + '): ' + String(data.reason || data.error || '');
        return;
      }
      if (jobEl) jobEl.textContent = 'Job ' + String(data.job_id || '') + ' RUNNING on Save-As copy…';
      const pollJob = async (jobId) => {
        const jr = await fetch('/api/remediation-job?job_id=' + encodeURIComponent(jobId), {cache: 'no-store'});
        if (!jr.ok) return;
        const jdata = await jr.json();
        if (jdata.status === 'RUNNING') {
          setTimeout(() => { pollJob(jobId); }, 1000);
          return;
        }
        if (jdata.status === 'COMPLETED' && jdata.receipt) {
          const r = jdata.receipt;
          if (jobEl) {
            jobEl.textContent = 'COMPLETED (' + String(jdata.job_id) + '): ' + String(r.status || '') +
              ' · Copy SHA=' + String(r.copy_edb_sha256 || '').slice(0, 12) + '…' +
              ' · Original restored=' + String(Boolean(r.original_model_restored)) +
              ' · NOT_PROVEN / NOT_READY';
          }
        } else if (jobEl) {
          jobEl.textContent = 'FAILED (' + String(jdata.job_id || '') + '): ' + String(jdata.error || 'UNKNOWN_ERROR');
        }
      };
      if (data.job_id) setTimeout(() => { pollJob(data.job_id); }, 400);
    } catch (err) {
      if (jobEl) jobEl.textContent = 'Apply request error: ' + err.message;
    }
  }

  byId('deskRefreshRemediation')?.addEventListener('click', () => {
    if (state.bundle?.runId) loadRemediationPlanForRun(state.bundle.runId);
  });
  byId('deskApplyRemediation')?.addEventListener('click', applyRemediationCopy);

  async function applyPhase2RemediationCopy() {
    const jobEl = byId('deskRemJobStatus');
    const plan = state.remediationPlan;
    const saveAs = (byId('deskRemSaveAs')?.value || '').trim();
    const restoreOrig = Boolean(byId('deskRemRestoreOrig')?.checked ?? true);
    const runAnalysis = Boolean(byId('deskRemRunAnalysis')?.checked ?? true);
    const massDir = byId('deskRemMassDir')?.value || 'align_wght_to_basis';
    const checked = Array.from(document.querySelectorAll('.desk-rem-p2-cb'))
      .filter((el) => el.checked && !el.disabled)
      .map((el) => el.dataset.actionId)
      .filter(Boolean);
    if (!saveAs) {
      if (jobEl) jobEl.textContent = 'Phase 2 rejected: enter a new Save-As .EDB copy path first.';
      return;
    }
    if (!checked.length) {
      if (jobEl) jobEl.textContent = 'Phase 2 rejected: select at least one READY Phase 2 action (seal Project Basis first).';
      return;
    }
    const actionConfigs = {};
    const p2List = Array.isArray(plan && plan.phase2_engineer_decisions) ? plan.phase2_engineer_decisions : [];
    const byP2 = Object.fromEntries(p2List.map((d) => [d.id, d]));
    if (checked.includes('wght_mass_source_alignment')) {
      actionConfigs.wght_mass_source_alignment = {
        direction: massDir,
        pattern_multipliers: (byP2.wght_mass_source_alignment && byP2.wght_mass_source_alignment.proposed_pattern_multipliers) || {},
      };
    }
    try {
      const res = await fetch('/api/remediation-apply-phase2', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          run_id: (state.bundle && state.bundle.runId) || '',
          save_as: saveAs,
          selected_actions: checked,
          action_configs: actionConfigs,
          run_analysis: runAnalysis,
          restore_original_open: restoreOrig,
          plan_sha256: plan && plan.result_sha256 ? plan.result_sha256 : null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        if (jobEl) jobEl.textContent = 'Phase 2 rejected (HTTP ' + res.status + '): ' + String(data.reason || data.error || '');
        return;
      }
      if (jobEl) jobEl.textContent = 'Phase 2 job ' + String(data.job_id || '') + ' RUNNING on Save-As copy…';
      const pollJob = async (jobId) => {
        const jr = await fetch('/api/remediation-job?job_id=' + encodeURIComponent(jobId), {cache: 'no-store'});
        if (!jr.ok) return;
        const jdata = await jr.json();
        if (jdata.status === 'RUNNING') {
          setTimeout(() => { pollJob(jobId); }, 1000);
          return;
        }
        if (jdata.status === 'COMPLETED' && jdata.receipt) {
          const r = jdata.receipt;
          if (jobEl) {
            jobEl.textContent = 'PHASE 2 COMPLETED (' + String(jdata.job_id) + '): ' + String(r.status || '') +
              ' · Copy SHA=' + String(r.copy_edb_sha256 || '').slice(0, 12) + '…' +
              ' · Original restored=' + String(Boolean(r.original_model_restored)) +
              ' · NOT_PROVEN / NOT_READY';
          }
        } else if (jobEl) {
          jobEl.textContent = 'PHASE 2 FAILED (' + String(jdata.job_id || '') + '): ' + String(jdata.error || 'UNKNOWN_ERROR');
        }
      };
      if (data.job_id) setTimeout(() => { pollJob(data.job_id); }, 400);
    } catch (err) {
      if (jobEl) jobEl.textContent = 'Phase 2 apply error: ' + err.message;
    }
  }

  async function compareSealedRuns() {
    const statusEl = byId('deskRemDiffStatus');
    const host = byId('deskRemDiffTable');
    const beforeId = (state.bundle && state.bundle.runId) || '';
    const afterId = (byId('deskDiffAfterRunId')?.value || '').trim();
    if (!beforeId || !afterId) {
      if (statusEl) statusEl.textContent = 'Select a current run and enter an after RUN-... ID to compare.';
      return;
    }
    try {
      const res = await fetch(
        '/api/remediation-diff?before_run_id=' + encodeURIComponent(beforeId) + '&after_run_id=' + encodeURIComponent(afterId),
        {cache: 'no-store'}
      );
      const data = await res.json();
      if (!res.ok) {
        if (statusEl) statusEl.textContent = 'Diff unavailable (HTTP ' + res.status + '): ' + String(data.error || '');
        return;
      }
      const g1 = data.preflight_g1_diff || {};
      if (statusEl) {
        statusEl.textContent = 'G1: ' + String(g1.gate_before || '—') + ' → ' + String(g1.gate_after || '—') +
          ' · Distinct source SHA: ' + String(Boolean(data.distinct_source_identity)) +
          ' · Physical shifted: ' + ((data.physical_controls_shifted || []).join(', ') || 'none') +
          ' · NOT_PROVEN / NOT_READY';
      }
      if (host) {
        const rows = (data.control_gates_diff || []).map((c) => [
          String(c.control_id || ''),
          String(c.category || ''),
          String(c.before_status || '') + ' (' + String(c.before_exceedances ?? '—') + ')',
          String(c.after_status || '') + ' (' + String(c.after_exceedances ?? '—') + ')',
          c.delta_exceedances === null || c.delta_exceedances === undefined ? '—' : String(c.delta_exceedances),
        ]);
        drawTable(host, {headers: ['Control', 'Category', 'Before (exc)', 'After (exc)', 'Delta'], rows});
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = 'Diff fetch error: ' + err.message;
    }
  }

  byId('deskApplyPhase2Remediation')?.addEventListener('click', applyPhase2RemediationCopy);
  byId('deskCompareRunsBtn')?.addEventListener('click', compareSealedRuns);

  byId('deskSaveProjectBasis')?.addEventListener('click', saveProjectBasis);
  byId('deskEditProjectBasisBtn')?.addEventListener('click', () => {
    openSettings('gates');
    const card = byId('deskProjectBasisCard');
    if (card && typeof card.scrollIntoView === 'function') {
      card.scrollIntoView({behavior: 'smooth', block: 'start'});
    }
    const target = byId('pbSds') || card;
    if (target && typeof target.focus === 'function') {
      if (target === card && !card.hasAttribute('tabindex')) card.setAttribute('tabindex', '-1');
      target.focus({preventScroll: true});
    }
  });

  byId('deskRefreshPreflight')?.addEventListener('click', () => {
    if (state.bundle?.runId) loadGatesForRun(state.bundle.runId);
  });
  byId('deskRefreshGate')?.addEventListener('click', () => {
    if (state.bundle?.runId) loadGatesForRun(state.bundle.runId);
  });
  byId('deskRefreshClosure')?.addEventListener('click', () => {
    if (state.bundle?.runId) loadGatesForRun(state.bundle.runId);
  });

  window.TBDYWorkspace = Object.freeze({
    setData,
    setLiveBusy(value) {state.liveBusy = value; render();},
    setLoader(loader) {loadResult = typeof loader === 'function' ? loader : undefined;},
    openCheck: selectCheck,
    openSettings,
    buildProjectBasisStripModel,
    describeBasementSync,
    getState() {
      return structuredClone({selectedCheck: state.selected, view: state.view,
        settingsSection: state.settingsSection, assignments: workingSettings(), pmmMember: state.pmmMember});
    },
  });
  buildNavigation();
  selectCheck(state.selected);
})();
