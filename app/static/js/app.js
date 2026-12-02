/* Office Portal: small client behaviours. Everything that changes data goes to the server through htmx. */
(() => {
const $ = s => document.querySelector(s);
const H12 = document.body.dataset.h12 !== '0';  /* Workspace time format */
const fmtT = m => { const h = Math.floor(m / 60), mm = String(m % 60).padStart(2, '0'); return H12 ? `${(h + 11) % 12 + 1}:${mm} ${h < 12 ? 'am' : 'pm'}` : `${String(h).padStart(2, '0')}:${mm}` };
const fmtD = m => { const h = Math.floor(m / 60), r = m % 60; return h ? (r ? `${h}h ${r}m` : `${h}h`) : `${r}m` };
const nowMin = () => { const d = new Date(new Date().toLocaleString('en-US', { timeZone: document.body.dataset.tz || undefined })); return d.getHours() * 60 + d.getMinutes() };
/* same rules as core/rules.py parse_t */
const parseT = str => { str = String(str || '').trim().toLowerCase().replace(/\s+/g, ''); if (!str) return null;
  const m = str.match(/^(\d{1,2})[:.]?(\d{2})?(am|pm|a|p)?$/); if (!m) return null;
  let h = +m[1]; const mm = +(m[2] || 0); if (mm > 59) return null;
  if (m[3]) { if (h < 1 || h > 12) return null; h = h % 12 + (m[3][0] === 'p' ? 12 : 0) } else if (h >= 1 && h <= 7) h += 12;
  return h > 23 ? null : h * 60 + mm };
const isToday = () => $('#myday')?.dataset.today === '1';

/* ---------- toast with undo ---------- */
let tT;
document.body.addEventListener('toast', ev => {
  const { msg, undo } = ev.detail; const t = $('#toast');
  t.innerHTML = ''; const s = document.createElement('span'); s.textContent = msg; t.append(s);
  if (undo) { const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Undo';
    b.onclick = () => { t.classList.remove('show'); htmx.ajax('POST', undo, { target: '#main' }) }; t.append(b) }
  t.classList.add('show'); clearTimeout(tT); tT = setTimeout(() => t.classList.remove('show'), undo ? 6000 : 3200);
});

/* htmx keeps no page copies (historyCacheSize 0); the sign-in page also drops any left from before, so
   Back after signing out never shows the last person's pages */
if (document.body.classList.contains('signin')) sessionStorage.removeItem('htmx-history-cache');

/* a message from the last page (Workspace saves) shows as the same toast */
if ($('#toast').dataset.msg) document.body.dispatchEvent(new CustomEvent('toast', { detail: { msg: $('#toast').dataset.msg } }));
/* forms that change someone's access ask first */
document.addEventListener('submit', ev => { const m = ev.target.dataset.confirm; if (m && !confirm(m)) ev.preventDefault() });

/* ---------- clicks that need no server ---------- */
document.addEventListener('click', ev => {
  const a = ev.target.closest('[data-act]'); if (!a) return;
  const act = a.dataset.act;
  if (act === 'note') { /* open the thread with the comment box */
    const notes = document.getElementById(`th-${a.dataset.id}`)?.closest('.notes');
    if (!notes) return; notes.hidden = false; const th = notes.querySelector('.cthread'); th.hidden = false;
    notes.querySelector('.ctog')?.setAttribute('aria-expanded', 'true');
    const f = th.querySelector('form'); f.hidden = false; th.querySelector('.nrp')?.setAttribute('hidden', '');
    f.querySelector('textarea').focus(); seen(notes.querySelector('.ctog'));
  } else if (act === 'note-x') {
    const notes = a.closest('.notes'), f = a.closest('form'); f.hidden = true; f.reset();
    notes.querySelector('.nrp')?.removeAttribute('hidden');
    if (!notes.querySelector('.ctog')) notes.hidden = true;
  } else if (act === 'ctog') {
    const th = document.getElementById(a.getAttribute('aria-controls')); const open = th.hidden;
    th.hidden = !open; a.setAttribute('aria-expanded', open);
    if (!open) { th.querySelector('form').hidden = true; th.querySelector('.nrp')?.removeAttribute('hidden') } else seen(a);
  } else if (act === 'dc') {
    const slot = a.closest('.dn-slot'); const add = slot.querySelector('.dn-add'); if (add) add.hidden = true;
    const sec = slot.querySelector('.daynote'); sec.hidden = false; a.hidden = true;
    const f = sec.querySelector('form'); f.hidden = false; f.querySelector('textarea').focus();
  } else if (act === 'dc-x') {
    const slot = a.closest('.dn-slot'), f = a.closest('form'); f.hidden = true; f.reset();
    const add = slot.querySelector('.dn-add'); if (add) { add.hidden = false; slot.querySelector('.daynote').hidden = true }
    else slot.querySelector('.dcb').hidden = false;
  } else if (act === 'fill') { /* "Add work" in a break fills the new-entry form */
    const f = document.querySelector('.qa:not(.ed)'); if (!f) return;
    f.elements.s.value = a.dataset.s; f.elements.e.value = a.dataset.e; f.elements.d.focus();
    f.scrollIntoView({ block: 'center', behavior: 'smooth' });
  } else if (act === 'now') {
    const i = a.closest('.qa').elements.e; i.value = fmtT(nowMin()); i.focus(); tpFill(i);
  } else if (act === 'pw-show') {
    const i = $('#l-pw'), show = i.type === 'password'; i.type = show ? 'text' : 'password';
    a.textContent = show ? 'Hide' : 'Show'; a.setAttribute('aria-pressed', show); a.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
  }
});
function seen(tog) { if (tog && tog.dataset.fresh) { delete tog.dataset.fresh; htmx.ajax('POST', `/entries/${tog.dataset.id}/seen/`, { swap: 'none' }) } }

/* task swatch beside the task select */
const paintTask = s => { const o = s.selectedOptions[0]; s.closest('.qtask').querySelector('.qsw').style.background = o && o.dataset.c || '' };
document.addEventListener('change', ev => { if (ev.target.matches('.qtask select')) paintTask(ev.target) });
htmx.onLoad(el => el.querySelectorAll('.qtask select').forEach(paintTask));

/* ---------- time picker (from the prototype) ---------- */
const TP = { i: null, act: -1, nav: false };
function tpOpts(i) { const f = i.form, isE = i.name === 'e', s = isE ? parseT(f.elements.s.value) : null, o = [];
  if (isE && isToday() && !f.dataset.id) { const n = nowMin(); if (s == null || n > s) o.push({ m: n, now: 1 }) }
  const lo = isE && s != null ? s : -1, v = parseT(i.value), xs = [];
  for (let m = Math.floor((lo + 1) / 15) * 15; m < 24 * 60; m += 15) if (m > lo) xs.push(m);
  if (v != null && v > lo && !xs.includes(v)) xs.push(v);
  xs.sort((a, b) => a - b).forEach(m => o.push({ m }));
  return o.map(x => ({ ...x, d: isE && s != null && x.m > s ? fmtD(x.m - s) : '' })) }
function tpFill(i) { const p = $('#tpop'), v = parseT(i.value), o = tpOpts(i); TP.i = i; TP.nav = false;
  p.innerHTML = o.map((x, n) => `<div class="to${x.now ? ' now' : ''}${!x.now && x.m === v ? ' sel' : ''}" role="option" data-m="${x.m}" id="tpo${n}"><span>${fmtT(x.m)}</span><small>${x.now ? 'Now' + (x.d ? ' · ' + x.d : '') : x.d}</small></div>`).join('');
  const r = i.getBoundingClientRect(); p.hidden = false;
  p.style.left = (Math.max(8, Math.min(r.left, innerWidth - p.offsetWidth - 8)) + scrollX) + 'px'; p.style.top = (r.bottom + scrollY + 6) + 'px';
  if (r.bottom + 270 > innerHeight && r.top > 290) p.style.top = (r.top + scrollY - p.offsetHeight - 6) + 'px';
  i.setAttribute('aria-expanded', 'true'); i.setAttribute('aria-controls', 'tpop');
  const els = [...p.children]; const tgt = v ?? (i.name === 's' ? nowMin() : null); let k = -1;
  if (tgt != null) k = els.findIndex(e => !e.classList.contains('now') && +e.dataset.m >= tgt - 7);
  TP.act = -1; if (k > -1) { p.scrollTop = Math.max(0, els[k].offsetTop - 6 - (v != null ? 0 : p.clientHeight / 2 - 20)); if (v != null) tpHi(k) } else p.scrollTop = 0 }
function tpHi(k) { const els = [...$('#tpop').children]; if (!els.length) return; k = Math.max(0, Math.min(els.length - 1, k));
  els.forEach(e => e.classList.remove('hi')); const e = els[k]; e.classList.add('hi'); TP.act = k; TP.i && TP.i.setAttribute('aria-activedescendant', e.id);
  const p = $('#tpop'); if (e.offsetTop < p.scrollTop) p.scrollTop = e.offsetTop - 6; else if (e.offsetTop + e.offsetHeight > p.scrollTop + p.clientHeight) p.scrollTop = e.offsetTop + e.offsetHeight - p.clientHeight + 6 }
function tpClose() { const p = $('#tpop'); if (p) p.hidden = true; if (TP.i) { TP.i.setAttribute('aria-expanded', 'false'); TP.i.removeAttribute('aria-activedescendant') } TP.i = null; TP.act = -1 }
function tpPick(m) { const i = TP.i; if (!i) return; i.value = fmtT(m); const f = i.form;
  if (i.name === 's') { const e = parseT(f.elements.e.value); if (e != null && e <= m) f.elements.e.value = ''; tpClose(); f.elements.e.focus() } else { tpClose(); f.elements.d.focus() } }
document.addEventListener('focusin', ev => { const i = ev.target; if (i.classList && i.classList.contains('tin')) tpFill(i) });
document.addEventListener('focusout', ev => { const i = ev.target; if (!i.classList || !i.classList.contains('tin')) return;
  const m = parseT(i.value); if (m != null) i.value = fmtT(m); setTimeout(() => { if (TP.i === i && document.activeElement !== i) tpClose() }, 0) });
document.addEventListener('mousedown', ev => { const o = ev.target.closest && ev.target.closest('#tpop'); if (!o) return; ev.preventDefault(); const t = ev.target.closest('.to'); if (t) tpPick(+t.dataset.m) });
document.addEventListener('input', ev => { const i = ev.target; if (i !== TP.i) return; const m = parseT(i.value); if (m == null) return;
  const els = [...$('#tpop').children]; const k = els.findIndex(e => !e.classList.contains('now') && +e.dataset.m >= m); if (k > -1) { TP.nav = false; tpHi(k) } });
document.addEventListener('keydown', ev => { const i = ev.target; if (i !== TP.i || $('#tpop').hidden) return;
  if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); TP.nav = true; tpHi(TP.act < 0 ? 0 : TP.act + (ev.key === 'ArrowDown' ? 1 : -1)) }
  else if (ev.key === 'Enter' && TP.nav && TP.act > -1) { ev.preventDefault(); ev.stopImmediatePropagation(); tpPick(+$('#tpop').children[TP.act].dataset.m) }
  else if (ev.key === 'Escape') { ev.stopImmediatePropagation(); tpClose() }
  else if (ev.key === 'Tab') tpClose() }, true);
