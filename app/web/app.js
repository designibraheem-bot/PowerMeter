'use strict';
/* ═════════ أدوات ═════════ */
const $ = id => document.getElementById(id);
const nf = (n, d = 0) => Number(n).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
const L = s => '<bdi dir="ltr">' + s + '</bdi>';
const pad = (n, l = 2) => String(n).padStart(l, '0');
const kwh = wh => nf(wh / 1000, 6), mwh = wh => nf(wh * 1000, 1);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const val = (x, d, u) => x == null ? '–' : L(nf(x, d) + ' ' + u);
const hourLabel = k => { const h = +k.slice(11, 13); return pad(h) + ':00 – ' + pad((h + 1) % 24) + ':00'; };
const kv = pairs => pairs.map(([k, v]) => `<div>${k}</div><div>${v}</div>`).join('');
const cell = (k, v, sub) => `<div class="cell"><div class="k">${k}</div><div class="v">${v}${sub ? '<small>' + sub + '</small>' : ''}</div></div>`;
const selecting = () => String(getSelection()).length > 0;
const dur = sec => {
  if (sec == null || !isFinite(sec)) return '–';
  sec = Math.round(sec);
  const d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  return [d && d + ' يوم', h && h + ' س', (d || h || m) && m + ' د', s + ' ث'].filter(Boolean).join(' ');
};
const get = async p => { const r = await fetch(p); if (!r.ok) throw new Error(r.status); return r.json(); };
const post = async (p, body = {}) => {
  try { return await (await fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})).json(); }
  catch (e) { return {ok: false, msg: 'تعذّر الاتصال بالعداد'}; }
};
function notice(msg, ok = true) {
  const n = $('notice'); n.textContent = msg; n.className = 'notice show ' + (ok ? 'ok' : 'err');
  clearTimeout(notice.t); notice.t = setTimeout(() => n.className = 'notice', 5000);
}

let S = null, D = null, tab = 'live', range = '1h', period = 'today', tableAt = 0, seriesAt = 0;
const RANGE_SEC = {'5m': 300, '1h': 3600, '6h': 21600, '24h': 86400, '7d': 604800, '30d': 2592000};
const cur = () => S ? S.cfg.currency : '';
const money = (wh, d = 3) => S ? L(nf(wh / 1000 * S.cfg.price, d) + ' ' + cur()) : '–';
const onBattery = () => S && S.now.mode === 'battery';

