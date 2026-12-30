/* Fusscut: small client behaviours. Everything that changes data goes to the server through htmx. */
(() => {
const $ = s => document.querySelector(s);
const H12 = document.body.dataset.h12 !== '0';  /* Workspace time format */
const fmtT = m => { const h = Math.floor(m / 60), mm = String(m % 60).padStart(2, '0'); return H12 ? `${(h + 11) % 12 + 1}:${mm} ${h < 12 ? 'am' : 'pm'}` : `${String(h).padStart(2, '0')}:${mm}` };
const fmtD = m => { const h = Math.floor(m / 60), r = m % 60; return h ? (r ? `${h}h ${r}m` : `${h}h`) : `${r}m` };
const nowMin = () => { const d = new Date(new Date().toLocaleString('en-US', { timeZone: document.body.dataset.tz || undefined })); return d.getHours() * 60 + d.getMinutes() };
/* same rules as core/rules.py parse_t */
const parseT = (str, after, arrive, leave) => { str = String(str || '').trim().toLowerCase().replace(/\s+/g, ''); if (!str) return null;
  const m = str.match(/^(\d{1,2})[:.]?(\d{2})?(am|pm|a|p)?$/); if (!m) return null;
  let h = +m[1]; const mm = +(m[2] || 0); if (mm > 59) return null;
  if (m[3]) { if (h < 1 || h > 12) return null; h = h % 12 + (m[3][0] === 'p' ? 12 : 0) }
  else if (h >= 1 && h <= 12 && m[1][0] !== '0') { const am = h % 12 * 60 + mm, pm = am + 720, usual = h >= (arrive ? 7 : 8) && h <= 11 ? am : pm;
    if (leave && h <= 9 && H12) return pm;
    return after == null ? usual : [am, pm].find(c => c > after && (c < 1320 || after >= 1080)) ?? usual }
  return h > 23 ? null : h * 60 + mm };
const isToday = () => $('#myday')?.dataset.today === '1';

/* ---------- toast with undo ---------- */
let tT;
document.body.addEventListener('toast', ev => {
  const { msg, undo, long } = ev.detail; const t = $('#toast');
  t.innerHTML = ''; const s = document.createElement('span'); s.textContent = msg; t.append(s);
  if (undo) { const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Undo';
    b.onclick = () => { t.classList.remove('show'); htmx.ajax('POST', undo, { target: '#main' }) }; t.append(b) }
  t.classList.add('show'); if (t.showPopover) { t.popover = 'manual'; if (t.matches(':popover-open')) t.hidePopover(); t.showPopover() }  /* above an open dialog */
  clearTimeout(tT); tT = setTimeout(() => t.classList.remove('show'), undo || long ? 6000 : 3200);
});

/* ---------- requests: a failure says so, a slow one shows a line, a form already on its way is not sent again ---------- */
const sorry = msg => document.body.dispatchEvent(new CustomEvent('toast', { detail: { msg, long: true } }));
const offline = () => sorry('Couldn’t reach the server. Check your connection and try again.');
document.addEventListener('htmx:sendError', offline);
document.addEventListener('htmx:timeout', offline);
document.addEventListener('htmx:responseError', ev => { const s = ev.detail.xhr.status;
  sorry(s === 403 ? 'This page is out of date. Reload it, then try again.'
    : s === 404 ? 'That isn’t there any more. Reload the page.' : 'Something went wrong. Try again.') });
let flying = 0;
document.addEventListener('htmx:beforeSend', ev => { const { elt, xhr, requestConfig } = ev.detail, bar = $('#busy');
  const form = elt.tagName === 'FORM' && requestConfig.verb === 'post' ? elt : null;
  if (form) form.dataset.sending = '';
  flying++; bar.hidden = false;
  xhr.addEventListener('loadend', () => { if (form) delete form.dataset.sending; bar.hidden = !--flying }) });
document.addEventListener('submit', ev => { if ('sending' in ev.target.dataset) { ev.preventDefault(); ev.stopImmediatePropagation() } }, true);
/* a plain form is on its way once nothing (a confirm dialog) has held it back */
addEventListener('submit', ev => { if (!ev.defaultPrevented && ev.target.method === 'post') ev.target.dataset.sending = '' });
addEventListener('pageshow', () => document.querySelectorAll('form[data-sending]').forEach(f => delete f.dataset.sending));

/* htmx keeps no page copies (historyCacheSize 0); the sign-in page also drops any left from before, so
   Back after signing out never shows the last person's pages */
if (document.body.classList.contains('signin')) sessionStorage.removeItem('htmx-history-cache');

/* a message from the last page (Workspace saves) shows as the same toast */
if ($('#toast').dataset.msg) document.body.dispatchEvent(new CustomEvent('toast', { detail: { msg: $('#toast').dataset.msg } }));
/* ---------- "are you sure?" in the page's own dialog ----------
   data-confirm on a plain form, hx-confirm on an htmx request. The question is the heading, what follows it the
   explanation; data-ok names the button that goes ahead. */
function ask(question, el, go) {
  const d = $('#ask'); if (!d || !d.showModal) { if (confirm(question)) go(); return }
  const cut = question.indexOf('? '), p = d.querySelector('#ask-p'), ok = d.querySelector('[value=ok]');
  d.querySelector('h2').textContent = cut < 0 ? question : question.slice(0, cut + 1);
  p.textContent = cut < 0 ? '' : question.slice(cut + 2); p.hidden = cut < 0;
  ok.textContent = el.dataset.ok || 'Continue'; ok.classList.toggle('red', 'danger' in el.dataset);
  d.returnValue = ''; d.onclose = () => { if (d.returnValue === 'ok') go() };
  d.showModal(); d.querySelector('[value=""]').focus() }  /* Enter alone cancels */
document.addEventListener('submit', ev => { if ('closes' in ev.target.dataset) ev.target.closest('dialog')?.close() });  /* a download leaves the page as it is */
const agreed = new WeakSet();
document.addEventListener('submit', ev => { const f = ev.target, q = f.dataset.confirm; if (!q || agreed.delete(f)) return;
  ev.preventDefault(); const by = ev.submitter; ask(q, f, () => { agreed.add(f); f.requestSubmit(by) }) });
document.addEventListener('htmx:confirm', ev => { if (!ev.detail.question) return;
  ev.preventDefault(); ask(ev.detail.question, ev.detail.elt, () => ev.detail.issueRequest(true)) });

/* Reject opens the reason box with the cursor in it; Cancel closes it (without script it reloads the page) */
document.addEventListener('toggle', ev => { if (ev.target.matches?.('details.lrrej[open]')) ev.target.querySelector('textarea').focus() }, true);
document.addEventListener('click', ev => { const a = ev.target.closest('[data-act=rj-x]'); if (!a) return;
  ev.preventDefault(); const d = a.closest('details'); d.querySelector('form').reset(); d.open = false; d.querySelector('summary').focus() });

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

/* ---------- time picker: hour, minute and am/pm columns under any time field (.tin) ----------
   The field stays the way in: type in it, or step it with the arrows (a minute) and Page Up and Down (an hour).
   The columns are for the mouse and touch, so they take no Tab stop and never take the cursor out of the field.
   On phones the picker is a bottom sheet and the keyboard stays down until "Type". */
const TP = { i: null, v: null, was: '', sent: '', nav: false, sheet: false, scrim: null, hop: false };
const phone = matchMedia('(max-width:760px)');
const pad = n => String(n).padStart(2, '0');
const isTin = i => i.classList && i.classList.contains('tin');
/* an end time (an entry's To, office Out) has to come after its start */
const arrives = i => i.dataset.tp === 'in' || i.dataset.tp === 'start';
const tpAfter = i => { if (i.name === 'e') return parseT(i.form.elements.s.value);
  return i.dataset.tp === 'out' ? parseT(i.closest('.afs').querySelector('[data-tp=in]')?.value, null, true) : null };
/* what a bare hour in this field is read against; nobody leaves the office before 8 am */
const tpFloor = i => i.dataset.tp === 'out' ? Math.max(tpAfter(i) ?? 0, 480) : tpAfter(i);
const readT = (i, str = i.value) => parseT(str, tpFloor(i), arrives(i), i.dataset.tp === 'out');
const tpToday = i => i.dataset.tp !== 'start' && isToday();  /* "Now" means something only on today */
/* where the columns open for an empty field; nothing is filled in until you pick */
function tpBase(i) { if (TP.v != null) return TP.v; const a = tpAfter(i), end = i.name === 'e' || i.dataset.tp === 'out';
  if (tpToday(i) && (end || i.dataset.tp) && (a == null || nowMin() > a)) return nowMin();
  return a != null ? Math.min(1439, a + 60) : i.dataset.tp === 'out' ? 1020 : 540 }
function tpBuild() { const p = $('#tpop');
  const col = (name, values, text) => `<div class="tp-col" data-col="${name}" role="group" aria-label="${{ h: 'Hour', m: 'Minute', p: 'am or pm' }[name]}">${values.map(x => `<button type="button" tabindex="-1" data-x="${x}">${text(x)}</button>`).join('')}</div>`;
  p.className = 'tpop' + (H12 ? '' : ' h24') + (TP.sheet ? ' sheet' : '');
  p.innerHTML = '<div class="tp-t"><b></b><span></span></div><div class="tp-cols">'
    + col('h', [...Array(H12 ? 12 : 24).keys()].map(x => H12 ? x + 1 : x), x => H12 ? x : pad(x))
    + col('m', [...Array(60).keys()], pad) + (H12 ? col('p', [0, 1], x => x ? 'pm' : 'am') : '')
    + '</div><div class="tp-f">' + (tpToday(TP.i) ? '<button type="button" class="tp-now" tabindex="-1" data-tp-act="now"></button>' : '')
    + '<button type="button" class="btn sm" tabindex="-1" data-tp-act="done">Done</button></div>'
    + (TP.sheet ? '<button type="button" class="tp-type" data-tp-act="type">Type</button>' : '') }
function tpMark() { const p = $('#tpop'), v = TP.v, a = tpAfter(TP.i), base = tpBase(TP.i), h = Math.floor(base / 60), mm = base % 60, pm = h >= 12 ? 1 : 0, lo = a ?? -1;
  p.querySelector('.tp-t b').textContent = v != null ? fmtT(v) : '–';
  p.querySelector('.tp-t span').textContent = a != null && v != null && v > a ? fmtD(v - a) : '';
  const at = { h: H12 ? h % 12 || 12 : h, m: mm, p: pm };
  const gone = { h: x => (H12 ? x % 12 + 12 : x) * 60 + 59 <= lo,  /* in 12-hour, gone only if gone in the afternoon too */ m: x => h * 60 + x <= lo, p: x => x * 720 + 719 <= lo };
  p.querySelectorAll('.tp-col button').forEach(b => { const c = b.parentNode.dataset.col, x = +b.dataset.x;
    b.toggleAttribute('data-at', x === at[c]); b.setAttribute('aria-pressed', v != null && x === at[c]); b.disabled = gone[c](x) });
  const now = p.querySelector('.tp-now'); if (now) { now.textContent = 'Now · ' + fmtT(nowMin()); now.disabled = nowMin() <= lo } }
/* bring the hour and minute near the top of their columns; picking never moves them */
function tpReveal() { $('#tpop').querySelectorAll('.tp-col').forEach(c => { const b = c.querySelector('[data-at]'); if (b) c.scrollTop = b.offsetTop - 2 * (b.offsetHeight + 2) }) }
function tpSet(m) { const a = tpAfter(TP.i); if (a != null && m <= a) m = a + 1;
  TP.v = Math.max(0, Math.min(1439, m)); TP.i.value = fmtT(TP.v); TP.nav = true; tpMark() }
function tpPlace() { const p = $('#tpop'), r = TP.i.getBoundingClientRect();
  if (TP.sheet) { p.style.left = p.style.top = ''; document.body.style.paddingBottom = p.offsetHeight + 'px'; scrollBy({ top: r.top - 72, behavior: 'instant' }); return }  /* the field stays above the sheet */
  p.style.left = (Math.max(8, Math.min(r.left, document.documentElement.clientWidth - p.offsetWidth - 8)) + scrollX) + 'px';
  const a = (TP.i.closest('.qtm') || TP.i).getBoundingClientRect();  /* clear of From and To both, so either stays clickable */
  const up = a.bottom + p.offsetHeight + 14 > innerHeight && a.top > p.offsetHeight + 14;
  p.style.top = ((up ? a.top - p.offsetHeight - 6 : a.bottom + 6) + scrollY) + 'px';
  if (!up) p.scrollIntoView({ block: 'nearest', behavior: 'instant' }) }
function tpOpen(i) { if (TP.i === i) return; tpClose();
  Object.assign(TP, { i, v: readT(i), p: null, was: i.value, sent: i.value, nav: false, sheet: phone.matches });
  if (TP.sheet) { i.dataset.im = i.getAttribute('inputmode') || ''; i.setAttribute('inputmode', 'none');
    TP.scrim = Object.assign(document.createElement('div'), { className: 'tp-scrim' }); document.body.append(TP.scrim) }
  tpBuild(); $('#tpop').hidden = false; i.setAttribute('aria-expanded', 'true'); i.setAttribute('aria-controls', 'tpop');
  tpMark(); tpPlace(); tpReveal() }
function tpHide() { const p = $('#tpop'); if (p) p.hidden = true; TP.scrim?.remove(); TP.scrim = null; document.body.style.paddingBottom = '' }
/* closing keeps what was picked. A value set by the columns raises no change event of its own, so one is raised
   here: office time saves on change */
function tpClose(keep = true) { const i = TP.i; if (!i) return; TP.i = null; tpHide();
  i.setAttribute('aria-expanded', 'false');
  if ('im' in i.dataset) { i.dataset.im ? i.setAttribute('inputmode', i.dataset.im) : i.removeAttribute('inputmode'); delete i.dataset.im }
  if (!keep || !i.isConnected) return;
  const m = readT(i), same = x => readT(i, x) ?? x.trim();
  if (i.name === 's' && m != null) { const e = parseT(i.form.elements.e.value); if (e != null && e <= m) i.form.elements.e.value = '' }
  if (same(i.value) !== same(TP.sent)) i.dispatchEvent(new Event('change', { bubbles: true })) }
function tpDone() { const i = TP.i; if (!i) return;
  if (i.name === 's' || i.name === 'e') { tpClose(); i.form.elements[i.name === 's' ? 'e' : 'd'].focus() } else i.blur() }
document.addEventListener('focusin', ev => { if (isTin(ev.target) && !TP.hop) tpOpen(ev.target) });
document.addEventListener('click', ev => { if (isTin(ev.target)) tpOpen(ev.target) });  /* again after Done or Esc left the cursor here */
document.addEventListener('focusout', ev => { const i = ev.target; if (!isTin(i) || TP.hop) return;
  const m = readT(i); if (m != null) i.value = fmtT(m); if (TP.i === i) tpClose() });
document.addEventListener('change', ev => { if (ev.target === TP.i) TP.sent = ev.target.value }, true);
document.addEventListener('mousedown', ev => { if (ev.target === TP.scrim) { ev.preventDefault(); TP.i.blur() } else if (ev.target.closest?.('#tpop')) ev.preventDefault() });
document.addEventListener('click', ev => { const b = ev.target.closest?.('#tpop button'); if (!b || !TP.i || b.disabled) return;
  const act = b.dataset.tpAct;
  if (act === 'done') tpDone();
  else if (act === 'now') { tpSet(nowMin()); tpReveal() }
  else if (act === 'type') { const i = TP.i; tpHide(); TP.hop = true; i.setAttribute('inputmode', 'text'); i.blur(); i.focus(); TP.hop = false }  /* focus again, so the keyboard comes up */
  else { const x = +b.dataset.x, c = b.parentNode.dataset.col, base = tpBase(TP.i), h = Math.floor(base / 60), mm = base % 60;
    if (c === 'm') tpSet(h * 60 + x);
    else if (c === 'p') { TP.p = x; tpSet((h % 12 + x * 12) * 60 + mm) }
    else if (!H12) tpSet(x * 60 + mm);
    else {  /* am or pm as typing the hour would read it, unless you tapped one; never a half that has already passed */
      let half = TP.p ?? (readT(TP.i, `${x}:59`) >= 720 ? 1 : 0);
      if ((x % 12 + half * 12) * 60 + 59 <= (tpAfter(TP.i) ?? -1)) half = 1;
      tpSet((x % 12 + half * 12) * 60 + mm) } } });
document.addEventListener('input', ev => { const i = ev.target; if (i !== TP.i) return; const m = readT(i); TP.nav = false; TP.p = null;
  if (m == null && i.value.trim()) return; TP.v = m; tpMark(); tpReveal() });
document.addEventListener('keydown', ev => { const i = ev.target; if (!isTin(i)) return;
  const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 60, PageUp: -60 }[ev.key];
  if (TP.i !== i || $('#tpop').hidden) { if (ev.key === 'ArrowDown') { ev.preventDefault(); TP.i = null; tpOpen(i) } return }
  if (step) { ev.preventDefault(); tpSet(TP.v == null ? tpBase(i) : TP.v + step); tpReveal() }
  else if (ev.key === 'Enter' && TP.nav) { ev.preventDefault(); ev.stopImmediatePropagation(); tpDone() }
  else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation(); i.value = TP.was; tpClose(false) } }, true);
