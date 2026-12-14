'use strict';
/* رسوم بدون مكتبات: خط تفاعلي (SVG)، أعمدة تتحدّث بمكانها، وخريطة حرارية. */
const charts = (() => {
  const pad = (n, l = 2) => String(n).padStart(l, '0');
  const niceMax = v => { const p = Math.pow(10, Math.floor(Math.log10(v))); return Math.ceil(v / p * 2) / 2 * p || 10; };
  const fmtTime = (t, long) => {
    const d = new Date(t * 1000), hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    return long ? `${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${hm}` : `${hm}:${pad(d.getSeconds())}`;
  };

  /* خط زمني: pts = [{t, w, max, cpu, gpu, oth, chg, fg}]. o.from/o.to = حدود المدى المطلوب.
     فترات البطارية (ما في عدّ) تظهر فراغ بالخط بدل ما توصل النقاط ببعض. */
  function line(el, pts, o = {}) {
    el._pts = pts; el._o = o;
    if (!pts.length) { el.innerHTML = '<div class="empty">ما في قراءات بهالفترة (العداد ما كان شغّال أو الجهاز كان على البطارية)</div>'; return; }
    const W = el.clientWidth || 800, H = 250, m = {l: 48, r: 12, t: 12, b: 26};
    const t0 = o.from ?? pts[0].t, t1 = o.to ?? pts[pts.length - 1].t, span = (t1 - t0) || 1;
    const gap = Math.max(10, 2.5 * span / 240);
    const ymax = niceMax(Math.max(10, ...pts.map(p => p.max ?? p.w)));
    const x = t => m.l + (t - t0) / span * (W - m.l - m.r), y = v => H - m.b - v / ymax * (H - m.t - m.b);
    const segs = [];
    pts.forEach((p, i) => { if (!i || p.t - pts[i - 1].t > gap) segs.push([]); segs[segs.length - 1].push(p); });
    const path = k => segs.map(sg => sg.map((p, i) => (i ? 'L' : 'M') + x(p.t).toFixed(1) + ' ' + y(p[k] || 0).toFixed(1)).join('')).join('');
    const area = segs.map(sg => sg.map((p, i) => (i ? 'L' : 'M') + x(p.t).toFixed(1) + ' ' + y(p.w || 0).toFixed(1)).join('') +
      `L${x(sg[sg.length - 1].t).toFixed(1)} ${y(0)}L${x(sg[0].t).toFixed(1)} ${y(0)}Z`).join('');
    const grid = [0, .25, .5, .75, 1].map(f => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(ymax * f)}" y2="${y(ymax * f)}" style="stroke:var(--line)"/>` +
      `<text x="${m.l - 6}" y="${y(ymax * f) + 4}" style="fill:var(--mut)" font-size="11" text-anchor="end">${Math.round(ymax * f)} W</text>`).join('');
    const xl = [0, .25, .5, .75, 1].map(f => `<text x="${m.l + f * (W - m.l - m.r)}" y="${H - 7}" style="fill:var(--mut)" font-size="11" text-anchor="${f === 0 ? 'start' : f === 1 ? 'end' : 'middle'}">${fmtTime(t0 + f * span, o.long)}</text>`).join('');
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}">${grid}${xl}` +
      `<defs><linearGradient id="la" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ebb129" stop-opacity=".34"/><stop offset="1" stop-color="#6a46b8" stop-opacity="0"/></linearGradient>` +
      `<linearGradient id="ll" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ffd970"/><stop offset="1" stop-color="#ebb129"/></linearGradient></defs>` +
      `<path d="${area}" fill="url(#la)"/><path d="${path('w')}" fill="none" stroke="url(#ll)" stroke-width="2.2" stroke-linejoin="round"/>` +
      (o.parts ? `<path d="${path('cpu')}" fill="none" stroke="#38c6ff" stroke-width="1.4" stroke-opacity=".9"/><path d="${path('gpu')}" fill="none" stroke="#4fe38f" stroke-width="1.4" stroke-opacity=".9"/>` : '') +
      `<line class="hv" y1="${m.t}" y2="${H - m.b}" stroke-dasharray="3 3" style="display:none;stroke:rgba(var(--ink),.35)"/></svg><div class="tip"></div>`;
    el._geo = {m, W, t0, span, gap};
    if (!el._bound) {
      el._bound = true;
      el.addEventListener('mousemove', e => { el._mx = e.clientX - el.getBoundingClientRect().left; hover(el); });
      el.addEventListener('mouseleave', () => { el._mx = null; hover(el); });
    }
    hover(el);
  }

  function hover(el) {
    const svgHv = el.querySelector('.hv'), tip = el.querySelector('.tip');
    if (!svgHv || !el._pts || !el._pts.length) return;
    if (el._mx == null) { svgHv.style.display = 'none'; tip.style.display = 'none'; return; }
    const {m, W, t0, span} = el._geo, k = el.clientWidth / W;
    const t = t0 + Math.min(1, Math.max(0, (el._mx / k - m.l) / (W - m.l - m.r))) * span;
    const p = el._pts.reduce((a, b) => Math.abs(b.t - t) < Math.abs(a.t - t) ? b : a);
    if (Math.abs(p.t - t) > el._geo.gap) { svgHv.style.display = 'none'; tip.style.display = 'none'; return; }   // فوق فراغ
    const px = m.l + (p.t - t0) / span * (W - m.l - m.r);
    svgHv.setAttribute('x1', px); svgHv.setAttribute('x2', px); svgHv.style.display = '';
    const f = v => (v ?? 0).toFixed(1), B = x => `<bdi dir="ltr">${x}</bdi>`;
    tip.innerHTML = B(`<b>${fmtTime(p.t, el._o.long)}</b>`) + ' · ' + B(f(p.w) + ' W') + (p.max != null && el._o.long ? ' (أعلى ' + B(f(p.max)) + ')' : '') +
      (p.cpu != null ? `<br>معالج ${B(f(p.cpu))} · كرت ${B(f(p.gpu))} · شاشة وباقي ${B(f(p.oth))}${p.chg > .5 ? ' · شحن ' + B(f(p.chg)) : ''}` : '') +
      (p.fg ? `<br>البرنامج الأمامي: <b>${B(String(p.fg).replace(/[&<>"']/g, ''))}</b>` : '');
    tip.style.display = 'block';
    const left = px * k + 12;
    tip.style.left = Math.min(left, el.clientWidth - tip.offsetWidth - 4) + 'px';
    tip.style.top = '8px';
  }

  /* أعمدة تتحدّث بمكانها (فما يختفي التلميح): items = [{label, v, tip, cls}] */
  function bars(el, items) {
    if (el.children.length !== items.length) {
      el.innerHTML = items.map(() => '<div class="col"><div class="bar"></div><div class="hl"></div></div>').join('');
    }
    const mx = Math.max(1e-9, ...items.map(i => i.v));
    items.forEach((it, i) => {
      const bar = el.children[i].firstChild;
      bar.className = 'bar ' + (it.cls || '');
      bar.style.height = (it.v > 0 ? Math.max(2, it.v / mx * 88) : 1.5) + '%';
      bar.dataset.t = it.tip;
      el.children[i].lastChild.textContent = it.label;
    });
  }

  /* خريطة حرارية: cells = [{wd (الأحد=0), h, w}] */
  const DAYS = ['السبت', 'الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة'], ORDER = [6, 0, 1, 2, 3, 4, 5];
  function heat(el, cells) {
    const map = Object.fromEntries(cells.map(c => [c.wd + '-' + c.h, c.w])), mx = Math.max(1, ...cells.map(c => c.w));
    let html = '<div class="rl cl"></div>' + Array.from({length: 24}, (_, h) => `<div class="cl">${h % 3 === 0 ? pad(h) : ''}</div>`).join('');
    ORDER.forEach((wd, r) => {
      html += `<div class="rl">${DAYS[r]}</div>`;
      for (let h = 0; h < 24; h++) {
        const w = map[wd + '-' + h];
        html += w == null ? '<div></div>' : `<div title="${DAYS[r]} ${pad(h)}:00 · ${w.toFixed(1)} W" style="background:rgba(235,177,41,${(.12 + .88 * w / mx).toFixed(2)})"></div>`;
      }
    });
    el.innerHTML = html;
  }

  return {line, bars, heat, hover};
})();