/* ═════════ ساعة بالملي ثانية ═════════ */
const DAYS = ['الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت'];
setInterval(() => {
  if (document.hidden) return;
  const d = new Date();
  $('clk').textContent = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`;
  $('date').textContent = `${DAYS[d.getDay()]} ${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  $('hourbar').style.width = ((d.getMinutes() * 60 + d.getSeconds() + d.getMilliseconds() / 1000) / 36) + '%';
}, 40);

/* ═════════ شريط الحالة + شريط الكيلو (دايماً ظاهرين) ═════════ */
function setStatus(cls, icon, title, text) {
  $('status').className = 'status ' + cls; $('st-icon').textContent = icon; $('st-title').textContent = title; $('st-text').textContent = text;
}
function renderStatus(s) {
  const n = s.now;
  if (n.mode === 'plugged') {
    setStatus('on' + (n.cpu_source === 'model' ? ' approx' : ''), '🔌', 'الشاحن موصول — العداد بيحسب',
      n.charge_w > 0.5 ? 'الجهاز بيشحن البطارية كمان، وهذا داخل بالحساب.' : 'كل ثانيتين بيقيس قديش جهازك بيسحب من الكهرباء.');
  } else if (n.mode === 'battery') {
    setStatus('bat', '🔋', 'على البطارية — العداد واقف مؤقتاً',
      'ما في سحب من الكهرباء هلأ. الطاقة اللي بتصرفها من البطارية بتنحسب لما توصل الشاحن وتشحنها.');
  } else {
    setStatus('', '⏳', 'يبدأ القياس…', 'ثواني وبتطلع الأرقام.');
  }
}

function renderKilo(s) {
  const c = s.cfg, cy = s.cycle, n = s.now;
  const prog = Math.max(0, cy.progress_wh), left = Math.max(0, cy.target_wh - prog), pct = Math.min(100, prog / cy.target_wh * 100);
  const tgt = nf(c.alert_kwh, c.alert_kwh % 1 ? 2 : 0);
  $('kilo').className = 'card kilo ' + (pct >= 90 ? 'danger' : pct >= 60 ? 'warn' : '');
  $('k-n').textContent = cy.kilos ? `(وصلته ${cy.kilos} مرة قبل)` : '';
  $('k-target').textContent = tgt; $('k-end').textContent = tgt + ' kWh';
  $('k-fill').style.width = pct + '%'; $('k-pct').innerHTML = L(nf(pct, 3) + '%');
  $('k-used').innerHTML = L(kwh(prog) + ' kWh') + '<small>' + L(mwh(prog) + ' mWh') + '</small>';
  $('k-left').innerHTML = L(kwh(left) + ' kWh') + '<small>' + L(mwh(left) + ' mWh') + '</small>';
  $('k-cost').innerHTML = L(nf(prog / 1000 * c.price, 4) + ' ' + c.currency) + '<small>من ' + L(nf(c.alert_kwh * c.price, 2) + ' ' + c.currency) + '</small>';
  if (n.mode !== 'plugged') $('k-eta').innerHTML = 'واقف<small>' + (n.mode === 'battery' ? 'الجهاز على البطارية' : '…') + '</small>';
  else {
    const eta = n.total_w > 1 ? left / n.total_w * 3600 : Infinity;
    $('k-eta').innerHTML = dur(eta) + (isFinite(eta) ? '<small>' + L(new Date(Date.now() + eta * 1000).toLocaleString('en-GB', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'})) + '</small>' : '');
  }
  $('alert').classList.toggle('show', cy.kilos > cy.acked);
  if (cy.kilos > cy.acked) {
    $('al-t').textContent = `⚡ وصلت ${tgt} كيلوواط ساعة! (المرة رقم ${cy.kilos})`;
    $('al-s').textContent = `التكلفة: ${nf(c.alert_kwh * c.price, 2)} ${c.currency} — الشريط بدأ من جديد لحاله`;
  }
}

/* ═════════ تبويب: الآن ═════════ */
// رقم بيتحرّك بنعومة لقيمته الجديدة
function tween(el, to, d) {
  const from = el._v ?? to; el._v = to; cancelAnimationFrame(el._raf);
  if (!isFinite(to)) { el.textContent = '–'; return; }
  const t0 = performance.now(), D = 650;
  const step = t => { const k = Math.min(1, (t - t0) / D), e = 1 - Math.pow(1 - k, 3);
    el.textContent = nf(from + (to - from) * e, d); if (k < 1) el._raf = requestAnimationFrame(step); };
  el._raf = requestAnimationFrame(step);
}

// العدّاد الدائري: القوس نفسه مقسوم لألوان القطع
const GR = 118, GC = 2 * Math.PI * GR, GL = GC * 0.75, PARTS = ['cpu', 'gpu', 'oth', 'chg'];
const GMAX = 300;                                    // المقياس ثابت: 0 لـ 300 واط
function gaugeInit() {
  const svg = $('gauge'); if (svg.childElementCount) return;
  const ang = f => (135 + 270 * f) * Math.PI / 180, pt = (f, r) => [150 + r * Math.cos(ang(f)), 150 + r * Math.sin(ang(f))];
  let ticks = '';
  for (let i = 0; i <= 20; i++) { const [x1, y1] = pt(i / 20, 98), [x2, y2] = pt(i / 20, i % 5 ? 103 : 107);
    ticks += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" style="stroke:rgba(var(--ink),${i % 5 ? .12 : .3})" stroke-width="${i % 5 ? 1 : 2}" stroke-linecap="round"/>`; }
  const labels = [0, .25, .5, .75, 1].map(f => { const [x, y] = pt(f, 146); return `<text x="${x}" y="${y + 4}" style="fill:var(--mut)" font-size="12" text-anchor="middle">${Math.round(GMAX * f)}</text>`; }).join('');
  svg.innerHTML = `<defs><filter id="gglow" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="1.6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>` +
    `<circle cx="150" cy="150" r="${GR}" fill="none" style="stroke:rgba(var(--ink),.06)" stroke-width="20" stroke-linecap="round" stroke-dasharray="${GL} ${GC}" transform="rotate(135 150 150)"/>` +
    ticks + labels + '<g filter="url(#gglow)">' +
    PARTS.map(k => `<circle class="seg-arc" id="ga-${k}" cx="150" cy="150" r="${GR}" fill="none" stroke="var(--${k})" stroke-width="20" stroke-dasharray="0 ${GC}" transform="rotate(135 150 150)"/>`).join('') +
    `<circle id="g-tip" r="7" fill="#fff" style="transition:cx .9s cubic-bezier(.2,.8,.2,1),cy .9s cubic-bezier(.2,.8,.2,1)"/></g>`;
}
function gauge(vals, total) {
  gaugeInit();
  const max = GMAX;
  let start = 0;
  const k0 = total > max ? max / total : 1;              // لو عدّى 300 القوس بيمتلي كامل بنفس النسب
  PARTS.forEach(k => {
    const len = Math.max(0, vals[k] * k0 / max * GL), el = $('ga-' + k), gap = len > 6 ? 2 : 0;
    el.style.strokeDasharray = `${Math.max(0, len - gap)} ${GC}`; el.style.strokeDashoffset = -start; start += len;
  });
  const f = Math.min(1, total / max), a = (135 + 270 * f) * Math.PI / 180, tip = $('g-tip');
  tip.setAttribute('cx', 150 + GR * Math.cos(a)); tip.setAttribute('cy', 150 + GR * Math.sin(a)); tip.style.opacity = total > 0.5 ? 1 : 0;
}

// رسم صغير (أعمدة) داخل البطاقات
function spark(el, vals, cur) {
  if (!el) return;
  const n = vals.length, mx = Math.max(1e-9, ...vals), W = 240, H = 44, bw = W / n;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><defs><linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffd970"/><stop offset="1" stop-color="#ebb129" stop-opacity=".55"/></linearGradient></defs>` +
    vals.map((v, i) => { const h = v > 0 ? Math.max(2, v / mx * (H - 2)) : 1.5;
      return `<rect x="${i * bw + bw * .14}" y="${H - h}" width="${bw * .72}" height="${h}" rx="1.5" style="fill:${v > 0 ? 'url(#sg)' : 'rgba(var(--ink),.06)'}" opacity="${i === cur ? 1 : .7}"/>`; }).join('') + '</svg>';
}

function ring(el, pct, color) {
  const r = 32, c = 2 * Math.PI * r, p = Math.max(0, Math.min(100, pct || 0));
  el.innerHTML = `<svg viewBox="0 0 78 78"><circle cx="39" cy="39" r="${r}" fill="none" style="stroke:rgba(var(--ink),.07)" stroke-width="8"/>` +
    `<circle cx="39" cy="39" r="${r}" fill="none" stroke="${color}" stroke-width="8" stroke-linecap="round" stroke-dasharray="${c * p / 100} ${c}" style="transition:stroke-dasharray .8s"/></svg>` +
    `<span>${pct == null ? '–' : Math.round(p) + '%'}</span>`;
}

const LEVEL = {excellent: 'ممتازة', high: 'عالية', good: 'جيدة', approx: 'تقريبية'};
function renderAccuracy(s) {
  const a = s.accuracy, n = s.now, ok = t => `<span class="ok-t">✓ ${t}</span>`, est = t => `<span class="est-t">${t}</span>`;
  ring($('acc-ring'), a.measured_pct, a.level === 'approx' ? 'var(--amber)' : 'var(--green)');
  $('acc-lvl').className = 'lvl ' + a.level; $('acc-lvl').textContent = 'الدقة: ' + LEVEL[a.level];
  $('acc-note').textContent = (a.measured_pct == null ? '' : 'الدائرة = قديش من استهلاك اليوم مقاس مباشرة من القطع. ') + a.note;
  const hasGpu = n.gpu_temp != null || n.gpu_sleep;
  $('kv-acc').innerHTML = kv([
    ['المعالج', n.cpu_source === 'model' ? est('تقدير من الاستخدام') : ok('مقاس من الجهاز')],
    ['كرت الشاشة', !hasGpu ? '–' : n.gpu_sleep ? ok('نايم = 0 واط') : ok('مقاس من NVIDIA')],
    ['شحن البطارية', ok('مقاس من البطارية')],
    ['الشاشة والقطع', a.learn_n >= 150 ? ok('متعلَّم من البطارية') : est('تقدير (بيتعلّم)')],
    ['فقد الشاحن والتحويل', a.plug ? ok('داخل بقراءة القابس') : est('نموذج فيزيائي')],
    a.plug ? ['المجموع من الحيط', ok('مقاس من القابس الذكي')]
      : ['معايرة بقابس ذكي', a.level === 'excellent' ? ok('معايَر') : '<span class="mut">اختياري</span>'],
  ]);
}

function renderLive(s) {
  const n = s.now, bat = onBattery(), c = s.cfg;
  $('hero').classList.toggle('dim', bat);
  $('w-lbl').textContent = bat ? 'سحب البطارية الآن (ما بينحسب)' : 'السحب من الكهرباء الآن';
  tween($('w'), n.mode === 'start' ? NaN : n.total_w, n.total_w >= 100 ? 1 : 2);
  $('w-cost').innerHTML = n.mode === 'plugged' ? '≈ ' + L(nf(n.total_w / 1000 * c.price, 3) + ' ' + c.currency) + ' بالساعة لو ضل هيك'
    : n.mode === 'battery' ? 'على البطارية — ما بينحسب' : 'لحظة…';
  const v = {cpu: n.cpu_w, gpu: n.gpu_w, oth: n.other_w, chg: n.charge_w};
  gauge(v, n.total_w);
  PARTS.forEach(k => $('l-' + k).innerHTML = (k === 'gpu' && n.gpu_sleep) ? 'نايم' : L(nf(v[k], 1) + ' W'));

  const cr = s.rows.find(r => r.hour === s.current_hour_key) || {wh: 0, sec: 0};
  $('hk').textContent = hourLabel(s.current_hour_key);
  tween($('h-mwh'), cr.wh * 1000, 1);
  $('h-sub').innerHTML = L(kwh(cr.wh) + ' kWh') + ' · ' + money(cr.wh) +
    (cr.sec >= 60 ? '<br>لو ضل هيك لآخر الساعة: ' + L(nf(cr.wh / cr.sec * 3600, 1) + ' Wh') : '') +
    '<br>وقت على الشاحن هالساعة: ' + dur(cr.sec);
  [['d', s.today], ['m', s.month]].forEach(([p, a]) => {
    tween($(p + '-kwh'), a.wh / 1000, 4);
    $(p + '-sub').innerHTML = 'التكلفة: <b>' + money(a.wh) + '</b> · ' + L(mwh(a.wh) + ' mWh') + '<br>متوسط ' + val(a.avg_w, 1, 'W') + ' · أعلى ' + val(a.peak, 1, 'W');
  });
  const day = s.current_hour_key.slice(0, 10), byH = Object.fromEntries(s.rows.filter(r => r.hour.startsWith(day)).map(r => [+r.hour.slice(11), r.wh]));
  spark($('sp-d'), Array.from({length: 24}, (_, h) => byH[h] || 0), +s.current_hour_key.slice(11));
  if (D) spark($('sp-m'), D.daily.map(d => d.wh), D.daily.length - 1);

  renderAccuracy(s);
  renderTips();
  const state = n.charge_w > 0.5 ? 'بتشحن' : n.online ? 'على الشاحن' : 'بتفضى';
  const hasGpu = n.gpu_temp != null || n.gpu_sleep;
  $('kv-live').innerHTML = kv([
    ['البطارية', n.battery_pct == null ? 'ما في (جهاز مكتبي)' : L(nf(n.battery_pct) + '%') + ' · ' + state],
    ['المعالج' + (n.cpu_source === 'model' ? ' (تقدير)' : ''), val(n.cpu_w, 1, 'W') + ' · شغّال ' + val(n.cpu_util, 0, '%')],
    ['كرت الشاشة', !hasGpu ? 'غير موجود أو مش NVIDIA' : n.gpu_sleep ? 'نايم — ما بيسحب' : val(n.gpu_w, 1, 'W') + ' · ' + val(n.gpu_util, 0, '%') + ' · ' + val(n.gpu_temp, 0, '°C')],
    ['شحن البطارية', val(n.charge_w, 1, 'W')],
    ['الشاشة وباقي القطع', val(n.other_w, 1, 'W') + (n.brightness != null ? ' · سطوع ' + L(nf(n.brightness) + '%') : '')],
    ['منها فقد الشاحن والتحويل', n.mode === 'plugged' ? val(n.loss_w, 1, 'W') : '–'],
    ['أكثر برنامج بيستهلك الآن', n.top_app ? esc(n.top_app) : '–'],
    ['البرنامج اللي قدامك', n.fg_app ? esc(n.fg_app) : '–'],
  ]);
  const ss = s.session, avg = ss.sec > 0 ? ss.wh * 3600 / ss.sec : 0;
  $('kv-sess').innerHTML = kv([
    ['العداد شغّال من', dur(Date.now() / 1000 - ss.start)],
    ['استهلكت من وقتها', L(kwh(ss.wh) + ' kWh') + ' · ' + money(ss.wh)],
    ['متوسط · أعلى سحب', val(avg, 1, 'W') + ' · ' + val(ss.peak, 1, 'W')],
    ['وقت على البطارية (ما انحسب)', dur(ss.bat_sec)],
    ['المجموع من أول ما ثبّتّه', L(kwh(s.total_wh) + ' kWh') + ' · ' + money(s.total_wh)],
  ]);
}

async function loadSeries() {
  if (tab !== 'live') return;
  const sec = RANGE_SEC[range];
  if (sec > 21600 && Date.now() - seriesAt < 30000) return;     // المدى الطويل يتحدّث أبطأ
  try {
    const pts = await get('/api/series?range=' + range), now = Date.now() / 1000;
    charts.line($('chart-live'), pts, {parts: $('parts').checked && sec <= 21600, long: sec > 21600, from: now - sec, to: now});
    seriesAt = Date.now();
  } catch (e) { /* العداد متوقف: شريط الحالة بيبيّن */ }
}
document.querySelectorAll('#range-btns button').forEach(b => b.onclick = () => { range = b.dataset.range; seriesAt = 0; markRange(); loadSeries(); });
$('parts').onchange = () => { seriesAt = 0; loadSeries(); };
const markRange = () => document.querySelectorAll('#range-btns button').forEach(b => b.classList.toggle('on', b.dataset.range === range));

function renderTips() {
  if (!D) return;
  $('tips').innerHTML = D.tips.length ? D.tips.map(t => `<div class="tipc"><div class="ic">${t.icon}</div><div><b>${esc(t.title)}</b><div class="sub" style="margin:0">${esc(t.text)}</div></div>` +
    (t.saving >= 0.01 ? `<div class="sv">وفّر ≈ ${L(nf(t.saving, 2) + ' ' + cur())}<br><span class="mut">بالشهر</span></div>` : '') + '</div>').join('')
    : '<div class="empty" style="padding:14px">لسا ما في نصائح. بتطلع لما يتجمّع كم يوم من البيانات.</div>';
}

/* ═════════ تبويب: البرامج ═════════ */
function renderApps() {
  if (!D || !S || selecting()) return;
  const a = D.apps[period], total = Math.max(a.total_wh, 1e-9), share = wh => nf(wh / total * 100, 1) + '%';
  const bar = wh => `<div class="pbar"><div style="width:${Math.min(100, wh / total * 100)}%"></div></div>`;
  const rawNames = r => r.raw && (r.raw.length > 1 || r.raw[0] !== r.app) ? ` <span class="mut" title="${esc(r.raw.join(', '))}">(${esc(r.raw.slice(0, 3).join('، '))}${r.raw.length > 3 ? '…' : ''})</span>` : '';
  const rows = a.rows.filter(r => r.wh > 0).slice(0, 15).map((r, i) => `<tr><td>${i + 1}</td><td>${esc(r.app)}${rawNames(r)}</td><td>${mwh(r.wh)}</td><td>${bar(r.wh)}${share(r.wh)}</td><td>${money(r.wh, 4)}</td></tr>`).join('');
  $('apps-rows').innerHTML = (rows || '<tr><td colspan="5" class="empty">لسا ما في بيانات بهالفترة</td></tr>') +
    (a.hidden_wh > 0 ? `<tr class="sys"><td>—</td><td>برامج مخفية</td><td>${mwh(a.hidden_wh)}</td><td>${bar(a.hidden_wh)}${share(a.hidden_wh)}</td><td>${money(a.hidden_wh, 4)}</td></tr>` : '') +
    `<tr class="sys"><td>—</td><td>الجهاز نفسه (شاشة، خامل، شحن)</td><td>${mwh(a.system_wh)}</td><td>${bar(a.system_wh)}${share(a.system_wh)}</td><td>${money(a.system_wh, 4)}</td></tr>` +
    `<tr><td></td><td><b>المجموع</b></td><td><b>${mwh(a.total_wh)}</b></td><td></td><td><b>${money(a.total_wh, 4)}</b></td></tr>`;
  const fg = a.rows.filter(r => r.fg_sec > 0).sort((x, y) => y.fg_sec - x.fg_sec).slice(0, 15);
  $('fg-rows').innerHTML = fg.map(r => `<tr><td>${esc(r.app)}</td><td>${dur(r.fg_sec)}</td><td>${mwh(r.fg_wh)}</td><td>${val(r.fg_wh * 3600 / r.fg_sec, 1, 'W')}</td><td>${money(r.fg_wh, 4)}</td></tr>`).join('') ||
    '<tr><td colspan="5" class="empty">لسا ما في بيانات بهالفترة</td></tr>';
  document.querySelectorAll('#apps-btns button').forEach(b => b.classList.toggle('on', b.dataset.period === period));
}
document.querySelectorAll('#apps-btns button').forEach(b => b.onclick = () => { period = b.dataset.period; renderApps(); });
const appsForm = $('apps-form');
let appsFilled = false;
function fillApps(force) {
  if (!D || (appsFilled && !force) || appsForm.contains(document.activeElement)) return;
  appsForm.elements.app_aliases.value = D.app_rules.aliases; appsForm.elements.app_hidden.value = D.app_rules.hidden; appsFilled = true;
}
appsForm.onsubmit = async e => {
  e.preventDefault();
  const r = await post('/api/settings', Object.fromEntries(new FormData(appsForm)));
  notice(r.msg || (r.ok ? 'انحفظت' : 'ما انحفظت'), r.ok);
  if (r.ok) { await tickDetails(); fillApps(true); }
};

/* ═════════ تبويب: الأيام ═════════ */
function pctBar(spent, budget) {
  const p = spent / budget * 100;
  return `<div class="pbar ${p >= 100 ? 'red' : ''}"><div style="width:${Math.min(100, p)}%"></div></div>${nf(p, 0)}%`;
}
function renderDays() {
  if (!D || !S) return;
  const c = D.compare, f = D.forecast, b = D.budgets, cu = cur();
  const diff = c.yesterday_same_time_wh > 0 ? (c.today_wh - c.yesterday_same_time_wh) / c.yesterday_same_time_wh * 100 : null;
  $('cmp').innerHTML =
    cell('اليوم لحد الآن', L(nf(c.today_wh / 1000, 4) + ' kWh'), money(c.today_wh)) +
    cell('أمس لنفس الساعة', L(nf(c.yesterday_same_time_wh / 1000, 4) + ' kWh'), money(c.yesterday_same_time_wh)) +
    cell('الفرق', diff == null ? '–' : `<span class="${diff > 0 ? 'up' : 'down'}">${diff > 0 ? '↑' : '↓'} ${L(nf(Math.abs(diff), 1) + '%')}</span>`, diff == null ? 'ما في بيانات من أمس' : diff > 0 ? 'أكثر من أمس' : 'أقل من أمس') +
    cell('أمس كله', L(nf(c.yesterday_wh / 1000, 4) + ' kWh'), money(c.yesterday_wh)) +
    cell('متوسط اليوم (آخر 7 أيام)', c.avg7_wh == null ? '–' : L(nf(c.avg7_wh / 1000, 4) + ' kWh'), c.avg7_wh == null ? 'بيظهر بعد أول يوم' : money(c.avg7_wh) + ' · من ' + c.days_with_data + ' أيام');
  const sure = f.confidence === 'ok' && f.forecast_wh != null;        // التوقع بدون 3 أيام مضلّل، فما نعرضه
  $('fc').innerHTML =
    cell('الشهر لحد الآن', L(nf(f.month_wh / 1000, 3) + ' kWh'), L(nf(f.month_cost, 2) + ' ' + cu)) +
    cell('المتوقع لآخر الشهر', sure ? L(nf(f.forecast_wh / 1000, 1) + ' kWh') : '–', sure ? '≈ ' + L(nf(f.forecast_cost, 2) + ' ' + cu) : 'بيظهر بعد 3 أيام استخدام') +
    cell('اليوم ' + f.day_of_month + ' من ' + f.days_in_month, sure ? 'معدلك ' + L(nf(f.avg_daily_wh / 1000, 3) + ' kWh') : '–', sure ? 'باليوم، من آخر ' + f.full_days + ' أيام' : 'أيام لحد الآن: ' + f.full_days);
  $('budgets').innerHTML = (b.daily > 0 || b.monthly > 0) ? '<div class="grid" style="margin-top:10px">' +
    (b.daily > 0 ? cell('ميزانية اليوم', L(nf(b.today_cost, 2) + ' / ' + nf(b.daily, 2) + ' ' + cu), pctBar(b.today_cost, b.daily)) : '') +
    (b.monthly > 0 ? cell('ميزانية الشهر', L(nf(b.month_cost, 2) + ' / ' + nf(b.monthly, 2) + ' ' + cu), pctBar(b.month_cost, b.monthly)) : '') + '</div>'
    : '<div class="note">بدك تنبيه لما تقرّب من مبلغ معيّن؟ حط ميزانية يومية أو شهرية من تبويب «الإعدادات والجهاز».</div>';
  const todayKey = S.current_hour_key.slice(0, 10);
  charts.bars($('daily-chart'), D.daily.map(d => ({label: d.date.slice(8), v: d.wh, cls: d.date === todayKey ? 'cur' : d.wh > 0 ? '' : 'empty',
    tip: `${d.date} · ${nf(d.wh / 1000, 3)} kWh · ${nf(d.wh / 1000 * S.cfg.price, 2)} ${cu}` + (d.avg_w ? ` · متوسط ${nf(d.avg_w, 1)} W` : '')})));
  charts.heat($('heat'), D.heatmap);
}

function renderTable(s, force) {
  if (!force && (Date.now() - tableAt < 5000 || selecting())) return;
  tableAt = Date.now();
  $('rows').innerHTML = s.rows.slice().reverse().map(r =>
    `<tr class="${r.hour === s.current_hour_key ? 'cur' : ''}"><td>${L(r.hour.slice(5, 10) + ' · ' + hourLabel(r.hour))}</td>` +
    `<td>${kwh(r.wh)}</td><td>${money(r.wh, 4)}</td><td>${nf(r.avg_w, 1)}</td><td>${nf(r.peak, 1)}</td><td>${dur(r.sec)}</td>` +
    `<td class="det">${mwh(r.cpu)}</td><td class="det">${mwh(r.gpu)}</td><td class="det">${mwh(r.other)}</td><td class="det">${mwh(r.chg)}</td></tr>`
  ).join('') || '<tr><td colspan="6" class="empty">لسا ما في بيانات</td></tr>';
}
$('det').onchange = () => $('hours-table').classList.toggle('show-det', $('det').checked);

/* ═════════ تبويب: الجلسات ═════════ */
function renderActive() {
  const a = S && S.session_active;
  $('sess-form').hidden = !!a; $('sess-act').hidden = !a;
  if (!a) return;
  $('sess-cells').innerHTML = cell('المشروع', esc(a.name), 'بدأت ' + L(new Date(a.start * 1000).toLocaleTimeString('en-GB'))) +
    cell('وقت على الشاحن', dur(a.sec)) + cell('الاستهلاك', L(kwh(a.wh) + ' kWh'), L(mwh(a.wh) + ' mWh')) + cell('التكلفة', money(a.wh, 4)) +
    cell('متوسط · أعلى', val(a.avg_w, 1, 'W') + ' · ' + val(a.peak, 1, 'W')) +
    cell('أكثر البرامج', a.apps.map(([n, w]) => esc(n) + ' ' + L(nf(w * 1000) + ' mWh')).join('<br>') || '–');
}
function renderSessions() {
  if (!D || selecting()) return;
  $('sess-rows').innerHTML = D.sessions.recent.map(s => `<tr><td>${esc(s.name)}</td><td>${L(new Date(s.start * 1000).toLocaleString('en-GB'))}</td><td>${dur(s.sec)}</td>` +
    `<td>${kwh(s.wh)}</td><td>${money(s.wh, 4)}</td><td>${val(s.sec ? s.wh * 3600 / s.sec : 0, 1, 'W')}</td><td>${s.apps.map(([n]) => esc(n)).join('، ') || '–'}</td></tr>`).join('') ||
    '<tr><td colspan="7" class="empty">لسا ما في جلسات</td></tr>';
}
$('sess-go').onclick = async () => {
  const r = await post('/api/session/start', {name: $('sess-name').value});
  notice(r.ok ? 'بدأت الجلسة: ' + r.msg : r.msg, r.ok); $('sess-name').value = ''; await tickState(); tickDetails();
};
$('sess-name').onkeydown = e => { if (e.key === 'Enter') $('sess-go').click(); };
$('sess-stop').onclick = async () => { const r = await post('/api/session/stop'); notice(r.ok ? 'انحفظت الجلسة ✓' : 'ما في جلسة شغّالة', r.ok); await tickState(); tickDetails(); };

/* ═════════ تبويب: الإعدادات والجهاز ═════════ */
const form = $('set-form');
let formFilled = false;
function fillForm(set, force) {
  if ((formFilled && !force) || form.contains(document.activeElement)) return;      // ما نكتب فوق شي المستخدم بيعدّله
  for (const k of ['price_per_kwh', 'currency', 'alert_kwh', 'daily_budget', 'monthly_budget', 'high_watts']) form.elements[k].value = set[k];
  formFilled = true;
}
form.onsubmit = async e => {
  e.preventDefault();
  const r = await post('/api/settings', Object.fromEntries(new FormData(form)));
  notice(r.msg || (r.ok ? 'انحفظت' : 'ما انحفظت'), r.ok);
  if (r.ok) { await tickState(); await tickDetails(); fillForm(D.settings, true); }
};
function renderDevice() {
  if (!D || !S) return;
  const b = D.battery, set = D.settings, cal = D.calibration;
  fillForm(set);
  $('set-extra').innerHTML = 'إعدادات متقدمة بملف <bdi dir="ltr">config.json</bdi>: كفاءة الشاحن ' + L(nf(set.eff * 100) + '%') +
    (set.tiers.length ? '، شرائح الفاتورة' : '') + (set.telegram ? '، تيليجرام مفعّل' : '');
  const hp = b.health_pct, col = hp >= 80 ? 'var(--green)' : hp >= 60 ? 'var(--amber)' : 'var(--red)';
  $('battery').innerHTML = '<h2>🔋 صحة البطارية</h2>' + (hp == null ? '<div class="empty">ما في بطارية، أو ويندوز ما أعطى تقريرها</div>' :
    `<div class="big" style="color:${col}">${nf(hp, 1)}<small>% من سعتها وهي جديدة</small></div><div class="healthbar"><div style="width:${Math.min(100, hp)}%;background:${col}"></div></div>` +
    '<div class="kv" style="margin-top:12px">' + kv([['سعتها وهي جديدة', val(b.design_mwh, 0, 'mWh')], ['سعتها الآن (شحنة كاملة)', val(b.full_mwh, 0, 'mWh')],
      ['مرات الشحن الكاملة', b.cycles == null ? '–' : L(nf(b.cycles))]]) + '</div>' +
    '<div class="note">' + (hp < 70 ? 'البطارية فقدت جزء كبير من سعتها، فبتخلص أسرع من الطبيعي.' : 'البطارية بحالة جيدة.') + '</div>');
  $('kv-cal').innerHTML = kv([['تعديل المعايرة الحالي', val(cal.offset_w, 1, 'W')],
    ['الشاشة وباقي القطع (تعلّمها العداد)', cal.learned_other_w != null ? val(cal.learned_other_w, 1, 'W') : 'لسا — بيتعلّمها لما تشتغل على البطارية']]);
  $('lnk-report').href = '/report?month=' + D.month;
  renderPlug();
}
const plugForm = $('plug-form');
let plugFilled = false;
const PLUG_ERR = {URLError: 'ما في رد (العنوان غلط أو مطفي)', TimeoutError: 'ما ردّ بالوقت', HTTPError: 'العنوان مش قابس من هالنوع', KeyError: 'العنوان مش قابس من هالنوع', ValueError: 'قراءة غير مفهومة'};
function renderPlug() {
  const p = D.plug;
  if (!plugFilled && !plugForm.contains(document.activeElement)) { plugForm.elements.plug_type.value = p.type; plugForm.elements.plug_host.value = p.host; plugFilled = true; }
  $('kv-plug').innerHTML = !p.configured ? '' : kv([
    ['الحالة', p.live ? '<span class="plug-live">✓ متصل — العداد بيستخدم قراءته</span>' : `<span class="est-t">مش متصل${p.err ? ' — ' + esc(PLUG_ERR[p.err] || p.err) : ''} (بيستخدم التقدير)</span>`],
    ['آخر قراءة', p.w == null ? '–' : val(p.w, 1, 'W') + (p.age != null ? ' · قبل ' + dur(p.age) : '')]]);
}
plugForm.onsubmit = async e => {
  e.preventDefault();
  const r = await post('/api/settings', Object.fromEntries(new FormData(plugForm)));
  notice(r.msg || (r.ok ? 'انحفظت' : 'ما انحفظت'), r.ok);
  if (r.ok) { plugFilled = false; tickDetails(); }
};
$('plug-test').onclick = async () => {
  const f = plugForm.elements;
  const r = await post('/api/plug/test', {type: f.plug_type.value, host: f.plug_host.value});
  notice(r.msg || 'ما زبط', r.ok);
};
$('cal-go').onclick = async () => {
  const r = await post('/api/calibrate', {watts: $('cal-w').value}); notice(r.msg || (r.ok ? 'تمت المعايرة' : 'ما زبطت المعايرة'), r.ok); tickDetails();
};
$('cal-reset').onclick = async () => { await post('/api/calibrate/reset'); notice('رجعت المعايرة للصفر'); tickDetails(); };

/* ═════════ أزرار عامة ═════════ */
$('btn-reset').onclick = async () => {
  if (confirm('تبدأ شريط الكيلو من الصفر؟ (السجلات والأيام ما بتنمسح)')) { await post('/api/reset_cycle'); tickState(); }
};
$('al-ok').onclick = async () => { await post('/api/ack'); tickState(); };

/* ═════════ التبويبات والتحديث ═════════ */
function renderTab() {
  if (tab === 'live' && S) renderLive(S);
  else if (tab === 'apps') { renderApps(); fillApps(); }
  else if (tab === 'days') { renderDays(); if (S) renderTable(S, true); }
  else if (tab === 'sess') { renderActive(); renderSessions(); }
  else if (tab === 'device') renderDevice();
}
function showTab(t) {
  if (!$('p-' + t)) t = 'live';
  tab = t; history.replaceState(null, '', '#' + t);
  document.querySelectorAll('.pane').forEach(p => p.classList.toggle('on', p.id === 'p-' + t));
  document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  seriesAt = 0; renderTab(); loadSeries();
}
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => showTab(b.dataset.tab));

async function tickState() {
  try {
    S = await get('/api/state');
    renderStatus(S); renderKilo(S);
    if (tab === 'live') renderLive(S);
    else if (tab === 'days') renderTable(S);
    else if (tab === 'sess') renderActive();
  } catch (e) {
    setStatus('off', '⛔', 'العداد مش شغّال', 'شغّله من أيقونة «Power Meter» على سطح المكتب، وهالصفحة بترجع لحالها.');
  }
}
async function tickDetails() { try { D = await get('/api/details'); renderTab(); } catch (e) { /* شريط الحالة بيبيّن */ } }

/* ═════════ فاتح / داكن ═════════ */
const themeIcon = () => $('theme-btn').textContent = document.documentElement.dataset.theme === 'light' ? '🌙' : '☀️';
$('theme-btn').onclick = () => {
  const t = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
  document.documentElement.dataset.theme = t; localStorage.setItem('theme', t); themeIcon();
};
themeIcon();

/* الصفحة مخفية (تبويب ثاني أو مصغّرة): ما نسأل العداد ولا نرسم، وبنرجع نحدّث أول ما ترجع */
const visible = () => !document.hidden;
document.addEventListener('visibilitychange', () => { if (visible()) { seriesAt = 0; tickState(); tickDetails(); loadSeries(); } });

markRange();
showTab(location.hash.slice(1) || 'live');
tickState(); tickDetails();
setInterval(() => visible() && tickState(), 1000); setInterval(() => visible() && tickDetails(), 5000); setInterval(() => visible() && loadSeries(), 3000);
window.addEventListener('resize', () => { seriesAt = 0; loadSeries(); });