addEventListener('resize', () => { if (TP.i && (!TP.sheet || !phone.matches)) tpClose() });  /* a phone's own bars resize the window */
document.addEventListener('htmx:beforeSwap', ev => { if (TP.i && ev.detail.target.contains(TP.i)) tpClose(false);
  /* htmx puts the cursor back after a swap: not into a time field whose own save this is, or its picker reopens */
  const a = document.activeElement; if (isTin(a) && ev.detail.requestConfig?.elt?.contains(a)) a.blur() });

/* ---------- date picker: one month under any date field (input[data-dp]) ----------
   Without script the field stays the browser's own. With it, the field becomes one you can type in
   ("16 dec", "tomorrow"), and a hidden input of the same name carries the ISO date the server reads;
   text that is not a date goes as typed, for the server to refuse. One click picks and closes.
   The month's name switches to months and years. The footer describes the day under the pointer. */
const DP = { i: null, o: null, p: null, scrim: null, at: null, months: false, was: '', nav: false, hop: false };
const WSD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'], MOS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MOL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const dDay = (y, m, d) => new Date(y, m, d, 12);  /* noon, so daylight saving never moves a day */
const dAdd = (d, k) => dDay(d.getFullYear(), d.getMonth(), d.getDate() + k);
const dMonths = (d, k) => dDay(d.getFullYear(), d.getMonth() + k, Math.min(d.getDate(), dDay(d.getFullYear(), d.getMonth() + k + 1, 0).getDate()));
const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const fromIso = s => { const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(s || ''); if (!m) return null; const d = dDay(+m[1], m[2] - 1, +m[3]); return iso(d) === s ? d : null };
const dOffice = i => ({ today: fromIso(i.dataset.today), min: fromIso(i.dataset.min), first: +i.dataset.first,
  weekend: i.dataset.weekend.split(',').filter(Boolean).map(Number), holidays: JSON.parse(i.dataset.holidays),
  extra: (i.dataset.extra || '').split(',').filter(Boolean) });