addEventListener('resize', tpClose);
document.addEventListener('htmx:beforeSwap', tpClose);

/* ---------- keyboard ---------- */
document.addEventListener('keydown', ev => {
  if (ev.key === 'Escape') { const f = ev.target.closest?.('.qa'); if (f) {
      const c = f.querySelector('[data-act=cancel]'); if (c) { c.click(); return }
      f.elements.e.value = ''; f.elements.d.value = ''; f.querySelector('.qerr').textContent = ''; ev.target.blur(); return }
    const pe = ev.target.closest?.('.prop.ed'); if (pe) { pe.querySelector('[data-act=cancel]').click(); return } }
  if (/INPUT|TEXTAREA|SELECT/.test(ev.target.tagName) || ev.target.isContentEditable || ev.metaKey || ev.ctrlKey || ev.altKey) return;
  if (document.querySelector('dialog[open]') || document.querySelector('details.pm[open]')) return;  /* a dialog or menu has the keys */
  const pages = document.querySelectorAll('.side .nav a');
  if (ev.key === '?') { const d = $('#keys'); if (!d || !d.showModal) return; ev.preventDefault();
    $('#keys-n').textContent = pages.length; d.showModal() }
  else if (ev.key === '/') { const q = document.querySelector('main input[type=search]'); if (q) { ev.preventDefault(); q.focus() } }
  else if (/^[1-9]$/.test(ev.key) && pages[+ev.key - 1]) { ev.preventDefault(); pages[+ev.key - 1].click() }  /* click keeps Attendance's hx-boost */
  else if (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') { const b = document.querySelectorAll('.strip .nav-a')[ev.key === 'ArrowLeft' ? 0 : 1]; if (b && !b.disabled) { ev.preventDefault(); b.click() } }
  else if (ev.key === 'n') { const f = document.querySelector('.qa:not(.ed)'); if (f) { ev.preventDefault(); (f.elements.s.value ? f.elements.e : f.elements.s).focus() } }
});

/* an Overview row just opened above the screen: bring it to the top, as the prototype does */
document.addEventListener('htmx:afterSettle', ev => { const r = ev.detail.target?.querySelector?.('.rc-row.open');
  if (r && ev.detail.requestConfig?.elt?.classList?.contains('rc-row') && r.getBoundingClientRect().top < 0) r.scrollIntoView({ block: 'start' }) });

/* ---------- tasks ---------- */
/* New task opens the composer dialog; without script the link opens it as a page */
document.addEventListener('click', ev => {
  const a = ev.target.closest('[data-act]');
  if (a && a.dataset.act === 'newtask') { const d = $('#composer'); if (!d || !d.showModal) return;
    ev.preventDefault(); d.showModal(); d.querySelector('#nt-title')?.focus() }
  else if (a && a.dataset.act === 'dialog') { const d = document.getElementById(a.dataset.d); if (!d || !d.showModal) return;
    ev.preventDefault(); d.showModal(); d.querySelector('input:not([type=hidden]):not([type=checkbox])')?.focus() }  /* Add person, Change password: the link opens a page without script */
  else if (a && a.dataset.act === 'close') a.closest('dialog')?.close();
  /* a pill menu closes when you click elsewhere */
  document.querySelectorAll('details.pm[open]').forEach(d => { if (!d.contains(ev.target)) d.open = false });
});
/* picking who or when updates the pill and closes its menu */
document.addEventListener('change', ev => { const t = ev.target, pm = t.closest('details.pm'); if (!pm) return;
  if (t.type === 'date') { const x = pm.querySelector('input[value=x]'); if (x) x.checked = true }
  const r = pm.querySelector('input[type=radio]:checked'); if (!r) return; const sm = pm.querySelector('summary');
  if (r.name === 'to') { sm.querySelector('.av')?.replaceWith(Object.assign(r.parentNode.querySelector('.av').cloneNode(true), { className: r.parentNode.querySelector('.av').className.replace(/\bs\b/, 'xs') })); sm.querySelector('.pv').textContent = r.dataset.l }
  else { const v = r.value === 'x' ? pm.querySelector('input[type=date]').value : null;
    sm.querySelector('.pv').textContent = v ? `Due ${new Date(v + 'T00:00').toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: 'short' }).replace(',', '')}` : r.dataset.l }
  if (t.type === 'radio' && t.value !== 'x') pm.open = false });
document.addEventListener('keydown', ev => { if (ev.key !== 'Escape') return; const d = document.querySelector('details.pm[open]'); if (d) { d.open = false; d.querySelector('summary').focus(); ev.stopPropagation() } }, true);
/* Updates and Activity: the arrow keys move to the other tab (the inactive one is not in the Tab order) */
let ftabKey = false;
document.addEventListener('keydown', ev => { if (!ev.target.closest?.('.ftabs') || (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight')) return;
  ev.preventDefault(); ev.stopImmediatePropagation(); const b = document.querySelector('.ftabs [aria-selected=false]'); if (b) { ftabKey = true; b.click() } }, true);
document.body.addEventListener('htmx:afterSettle', () => { if (!ftabKey) return; ftabKey = false; document.querySelector('.ftabs [aria-selected=true]')?.focus() });
/* the progress value follows the slider; the change is saved when you let go */
document.addEventListener('input', ev => { const r = ev.target; if (r.id !== 'tp-p') return; r.style.setProperty('--v', r.value + '%'); const b = $('#tp-pv'); if (b) b.textContent = r.value + '%' });

/* keep the picked day centred in the week strip on phones */
htmx.onLoad(el => { const d = el.querySelector?.('.strip .days') || (el.matches?.('.strip .days') && el); const b = d && d.querySelector('[aria-pressed=true]');
  if (b && d.scrollWidth > d.clientWidth) d.scrollLeft = b.offsetLeft - d.offsetLeft - (d.clientWidth - b.offsetWidth) / 2 });
/* autofocus puts the cursor at the end, never selects the text */
htmx.onLoad(el => { const f = el.querySelector?.('[autofocus]'); if (f && f.setSelectionRange && f.value) try { f.setSelectionRange(f.value.length, f.value.length) } catch { /* email fields have no caret API */ } });
/* profile photo: picking a file uploads it */
document.addEventListener('change', ev => { const i = ev.target; if (i.name === 'photo' && i.form?.classList.contains('pf-up') && i.files.length) i.form.submit() });
})();

/* ---------- sidebar width: drag the edge, or arrow keys on it; remembered on this computer ---------- */
(() => { const h = document.getElementById('rsz'); if (!h) return; const DEF = 272, MIN = 200, KEY = 'officeportal.sideW';
  const max = () => Math.max(236, Math.min(420, innerWidth - 760));
  let want = DEF; try { want = +localStorage.getItem(KEY) || DEF } catch (_) {}
  /* "want" is the chosen width; a narrow window shows less without forgetting it */
  const apply = () => { const w = Math.round(Math.max(MIN, Math.min(max(), want))); document.documentElement.style.setProperty('--side-w', w + 'px');
    h.setAttribute('aria-valuemin', MIN); h.setAttribute('aria-valuemax', max()); h.setAttribute('aria-valuenow', w); return w };
  const save = () => { try { localStorage.setItem(KEY, want) } catch (_) {} };
  const set = w => { want = Math.max(MIN, Math.min(max(), w)); apply() };
  let off = null;
  h.addEventListener('pointerdown', e => { if (e.button) return; e.preventDefault(); off = e.clientX - apply(); h.setPointerCapture(e.pointerId); h.classList.add('drag'); document.body.classList.add('resizing') });
  h.addEventListener('pointermove', e => { if (off != null) set(e.clientX - off) });
  const end = () => { if (off == null) return; off = null; h.classList.remove('drag'); document.body.classList.remove('resizing'); save() };
  h.addEventListener('pointerup', end); h.addEventListener('lostpointercapture', end);
  h.addEventListener('dblclick', () => { want = DEF; apply(); save() });
  h.addEventListener('keydown', e => { const w = apply(), to = { ArrowLeft: w - 16, ArrowRight: w + 16, Home: MIN, End: max() }[e.key]; if (to == null) return;
    e.preventDefault(); e.stopPropagation(); set(to); save() });
  addEventListener('resize', apply); apply() })();

/* ---------- a textarea grows with what is typed, never below its starting rows (as the prototype's task title, brief and comments) ---------- */
document.addEventListener('input', ev => { const t = ev.target; if (t.tagName !== 'TEXTAREA') return;
  t.style.height = 'auto'; if (t.scrollHeight > t.clientHeight) t.style.height = t.scrollHeight + 2 + 'px' });
