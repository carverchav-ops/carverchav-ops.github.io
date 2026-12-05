/* APPLN chart: candlesticks + volume on a <canvas>, with optional
   SMA, EMA, Bollinger, RSI and MACD. No libraries. */
(function () {
  "use strict";

  // ---- indicators ---------------------------------------------------
  function sma(xs, n) {
    const out = new Array(xs.length).fill(null);
    let sum = 0;
    for (let i = 0; i < xs.length; i++) {
      sum += xs[i];
      if (i >= n) sum -= xs[i - n];
      if (i >= n - 1) out[i] = sum / n;
    }
    return out;
  }
  function ema(xs, n) {
    const out = new Array(xs.length).fill(null);
    const k = 2 / (n + 1);
    let prev = null;
    for (let i = 0; i < xs.length; i++) {
      if (xs[i] == null) continue;
      if (prev == null) {
        if (i >= n - 1) {
          let s = 0, c = 0;
          for (let j = i - n + 1; j <= i; j++) if (xs[j] != null) { s += xs[j]; c++; }
          if (c === n) prev = s / n;
        }
      } else {
        prev = xs[i] * k + prev * (1 - k);
      }
      out[i] = prev;
    }
    return out;
  }
  function rsi(xs, n) {
    const out = new Array(xs.length).fill(null);
    let g = 0, l = 0;
    for (let i = 1; i < xs.length; i++) {
      const d = xs[i] - xs[i - 1];
      const up = Math.max(d, 0), dn = Math.max(-d, 0);
      if (i <= n) {
        g += up; l += dn;
        if (i === n) { g /= n; l /= n; out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l); }
      } else {
        g = (g * (n - 1) + up) / n;
        l = (l * (n - 1) + dn) / n;
        out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
      }
    }
    return out;
  }
  function macd(xs, f, s, sig) {
    const a = ema(xs, f), b = ema(xs, s);
    const line = xs.map((_, i) => (a[i] != null && b[i] != null ? a[i] - b[i] : null));
    const signal = ema(line, sig);
    const hist = line.map((v, i) => (v != null && signal[i] != null ? v - signal[i] : null));
    return { line, signal, hist };
  }
  function bollinger(xs, n, k) {
    const mid = sma(xs, n);
    const up = new Array(xs.length).fill(null), lo = new Array(xs.length).fill(null);
    for (let i = n - 1; i < xs.length; i++) {
      let v = 0;
      for (let j = i - n + 1; j <= i; j++) v += (xs[j] - mid[i]) ** 2;
      const sd = Math.sqrt(v / n);
      up[i] = mid[i] + k * sd;
      lo[i] = mid[i] - k * sd;
    }
    return { mid, up, lo };
  }

  const OVERLAYS = {
    sma20: { label: "SMA 20", color: "--c1", calc: (c) => sma(c, 20) },
    sma50: { label: "SMA 50", color: "--c2", calc: (c) => sma(c, 50) },
    sma200: { label: "SMA 200", color: "--c3", calc: (c) => sma(c, 200) },
    ema12: { label: "EMA 12", color: "--c4", calc: (c) => ema(c, 12) },
    ema26: { label: "EMA 26", color: "--c5", calc: (c) => ema(c, 26) },
  };
  const INDICATORS = [
    ["sma20", "SMA 20"], ["sma50", "SMA 50"], ["sma200", "SMA 200"],
    ["ema12", "EMA 12"], ["ema26", "EMA 26"], ["bb", "Bollinger 20,2"],
    ["rsi", "RSI 14"], ["macd", "MACD 12,26,9"],
  ];

  // ---- helpers ------------------------------------------------------
  function css(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#000";
  }
  function niceTicks(lo, hi, count) {
    if (!(hi > lo)) { hi = lo + 1; }
    const raw = (hi - lo) / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / mag;
    const step = (norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10) * mag;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(v);
    return { ticks: out, step };
  }
  function fmtPrice(v, step) {
    const d = step >= 1 ? 0 : Math.min(6, Math.ceil(-Math.log10(step)));
    return v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function fmtBig(v) {
    const a = Math.abs(v);
    if (a >= 1e9) return (v / 1e9).toFixed(1) + "B";
    if (a >= 1e6) return (v / 1e6).toFixed(1) + "M";
    if (a >= 1e3) return (v / 1e3).toFixed(0) + "K";
    return String(Math.round(v));
  }
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function fmtTime(t, interval, long) {
    const d = new Date(t * 1000);
    const intraday = interval === "5m" || interval === "15m";
    if (intraday) {
      const hm = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
      return long ? `${MONTHS[d.getMonth()]} ${d.getDate()} ${hm}` : hm;
    }
    const m = MONTHS[d.getUTCMonth()], day = d.getUTCDate(), y = d.getUTCFullYear();
    if (long) return `${m} ${day}, ${y}`;
    return interval === "1W" ? `${m} ${y}` : `${m} ${day}`;
  }

  // ---- drawing ------------------------------------------------------
  function render(canvas, data, on, readout) {
    const bars = data.bars;
    const closes = bars.map((b) => b[4]);
    let i0 = bars.findIndex((b) => b[0] >= data.view_from);
    if (i0 < 0) i0 = 0;
    const vis = bars.slice(i0);
    const n = vis.length;

    const lines = [];
    for (const key of Object.keys(OVERLAYS)) {
      if (on[key]) lines.push({ key, label: OVERLAYS[key].label, color: css(OVERLAYS[key].color),
                                values: OVERLAYS[key].calc(closes).slice(i0) });
    }
    let bb = null;
    if (on.bb) {
      const b = bollinger(closes, 20, 2);
      bb = { up: b.up.slice(i0), mid: b.mid.slice(i0), lo: b.lo.slice(i0), color: css("--c6") };
    }
    const r = on.rsi ? rsi(closes, 14).slice(i0) : null;
    let m = null;
    if (on.macd) {
      const mm = macd(closes, 12, 26, 9);
      m = { line: mm.line.slice(i0), signal: mm.signal.slice(i0), hist: mm.hist.slice(i0) };
    }

    const dpr = window.devicePixelRatio || 1;
    const W = canvas.clientWidth, H = canvas.clientHeight;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const fg = css("--fg"), muted = css("--muted"), grid = css("--grid"), rule = css("--rule");
    const upC = css("--up"), dnC = css("--down");
    ctx.clearRect(0, 0, W, H);
    ctx.font = '11px "Times New Roman", Times, serif';
    ctx.textBaseline = "middle";

    const axisW = 62, axisH = 16, left = 2;
    const plotW = Math.max(10, W - axisW - left);
    const plotH = H - axisH;
    const shares = { price: 1, vol: 0.22, rsi: on.rsi ? 0.26 : 0, macd: on.macd ? 0.26 : 0 };
    const total = shares.price + shares.vol + shares.rsi + shares.macd;
    const panes = [];
    let y = 0;
    for (const k of ["price", "vol", "rsi", "macd"]) {
      if (!shares[k]) continue;
      const h = (plotH * shares[k]) / total;
      panes.push({ k, y, h });
      y += h;
    }
    const pane = Object.fromEntries(panes.map((p) => [p.k, p]));
    const bw = plotW / Math.max(1, n);
    const xAt = (i) => left + (i + 0.5) * bw;

    function frame(p) {
      ctx.strokeStyle = rule;
      ctx.lineWidth = 1;
      ctx.strokeRect(left + 0.5, Math.round(p.y) + 0.5, plotW, Math.round(p.h));
    }
    function hgrid(p, lo, hi, count, fmt) {
      const { ticks, step } = niceTicks(lo, hi, count);
      const yAt = (v) => p.y + p.h - ((v - lo) / (hi - lo)) * p.h;
      ctx.fillStyle = muted;
      for (const t of ticks) {
        const yy = Math.round(yAt(t)) + 0.5;
        if (yy < p.y + 4 || yy > p.y + p.h - 4) continue;
        ctx.strokeStyle = grid;
        ctx.beginPath(); ctx.moveTo(left, yy); ctx.lineTo(left + plotW, yy); ctx.stroke();
        ctx.fillText(fmt(t, step), left + plotW + 4, yy);
      }
      return yAt;
    }
    function path(values, yAt, color, width, dash) {
      ctx.strokeStyle = color;
      ctx.lineWidth = width || 1.2;
      ctx.setLineDash(dash || []);
      ctx.beginPath();
      let pen = false;
      values.forEach((v, i) => {
        if (v == null) { pen = false; return; }
        const x = xAt(i), yy = yAt(v);
        if (pen) ctx.lineTo(x, yy); else { ctx.moveTo(x, yy); pen = true; }
      });
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // price pane
    const P = pane.price;
    let lo = Infinity, hi = -Infinity;
    for (const b of vis) { lo = Math.min(lo, b[3]); hi = Math.max(hi, b[2]); }
    for (const l of lines) for (const v of l.values) if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    if (bb) for (let i = 0; i < n; i++) {
      if (bb.up[i] != null) hi = Math.max(hi, bb.up[i]);
      if (bb.lo[i] != null) lo = Math.min(lo, bb.lo[i]);
    }
    const pad = (hi - lo) * 0.05 || 1;
    lo -= pad; hi += pad;
    const yP = hgrid(P, lo, hi, 6, fmtPrice);
    if (bb) {
      path(bb.up, yP, bb.color, 1, [4, 3]);
      path(bb.mid, yP, bb.color, 1);
      path(bb.lo, yP, bb.color, 1, [4, 3]);
    }
    const bodyW = Math.max(1, Math.min(14, bw * 0.7));
    vis.forEach((b, i) => {
      const [, o, h, l, c] = b;
      const color = c >= o ? upC : dnC;
      const x = Math.round(xAt(i)) + 0.5;
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, yP(h)); ctx.lineTo(x, yP(l)); ctx.stroke();
      const top = yP(Math.max(o, c)), bot = yP(Math.min(o, c));
      ctx.fillRect(Math.round(xAt(i) - bodyW / 2), Math.round(top), Math.round(bodyW), Math.max(1, Math.round(bot - top)));
    });
    for (const l of lines) path(l.values, yP, l.color, 1.3);
    frame(P);

    // volume pane
    const V = pane.vol;
    const vmax = Math.max(1, ...vis.map((b) => b[5] || 0));
    ctx.fillStyle = muted;
    ctx.fillText("Vol " + fmtBig(vmax), left + plotW + 4, V.y + 8);
    vis.forEach((b, i) => {
      const h = ((b[5] || 0) / vmax) * (V.h - 4);
      ctx.fillStyle = b[4] >= b[1] ? upC : dnC;
      ctx.globalAlpha = 0.55;
      ctx.fillRect(Math.round(xAt(i) - bodyW / 2), V.y + V.h - h, Math.round(bodyW), h);
      ctx.globalAlpha = 1;
    });
    frame(V);

    // RSI pane
    if (r) {
      const R = pane.rsi;
      const yR = hgrid(R, 0, 100, 4, (v) => String(v));
      ctx.strokeStyle = muted;
      ctx.setLineDash([2, 3]);
      for (const lv of [30, 70]) { ctx.beginPath(); ctx.moveTo(left, yR(lv)); ctx.lineTo(left + plotW, yR(lv)); ctx.stroke(); }
      ctx.setLineDash([]);
      path(r, yR, css("--c3"), 1.2);
      ctx.fillStyle = fg;
      ctx.fillText("RSI 14", left + 4, R.y + 9);
      frame(R);
    }
    // MACD pane
    if (m) {
      const M = pane.macd;
      let a = Infinity, b = -Infinity;
      for (const arr of [m.line, m.signal, m.hist]) for (const v of arr) if (v != null) { a = Math.min(a, v); b = Math.max(b, v); }
      if (!isFinite(a)) { a = -1; b = 1; }
      const ext = Math.max(Math.abs(a), Math.abs(b)) * 1.1 || 1;
      const yM = hgrid(M, -ext, ext, 4, fmtPrice);
      m.hist.forEach((v, i) => {
        if (v == null) return;
        ctx.fillStyle = v >= 0 ? upC : dnC;
        ctx.globalAlpha = 0.5;
        const y0 = yM(0), y1 = yM(v);
        ctx.fillRect(Math.round(xAt(i) - bodyW / 2), Math.min(y0, y1), Math.round(bodyW), Math.abs(y1 - y0));
        ctx.globalAlpha = 1;
      });
      path(m.line, yM, css("--c1"), 1.2);
      path(m.signal, yM, css("--c2"), 1.2);
      ctx.fillStyle = fg;
      ctx.fillText("MACD 12,26,9", left + 4, M.y + 9);
      frame(M);
    }

    // time axis
    ctx.fillStyle = muted;
    ctx.textAlign = "center";
    const labels = Math.max(2, Math.floor(plotW / 90));
    const every = Math.max(1, Math.ceil(n / labels));
    for (let i = Math.floor(every / 2); i < n; i += every) {
      ctx.fillText(fmtTime(vis[i][0], data.interval), xAt(i), plotH + axisH / 2 + 1);
    }
    ctx.textAlign = "left";

    // hover read-out
    const base = ctx.getImageData(0, 0, canvas.width, canvas.height);
    function describe(i) {
      const b = vis[i];
      const d = Math.abs(b[4]) >= 1000 ? 2 : Math.abs(b[4]) >= 1 ? 2 : 5;
      const f = (v) => (v == null ? "—" : v.toFixed(d));
      let s = `${fmtTime(b[0], data.interval, true)}  O ${f(b[1])}  H ${f(b[2])}  L ${f(b[3])}  C ${f(b[4])}  V ${fmtBig(b[5] || 0)}`;
      for (const l of lines) s += `  ${l.label} ${f(l.values[i])}`;
      if (bb) s += `  BB ${f(bb.lo[i])}/${f(bb.up[i])}`;
      if (r) s += `  RSI ${r[i] == null ? "—" : r[i].toFixed(1)}`;
      if (m) s += `  MACD ${f(m.line[i])}/${f(m.signal[i])}`;
      return s;
    }
    if (readout) readout.textContent = n ? describe(n - 1) : "";
    canvas.onmousemove = (ev) => {
      const rect = canvas.getBoundingClientRect();
      const i = Math.floor((ev.clientX - rect.left - left) / bw);
      if (i < 0 || i >= n) return;
      ctx.putImageData(base, 0, 0);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.strokeStyle = muted;
      ctx.setLineDash([3, 3]);
      const x = Math.round(xAt(i)) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, plotH); ctx.stroke();
      ctx.setLineDash([]);
      if (readout) readout.textContent = describe(i);
    };
    canvas.onmouseleave = () => {
      ctx.putImageData(base, 0, 0);
      if (readout) readout.textContent = n ? describe(n - 1) : "";
    };
    return lines.map((l) => ({ label: l.label, color: l.color }))
      .concat(bb ? [{ label: "Bollinger 20,2", color: bb.color }] : []);
  }

  // Small line chart (yield curve, sparklines).
  function lineChart(canvas, labels, seriesList, opts) {
    opts = opts || {};
    const dpr = window.devicePixelRatio || 1;
    const W = canvas.clientWidth, H = canvas.clientHeight;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const muted = css("--muted"), grid = css("--grid"), rule = css("--rule");
    const axes = !opts.spark;
    const L = axes ? 40 : 1, R = axes ? 8 : 1, T = axes ? 8 : 2, B = axes ? 18 : 2;
    let lo = Infinity, hi = -Infinity;
    for (const s of seriesList) for (const v of s.values) if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    if (!isFinite(lo)) return;
    const pad = (hi - lo) * 0.1 || 0.5;
    lo -= pad; hi += pad;
    const n = labels.length;
    const xAt = (i) => L + (n > 1 ? (i / (n - 1)) * (W - L - R) : (W - L - R) / 2);
    const yAt = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
    ctx.font = '11px "Times New Roman", Times, serif';
    ctx.textBaseline = "middle";
    if (axes) {
      const { ticks, step } = niceTicks(lo, hi, 5);
      for (const t of ticks) {
        const yy = Math.round(yAt(t)) + 0.5;
        ctx.strokeStyle = grid;
        ctx.beginPath(); ctx.moveTo(L, yy); ctx.lineTo(W - R, yy); ctx.stroke();
        ctx.fillStyle = muted;
        ctx.textAlign = "right";
        ctx.fillText(fmtPrice(t, step) + (opts.unit || ""), L - 4, yy);
      }
      ctx.textAlign = "center";
      labels.forEach((lab, i) => ctx.fillText(lab, xAt(i), H - B / 2 + 2));
      ctx.textAlign = "left";
      ctx.strokeStyle = rule;
      ctx.strokeRect(L + 0.5, T + 0.5, W - L - R, H - T - B);
    }
    for (const s of seriesList) {
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.width || 1.6;
      ctx.setLineDash(s.dash || []);
      ctx.beginPath();
      let pen = false;
      s.values.forEach((v, i) => {
        if (v == null) { pen = false; return; }
        if (pen) ctx.lineTo(xAt(i), yAt(v)); else { ctx.moveTo(xAt(i), yAt(v)); pen = true; }
      });
      ctx.stroke();
      ctx.setLineDash([]);
      if (axes) {
        ctx.fillStyle = s.color;
        s.values.forEach((v, i) => { if (v != null) ctx.fillRect(xAt(i) - 2, yAt(v) - 2, 4, 4); });
      }
    }
  }

  window.APPLNChart = { render, lineChart, INDICATORS, css, _calc: { sma, ema, rsi, macd, bollinger } };
})();