/* one of the office's weekend days, unless the office works it as an extra working day */
const dWeekend = (d, o) => o.weekend.includes(d.getDay()) && !o.extra.includes(iso(d));
const fmtDay = (d, o) => `${WSD[d.getDay()]} ${pad(d.getDate())} ${MOS[d.getMonth()]}${d.getFullYear() !== o.today.getFullYear() ? ' ' + d.getFullYear() : ''}`;
const dAway = (d, o) => { const k = Math.round((d - o.today) / 864e5); return k === 0 ? 'today' : k === 1 ? 'tomorrow' : k === -1 ? 'yesterday' : k > 0 ? `in ${k} days` : `${-k} days ago` };
/* "today", "tomorrow" (the next working day), "fri", "16", "16 dec", "dec 16 2027", "16/12", ISO.
   Without a year or month it is the next such day from today; numbers read day first, as the app writes them */
function parseDay(s, o) {
  s = s.trim().toLowerCase(); if (!s) return null;
  if (fromIso(s)) return fromIso(s);
  if (s === 'today') return o.today;
  if (s === 'tomorrow') { let d = o.today; for (let k = 0; k < 60; k++) { d = dAdd(d, 1); if (!dWeekend(d, o) && !(iso(d) in o.holidays)) break } return d }
  const rest = s.replace(/\b(sun|mon|tue|wed|thu|fri|sat)[a-z]*/g, '').replace(/(\d)(st|nd|rd|th)\b/g, '$1');
  const nums = rest.match(/\d+/g)?.map(Number) || [], words = rest.match(/[a-z]+/g) || [];
  const wd = WSD.findIndex(x => new RegExp(`\\b${x.toLowerCase()}`).test(s));
  if (!nums.length) return wd >= 0 && !words.length ? dAdd(o.today, (wd - o.today.getDay() + 7) % 7 || 7) : null;
  const mi = words.length ? MOL.findIndex(x => words[0].length > 2 && x.toLowerCase().startsWith(words[0])) : -1;
  if (words.length > 1 || (words.length && mi < 0) || nums.length > (mi >= 0 ? 2 : 3)) return null;
  const d = nums[0], month = mi >= 0 ? mi : nums.length > 1 ? nums[1] - 1 : null, given = nums[mi >= 0 ? 1 : 2];
  const y = given == null ? o.today.getFullYear() : given < 100 ? 2000 + given : given;
  const make = (y, m) => { const x = dDay(y, m, d); return m >= 0 && m < 12 && x.getDate() === d ? x : null };
  const out = make(y, month ?? o.today.getMonth());
  if (given != null || (out && out >= o.today)) return out;
  return month != null ? make(y + 1, month) : make(y, o.today.getMonth() + 1) || (o.today.getMonth() === 11 ? make(y + 1, 0) : null) }

/* the field people see, in front of the input the form sends */
function dpUpgrade(src) { if (src.type !== 'date') return;
  const o = dOffice(src), raw = src.getAttribute('value') || '', d = fromIso(raw);
  const i = Object.assign(document.createElement('input'), { className: 'din', value: d ? fmtDay(d, o) : raw, placeholder: src.dataset.hint || '16 Dec', autocomplete: 'off', required: src.required });
  i.setAttribute('aria-label', src.getAttribute('aria-label')); i.setAttribute('role', 'combobox'); i.setAttribute('aria-haspopup', 'dialog'); i.setAttribute('aria-expanded', 'false');
  const focus = src.hasAttribute('autofocus'); src.removeAttribute('autofocus'); src.required = false;
  src.type = 'hidden'; src.value = raw; i.real = src;  /* not .src, which an input already has */ src.before(i); if (focus) i.focus() }
htmx.onLoad(el => el.querySelectorAll('input[type=date][data-dp]').forEach(dpUpgrade));

