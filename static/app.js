/* Lämpöviisas — Materiaalit-välilehti */
'use strict';

const $ = sel => document.querySelector(sel);
const $$ = sel => Array.from(document.querySelectorAll(sel));

const state = {
  selectedId: null,
  tree: null,          // alla olevan editorin materiaali (puuna)
  allMaterials: [],    // lista-DB-objektit
};

async function api(path, method = 'GET', body) {
  const opts = { method, headers: { 'Content-Type': 'application/json' } };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const res = await fetch('/api' + path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function toast(msg, isError = false) {
  const t = $('#toast');
  t.textContent = msg;
  t.className = isError ? 'show error' : 'show';
  setTimeout(() => t.className = '', 3000);
}

const fmt = (v, digits = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? '–'
    : Number(v).toLocaleString('fi-FI', { maximumFractionDigits: digits });

function parseNum(el) {
  const s = el.value.trim();
  return s === '' ? null : parseFloat(s.replace(',', '.'));
}

/* ---------- lista ---------- */

async function loadList() {
  state.allMaterials = await api('/materials');
  const tbody = $('#mat-list tbody');
  tbody.innerHTML = '';
  for (const m of state.allMaterials) {
    const tr = document.createElement('tr');
    tr.dataset.id = m.id;
    if (m.id === state.selectedId) tr.classList.add('selected');
    tr.innerHTML = `
      <td>${esc(m.name)}${m.warnings ? ` <span class="warn-dot" title="${m.warnings} varoitusta">⚠</span>` : ''}</td>
      <td>${m.kind === 'composite' ? `yhdistelmä (${m.n_components})` : 'yksinkertainen'}</td>
      <td class="num">${fmt(m.price_m2)}</td>
      <td class="num">${fmt(m.u_value, 3)}</td>
      <td class="num">${fmt(m.r_total, 3)}</td>
      <td></td>`;
    tr.addEventListener('click', () => selectMaterial(m.id));
    tbody.appendChild(tr);
  }
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"]/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

/* ---------- editorin yleinen osa ---------- */

async function selectMaterial(id) {
  state.selectedId = id;
  state.tree = await api('/materials/' + id);
  renderEditor();
  $$('#mat-list tbody tr').forEach(tr =>
    tr.classList.toggle('selected', tr.dataset.id === id));
  $('#editor-empty').hidden = true;
  $('#editor-body').hidden = false;
}

function renderEditor() {
  const m = state.tree;
  $('#ed-title').textContent = `Editointi: ${m.name}`;
  $('#f-name').value = m.name || '';
  $('#f-notes').value = m.notes || '';
  $('#btn-convert').hidden = m.kind === 'composite';

  const simpleMode = m.kind === 'simple';
  $('#fs-simple').hidden = !simpleMode;
  $('#fs-composite').hidden = simpleMode;

  if (simpleMode) {
    $('#f-price-m2').value = m.price_m2 ?? '';
    $('#f-price-kpl').value = m.price_kpl ?? '';
    $('#f-m2-kpl').value = m.m2_kpl ?? '';
    $('#f-u-direct').value = m.u_direct ?? '';
    $('#f-lambda').value = m.lambda_ ?? '';
    $('#f-thickness').value = m.thickness_mm ?? '';
    applyLocks();
  } else {
    $('#f-rsi').value = m.rsi ?? '';
    $('#f-rse').value = m.rse ?? '';
    renderComponents();
  }
  renderDerived(m.derived);
}

function renderDerived(d) {
  d = d || {};
  $('#d-price').textContent = fmt(d.price_m2);
  $('#d-u').textContent = fmt(d.u_value, 3);
  $('#d-r').textContent = fmt(d.r_total, 3);
  $('#d-ratio').textContent = fmt(d.ratio, 3);
  const ul = $('#warnings');
  ul.innerHTML = '';
  for (const w of d.warnings || []) {
    const li = document.createElement('li');
    li.textContent = w;
    ul.appendChild(li);
  }
}

/* Hinta/U-kenttien automaattinen lukitus (harmaa) käyttäjän säännön mukaan */
function applyLocks() {
  const pKpl = $('#f-price-kpl').value.trim() !== '';
  const m2Kpl = $('#f-m2-kpl').value.trim() !== '';
  const pEl = $('#f-price-m2');
  if (pKpl || m2Kpl) {
    pEl.classList.add('auto');
    pEl.readOnly = true;
    const p = parseNum($('#f-price-kpl')), k = parseNum($('#f-m2-kpl'));
    pEl.value = (p !== null && k !== null) ? (p * k).toFixed(2) : '';
    pEl.placeholder = '–';
  } else {
    pEl.classList.remove('auto');
    pEl.readOnly = false;
    pEl.placeholder = '';
  }

  const lam = $('#f-lambda').value.trim() !== '';
  const th = $('#f-thickness').value.trim() !== '';
  const uEl = $('#f-u-direct');
  if (lam && th) {
    uEl.classList.add('auto');
    uEl.readOnly = true;
    const l = parseNum($('#f-lambda')), d = parseNum($('#f-thickness'));
    uEl.value = (l && d) ? (l / (d / 1000)).toFixed(3) : '';
    uEl.placeholder = 'lasketaan';
  } else {
    uEl.classList.remove('auto');
    uEl.readOnly = false;
    uEl.placeholder = '';
  }
}

/* ---------- osamateriaalitaulu ---------- */

function* iterComponents(tree) {
  for (const c of tree.components || []) {
    yield c;
    yield* iterComponents(c.child);
  }
}

function forbiddenIds() {
  // tämä + kaikki sen alimateriaalit eivätpäädy valintaan (syklien esto)
  const ids = new Set([state.tree.id]);
  for (const c of iterComponents(state.tree)) ids.add(c.child.id);
  return ids;
}

function renderComponents() {
  const m = state.tree;
  const tbody = $('#comp-table tbody');
  tbody.innerHTML = '';
  const comps = (m.components || []).slice().sort((a, b) =>
    a.layer - b.layer || a.position - b.position);
  for (const c of comps) {
    const tr = document.createElement('tr');
    tr.dataset.comp = c.comp_id;
    tr.innerHTML = `
      <td><input type="number" class="c-layer" value="${c.layer}" min="1" style="width:4.5em"></td>
      <td class="c-name">${esc(c.child.name)}</td>
      <td><input type="number" class="c-share" value="${c.share}" step="0.05" min="0" max="1" style="width:5.5em"></td>
      <td class="num">${fmt(c.child.derived?.price_m2)}</td>
      <td class="num">${fmt(c.child.derived?.u_value, 3)}</td>
      <td><button class="c-del danger" title="Poista riviltä">✕</button></td>`;
    tr.querySelector('.c-del').addEventListener('click', async () => {
      state.tree = await api('/components/' + c.comp_id, 'DELETE');
      refreshAfterTree();
    });
    const commit = async () => {
      const layer = parseInt(tr.querySelector('.c-layer').value, 10) || 1;
      const share = parseNum(tr.querySelector('.c-share')) ?? 1;
      state.tree = await api('/components/' + c.comp_id, 'PUT', { layer, share });
      refreshAfterTree();
    };
    tr.querySelector('.c-layer').addEventListener('change', commit);
    tr.querySelector('.c-share').addEventListener('change', commit);
    tbody.appendChild(tr);
  }
  // lapsivalinta: kaikki paitsi itse ja omat alimateriaalit
  const forbidden = forbiddenIds();
  const sel = $('#add-child');
  sel.innerHTML = '<option value="">valitse…</option>' + state.allMaterials
    .filter(x => !forbidden.has(x.id))
    .map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('');
}

function refreshAfterTree() {
  renderEditor();
  loadList();
}

/* ---------- painikkeet ---------- */

$('#btn-new').addEventListener('click', async () => {
  const name = prompt('Uuden materiaalin nimi:');
  if (!name || !name.trim()) return;
  try {
    const m = await api('/materials', 'POST', { name: name.trim() });
    await loadList();
    await selectMaterial(m.id);
    toast('Materiaali luotu');
  } catch (e) { toast(e.message, true); }
});

$('#btn-save').addEventListener('click', async () => {
  const m = state.tree;
  const body = {
    name: $('#f-name').value.trim(),
    notes: $('#f-notes').value.trim() || null,
  };
  if (!body.name) return toast('Nimi puuttuu', true);
  if (m.kind === 'simple') {
    // älä tallenna lukittujen kenttien automaattiarvoja manuaalisina
    const pLocked = $('#f-price-m2').classList.contains('auto');
    const uLocked = $('#f-u-direct').classList.contains('auto');
    body.price_m2 = pLocked ? (m.price_m2 ?? null) : parseNum($('#f-price-m2'));
    body.price_kpl = parseNum($('#f-price-kpl'));
    body.m2_kpl = parseNum($('#f-m2-kpl'));
    body.u_direct = uLocked ? (m.u_direct ?? null) : parseNum($('#f-u-direct'));
    body.lambda_ = parseNum($('#f-lambda'));
    body.thickness_mm = parseNum($('#f-thickness'));
  } else {
    body.rsi = parseNum($('#f-rsi'));
    body.rse = parseNum($('#f-rse'));
  }
  try {
    state.tree = await api('/materials/' + m.id, 'PUT', body);
    renderDerived(state.tree.derived);
    await loadList();
    toast('Tallennettu');
  } catch (e) { toast(e.message, true); }
});

$('#btn-copy').addEventListener('click', async () => {
  try {
    const m = await api('/materials/' + state.selectedId + '/copy', 'POST');
    await loadList();
    await selectMaterial(m.id);
    toast('Kopioitu (myös osamateriaalit)');
  } catch (e) { toast(e.message, true); }
});

$('#btn-convert').addEventListener('click', async () => {
  try {
    state.tree = await api('/materials/' + state.selectedId + '/convert', 'POST');
    renderEditor();
    await loadList();
    toast('Muunnettu osamateriaaleja sisältäväksi');
  } catch (e) { toast(e.message, true); }
});

$('#btn-delete').addEventListener('click', async () => {
  if (!confirm(`Poistetaanko "${state.tree.name}"?\nMyös sen sellaiset osamateriaalit poistetaan, joita ei muualla käytetä.`)) return;
  try {
    await api('/materials/' + state.selectedId + '?cascade=1', 'DELETE');
    state.selectedId = null;
    $('#editor-body').hidden = true;
    $('#editor-empty').hidden = false;
    await loadList();
    toast('Poistettu');
  } catch (e) { toast(e.message, true); }
});

$('#btn-close').addEventListener('click', () => {
  state.selectedId = null;
  $('#editor-body').hidden = true;
  $('#editor-empty').hidden = false;
  $$('#mat-list tbody tr').forEach(tr => tr.classList.remove('selected'));
});

$('#btn-add-comp').addEventListener('click', async () => {
  const child_id = $('#add-child').value;
  if (!child_id) return toast('Valitse osamateriaali', true);
  try {
    state.tree = await api('/materials/' + state.selectedId + '/components', 'POST', {
      child_id,
      layer: parseInt($('#add-layer').value, 10) || 1,
      share: parseNum($('#add-share')) ?? 1,
    });
    refreshAfterTree();
  } catch (e) { toast(e.message, true); }
});

['#f-price-kpl', '#f-m2-kpl', '#f-lambda', '#f-thickness'].forEach(sel =>
  $(sel).addEventListener('input', applyLocks));

/* ---------- välilehtien vaihto ---------- */
$$('#tabs .tab').forEach(b => b.addEventListener('click', () => {
  const tab = b.dataset.tab;
  if (!tab) return;
  $$('#tabs .tab').forEach(x => x.classList.toggle('active', x === b));
  $('#view-materials').hidden = tab !== 'materials';
  $('#view-surfaces').hidden = tab !== 'surfaces';
  $('#view-costs').hidden = tab !== 'costs';
  if (tab === 'surfaces') loadSurfaces().catch(e => toast(e.message, true));
  if (tab === 'costs') loadCostRows().catch(e => toast(e.message, true));
}));

/* ---------- jaettu näkymä: raahattava jakaja (molemmissa näkymissä) ---------- */
(function initSplitters() {
  const saved = parseFloat(localStorage.getItem('split-w'));
  $$('.split').forEach(split => {
    const bar = split.querySelector('.splitter');
    if (!bar) return;
    if (saved >= 20 && saved <= 78) split.style.setProperty('--split-w', saved + '%');
    let dragging = false;
    bar.addEventListener('pointerdown', e => {
      dragging = true;
      bar.classList.add('dragging');
      document.body.classList.add('resizing');
      bar.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    bar.addEventListener('pointermove', e => {
      if (!dragging) return;
      const rect = split.getBoundingClientRect();
      let pct = ((e.clientX - rect.left) / rect.width) * 100;
      pct = Math.min(78, Math.max(20, pct));
      split.style.setProperty('--split-w', pct.toFixed(2) + '%');
    });
    const stop = () => {
      if (!dragging) return;
      dragging = false;
      bar.classList.remove('dragging');
      document.body.classList.remove('resizing');
      const w = getComputedStyle(split).getPropertyValue('--split-w');
      localStorage.setItem('split-w', parseFloat(w));
    };
    bar.addEventListener('pointerup', stop);
    bar.addEventListener('pointercancel', stop);
    bar.addEventListener('dblclick', () => {
      $$('.split').forEach(s => s.style.setProperty('--split-w', '42%'));
      localStorage.setItem('split-w', '42');
    });
  });
})();

/* ============================================================
   Asunnot / pinnat
   ============================================================ */

const sstate = {
  selectedId: null,
  node: null,      // valittu pinta puuna
  all: [],         // kaikki pinnat (lista)
  materials: null, // materiaalicache
};

async function materialsCache() {
  if (!sstate.materials) sstate.materials = await api('/materials');
  return sstate.materials;
}

async function loadSurfaces() {
  sstate.all = await api('/surfaces');
  const tb = $('#surface-list tbody');
  tb.innerHTML = '';
  for (const s of sstate.all) {
    const c = s.calc || {};
    const tr = document.createElement('tr');
    if (s.id === sstate.selectedId) tr.classList.add('selected');
    const warn = (c.warnings || []).length
      ? ' <span class="warn-dot" title="varoituksia">⚠</span>' : '';
    tr.innerHTML = `<td>${esc(s.name)}${warn}</td>`
      + `<td>${s.material ? esc(s.material.name) : '<i>kokoava</i>'}</td>`
      + `<td class="num">${fmt(c.area)}</td>`
      + `<td class="num">${fmt(c.loss)}</td>`
      + `<td class="num">${fmt(c.u, 3)}</td>`
      + `<td class="num">${fmt(c.cost)}</td><td></td>`;
    tr.addEventListener('click', () => selectSurface(s.id));
    tb.appendChild(tr);
  }
}

function showSurfaceEmpty() {
  sstate.selectedId = null;
  sstate.node = null;
  $('#surface-editor-body').hidden = true;
  $('#surface-editor-empty').hidden = false;
}

async function selectSurface(sid) {
  try {
    sstate.node = await api('/surfaces/' + sid);
    sstate.selectedId = sid;
    $('#surface-editor-empty').hidden = true;
    $('#surface-editor-body').hidden = false;
    await renderSurface();
    loadSurfaces().catch(() => {});
  } catch (e) { toast(e.message, true); }
}

async function renderSurface() {
  const s = sstate.node;
  const c = s.calc || {};
  $('#se-title').textContent = 'Pinta: ' + s.name;
  $('#se-name').value = s.name;
  $('#se-notes').value = s.notes || '';

  // materiaalivalinta
  const mats = await materialsCache();
  const sel = $('#se-material');
  sel.innerHTML = '<option value="">— ei materiaalia (kokoava pinta) —</option>'
    + mats.map(m => `<option value="${m.id}">${esc(m.name)}</option>`).join('');
  sel.value = s.material_id || '';

  $('#sc-area').textContent = fmt(c.area);
  $('#sc-mat-area').textContent = s.material_id ? fmt(c.material_area) : '–';
  $('#sc-loss').textContent = fmt(c.loss);
  $('#sc-u').textContent = fmt(c.u, 3);
  $('#sc-cost').textContent = fmt(c.cost);
  $('#se-warnings').innerHTML = (c.warnings || [])
    .map(w => `<li>${esc(w)}</li>`).join('');

  // koot
  const ztb = $('#size-table tbody');
  ztb.innerHTML = '';
  for (const z of (s.sizes || [])) {
    const tr = document.createElement('tr');
    tr.innerHTML =
      `<td><input type="number" step="0.01" min="0" value="${z.x}" data-z="${z.id}" data-f="x"></td>`
      + `<td><input type="number" step="0.01" min="0" value="${z.y}" data-z="${z.id}" data-f="y"></td>`
      + `<td><input type="number" min="1" value="${z.kpl}" data-z="${z.id}" data-f="kpl"></td>`
      + `<td class="num">${fmt(z.x * z.y * z.kpl)}</td>`
      + `<td><button class="danger" data-del-z="${z.id}">✕</button></td>`;
    tr.querySelectorAll('input').forEach(inp =>
      inp.addEventListener('change', async () => {
        try {
          sstate.node = await api(`/surfaces/${s.id}/sizes/${inp.dataset.z}`,
            'PUT', { [inp.dataset.f]: parseFloat(inp.value.replace(',', '.')) });
          await renderSurface();
        } catch (e2) { toast(e2.message, true); }
      }));
    tr.querySelector('[data-del-z]').addEventListener('click', async () => {
      try {
        sstate.node = await api(`/surfaces/${s.id}/sizes/${z.id}`, 'DELETE');
        await renderSurface();
      } catch (e2) { toast(e2.message, true); }
    });
    ztb.appendChild(tr);
  }

  // alapinnat
  const ptb = $('#part-table tbody');
  ptb.innerHTML = '';
  for (const p of (s.parts || [])) {
    const pc = p.child.calc || {};
    const tr = document.createElement('tr');
    tr.innerHTML =
      `<td><select data-sign="${p.part_id}">
         <option value="1" ${p.sign === 1 ? 'selected' : ''}>+ lisää</option>
         <option value="-1" ${p.sign === -1 ? 'selected' : ''}>− vähentää</option>
       </select></td>`
      + `<td>${esc(p.child.name)}</td>`
      + `<td class="num">${fmt(pc.area)}</td>`
      + `<td class="num">${fmt(pc.loss)}</td>`
      + `<td class="num">${fmt(pc.cost)}</td>`
      + `<td><button class="danger" data-del-p="${p.part_id}">✕</button></td>`;
    tr.querySelector('[data-sign]').addEventListener('change', async ev => {
      try {
        sstate.node = await api(`/surfaces/${s.id}/parts/${p.part_id}`,
          'PUT', { sign: parseInt(ev.target.value, 10) });
        await renderSurface();
      } catch (e2) { toast(e2.message, true); }
    });
    tr.querySelector('[data-del-p]').addEventListener('click', async () => {
      try {
        sstate.node = await api(`/surfaces/${s.id}/parts/${p.part_id}`, 'DELETE');
        await renderSurface();
      } catch (e2) { toast(e2.message, true); }
    });
    ptb.appendChild(tr);
  }

  // lisäysvalinnat: ei samaa itseään eikä jälkeläisiä (kierto)
  const opts = sstate.all.filter(x => x.id !== s.id)
    .map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('');
  $('#add-part-child').innerHTML = opts || '<option value="">(ei muita pintoja)</option>';
}

$('#btn-new-surface').addEventListener('click', async () => {
  try {
    const s = await api('/surfaces', 'POST', { name: 'Uusi pinta' });
    await loadSurfaces();
    await selectSurface(s.id);
    $('#se-name').focus();
    $('#se-name').select();
  } catch (e) { toast(e.message, true); }
});

$('#btn-se-save').addEventListener('click', async () => {
  try {
    sstate.node = await api('/surfaces/' + sstate.selectedId, 'PUT', {
      name: $('#se-name').value.trim() || 'nimetön',
      material_id: $('#se-material').value || null,
      notes: $('#se-notes').value.trim() || null,
    });
    await renderSurface();
    await loadSurfaces();
    toast('Tallennettu');
  } catch (e) { toast(e.message, true); }
});

$('#btn-se-copy').addEventListener('click', async () => {
  try {
    const s = await api('/surfaces/' + sstate.selectedId + '/copy', 'POST');
    await loadSurfaces();
    await selectSurface(s.id);
    toast('Kopioitu (myös alapinnat omiksi kopioikseen)');
  } catch (e) { toast(e.message, true); }
});

$('#btn-se-delete').addEventListener('click', async () => {
  if (!confirm('Poistetaanko pinta? Myös vain tämän alapinnat poistuvat.')) return;
  try {
    await api('/surfaces/' + sstate.selectedId + '?cascade=1', 'DELETE');
    showSurfaceEmpty();
    await loadSurfaces();
  } catch (e) { toast(e.message, true); }
});

$('#btn-se-close').addEventListener('click', showSurfaceEmpty);

$('#btn-add-size').addEventListener('click', async () => {
  const x = parseNum($('#add-x')), y = parseNum($('#add-y'));
  const kpl = parseInt($('#add-kpl').value || '1', 10);
  if (!(x > 0) || !(y > 0)) { toast('Anna x ja y (> 0)', true); return; }
  try {
    sstate.node = await api('/surfaces/' + sstate.selectedId + '/sizes',
      'POST', { x, y, kpl });
    $('#add-x').value = ''; $('#add-y').value = ''; $('#add-kpl').value = '1';
    await renderSurface();
  } catch (e) { toast(e.message, true); }
});

$('#btn-add-part').addEventListener('click', async () => {
  const child_id = $('#add-part-child').value;
  if (!child_id) { toast('Valitse alapinta', true); return; }
  try {
    sstate.node = await api('/surfaces/' + sstate.selectedId + '/parts',
      'POST', { child_id, sign: parseInt($('#add-part-sign').value, 10) });
    await renderSurface();
    await loadSurfaces();
  } catch (e) { toast(e.message, true); }
});

/* ============================================================
   Kustannukset
   ============================================================ */

const costSel = new Set();   // valitut kustannusrivit (käyrille)
const COST_COLORS = ['#2563eb', '#dc2626', '#059669', '#d97706',
                     '#7c3aed', '#0891b2', '#be185d', '#4d7c0f'];

async function loadCostRows() {
  const [rows, surfaces] = await Promise.all([api('/cost_rows'), api('/surfaces')]);
  const ids = new Set(rows.map(r => r.id));
  for (const id of [...costSel]) if (!ids.has(id)) costSel.delete(id);

  const tb = $('#cost-table tbody');
  tb.innerHTML = '';
  rows.forEach((r, i) => {
    const c = r.calc || {};
    const tr = document.createElement('tr');
    tr.innerHTML =
      `<td><input type="checkbox" class="cost-check" ${costSel.has(r.id) ? 'checked' : ''}></td>`
      + `<td><select data-f="surface_id">`
      + surfaces.map(s => `<option value="${s.id}" ${s.id === r.surface_id ? 'selected' : ''}>${esc(s.name)}</option>`).join('')
      + `</select></td>`
      + `<td><input type="number" step="0.1" min="0" value="${r.keskiarvo_k}" data-f="keskiarvo_k"></td>`
      + `<td><input type="number" step="0.1" min="0" value="${r.cop}" data-f="cop"></td>`
      + `<td><input type="number" step="0.01" min="0" value="${r.c_kwh}" data-f="c_kwh"></td>`
      + `<td class="num">${fmt(c.w_k)}</td>`
      + `<td class="num">${fmt(c.hint_w)}</td>`
      + `<td class="num">${fmt(c.lampo_w)}</td>`
      + `<td class="num">${fmt(c.kwh_a, 0)}</td>`
      + `<td class="num"><b>${fmt(c.eur_a, 0)}</b></td>`
      + `<td class="num">${fmt(c.material_cost_e)}</td>`
      + `<td><button class="danger" data-del="${r.id}">✕</button></td>`;
    tr.querySelector('.cost-check').addEventListener('change', ev => {
      if (ev.target.checked) costSel.add(r.id); else costSel.delete(r.id);
      renderCostChart(rows);
    });
    tr.querySelectorAll('select, input:not(.cost-check)').forEach(el =>
      el.addEventListener('change', async () => {
        try {
          const body = el.dataset.f === 'surface_id'
            ? { surface_id: el.value }
            : { [el.dataset.f]: parseFloat(el.value.replace(',', '.')) || 0 };
          await api('/cost_rows/' + r.id, 'PUT', body);
          await loadCostRows();
        } catch (e2) { toast(e2.message, true); }
      }));
    tr.querySelector('[data-del]').addEventListener('click', async () => {
      try {
        await api('/cost_rows/' + r.id, 'DELETE');
        await loadCostRows();
      } catch (e2) { toast(e2.message, true); }
    });
    tb.appendChild(tr);
  });
  $('#add-cost-surface').innerHTML = surfaces.length
    ? surfaces.map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join('')
    : '<option value="">(ei pintoja — tee niitä Asunnot-välilehdellä)</option>';
  $('#cost-check-all').checked = rows.length > 0 && costSel.size === rows.length;
  renderCostChart(rows);
}

$('#cost-check-all').addEventListener('change', async ev => {
  const checks = $$('#cost-table tbody .cost-check');
  checks.forEach(cb => cb.checked = ev.target.checked);
  costSel.clear();
  if (ev.target.checked) checks.forEach((cb, i) => {
    const tr = cb.closest('tr');
    const del = tr.querySelector('[data-del]');
    if (del) costSel.add(parseInt(del.dataset.del, 10));
  });
  loadCostRows().catch(() => {});
});

$('#cost-years').addEventListener('change', () => {
  api('/cost_rows').then(renderCostChart).catch(() => {});
});

function niceStep(max, target = 5) {
  const raw = max / target;
  const pow = Math.pow(10, Math.floor(Math.log10(raw || 1)));
  for (const m of [1, 2, 2.5, 5, 10]) if (pow * m >= raw) return pow * m;
  return pow * 10;
}

function renderCostChart(rows) {
  const box = $('#cost-chart');
  const years = Math.max(1, Math.min(60, parseInt($('#cost-years').value || '10', 10)));
  const sel = rows.filter(r => costSel.has(r.id));
  if (!sel.length) {
    box.innerHTML = '<p class="hint">Ei valittuja rivejä — rastita rivejä nähdäksesi vertailukäyrät.</p>';
    return;
  }
  // käyrät: k(k) = hankinta + n × sähkö €/a
  const series = sel.map((r, i) => ({
    name: r.surface_name,
    y0: (r.calc.material_cost_e || 0),
    slope: (r.calc.eur_a || 0),
    color: COST_COLORS[i % COST_COLORS.length],
  }));
  // skaalaus: käyrien alin ja ylin arvo, ±2 % tilaa molemmille päille
  let lo = Math.min(...series.map(s => s.y0));
  let hi = Math.max(...series.map(s => s.y0 + s.slope * years));
  const pad = Math.max((hi - lo) * 0.02, Math.abs(hi) * 0.02, 1);
  lo -= pad; hi += pad;
  const step = niceStep(hi - lo);
  const ytop = Math.ceil(hi / step) * step;
  const ybot = Math.floor(lo / step) * step;

  const W = 920, H = 340, L = 80, R = 16, T = 14, B = 40;
  const iw = W - L - R, ih = H - T - B;
  const X = n => L + iw * n / years;
  const Y = v => T + ih * (1 - (v - ybot) / (ytop - ybot));

  let g = '';
  for (let v = ybot; v <= ytop + 1e-9; v += step) {
    g += `<line x1="${L}" y1="${Y(v)}" x2="${W - R}" y2="${Y(v)}" stroke="var(--line)" stroke-width="1"/>`
      + `<text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end" class="ax">${fmt(v, 0)}</text>`;
  }
  const xstep = years <= 12 ? 1 : Math.ceil(years / 10);
  for (let n = 0; n <= years; n += xstep) {
    g += `<text x="${X(n)}" y="${H - B + 18}" text-anchor="middle" class="ax">${n}</text>`;
  }
  g += `<text x="${W - R}" y="${H - 6}" text-anchor="end" class="ax">vuotta</text>`
    + `<text x="14" y="${T + 4}" class="ax">€</text>`;

  let lines = '';
  series.forEach(s => {
    lines += `<polyline fill="none" stroke="${s.color}" stroke-width="2.5" points="`
      + `${X(0)},${Y(s.y0)} ${X(years)},${Y(s.y0 + s.slope * years)}"`
      + `/>`;
  });
  // päätepisteet arvoineen
  let dots = '';
  series.forEach(s => {
    const yv = s.y0 + s.slope * years;
    dots += `<circle cx="${X(years)}" cy="${Y(yv)}" r="4" fill="${s.color}"/>`
      + `<text x="${X(years) - 6}" y="${Y(yv) - 8}" text-anchor="end" class="ax" fill="${s.color}">${fmt(yv, 0)} €</text>`;
  });

  const legend = series.map(s =>
    `<span class="legend-item"><span class="legend-chip" style="background:${s.color}"></span>`
    + `${esc(s.name)} <small>(hankinta ${fmt(s.y0, 0)} €, ${fmt(s.slope, 0)} €/a)</small></span>`).join('');

  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img">${g}${lines}${dots}</svg>`
    + `<div id="cost-legend">${legend}</div>`;
}

$('#btn-add-cost').addEventListener('click', async () => {
  const sid = $('#add-cost-surface').value;
  if (!sid) { toast('Valitse pinta', true); return; }
  try {
    await api('/cost_rows', 'POST', {
      surface_id: sid,
      keskiarvo_k: parseFloat($('#add-cost-k').value.replace(',', '.')) || 0,
      cop: parseFloat($('#add-cost-cop').value.replace(',', '.')) || 1,
      c_kwh: parseFloat($('#add-cost-c').value.replace(',', '.')) || 0,
    });
    await loadCostRows();
  } catch (e) { toast(e.message, true); }
});

loadList().catch(e => toast(e.message, true));
