/* APPLN main window. */
(function () {
  "use strict";

  const TOKEN = document.querySelector('meta[name="appln-token"]').content;
  const $ = (sel, root) => (root || document).querySelector(sel);

  const TICKER_FUNCS = {
    GP: "Chart", Q: "Quote", FA: "Fundamentals", N: "News", OMON: "Options", ALRT: "Alerts",
  };
  const GLOBAL_FUNCS = {
    W: "Watchlist", EQS: "Screener", ECO: "Macro", HELP: "Help", N: "Market news", ALRT: "Alerts",
  };
  const SYMBOL_RE = /^[A-Z0-9][A-Z0-9.\-=^]{0,14}$|^\^[A-Z0-9.]{1,14}$/;
  const WATCH_EVERY = 15000;

  const S = {
    state: null,
    version: -1,
    symbol: "AAPL",
    func: "GP",
    global: false,
    range: "1Y",
    ind: {},
    period: "annual",
    gen: 0,
    newsGen: 0,
    wlGen: 0,
    chartData: null,
    eqs: { rows: [], sort: "market_cap", dir: -1 },
  };

  // ---------------------------------------------------------------------
  // helpers
  // ---------------------------------------------------------------------
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  async function api(path, body) {
    const opts = { headers: { "X-APPLN-Token": TOKEN } };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    try {
      const res = await fetch(path, opts);
      let data = null;
      try { data = await res.json(); } catch (e) { /* empty */ }
      return { status: res.status, data: data || {} };
    } catch (e) {
      return { status: 0, data: { retry_in: 2 } };
    }
  }
  function num(v, d) {
    if (v == null || isNaN(v)) return "—";
    if (d == null) d = Math.abs(v) >= 1000 ? 2 : Math.abs(v) >= 1 ? 2 : 4;
    return Number(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function big(v) {
    if (v == null || isNaN(v)) return "—";
    const a = Math.abs(v);
    if (a >= 1e12) return (v / 1e12).toFixed(2) + "T";
    if (a >= 1e9) return (v / 1e9).toFixed(2) + "B";
    if (a >= 1e6) return (v / 1e6).toFixed(2) + "M";
    if (a >= 1e3) return (v / 1e3).toFixed(1) + "K";
    return num(v);
  }
  function signed(v, d, suffix) {
    if (v == null || isNaN(v)) return "—";
    const cls = v > 0 ? "up" : v < 0 ? "down" : "";
    return `<span class="${cls}">${v > 0 ? "+" : ""}${num(v, d)}${suffix || ""}</span>`;
  }
  function clock(t, withDate) {
    if (!t) return "—";
    const d = new Date(t * 1000);
    const hms = d.toLocaleTimeString(undefined, { hour12: false });
    if (!withDate) return hms;
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " " + hms;
  }
  function ago(t) {
    if (!t) return "";
    const s = Math.max(0, Date.now() / 1000 - t);
    if (s < 3600) return Math.max(1, Math.round(s / 60)) + " min ago";
    if (s < 86400) return Math.round(s / 3600) + " h ago";
    return new Date(t * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }
  function stamp(q) {
    if (!q) return "";
    const sameDay = new Date(q.time * 1000).toDateString() === new Date().toDateString();
    return esc(clock(q.time, !sameDay)) + (q.delayed ? ' <span class="delayed">DELAYED</span>' : "");
  }
  const UNAVAILABLE = '<p class="err">DATA UNAVAILABLE — retrying</p>';

  /* Fetch `path` for a panel; on failure show DATA UNAVAILABLE and retry with
     backoff. Stops as soon as the panel's generation moves on (page change). */
  function load(el, path, render, genKey) {
    genKey = genKey || "gen";
    const gen = S[genKey];
    let attempt = 0;
    const go = async () => {
      if (gen !== S[genKey]) return;
      const r = await api(path);
      if (gen !== S[genKey]) return;
      if (r.status === 200) {
        try { render(r.data); } catch (e) { console.error(e); el.innerHTML = UNAVAILABLE; }
        return;
      }
      if (r.status === 409 && r.data.error === "need_key") { renderNeedKey(el); return; }
      if (r.status === 400) { el.innerHTML = `<p class="err">${esc(r.data.error || "BAD REQUEST")}</p>`; return; }
      attempt++;
      const wait = Math.min(60, Math.max(r.data.retry_in || 0, 2 ** attempt));
      el.innerHTML = UNAVAILABLE;
      setTimeout(go, wait * 1000);
    };
    el.innerHTML = '<p class="muted">loading…</p>';
    go();
  }

  // ---------------------------------------------------------------------
  // state, theme, settings
  // ---------------------------------------------------------------------
  async function refreshState() {
    const r = await api("/api/state");
    if (r.status !== 200) return;
    const prev = S.state;
    S.state = r.data;
    S.version = r.data.version;
    applySettings(r.data.settings);
    renderAlertBox();
    const wlChanged = !prev || prev.watchlist.join() !== r.data.watchlist.join();
    if (wlChanged) refreshWatchlist();
    if (prev && S.func === "ALRT") renderAlertsPage(true);
    if (prev && S.func === "W" && wlChanged) navigate(S.symbol, "W", true, true);
    if (prev && S.func === "ECO" && prev.has_fred_key !== r.data.has_fred_key) navigate(S.symbol, "ECO", true, true);
  }

  function applySettings(s) {
    const theme = s.theme === "dark" ? "dark" : "light";
    const themeChanged = document.documentElement.dataset.theme !== theme;
    document.documentElement.dataset.theme = theme;
    const main = $("#main");
    const hideNews = !s.show_news || (S.func === "N");
    const newsWas = !main.classList.contains("nonews");
    main.classList.toggle("nonews", hideNews);
    if (!hideNews && !newsWas) loadNews();
    if (themeChanged || newsWas === hideNews) redrawCharts();
  }

  // Fallback for browser mode; the desktop shell pushes changes instantly.
  setInterval(async () => {
    const r = await api("/api/version");
    if (r.status === 200 && r.data.version !== S.version) refreshState();
  }, 2000);

  $("#settingsbtn").addEventListener("click", async () => {
    // Desktop app: ask pywebview for a real window. Browser (--serve): a popup.
    if (window.pywebview && window.pywebview.api && window.pywebview.api.open_settings) {
      try {
        if (await window.pywebview.api.open_settings()) return;
      } catch (e) { console.error(e); }
    }
    const r = await api("/api/open_settings", {});
    if (!(r.status === 200 && r.data.opened)) {
      window.open("/settings", "appln-settings", "width=420,height=380,resizable=no");
    }
  });

  // Links open in the default browser.
  document.addEventListener("click", (ev) => {
    const a = ev.target.closest("a[href]");
    if (!a) return;
    const href = a.getAttribute("href");
    if (/^https?:\/\//.test(href)) {
      ev.preventDefault();
      api("/api/open", { url: href });
    } else if (a.dataset.cmd) {
      ev.preventDefault();
      run(a.dataset.cmd);
    }
  });

  // ---------------------------------------------------------------------
  // command bar
  // ---------------------------------------------------------------------
  const cmd = $("#cmd");
  function say(msg) { $("#cmdmsg").textContent = msg || ""; }

  function run(text) {
    const parts = text.trim().toUpperCase().split(/\s+/).filter(Boolean);
    say("");
    if (!parts.length) return;
    if (parts.length === 1) {
      const p = parts[0];
      if (p in GLOBAL_FUNCS && !(p in TICKER_FUNCS)) return navigate(null, p);
      if (p === "N" || p === "ALRT") return navigate(null, p);
      if (p in TICKER_FUNCS) return navigate(S.symbol, p);
      if (SYMBOL_RE.test(p)) return navigate(p, "GP");
      return say("UNKNOWN COMMAND — type HELP");
    }
    if (parts.length === 2 && SYMBOL_RE.test(parts[0]) && parts[1] in TICKER_FUNCS) {
      return navigate(parts[0], parts[1]);
    }
    return say("UNKNOWN COMMAND — type HELP");
  }
  $("#cmdform").addEventListener("submit", (ev) => {
    ev.preventDefault();
    run(cmd.value);
    cmd.select();
  });
  // Typing anywhere goes to the command bar, Bloomberg style.
  document.addEventListener("keydown", (ev) => {
    const tag = (ev.target.tagName || "").toLowerCase();
    if (["input", "select", "textarea", "button"].includes(tag) || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (ev.key.length === 1 && /[a-z0-9^=.\- ]/i.test(ev.key)) {
      cmd.value = "";
      cmd.focus();
    } else if (ev.key === "Escape") {
      cmd.value = "";
      say("");
    }
  });

  // ---------------------------------------------------------------------
  // navigation
  // ---------------------------------------------------------------------
  function navigate(symbol, func, keepScroll, force) {
    const global = symbol == null;
    if (!global) S.symbol = symbol;
    const sameTicker = !global && !S.global && symbol === S.symbol;
    if (!force && S.func === func && S.global === global && sameTicker && func !== "HELP" && func !== "N") {
      // same page: still re-render (the user asked for it)
    }
    S.func = func;
    S.global = global;
    S.gen++;
    const title = global ? GLOBAL_FUNCS[func] : TICKER_FUNCS[func];
    const crumbs = ['<a href="#" data-cmd="' + esc(S.symbol) + ' GP">APPLN</a>'];
    if (!global) crumbs.push(`<a href="#" data-cmd="${esc(S.symbol)} GP">${esc(S.symbol)}</a>`);
    crumbs.push(`${esc(title)} (${func})`);
    $("#crumbs").innerHTML = crumbs.join(" &gt; ");
    document.title = global ? `APPLN — ${title}` : `APPLN — ${S.symbol} ${func}`;
    if (!keepScroll) cmd.value = global ? func : `${S.symbol} ${func}`;

    const c = $("#center");
    c.innerHTML = "";
    const page = document.createElement("div");
    page.className = "page";
    c.appendChild(page);
    const pages = { GP: pageChart, Q: pageQuote, FA: pageFA, N: pageNews, OMON: pageOptions,
                    ALRT: pageAlerts, W: pageWatch, EQS: pageScreener, ECO: pageMacro, HELP: pageHelp };
    pages[func](page);
    if (S.state) applySettings(S.state.settings);
    loadNews();
  }

  // ---------------------------------------------------------------------
  // right column: news
  // ---------------------------------------------------------------------
  function loadNews() {
    if ($("#main").classList.contains("nonews")) return;
    S.newsGen++;
    const sym = S.global ? null : S.symbol;
    $("#newstitle").textContent = sym ? `News: ${sym}` : "News: market";
    load($("#newsbox"), "/api/news" + (sym ? "?symbol=" + encodeURIComponent(sym) : ""),
         (items) => { $("#newsbox").innerHTML = newsList(items); }, "newsGen");
  }
  function newsList(items) {
    if (!items.length) return '<p class="muted">No headlines.</p>';
    return '<ol class="news">' + items.map((n) => `<li><a href="${esc(n.url)}">${esc(n.title)}</a><br>` +
      `<small>${esc(n.source || "")}${n.source ? " · " : ""}${esc(ago(n.time))}</small></li>`).join("") + "</ol>";
  }

  // ---------------------------------------------------------------------
  // left column: watchlist + alerts
  // ---------------------------------------------------------------------
  let wlTimer = null;
  let wlQuotes = {};
  function refreshWatchlist() {
    clearTimeout(wlTimer);
    const gen = ++S.wlGen;
    let attempt = 0;
    const tick = async () => {
      if (gen !== S.wlGen || !S.state) return;
      const syms = S.state.watchlist;
      if (!syms.length) { $("#wlbox").innerHTML = '<p class="muted">Empty. Type <b>W</b> to add symbols.</p>'; return; }
      const r = await api("/api/quotes?symbols=" + encodeURIComponent(syms.join(",")));
      if (gen !== S.wlGen) return;
      if (r.status === 200) {
        attempt = 0;
        for (const q of r.data) wlQuotes[q.symbol] = q;
        renderWatchlist();
        if (S.func === "W") renderWatchPageRows();
        wlTimer = setTimeout(tick, WATCH_EVERY);
      } else {
        attempt++;
        $("#wlbox").innerHTML = UNAVAILABLE;
        wlTimer = setTimeout(tick, Math.min(60, 2 ** attempt) * 1000);
      }
    };
    tick();
  }
  function quoteCells(q) {
    if (!q || q.error) return '<td colspan="5" class="err">DATA UNAVAILABLE — retrying</td>';
    return `<td class="n">${num(q.last)}</td><td class="n">${signed(q.change)}</td>` +
      `<td class="n">${signed(q.change_percent, 2, "%")}</td><td class="n">${big(q.volume)}</td>` +
      `<td class="n">${stamp(q)}</td>`;
  }
  function renderWatchlist() {
    const rows = S.state.watchlist.map((s) => {
      const q = wlQuotes[s];
      return `<tr><td><a href="#" data-cmd="${esc(s)} GP">${esc(s)}</a></td>${q ? quoteCells(q) : '<td colspan="5" class="muted">…</td>'}</tr>`;
    }).join("");
    $("#wlbox").innerHTML = '<table id="wl" border="1" cellpadding="2" cellspacing="0">' +
      '<tr><th>Symbol</th><th class="n">Last</th><th class="n">Chg</th><th class="n">%Chg</th><th class="n">Vol</th><th class="n">Updated</th></tr>' +
      rows + "</table>";
  }

  const KIND_TEXT = { above: "price above", below: "price below", pct: "daily % change ≥" };
  function alertText(a) {
    return `${a.symbol} ${KIND_TEXT[a.kind]} ${a.kind === "pct" ? a.value + "%" : a.value}`;
  }
  function renderAlertBox() {
    if (!S.state) return;
    const active = S.state.alerts.filter((a) => a.active);
    const log = S.state.alert_log.slice(0, 5);
    let h = active.length
      ? "<ul style='margin:0;padding-left:18px'>" + active.map((a) => `<li>${esc(alertText(a))}</li>`).join("") + "</ul>"
      : '<p class="muted" style="margin:0">No active alerts.</p>';
    h += `<p style="margin:4px 0"><a href="#" data-cmd="ALRT">manage alerts</a> (${active.length} / 50 active)</p>`;
    h += "<b>Alert log</b>";
    h += log.length
      ? "<ul style='margin:0;padding-left:18px'>" + log.map((e) => `<li><small>${esc(clock(e.time, true))}</small> ${esc(e.message)}</li>`).join("") + "</ul>"
      : '<p class="muted" style="margin:0">Nothing has fired yet.</p>';
    $("#alertbox").innerHTML = h;
  }

  // ---------------------------------------------------------------------
  // pages
  // ---------------------------------------------------------------------
  function quoteLine(q) {
    if (q.error) return UNAVAILABLE;
    return `<b>${esc(q.symbol)}</b> <span class="muted">${esc(q.name || "")}</span> &nbsp; ` +
      `<b>${num(q.last)}</b> ${signed(q.change)} (${signed(q.change_percent, 2, "%")}) &nbsp; ` +
      `Vol ${big(q.volume)} &nbsp; <small>as of ${stamp(q)}</small>`;
  }

  function pageChart(page) {
    const sym = S.symbol;
    const inWl = S.state && S.state.watchlist.includes(sym);
    page.innerHTML =
      `<div id="qline"><p class="muted">loading…</p></div>` +
      `<div class="tabs">Range: ${["1D", "5D", "1M", "6M", "1Y", "5Y"].map((r) =>
        r === S.range ? `<b>[${r}]</b>` : `<a href="#" data-range="${r}">${r}</a>`).join(" | ")}` +
      ` &nbsp; ${inWl ? "" : `<a href="#" id="addwl">+ add ${esc(sym)} to watchlist</a>`}</div>` +
      `<div class="tabs"><small>Indicators:</small> ${APPLNChart.INDICATORS.map(([k, label]) =>
        `<label><input type="checkbox" data-ind="${k}" ${S.ind[k] ? "checked" : ""}>${esc(label)}</label>`).join(" ")}</div>` +
      `<div class="legend" id="legend"></div>` +
      `<div class="chartbox" id="chartbox"><canvas id="chart"></canvas></div>` +
      `<div id="readout"></div>`;
    load($("#qline", page), "/api/quote?symbol=" + encodeURIComponent(sym), (q) => { $("#qline").innerHTML = quoteLine(q); });
    page.querySelectorAll("[data-range]").forEach((a) => a.addEventListener("click", (ev) => {
      ev.preventDefault();
      S.range = a.dataset.range;
      navigate(sym, "GP", true);
    }));
    page.querySelectorAll("[data-ind]").forEach((box) => box.addEventListener("change", () => {
      S.ind[box.dataset.ind] = box.checked;
      drawChart();
    }));
    const add = $("#addwl", page);
    if (add) add.addEventListener("click", async (ev) => {
      ev.preventDefault();
      const r = await api("/api/watchlist", { action: "add", symbol: sym });
      if (r.status === 200) { add.remove(); refreshState(); } else say(r.data.error || "Could not add");
    });
    S.chartData = null;
    const box = $("#chartbox", page);
    load(box, `/api/chart?symbol=${encodeURIComponent(sym)}&range=${S.range}`, (d) => {
      box.innerHTML = '<canvas id="chart"></canvas>';
      S.chartData = d;
      drawChart();
    });
  }
  function drawChart() {
    const canvas = $("#chart");
    if (!canvas || !S.chartData) return;
    const legend = APPLNChart.render(canvas, S.chartData, S.ind, $("#readout"));
    $("#legend").innerHTML = legend.map((l) => `<span style="color:${esc(l.color)}">&#9472;&#9472; ${esc(l.label)}</span>`).join("");
  }
  let curveData = null;
  function redrawCharts() {
    drawChart();
    drawMacroCharts();
  }
  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(redrawCharts, 80);
  });

  function pageQuote(page) {
    const sym = S.symbol;
    page.innerHTML = '<div class="scroll" id="qbox"></div>';
    const box = $("#qbox", page);
    load(box, "/api/quote?symbol=" + encodeURIComponent(sym), (q) => {
      if (q.error) { box.innerHTML = UNAVAILABLE; return; }
      const rows = [
        ["Name", esc(q.name)], ["Type", esc(q.asset_type || "—")], ["Exchange", esc(q.exchange || "—")],
        ["Currency", esc(q.currency || "—")], ["Last", `<b>${num(q.last)}</b>`],
        ["Change", signed(q.change)], ["% change", signed(q.change_percent, 2, "%")],
        ["Previous close", num(q.prev_close)], ["Open", num(q.open)], ["Day high", num(q.high)],
        ["Day low", num(q.low)], ["Bid", num(q.bid)], ["Ask", num(q.ask)],
        ["Volume", big(q.volume)], ["Avg volume", big(q.avg_volume)],
        ["52-week high", num(q.year_high)], ["52-week low", num(q.year_low)],
        ["Market cap", big(q.market_cap)], ["P/E (trailing)", num(q.pe)],
        ["Last updated", stamp(q)], ["Market", q.open_now ? "open" : "closed"],
      ];
      box.innerHTML = `<h2>${esc(sym)} — Quote</h2><table border="1" cellpadding="3" cellspacing="0">` +
        rows.map(([k, v]) => `<tr><th>${k}</th><td class="n">${v}</td></tr>`).join("") + "</table>" +
        `<p><a href="#" data-cmd="${esc(sym)} GP">Chart</a> | <a href="#" data-cmd="${esc(sym)} FA">Fundamentals</a> | ` +
        `<a href="#" data-cmd="${esc(sym)} OMON">Options</a> | <a href="#" data-cmd="${esc(sym)} ALRT">Set an alert</a></p>`;
    });
  }

  function cellValue(v) {
    if (v == null) return "—";
    if (typeof v === "number") {
      if (Math.abs(v) >= 1e5) return big(v);
      return num(v, Math.abs(v) < 10 ? 3 : 2);
    }
    return esc(v);
  }
  function pageFA(page) {
    const sym = S.symbol;
    const sections = [["income", "Income statement"], ["balance", "Balance sheet"], ["cash", "Cash flow"],
                      ["ratios", "Key ratios"], ["earnings", "Earnings history"], ["filings", "SEC filings"]];
    page.innerHTML = `<div class="scroll"><h2>${esc(sym)} — Fundamentals</h2>` +
      `<p>Period: ${S.period === "annual" ? "<b>[Annual]</b> | <a href='#' id='perq'>Quarterly</a>"
                                          : "<a href='#' id='pera'>Annual</a> | <b>[Quarterly]</b>"}` +
      ` &nbsp; Jump to: ${sections.map(([k, t]) => `<a href="#fa-${k}">${t}</a>`).join(" · ")}</p>` +
      sections.map(([k, t]) => `<h3 id="fa-${k}">${t}</h3><div id="fab-${k}"></div><hr>`).join("") + "</div>";
    const toggle = (p) => (ev) => { ev.preventDefault(); S.period = p; navigate(sym, "FA", true); };
    const q = $("#perq", page), a = $("#pera", page);
    if (q) q.addEventListener("click", toggle("quarter"));
    if (a) a.addEventListener("click", toggle("annual"));
    page.querySelectorAll('a[href^="#fa-"]').forEach((l) => l.addEventListener("click", (ev) => {
      ev.preventDefault();
      $(l.getAttribute("href")).scrollIntoView();
    }));
    // all six sections load at once
    for (const [k] of sections) {
      const box = $("#fab-" + k, page);
      load(box, `/api/fa?section=${k}&symbol=${encodeURIComponent(sym)}&period=${S.period}`, (d) => {
        if (d.periods) {
          box.innerHTML = '<table border="1" cellpadding="2" cellspacing="0"><tr><th></th>' +
            d.periods.map((p) => `<th class="n">${esc(p)}</th>`).join("") + "</tr>" +
            d.rows.map((r) => `<tr><td>${esc(r[0])}</td>${r.slice(1).map((v) => `<td class="n">${cellValue(v)}</td>`).join("")}</tr>`).join("") +
            "</table>";
        } else {
          box.innerHTML = '<table border="1" cellpadding="2" cellspacing="0"><tr>' +
            d.columns.map((c) => `<th>${esc(c)}</th>`).join("") + "</tr>" +
            d.rows.map((r) => "<tr>" + r.map((v, i) => {
              if (d.columns[i] === "Link") return `<td>${v ? `<a href="${esc(v)}">open</a>` : ""}</td>`;
              if (d.columns[i] === "Surprise %") return `<td class="n">${v == null ? "—" : signed(v, 2, "%")}</td>`;
              return `<td${typeof v === "number" ? ' class="n"' : ""}>${cellValue(v)}</td>`;
            }).join("") + "</tr>").join("") + "</table>";
        }
        if (!d.rows.length) box.innerHTML = '<p class="muted">Nothing reported.</p>';
      });
    }
  }

  function pageNews(page) {
    const sym = S.global ? null : S.symbol;
    page.innerHTML = `<div class="scroll"><h2>${sym ? esc(sym) + " — News" : "Market news"}</h2><div id="nbig"></div></div>`;
    const box = $("#nbig", page);
    load(box, "/api/news" + (sym ? "?symbol=" + encodeURIComponent(sym) : ""), (items) => { box.innerHTML = newsList(items); });
  }

  function pageOptions(page, expiry) {
    const sym = S.symbol;
    page.innerHTML = `<div class="scroll"><h2>${esc(sym)} — Options</h2><div id="obox"></div></div>`;
    const box = $("#obox", page);
    const url = `/api/options?symbol=${encodeURIComponent(sym)}` + (expiry ? "&expiry=" + encodeURIComponent(expiry) : "");
    load(box, url, (d) => {
      const opt = (side, k) => {
        const o = d.rows[k][side];
        if (!o) return '<td></td><td></td><td></td><td></td><td></td>';
        return `<td class="n">${num(o.bid)}</td><td class="n">${num(o.ask)}</td><td class="n">${big(o.volume)}</td>` +
          `<td class="n">${big(o.oi)}</td><td class="n">${o.iv == null ? "—" : (o.iv * 100).toFixed(1) + "%"}</td>`;
      };
      box.innerHTML =
        `<p>Expiry: <select id="oexp">${d.expiries.map((e) => `<option${e === d.expiry ? " selected" : ""}>${esc(e)}</option>`).join("")}</select>` +
        ` &nbsp; Underlying: <b>${num(d.spot)}</b> &nbsp; <small>shaded = in the money; ±10 strikes around spot</small></p>` +
        '<table border="1" cellpadding="2" cellspacing="0">' +
        '<tr><th colspan="5" style="text-align:center">CALLS</th><th></th><th colspan="5" style="text-align:center">PUTS</th></tr>' +
        '<tr><th class="n">Bid</th><th class="n">Ask</th><th class="n">Vol</th><th class="n">OI</th><th class="n">IV</th>' +
        '<th class="n">Strike</th>' +
        '<th class="n">Bid</th><th class="n">Ask</th><th class="n">Vol</th><th class="n">OI</th><th class="n">IV</th></tr>' +
        d.rows.map((r, k) => {
          const callItm = d.spot != null && r.strike < d.spot, putItm = d.spot != null && r.strike > d.spot;
          const c = opt("call", k).replace(/<td/g, callItm ? '<td style="background:var(--hi)"' : "<td");
          const p = opt("put", k).replace(/<td/g, putItm ? '<td style="background:var(--hi)"' : "<td");
          return `<tr>${c}<th class="n">${num(r.strike)}</th>${p}</tr>`;
        }).join("") + "</table>";
      $("#oexp").addEventListener("change", (ev) => { S.gen++; pageOptions(page, ev.target.value); });
    });
  }

  function pageAlerts(page) {
    S.alertPage = page;
    renderAlertsPage(false);
  }
  function renderAlertsPage(refreshOnly) {
    const page = S.alertPage;
    if (!page || !S.state) return;
    const sym = S.global ? "" : S.symbol;
    const all = S.state.alerts.slice().sort((a, b) => (b.active - a.active) || (b.created - a.created));
    const active = all.filter((a) => a.active).length;
    const listHtml =
      '<table border="1" cellpadding="2" cellspacing="0"><tr><th>Symbol</th><th>Condition</th><th>Status</th><th></th></tr>' +
      (all.length ? all.map((a) => `<tr><td>${esc(a.symbol)}</td><td>${esc(KIND_TEXT[a.kind])} ${a.kind === "pct" ? a.value + "%" : a.value}</td>` +
        `<td>${a.active ? "active" : "fired " + esc(clock(a.fired, true))}</td>` +
        `<td><a href="#" data-del="${esc(a.id)}">delete</a></td></tr>`).join("")
        : '<tr><td colspan="4" class="muted">No alerts.</td></tr>') + "</table>";
    const logHtml = S.state.alert_log.length
      ? '<table border="1" cellpadding="2" cellspacing="0"><tr><th>Time</th><th>Alert</th></tr>' +
        S.state.alert_log.map((e) => `<tr><td>${esc(clock(e.time, true))}</td><td>${esc(e.message)}</td></tr>`).join("") + "</table>" +
        '<p><a href="#" id="clearlog">clear log</a></p>'
      : '<p class="muted">Nothing has fired yet.</p>';
    if (refreshOnly && $("#alist", page)) {
      $("#alist", page).innerHTML = listHtml;
      $("#alog", page).innerHTML = logHtml;
      $("#acount", page).textContent = active;
    } else {
      page.innerHTML = `<div class="scroll"><h2>Alerts</h2>` +
        '<form id="aform"><fieldset><legend>New alert</legend>' +
        `Symbol <input id="asym" size="10" value="${esc(sym)}" style="text-transform:uppercase"> ` +
        '<select id="akind"><option value="above">price above</option><option value="below">price below</option>' +
        '<option value="pct">daily % change ≥</option></select> ' +
        '<input id="aval" size="8" inputmode="decimal"> <input type="submit" value="Add alert"> <span id="amsg" class="err"></span>' +
        "</fieldset></form>" +
        '<p><small>Checked every 15 seconds while APPLN is open. Each alert fires once, then switches off. ' +
        `<span id="acount">${active}</span> / 50 active.</small></p>` +
        '<h3>Your alerts</h3><div id="alist">' + listHtml + "</div><hr>" +
        '<h3>Alert log</h3><div id="alog">' + logHtml + "</div></div>";
      $("#aform", page).addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const symbol = $("#asym").value.trim().toUpperCase();
        const value = parseFloat($("#aval").value.replace(",", "."));
        if (!SYMBOL_RE.test(symbol)) return ($("#amsg").textContent = "Enter a symbol.");
        if (isNaN(value)) return ($("#amsg").textContent = "Enter a number.");
        const r = await api("/api/alerts", { action: "add", symbol, kind: $("#akind").value, value });
        if (r.status !== 200) return ($("#amsg").textContent = r.data.error || "Could not add alert.");
        $("#amsg").textContent = "";
        $("#aval").value = "";
        refreshState();
      });
    }
    page.querySelectorAll("[data-del]").forEach((a) => a.addEventListener("click", async (ev) => {
      ev.preventDefault();
      await api("/api/alerts", { action: "delete", id: a.dataset.del });
      refreshState();
    }));
    const cl = $("#clearlog", page);
    if (cl) cl.addEventListener("click", async (ev) => {
      ev.preventDefault();
      await api("/api/alerts", { action: "clear_log" });
      refreshState();
    });
  }

  function pageWatch(page) {
    page.innerHTML = '<div class="scroll"><h2>Watchlist</h2>' +
      '<form id="wform">Add symbol: <input id="wsym" size="12" style="text-transform:uppercase"> <input type="submit" value="Add"> ' +
      `<span id="wmsg" class="err"></span> <small>(${S.state ? S.state.watchlist.length : 0} / 30)</small></form>` +
      '<p><small>Refreshes every 15 seconds. Stocks, ETFs, crypto (BTC-USD), FX (EURUSD=X) and futures (ES=F) all work.</small></p>' +
      '<div id="wtable"></div></div>';
    renderWatchPageRows();
    $("#wform", page).addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const symbol = $("#wsym").value.trim().toUpperCase();
      if (!SYMBOL_RE.test(symbol)) return ($("#wmsg").textContent = "Enter a symbol.");
      const r = await api("/api/watchlist", { action: "add", symbol });
      if (r.status !== 200) return ($("#wmsg").textContent = r.data.error || "Could not add.");
      refreshState();
    });
  }
  function renderWatchPageRows() {
    const box = $("#wtable");
    if (!box || !S.state) return;
    box.innerHTML = '<table border="1" cellpadding="2" cellspacing="0"><tr><th>Symbol</th><th>Name</th><th class="n">Last</th>' +
      '<th class="n">Chg</th><th class="n">%Chg</th><th class="n">Volume</th><th class="n">Updated</th><th></th></tr>' +
      S.state.watchlist.map((s) => {
        const q = wlQuotes[s];
        return `<tr><td><a href="#" data-cmd="${esc(s)} GP">${esc(s)}</a></td><td>${esc(q && q.name || "")}</td>` +
          (q ? quoteCells(q) : '<td colspan="5" class="muted">…</td>') +
          `<td><a href="#" data-wl="up" data-s="${esc(s)}">up</a> <a href="#" data-wl="down" data-s="${esc(s)}">down</a> ` +
          `<a href="#" data-wl="remove" data-s="${esc(s)}">remove</a></td></tr>`;
      }).join("") + "</table>";
    box.querySelectorAll("[data-wl]").forEach((a) => a.addEventListener("click", async (ev) => {
      ev.preventDefault();
      await api("/api/watchlist", { action: a.dataset.wl, symbol: a.dataset.s });
      refreshState();
    }));
  }

  function pageScreener(page) {
    const sectors = (S.state && S.state.sectors) || {};
    const f = S.eqs.form || {};
    const inp = (id, ph) => `<input id="${id}" size="7" placeholder="${ph}" value="${esc(f[id] || "")}">`;
    page.innerHTML = '<div class="scroll"><h2>Equity screener</h2>' +
      '<form id="eform"><table cellpadding="2">' +
      `<tr><td>Market cap ($bn)</td><td>${inp("mktcap_min", "min")} to ${inp("mktcap_max", "max")}</td>` +
      `<td>P/E</td><td>${inp("pe_min", "min")} to ${inp("pe_max", "max")}</td></tr>` +
      `<tr><td>Sector</td><td><select id="sector"><option value="">Any</option>${Object.entries(sectors).map(([k, v]) =>
        `<option value="${esc(k)}"${f.sector === k ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></td>` +
      `<td>% change</td><td>${inp("chg_min", "min")} to ${inp("chg_max", "max")}</td></tr>` +
      `<tr><td>Volume (min)</td><td>${inp("volume_min", "e.g. 1000000")}</td><td></td>` +
      '<td><input type="submit" value="Screen"></td></tr></table></form>' +
      '<p><small>US stocks. Top 50 by market cap; click a column heading to sort.</small></p><div id="ebox"></div></div>';
    $("#eform", page).addEventListener("submit", (ev) => { ev.preventDefault(); runScreen(page); });
    if (S.eqs.form) runScreen(page);
  }
  function runScreen(page) {
    const ids = ["mktcap_min", "mktcap_max", "pe_min", "pe_max", "chg_min", "chg_max", "volume_min", "sector"];
    const form = {};
    for (const id of ids) form[id] = $("#" + id, page).value.trim();
    S.eqs.form = form;
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(form)) {
      if (!v) continue;
      q.set(k, k.startsWith("mktcap") ? String(parseFloat(v) * 1e9) : v);
    }
    S.gen++;
    const box = $("#ebox", page);
    load(box, "/api/screener?" + q.toString(), (rows) => { S.eqs.rows = rows; renderScreen(box); });
  }
  function renderScreen(box) {
    const cols = [["symbol", "Symbol"], ["name", "Name"], ["price", "Price"], ["change_percent", "% Chg"],
                  ["volume", "Volume"], ["market_cap", "Mkt cap"], ["pe", "P/E"]];
    const { sort, dir } = S.eqs;
    const rows = S.eqs.rows.slice().sort((a, b) => {
      const x = a[sort], y = b[sort];
      if (x == null) return 1;
      if (y == null) return -1;
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * dir;
    });
    if (!rows.length) { box.innerHTML = '<p class="muted">No matches.</p>'; return; }
    box.innerHTML = `<p>${rows.length} results</p><table border="1" cellpadding="2" cellspacing="0"><tr>` +
      cols.map(([k, t]) => `<th class="sort${k === "symbol" || k === "name" ? "" : " n"}" data-sort="${k}">${t}${k === sort ? (dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("") + "</tr>" +
      rows.map((r) => `<tr><td><a href="#" data-cmd="${esc(r.symbol)} GP">${esc(r.symbol)}</a></td><td>${esc(r.name)}</td>` +
        `<td class="n">${num(r.price)}</td><td class="n">${signed(r.change_percent, 2, "%")}</td>` +
        `<td class="n">${big(r.volume)}</td><td class="n">${big(r.market_cap)}</td><td class="n">${r.pe == null ? "—" : num(r.pe, 1)}</td></tr>`).join("") +
      "</table>";
    box.querySelectorAll("[data-sort]").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.sort;
      S.eqs.dir = S.eqs.sort === k ? -S.eqs.dir : (k === "symbol" || k === "name" ? 1 : -1);
      S.eqs.sort = k;
      renderScreen(box);
    }));
  }

  function renderNeedKey(el) {
    el.innerHTML = '<div class="keybox"><b>The Macro page needs a free FRED API key.</b>' +
      '<p>Get one in a minute at <a href="https://fred.stlouisfed.org/docs/api/api_key.html">fred.stlouisfed.org</a>, then paste it here. ' +
      "The rest of APPLN works without it.</p>" +
      '<form id="kform">paste your free FRED key: <input id="fkey" size="34" spellcheck="false"> <input type="submit" value="Save"></form>' +
      '<p id="kmsg" class="err"></p></div>';
    $("#kform", el).addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const r = await api("/api/fred_key", { key: $("#fkey").value });
      if (r.status !== 200) return ($("#kmsg").textContent = r.data.error || "Could not save the key.");
      await refreshState();
      navigate(null, "ECO", true, true);
    });
  }
  function pageMacro(page) {
    page.innerHTML = '<div class="scroll"><h2>Macro</h2><div id="mbox"></div></div>';
    const box = $("#mbox", page);
    curveData = null;
    load(box, "/api/macro", (d) => {
      curveData = d;
      const c = d.curve;
      box.innerHTML = '<table border="1" cellpadding="3" cellspacing="0"><tr><th>Indicator</th><th class="n">Latest</th>' +
        '<th class="n">Previous</th><th>As of</th><th>Last 3 years</th></tr>' +
        d.series.map((s, i) => `<tr><td>${esc(s.label)}</td><td class="n"><b>${num(s.value, 2)}${s.unit === "%" ? "%" : ""}</b></td>` +
          `<td class="n">${num(s.prev, 2)}${s.unit === "%" ? "%" : ""}</td><td>${esc(s.date)}</td>` +
          `<td><canvas class="spark" data-spark="${i}"></canvas></td></tr>`).join("") + "</table>" +
        `<h3>Treasury yield curve</h3><p class="legend"><span style="color:var(--c1)">&#9472;&#9472; ${esc(c.latest.date || "")}</span>` +
        (c.year_ago.date ? `<span style="color:var(--c6)">- - ${esc(c.year_ago.date)} (a year earlier)</span>` : "") + "</p>" +
        '<div class="curvebox"><canvas id="curve"></canvas></div>' +
        '<table border="1" cellpadding="2" cellspacing="0" style="margin-top:6px"><tr><th></th>' +
        c.labels.map((l) => `<th class="n">${esc(l)}</th>`).join("") + "</tr>" +
        `<tr><td>${esc(c.latest.date || "")}</td>${c.latest.values.map((v) => `<td class="n">${v == null ? "—" : num(v, 2)}</td>`).join("")}</tr>` +
        (c.year_ago.date ? `<tr><td>${esc(c.year_ago.date)}</td>${c.year_ago.values.map((v) => `<td class="n">${v == null ? "—" : num(v, 2)}</td>`).join("")}</tr>` : "") +
        "</table>" +
        '<p><small><a href="#" id="chkey">change FRED key</a></small></p>';
      drawMacroCharts();
      $("#chkey", box).addEventListener("click", (ev) => { ev.preventDefault(); renderNeedKey(box); });
    });
  }
  function drawMacroCharts() {
    if (!curveData) return;
    const c = curveData.curve;
    const canvas = $("#curve");
    if (canvas) {
      const series = [{ values: c.latest.values, color: APPLNChart.css("--c1"), width: 2 }];
      if (c.year_ago.date) series.push({ values: c.year_ago.values, color: APPLNChart.css("--c6"), dash: [5, 4] });
      APPLNChart.lineChart(canvas, c.labels, series, { unit: "%" });
    }
    document.querySelectorAll("[data-spark]").forEach((cv) => {
      const s = curveData.series[+cv.dataset.spark];
      APPLNChart.lineChart(cv, s.history.map((p) => p[0]), [{ values: s.history.map((p) => p[1]), color: APPLNChart.css("--c1"), width: 1.2 }], { spark: true });
    });
  }

  function pageHelp(page) {
    const t = [
      ["&lt;TICKER&gt; GP", "Chart: candlesticks and volume, 1D to 5Y, with indicators", "AAPL GP"],
      ["&lt;TICKER&gt; Q", "Quote with last-updated time", "MSFT Q"],
      ["&lt;TICKER&gt; FA", "Fundamentals: statements, ratios, earnings, SEC filings", "NVDA FA"],
      ["&lt;TICKER&gt; N", "Latest 20 headlines for the ticker", "TSLA N"],
      ["&lt;TICKER&gt; OMON", "Options chain, calls and puts side by side", "SPY OMON"],
      ["&lt;TICKER&gt; ALRT", "Set a price or % change alert", "BTC-USD ALRT"],
      ["W", "Watchlist: add, remove and reorder symbols", "W"],
      ["EQS", "Equity screener", "EQS"],
      ["ECO", "Macro: rates, inflation, jobs, GDP, yield curve", "ECO"],
      ["N", "Market-wide news", "N"],
      ["ALRT", "All alerts and the alert log", "ALRT"],
      ["HELP", "This list", "HELP"],
    ];
    page.innerHTML = '<div class="scroll"><h2>Commands</h2>' +
      '<p>Type a command in the bar at the top and press Enter. Commands are not case-sensitive. ' +
      "A ticker on its own opens its chart. A function on its own (e.g. <tt>FA</tt>) uses the current ticker.</p>" +
      '<table border="1" cellpadding="3" cellspacing="0"><tr><th>Command</th><th>What it does</th><th>Try</th></tr>' +
      t.map(([c, d, e]) => `<tr><td><tt>${c}</tt></td><td>${d}</td><td><a href="#" data-cmd="${e}"><tt>${e}</tt></a></td></tr>`).join("") +
      "</table><h3>Symbols</h3><p>Stocks and ETFs: <tt>AAPL</tt>, <tt>SPY</tt>. Crypto: <tt>BTC-USD</tt>. " +
      "FX: <tt>EURUSD=X</tt>. Futures: <tt>ES=F</tt>, <tt>CL=F</tt>. Indices: <tt>^GSPC</tt>.</p>" +
      "<p>Quotes show when they were last updated. A quote more than 15 minutes old while its market is open is marked DELAYED.</p></div>";
  }

  // ---------------------------------------------------------------------
  // start
  // ---------------------------------------------------------------------
  window.APPLN = { refreshState, run };
  (async () => {
    await refreshState();
    if (S.state && S.state.watchlist.length) S.symbol = S.state.watchlist[0];
    navigate(S.symbol, "GP");
  })();
})();