const dpValue = () => fromIso(DP.i.real.value);
function dpStore(i, v) { if (i.real.value === v) return; i.real.value = v; i.real.dispatchEvent(new Event('change', { bubbles: true })) }
function dpSay(d) { const o = DP.o, v = dpValue(), name = d && o.holidays[iso(d)];
  const text = !d ? '' : v && iso(v) === iso(d) ? name || (dWeekend(d, o) ? 'Weekend' : o.extra.includes(iso(d)) ? 'Extra working day' : dAway(d, o)) : `${name || fmtDay(d, o)}, ${dAway(d, o)}`;
  const s = DP.p.querySelector('.dp-say'); s.textContent = text; s.title = text }
function dpDraw() { const o = DP.o, p = DP.p, v = dpValue(), at = DP.at, y = at.getFullYear(), min = o.min;
  const grid = p.querySelector('.dp-grid'), title = p.querySelector('.dp-title');
  const [prev, next] = p.querySelectorAll('.dp-step');
  title.textContent = DP.months ? y : `${MOL[at.getMonth()]} ${y}`;
  title.setAttribute('aria-label', `${title.textContent}, ${DP.months ? 'back to days' : 'choose month and year'}`);
  prev.setAttribute('aria-label', DP.months ? 'Previous year' : 'Previous month'); next.setAttribute('aria-label', DP.months ? 'Next year' : 'Next month');
  prev.disabled = !!min && (DP.months ? y <= min.getFullYear() : at <= min);
  const height = grid.offsetHeight;
  grid.textContent = ''; grid.className = 'dp-grid' + (DP.months ? ' months' : ''); grid.style.minHeight = DP.months && height ? height + 'px' : '';
  const cell = (text, cls, data) => { const b = Object.assign(document.createElement('button'), { type: 'button', tabIndex: -1, textContent: text, className: cls }); Object.assign(b.dataset, data); grid.append(b); return b };
  if (DP.months) MOS.forEach((m, k) => { const b = cell(m, '', { month: k }); b.disabled = !!min && dDay(y, k + 1, 0) < min; b.setAttribute('aria-pressed', !!v && v.getFullYear() === y && v.getMonth() === k) });
  else {
    for (let k = 0; k < 7; k++) grid.append(Object.assign(document.createElement('span'), { className: 'dp-w', textContent: WSD[(o.first + k) % 7][0] }));
    for (let k = 0; k < (at.getDay() - o.first + 7) % 7; k++) grid.append(document.createElement('span'));
    for (let d = at; d.getMonth() === at.getMonth(); d = dAdd(d, 1)) {
      const key = iso(d), name = o.holidays[key];
      const b = cell(d.getDate(), [dWeekend(d, o) || name ? 'dp-off' : '', name ? 'dp-hol' : '', key === iso(o.today) ? 'dp-today' : ''].join(' ').trim(), { day: key });
      b.disabled = !!min && d < min; b.setAttribute('aria-pressed', !!v && key === iso(v)); b.setAttribute('aria-label', fmtDay(d, o) + (name ? ', ' + name : '')) }
  }
  dpSay(v) }
function dpShow() { const v = dpValue() || DP.o.today, m = DP.o.min && v < DP.o.min ? DP.o.min : v; DP.at = dDay(m.getFullYear(), m.getMonth(), 1); DP.months = false; dpDraw() }
function dpPlace() { const p = DP.p; if (!p) return;
  if (p.classList.contains('sheet')) return;
  const r = DP.i.getBoundingClientRect();
  const up = r.bottom + p.offsetHeight + 14 > innerHeight && r.top > p.offsetHeight + 14;
  p.style.left = Math.max(8, Math.min(r.left, document.documentElement.clientWidth - p.offsetWidth - 8)) + 'px';
  p.style.top = Math.max(8, up ? r.top - p.offsetHeight - 6 : Math.min(r.bottom + 6, innerHeight - p.offsetHeight - 8)) + 'px' }
function dpClick(ev) { ev.stopPropagation();  /* a dialog around the field stays open */
  const b = ev.target.closest('button'); if (!b || b.disabled) return;
  const i = DP.i, act = b.dataset.act;
  if (b.dataset.day || act === 'today') dpPick(b.dataset.day || iso(DP.o.today));
  else if (act === 'title') { DP.months = !DP.months; dpDraw() }
  else if (act === 'step') { DP.at = dMonths(DP.at, +b.dataset.k * (DP.months ? 12 : 1)); dpDraw() }
  else if (b.dataset.month) { DP.at = dDay(DP.at.getFullYear(), +b.dataset.month, 1); DP.months = false; dpDraw() }
  else if (act === 'type') { dpHide(); DP.hop = true; i.setAttribute('inputmode', 'text'); i.blur(); i.focus(); DP.hop = false }
  if (DP.i && DP.p) dpPlace() }
function dpOpen(i) { if (DP.i === i && DP.p) return; dpClose(); tpClose();
  const sheet = phone.matches;
  Object.assign(DP, { i, o: dOffice(i.real), was: i.real.value, nav: false });
  /* inside the dialog that holds the field, or it could not be clicked; the top layer lets it out of its edges */
  const host = i.closest('dialog') || document.body;
  const p = DP.p = Object.assign(document.createElement('div'), { className: 'tpop dpop' + (sheet ? ' sheet' : ''), id: 'dpop', popover: 'manual' });
  p.setAttribute('role', 'dialog'); p.setAttribute('aria-label', 'Choose a date');
  p.innerHTML = '<div class="dp-h"><button type="button" class="dp-title" tabindex="-1" data-act="title"></button><span><button type="button" class="dp-step" tabindex="-1" data-act="step" data-k="-1">‹</button><button type="button" class="dp-step" tabindex="-1" data-act="step" data-k="1">›</button></span></div>'
    + '<div class="dp-grid"></div><div class="tp-f"><button type="button" class="tp-now" tabindex="-1" data-act="today">Today</button><span class="dp-say" aria-live="polite"></span></div>'
    + (sheet ? '<button type="button" class="tp-type" data-act="type">Type</button>' : '');
  p.addEventListener('click', dpClick);
  p.addEventListener('mousedown', ev => ev.preventDefault());
  p.addEventListener('pointerover', ev => { const b = ev.target.closest('[data-day]'); if (b) dpSay(fromIso(b.dataset.day)) });
  p.addEventListener('pointerout', ev => { if (ev.target.closest('[data-day]') && !ev.relatedTarget?.closest?.('[data-day]')) dpSay(dpValue()) });
  if (sheet) { i.dataset.im = i.getAttribute('inputmode') || ''; i.setAttribute('inputmode', 'none');
    DP.scrim = Object.assign(document.createElement('div'), { className: 'tp-scrim', popover: 'manual' });
    DP.scrim.addEventListener('mousedown', ev => ev.preventDefault());
    DP.scrim.addEventListener('click', ev => { ev.stopPropagation(); i.blur(); dpClose() });
    host.append(DP.scrim); DP.scrim.showPopover() }
  host.append(p); p.showPopover(); i.setAttribute('aria-expanded', 'true'); i.setAttribute('aria-controls', 'dpop');
  dpShow(); if (sheet) { document.body.style.paddingBottom = p.offsetHeight + 'px'; scrollBy({ top: i.getBoundingClientRect().top - 72, behavior: 'instant' }) } else dpPlace() }
function dpHide() { DP.p?.remove(); DP.scrim?.remove(); DP.p = DP.scrim = null; document.body.style.paddingBottom = '' }
function dpClose() { const i = DP.i; if (!i) return; dpHide(); DP.i = null;
  i.setAttribute('aria-expanded', 'false'); i.removeAttribute('aria-controls');
  if ('im' in i.dataset) { i.dataset.im ? i.setAttribute('inputmode', i.dataset.im) : i.removeAttribute('inputmode'); delete i.dataset.im }
  const d = fromIso(i.real.value); if (d) i.value = fmtDay(d, dOffice(i.real)) }
function dpPick(v) { const i = DP.i, sheet = DP.p?.classList.contains('sheet');
  dpStore(i, v); dpClose();  /* stored first: closing writes the field from what is stored */
  if (sheet) i.blur() }
const isDin = i => i.classList && i.classList.contains('din');
document.addEventListener('focusin', ev => { if (isDin(ev.target) && !DP.hop) dpOpen(ev.target) });
document.addEventListener('click', ev => { if (isDin(ev.target)) dpOpen(ev.target) });  /* again after a pick or Esc left the cursor here */
document.addEventListener('focusout', ev => { if (ev.target === DP.i && !DP.hop) dpClose() });
document.addEventListener('input', ev => { const i = ev.target; if (!isDin(i)) return;
  const o = dOffice(i.real), d = parseDay(i.value, o); DP.nav = false;
  dpStore(i, d ? iso(d) : i.value.trim()); if (DP.i === i && DP.p) { dpShow(); dpPlace() } });
document.addEventListener('keydown', ev => { const i = ev.target; if (!isDin(i)) return;
  const step = { ArrowDown: d => dAdd(d, 1), ArrowUp: d => dAdd(d, -1), PageDown: d => dMonths(d, 1), PageUp: d => dMonths(d, -1) }[ev.key];
  if (DP.i !== i || !DP.p) { if (ev.key === 'ArrowDown') { ev.preventDefault(); DP.i = null; dpOpen(i) } return }
  if (step) { ev.preventDefault(); const v = dpValue(); let d = v ? step(v) : DP.o.today; if (DP.o.min && d < DP.o.min) d = DP.o.min;
    DP.nav = true; i.value = fmtDay(d, DP.o); dpStore(i, iso(d)); dpShow(); dpPlace() }
  else if (ev.key === 'Enter' && DP.nav) { ev.preventDefault(); ev.stopImmediatePropagation(); dpPick(i.real.value) }
  else if (ev.key === 'Enter') dpClose();  /* and the form takes the Enter */
  else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation();
    const d = fromIso(DP.was); i.value = d ? fmtDay(d, DP.o) : DP.was; dpStore(i, DP.was); dpClose() } }, true);
addEventListener('scroll', ev => { if (DP.p && !DP.p.contains(ev.target)) dpPlace() }, true);
addEventListener('resize', () => { if (DP.p && (!DP.p.classList.contains('sheet') || !phone.matches)) dpClose() });
document.addEventListener('htmx:beforeSwap', ev => { if (DP.i && ev.detail.target.contains(DP.i)) dpClose() });

/* ---------- dropdowns: the app's own list over each <select>, matching the pickers ----------
   The select stays in the form and holds the value; picking sets it and raises its change event. Phones and
   touch screens (see the stylesheet), and pages without script, keep the browser's own list. */
const DD = { s: null, b: null, p: null, hit: [], at: -1, typed: '', t: 0 };
const make = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || '', textContent: text || '' });
/* what an option shows: status icons, a task's swatch and ID, a person's face; otherwise its words */
function ddParts(s, o, closed) { const d = o.dataset, out = [];
  if ('st' in d) { if (/^(todo|doing|blocked|done)$/.test(d.st)) out.push(make('span', 'st ' + d.st)); else if (!closed) out.push(make('span', 'dd-gap')) }
  if (s.closest('.qtask') && !closed) { const sw = make('span', 'dd-sw'); sw.style.background = d.c || ''; out.push(sw) }
  if (d.code) out.push(make('span', 'dd-id', d.code), make('span', 'dd-t', o.textContent.slice(o.textContent.indexOf('· ') + 2)));
  else if (d.name) { const face = s.parentNode.parentNode.querySelector(`template[data-face="${o.value}"]`)?.content.firstElementChild.cloneNode(true);
    if (face) { if (closed) face.classList.replace('s', 'xs'); out.push(face) }
    const t = make('span', 'dd-t', d.name); if (d.sub && !closed) t.append(make('em', '', d.sub)); out.push(t) }
  else out.push(make('span', 'dd-t', 'search' in s.dataset ? o.textContent.replace(/_/g, ' ') : o.textContent));
  return out }
function ddFace(b, s) { const o = s.selectedOptions[0]; b.textContent = ''; if (!o) return;
  b.append(...ddParts(s, o, true)) }
function ddUpgrade(s) { if (s.parentNode.classList.contains('dd')) return;
  const label = s.id && document.querySelector(`label[for="${s.id}"]`);
  s.dataset.label = s.getAttribute('aria-label') || label?.textContent || '';
  const w = make('span', 'dd'), b = Object.assign(make('button', 'ddb'), { type: 'button', id: `${s.id || 'dd-' + s.name}-b` });
  b.setAttribute('role', 'combobox'); b.setAttribute('aria-label', s.dataset.label); b.setAttribute('aria-haspopup', 'listbox'); b.setAttribute('aria-expanded', 'false');
  if (s.hasAttribute('aria-describedby')) b.setAttribute('aria-describedby', s.getAttribute('aria-describedby'));
  s.before(w); w.append(b, s); if (label) label.htmlFor = b.id;
  b.sel = s; ddFace(b, s); s.addEventListener('change', () => ddFace(b, s));
  if (s.hasAttribute('autofocus')) setTimeout(() => b.focus(), 30) }
htmx.onLoad(el => el.querySelectorAll('select').forEach(ddUpgrade));
const ddHolder = () => DD.p.querySelector('.dd-find') || DD.b;
function ddMark(i, scroll = true) { const list = DD.p.querySelector('.dd-list'); DD.at = i;
  [...list.querySelectorAll('.ddo')].forEach((r, k) => r.classList.toggle('at', k === i));
  const r = list.querySelectorAll('.ddo')[i]; if (!r) { ddHolder().removeAttribute('aria-activedescendant'); return }
  ddHolder().setAttribute('aria-activedescendant', r.id);
  if (scroll) { if (r.offsetTop < list.scrollTop) list.scrollTop = r.offsetTop; else if (r.offsetTop + r.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = r.offsetTop + r.offsetHeight - list.clientHeight } }
const ddText = o => o.textContent.toLowerCase().replace(/_/g, ' ');
function ddDraw(q = '') { const s = DD.s, list = DD.p.querySelector('.dd-list'); list.textContent = '';
  DD.hit = [...s.options].filter(o => !o.hidden && (!q || ddText(o).includes(q.trim().toLowerCase())));  // a hidden option is a prompt, never a choice
  DD.hit.forEach((o, k) => { const r = make('div', 'ddo'); r.id = 'ddo-' + k; r.setAttribute('role', 'option'); r.setAttribute('aria-selected', o.selected); r.append(...ddParts(s, o)); list.append(r) });
  if (!DD.hit.length) list.append(make('p', 'dd-none', s.dataset.none || 'Nothing matches'));
  ddMark(DD.hit.length ? Math.max(0, DD.hit.findIndex(o => o.selected)) : -1) }
function ddPlace() { const p = DD.p, r = DD.b.getBoundingClientRect();
  p.style.minWidth = Math.min(r.width, 360) + 'px';
  const up = r.bottom + p.offsetHeight + 14 > innerHeight && r.top > p.offsetHeight + 14;
  p.style.left = Math.max(8, Math.min(r.left, document.documentElement.clientWidth - p.offsetWidth - 8)) + 'px';
  p.style.top = Math.max(8, up ? r.top - p.offsetHeight - 6 : Math.min(r.bottom + 6, innerHeight - p.offsetHeight - 8)) + 'px' }
function ddOpen(b) { ddClose(); tpClose(); dpClose(); b.focus();
  const s = b.sel, p = make('div', 'ddm'); p.popover = 'manual'; p.id = 'ddm';
  if ('search' in s.dataset) { const f = Object.assign(make('input', 'dd-find'), { placeholder: s.dataset.search, autocomplete: 'off' });
    f.setAttribute('role', 'combobox'); f.setAttribute('aria-expanded', 'true'); f.setAttribute('aria-controls', 'dd-list'); f.setAttribute('aria-label', s.dataset.search);
    f.addEventListener('input', () => { ddDraw(f.value); ddPlace() }); p.append(f) }
  const list = make('div', 'dd-list'); list.id = 'dd-list'; list.setAttribute('role', 'listbox'); list.setAttribute('aria-label', s.dataset.label); p.append(list);
  p.addEventListener('mousedown', ev => { if (!ev.target.matches('input')) ev.preventDefault() });
  p.addEventListener('pointermove', ev => { const r = ev.target.closest('.ddo'); if (r) { p.classList.remove('kb'); ddMark([...list.children].indexOf(r), false) } });
  p.addEventListener('click', ev => { ev.preventDefault(); ev.stopPropagation(); const r = ev.target.closest('.ddo'); if (r) ddPick([...list.children].indexOf(r)) });
  p.addEventListener('focusout', ddLeft);
  Object.assign(DD, { s, b, p });
  (b.closest('dialog') || document.body).append(p); p.showPopover(); b.setAttribute('aria-expanded', 'true'); b.setAttribute('aria-controls', 'dd-list');
  ddDraw(); ddPlace(); const r = list.querySelector('.at'); if (r) list.scrollTop = r.offsetTop - (list.clientHeight - r.offsetHeight) / 2;
  p.querySelector('.dd-find')?.focus() }
function ddClose(back) { const { b, p } = DD; if (!p) return; DD.p = null;
  b.setAttribute('aria-expanded', 'false'); b.removeAttribute('aria-controls'); b.removeAttribute('aria-activedescendant');
  if (back) b.focus(); p.remove() }
function ddPick(k) { const o = DD.hit[k], s = DD.s; if (!o) return; ddClose(true);
  if (s.value !== o.value) { s.value = o.value; s.dispatchEvent(new Event('change', { bubbles: true })) } }
function ddLeft(ev) { if (DD.p && ev.relatedTarget !== DD.b && !DD.p.contains(ev.relatedTarget)) ddClose() }
document.addEventListener('focusout', ev => { if (ev.target === DD.b) ddLeft(ev) });
document.addEventListener('mousedown', ev => { if (DD.p && !DD.p.contains(ev.target) && !DD.b.contains(ev.target)) ddClose() });  /* Safari gives buttons no focus */
document.addEventListener('click', ev => { const b = ev.target.closest?.('.ddb'); if (!b) return; ev.preventDefault();
  if (DD.p && DD.b === b) ddClose(); else ddOpen(b) });
document.addEventListener('keydown', ev => { const k = ev.key, own = ev.target.closest?.('.ddb'), open = DD.p && (ev.target === DD.b || DD.p.contains(ev.target));
  if (!own && !open || ev.metaKey || ev.ctrlKey || ev.altKey) return;
  const search = ev.target.matches('.dd-find'), letter = k.length === 1 && k !== ' ';
  const took = () => { ev.preventDefault(); ev.stopPropagation() };
  if (!open) { if (['Enter', ' ', 'ArrowDown', 'ArrowUp'].includes(k)) { took(); ddOpen(own); DD.p.classList.add('kb'); return }
    if (k === 'ArrowLeft' || k === 'ArrowRight') { ev.stopPropagation(); return }
    if (!letter) return; ddOpen(own) }
  DD.p.classList.add('kb');
  const last = DD.hit.length - 1, to = { ArrowDown: Math.min(last, DD.at + 1), ArrowUp: Math.max(0, DD.at - 1), PageDown: Math.min(last, DD.at + 6), PageUp: Math.max(0, DD.at - 6) }[k]
    ?? (search ? undefined : { Home: 0, End: last }[k]);
  if (to !== undefined) { took(); ddMark(to) }
  else if (k === 'Enter' || k === ' ' && !search) { took(); ddPick(DD.at) }
  else if (k === 'Escape') { took(); ddClose(true) }
  else if (k === 'Tab') ddClose(true)
  else if (letter && !DD.p.querySelector('.dd-find')) { took(); clearTimeout(DD.t); DD.typed += k.toLowerCase(); DD.t = setTimeout(() => DD.typed = '', 700);
    const i = DD.hit.findIndex(o => ddText(o).startsWith(DD.typed)); if (i >= 0) ddMark(i) }
  else if (letter || k === ' ') ev.stopPropagation() }, true);
addEventListener('scroll', ev => { if (DD.p && !DD.p.contains(ev.target)) ddPlace() }, true);
addEventListener('resize', () => ddClose());
document.addEventListener('htmx:beforeSwap', ev => { if (DD.p && ev.detail.target.contains(DD.b)) ddClose() });
/* htmx puts focus back before the new buttons exist, so a dropdown's is put back once they do */
let ddKeep = null;
document.addEventListener('htmx:beforeSwap', ev => { const a = document.activeElement; if (a?.classList.contains('ddb') && ev.detail.target.contains(a)) ddKeep = a.id });
document.addEventListener('htmx:afterSettle', () => { if (!ddKeep) return; document.getElementById(ddKeep)?.focus(); ddKeep = null });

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
  else if (a && a.dataset.act === 'load') { const d = $('#sdlg'); if (!d || !d.showModal || ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
    ev.preventDefault(); htmx.ajax('GET', a.getAttribute('href'), { target: '#sdlg', swap: 'innerHTML', source: '#sdlg' }) }  /* Stationery's short forms: each opens here from its own address, a page without script */
  else if (a && a.dataset.act === 'close') a.closest('dialog')?.close();
  /* a pill menu closes when you click elsewhere */
  document.querySelectorAll('details.pm[open]').forEach(d => { if (!d.contains(ev.target)) d.open = false });
});
/* picking who updates the pill and closes its menu */
document.addEventListener('change', ev => { const r = ev.target, pm = r.closest('details.pm'); if (!pm || r.name !== 'to') return;
  const sm = pm.querySelector('summary'), av = r.parentNode.querySelector('.av');
  sm.querySelector('.av')?.replaceWith(Object.assign(av.cloneNode(true), { className: av.className.replace(/\bs\b/, 'xs') })); sm.querySelector('.pv').textContent = r.dataset.l;
  pm.open = false });
document.addEventListener('keydown', ev => { if (ev.key !== 'Escape') return; const d = document.querySelector('details.pm[open]'); if (d) { d.open = false; d.querySelector('summary').focus(); ev.stopPropagation() } }, true);
/* Tabs (Updates and Activity, the Overview's Open tasks): the arrow keys move to the next or previous tab (only the
   picked one is in the Tab order), and focus stays on the tabs after the swap */
let ftabKey = null;
document.addEventListener('keydown', ev => { const l = ev.target.closest?.('[role=tablist]'); if (!l || (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight')) return;
  ev.preventDefault(); ev.stopImmediatePropagation(); const ts = [...l.querySelectorAll('[role=tab]')], i = ts.findIndex(t => t.getAttribute('aria-selected') === 'true');
  const b = ts[(i + (ev.key === 'ArrowRight' ? 1 : -1) + ts.length) % ts.length]; if (b && b !== ts[i]) { ftabKey = l.getAttribute('aria-label'); b.click() } }, true);
document.body.addEventListener('htmx:afterSettle', () => { if (!ftabKey) return; const l = [...document.querySelectorAll('[role=tablist]')].find(x => x.getAttribute('aria-label') === ftabKey); ftabKey = null; l?.querySelector('[aria-selected=true]')?.focus() });
/* Stationery: the loaded form opens in its dialog with the cursor at the end of the first field that is not a date, whose calendar would cover the form */
document.addEventListener('htmx:afterSwap', ev => { const d = ev.detail.target; if (d.id !== 'sdlg' || d.open) return; d.showModal();
  const f = d.querySelector('input:not([type=hidden],[type=checkbox],[type=file],[type=date]),textarea'); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length) } });
/* Add or edit a holiday: a sentence saying what the picked days mean */
function hfSay(f) { const p = f.querySelector('.hf-s'), day = n => { const i = f.elements[n], d = fromIso(i.value); return d && fmtDay(d, dOffice(i)) };
  const swap = f.elements.swap.value === '1', off = day('day'), on = swap && day('makeup'), was = fromIso(f.dataset.was), b = t => make('b', '', t);
  p.replaceChildren(); if (!off) return;
  p.append('Everyone is off ', b(off)); if (on) p.append(' and works ', b(on), ' instead.'); else p.append(swap ? '. It stays under To make up until you set the day.' : '.');
  if (was && (!swap || iso(was) !== f.elements.makeup.value)) p.append(' ', b(fmtDay(was, dOffice(f.elements.day))), ' is off again.') }
document.addEventListener('change', ev => { const f = ev.target.closest?.('.hform'); if (f) hfSay(f) });
htmx.onLoad(el => { for (const f of el.matches?.('.hform') ? [el] : el.querySelectorAll('.hform')) hfSay(f) });
/* minus and plus beside a number */
document.addEventListener('click', ev => { const b = ev.target.closest('[data-step]'); if (!b) return; const i = b.parentNode.querySelector('input');
  i.value = Math.max(+i.dataset.least, (parseInt(i.value, 10) || 0) + +b.dataset.step) });
/* the picture picked for an item: its name on the button */
document.addEventListener('change', ev => { const i = ev.target; if (i.name === 'picture' && i.files.length) i.previousElementSibling.textContent = i.files[0].name });
/* Stock: the item opened beside the list is the marked one; on a phone it takes the list's place */
document.addEventListener('htmx:afterSwap', ev => { if (ev.detail.target.id !== 'sdet') return; const at = ev.detail.requestConfig.elt;
  document.querySelectorAll('#snl a').forEach(x => x === at ? x.setAttribute('aria-current', 'true') : x.removeAttribute('aria-current'));
  $('#snpane').classList.add('one'); if (phone.matches) scrollTo(0, 0) });
/* the progress value follows the slider; the change is saved when you let go */
document.addEventListener('input', ev => { const r = ev.target; if (r.id !== 'tp-p') return; r.style.setProperty('--v', r.value + '%'); const b = $('#tp-pv'); if (b) b.textContent = r.value + '%' });

/* autofocus puts the cursor at the end, never selects the text */
htmx.onLoad(el => { const f = el.querySelector?.('[autofocus]'); if (f && f.setSelectionRange && f.value) try { f.setSelectionRange(f.value.length, f.value.length) } catch { /* email fields have no caret API */ } });
/* profile photo and office logo: picking a file uploads it */
document.addEventListener('change', ev => { const i = ev.target; if (i.type === 'file' && i.form?.classList.contains('autoup') && i.files.length) i.form.submit() });
/* accent colour: the page takes it at once, while htmx saves it */
document.addEventListener('change', ev => { if (ev.target.name === 'accent') document.documentElement.dataset.accent = ev.target.value });
/* skin: the same; the server then names the accent you use in that skin */
document.addEventListener('change', ev => { if (ev.target.name === 'skin') document.documentElement.dataset.skin = ev.target.value });
document.addEventListener('change', ev => { if (ev.target.name === 'palette') document.documentElement.dataset.palette = ev.target.value });
document.addEventListener('accent', ev => { const v = ev.detail.v; document.documentElement.dataset.accent = v; const r = document.querySelector(`.accents [value="${v}"]`); if (r) r.checked = true });
})();

/* ---------- sidebar width: drag the edge, or arrow keys on it; remembered on this computer ---------- */
(() => { const h = document.getElementById('rsz'); if (!h) return; const DEF = 272, MIN = 200, KEY = 'fusscut.sideW';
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

/* ---------- a search box with data-filter hides the rows of the list it names that don't contain what is typed ---------- */
document.addEventListener('input', ev => { const i = ev.target, sel = i.dataset && i.dataset.filter; if (!sel) return;
  const list = document.querySelector(sel), q = i.value.trim().toLowerCase(); let n = 0;
  for (const li of list.children) { if (li.classList.contains('hg')) { li.hidden = !!q; continue }  // a group heading: only without a search
    const hit = li.textContent.toLowerCase().includes(q); li.hidden = !hit || (!q && 'away' in li.dataset); if (hit) n++ }  // away: only a search finds it
  const none = document.querySelector(sel + '-n'); if (none) none.hidden = n > 0 || !q });

/* Apply for leave: a half day shades its calendar day at once */
document.addEventListener('change', e => {
  const sel = e.target.closest && e.target.closest('#lvform select[name^="part-"]'); if (!sel) return;
  const box = document.querySelector(`#lvform input[name=day][value="${sel.name.slice(5)}"]`);
  const day = box?.closest('label'); if (day) day.dataset.part = sel.value;  // a day in another month has no cell
});

/* Apply for leave: files picked in several goes add up (a file field alone keeps only the last pick), at most five,
   each listed with its size and a button to take it out; the field holds them all, so the form posts them as usual */
const lvPicked = new WeakMap();
const lvEl = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || '', textContent: text || '' });
function lvSkipped(n) { const p = document.getElementById('lv-fskip'); if (!p) return;
  p.hidden = !n; p.textContent = n ? `5 files at most: ${n} not added.` : '' }
function lvFileList(i) {
  const dt = lvPicked.get(i), ul = document.getElementById('lv-flist'); if (!dt || !ul) return;
  const size = n => n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
  ul.replaceChildren(...[...dt.files].map((f, n) => { const li = lvEl('li');
    const x = Object.assign(lvEl('button', 'ib lvfx'), { type: 'button', title: 'Remove' });
    x.append(document.getElementById('lv-xic').content.cloneNode(true));  // the picked days' remove icon
    x.dataset.n = n; x.setAttribute('aria-label', 'Remove ' + f.name);
    li.append(lvEl('span', 'lvfn', f.name), lvEl('small', '', size(f.size)), x); return li }));
}
document.addEventListener('change', e => { const i = e.target; if (!i.matches || !i.matches('#lv-files')) return;
  const dt = lvPicked.get(i) || new DataTransfer();
  let over = 0;
  for (const f of i.files) { if ([...dt.files].some(g => g.name === f.name && g.size === f.size)) continue;
    if (dt.files.length < 5) dt.items.add(f); else over++ }
  lvPicked.set(i, dt); i.files = dt.files; lvFileList(i); lvSkipped(over);
});
document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('.lvfx'); if (!b) return;
  const i = document.getElementById('lv-files'), dt = lvPicked.get(i); if (!dt) return;
  dt.items.remove(Number(b.dataset.n)); i.files = dt.files; lvFileList(i); lvSkipped(0); i.focus();
});

/* Record an incident: picking a person or an item, or adding a visitor's name, adds a row the form sends; × takes it
   out. Without script the pickers send one of each themselves, so with script they are only pickers. */
const irRow = (kind, value, name) => { const li = document.getElementById('ir-row-' + kind).content.firstElementChild.cloneNode(true);
  li.querySelector('.ipw').append(name); li.querySelector('.ipx').setAttribute('aria-label', 'Remove ' + name);
  if (kind === 'item') { li.querySelector('input[type=hidden]').value = value; li.querySelector('input[name=n]').setAttribute('aria-label', 'How many ' + name); return li }
  /* a person: a row number of its own, and first aid to start with when someone is ill or injured */
  const k = Math.max(-1, ...[...document.querySelectorAll('#ir-people [name=row]')].map(r => +r.value)) + 1;
  li.querySelector('[name=row]').value = k; li.querySelector('legend').textContent = 'What happened to ' + name;
  li.querySelectorAll('[name$="-0"]').forEach(x => x.name = x.name.replace(/0$/, k));
  li.querySelector(`[name="${kind === 'person' ? 'who' : 'name'}-${k}"]`).value = value;
  li.dataset.auto = ''; irResult(li); return li };
/* until their result is picked by hand, it follows the kind */
const irResult = li => { const ill = ['illness', 'injury'].includes(document.querySelector('.irep [name=kind]:checked')?.value);
  li.querySelector(`[type=radio][value=${ill ? 'first_aid' : 'ok'}]`).checked = true };
document.addEventListener('change', e => { const i = e.target; if (!i.matches || !i.matches('.irep [type=radio]')) return;
  if (i.name === 'kind') document.querySelectorAll('#ir-people [data-auto]').forEach(irResult); else delete i.closest('li')?.dataset.auto });
/* a visitor's name typed but not added is added */
document.addEventListener('submit', e => { const i = e.target.matches('.irep') && e.target.querySelector('.iadd input'); if (i) irVisitor(i) }, true);
const irHas = pk => document.querySelector(`#ir-people [name^=who-][value="${pk}"]`);
const irMe = () => { const b = document.querySelector('.irep [data-add=me]'); if (b) b.hidden = !!irHas(b.dataset.pk) };
const irPerson = (pk, name) => { if (irHas(pk)) return; const li = irRow('person', pk, name);
  li.querySelector('[name^=who-]').setAttribute('value', pk);
  const face = document.querySelector(`.irep template[data-face="${pk}"]`)?.content.firstElementChild.cloneNode(true);
  if (face) { face.classList.replace('s', 'xs'); li.querySelector('.ipw').prepend(face) }
  document.getElementById('ir-people').append(li); irMe() };
const irVisitor = i => { const v = i.value.trim(); if (!v) return; const li = irRow('visitor', v, v), s = document.createElement('small'); s.textContent = 'visitor';
  li.querySelector('.ipw').append(s); document.getElementById('ir-people').append(li); i.value = '' };
htmx.onLoad(el => el.querySelectorAll('.irep [data-add=people], .irep [data-add=item]').forEach(s => s.removeAttribute('name')));
document.addEventListener('change', e => { const s = e.target; if (!s.matches || !s.matches('.irep select[data-add]') || !s.value) return;
  const o = s.selectedOptions[0], name = o.dataset.name || o.textContent, list = document.getElementById('ir-items');
  if (s.dataset.add === 'people') irPerson(o.value, name);
  else if (!list.querySelector(`input[type=hidden][value="${o.value}"]`)) { const li = irRow('item', o.value, name); list.append(li); li.querySelector('input[name=n]').select() }
  s.value = ''; s.dispatchEvent(new Event('change')) });
document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('.irep :is([data-add=visitor], [data-add=me], .ipx)'); if (!b) return;
  if (b.dataset.add === 'visitor') irVisitor(b.previousElementSibling); else if (b.dataset.add === 'me') irPerson(b.dataset.pk, b.dataset.name);
  else { const li = b.closest('li'), list = li.parentNode, next = li.nextElementSibling || li.previousElementSibling; li.remove(); irMe();
    (next?.querySelector('.ipx') || list.parentNode.querySelector('.ddb, select'))?.focus() } });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches && e.target.matches('.irep .iadd input')) { e.preventDefault(); irVisitor(e.target) } });

/* ---------- desktop notifications: new Updates as the computer's own notifications, while a page is open ----------
   Switched on per person and browser (Profile). Every page asks /feed/new/ once a minute, the open tabs taking turns:
   what was last seen is shared between them, so each Update is announced once. */
(() => { const { uid, brand, sw } = document.body.dataset; if (!uid) return;
  const logo = document.querySelector('link[rel=icon][type="image/png"]')?.href;  /* the office's, if it has one */
  const ON = `fusscut.desk.${uid}`, AT = `fusscut.deskAt.${uid}`, MIN = 55000, FEW = 3;  /* a little under a minute: a hidden tab's timer runs once a minute */
  const able = 'Notification' in window && 'serviceWorker' in navigator && 'locks' in navigator;
  const computer = matchMedia('(hover:hover) and (pointer:fine)').matches;  /* phones pause a page in the background */
  const get = k => { try { return localStorage.getItem(k) } catch (_) { return null } };
  const put = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v) } catch (_) {} };
  const on = () => able && computer && Notification.permission === 'granted' && get(ON) === '1';
  const worker = async () => { const reg = await navigator.serviceWorker.register(sw);
    const w = reg.active || reg.waiting || reg.installing;
    if (w.state !== 'activated') await new Promise((ok, no) => w.addEventListener('statechange', () => {
      if (w.state === 'activated') ok(); else if (w.state === 'redundant') no(new Error('worker')) }));
    return reg };
  const show = async (body, url, tag) => (await worker()).showNotification(brand, { body, tag, renotify: true, data: { url }, ...(logo && { icon: logo }) });

  const check = () => on() && navigator.locks.request('fusscut.desk', { ifAvailable: true }, async lock => { if (!lock) return;
    const was = JSON.parse(get(AT) || '{}'), now = Date.now(), gap = now - (was.at || 0);
    if (gap >= 0 && gap < MIN) return;
    put(AT, JSON.stringify({ ...was, at: now }));
    const r = await fetch('/feed/new/' + (was.seen == null ? '' : `?after=${was.seen}`));
    if (!r.ok || r.redirected) return;  /* signed out */
    const d = await r.json(); if (String(d.uid) !== uid) return;  /* someone else signed in from another tab */
    put(AT, JSON.stringify({ at: now, seen: d.latest }));
    if (!d.count) return;
    document.body.dispatchEvent(new CustomEvent('feedChanged'));
    const away = gap > 5 * MIN;  /* no page was open, or the computer slept */
    try { if (d.count > FEW || away && d.count > 1) await show(`${d.count} new updates${away ? ' while you were away' : ''}`, '/updates/', 'fusscut-many');
    else for (const it of d.items) await show(it.text, it.url, `fusscut-${it.id}`) }
    catch (_) { put(AT, JSON.stringify({ at: now, seen: was.seen })) }  /* not shown: the next minute tries again */
  }).catch(() => {});  /* offline: the next minute tries again */

  /* the switch on your own profile, or why there is none */
  const paint = () => { const s = document.getElementById('desk'); if (!s) return;
    const blocked = able && Notification.permission === 'denied', why = !isSecureContext ? 'https' : blocked ? 'blocked' : '';
    s.hidden = !computer || !able && !why;
    s.querySelector('.sw').hidden = !!why; s.querySelector('input').checked = on();
    s.querySelectorAll('[data-why]').forEach(p => p.hidden = p.dataset.why !== why) };
  document.addEventListener('change', async ev => { const i = ev.target; if (!i.matches('#desk input')) return;
    const want = i.checked; put(ON, null);
    if (want && await Notification.requestPermission() === 'granted') { put(AT, null); put(ON, '1');  /* from now on, not what is already there */
      try { await show('Desktop notifications are on.', '/updates/', 'fusscut-on') } catch (_) { put(ON, null) }
      check() }
    paint() });
  document.addEventListener('htmx:afterSettle', paint);
  addEventListener('storage', ev => { if (ev.key === ON) paint() });
  paint(); check(); setInterval(check, 15000) })();
