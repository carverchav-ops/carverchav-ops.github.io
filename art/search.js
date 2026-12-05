// Search suggestions for artist names and work titles. The only script on
// the site; without it the search box stays hidden and everything else works.
(function () {
  var box = document.getElementById("search");
  if (!box) return;
  var input = document.getElementById("q");
  var list = document.getElementById("suggestions");
  var none = document.getElementById("noresult");
  box.hidden = false;

  var MAX = 10;
  var entries = null; // [{n: normalized, t: tokens, label, kind, url, artist}]
  var loading = null;
  var active = -1;
  var results = [];

  function norm(s) {
    return s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
      .replace(/[^a-z0-9]+/g, " ").trim();
  }

  function load() {
    if (!loading) {
      loading = fetch("/art/search-index.json").then(function (r) { return r.json(); }).then(function (d) {
        entries = [];
        d.a.forEach(function (a) {
          var n = norm(a[0]);
          entries.push({ n: n, t: n.split(" "), label: a[0], kind: "Artist", url: "/art/" + a[1] + "/", artist: true });
        });
        d.w.forEach(function (w) {
          var a = d.a[w[1]], n = norm(w[0]);
          entries.push({ n: n, t: n.split(" "), label: w[0] + (w[3] ? " (" + w[3] + ")" : ""),
            kind: a[0], url: "/art/" + a[1] + "/" + w[2] + "/", artist: false });
        });
      });
    }
    return loading;
  }

  // Damerau-Levenshtein (optimal string alignment) with early exit.
  function dist(a, b, max) {
    if (Math.abs(a.length - b.length) > max) return max + 1;
    var prev2 = null, prev = [], cur, i, j;
    for (j = 0; j <= b.length; j++) prev[j] = j;
    for (i = 1; i <= a.length; i++) {
      cur = [i];
      var rowMin = i;
      for (j = 1; j <= b.length; j++) {
        var c = a[i - 1] === b[j - 1] ? 0 : 1;
        var v = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + c);
        if (prev2 && i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, prev2[j - 2] + 1);
        cur[j] = v;
        if (v < rowMin) rowMin = v;
      }
      if (rowMin > max) return max + 1;
      prev2 = prev; prev = cur;
    }
    return prev[b.length];
  }

  function allowed(len) { return len >= 8 ? 2 : len >= 4 ? 1 : 0; }

  // Cost of matching one query token against an entry's tokens:
  // 0 exact prefix, otherwise edit distance to a token or its prefix.
  function tokenCost(q, tokens, last) {
    var max = allowed(q.length), best = max + 1;
    for (var k = 0; k < tokens.length; k++) {
      var t = tokens[k];
      if (t === q || (last && t.indexOf(q) === 0)) return 0;
      if (max === 0) continue;
      var d = dist(q, t, max);
      if (last && t.length > q.length) d = Math.min(d, dist(q, t.slice(0, q.length), max));
      if (d < best) best = d;
      if (best === 1 && max === 1) break;
    }
    return best <= max ? best : -1;
  }

  function search(raw) {
    var q = norm(raw);
    if (!q) return [];
    var qt = q.split(" ");
    var hits = [];
    for (var i = 0; i < entries.length; i++) {
      var e = entries[i], tier;
      if (e.n.indexOf(q) === 0) tier = 0;
      else if (e.n.indexOf(" " + q) >= 0) tier = 1;
      else if (e.n.indexOf(q) >= 0) tier = 2;
      else {
        var cost = 0;
        for (var k = 0; k < qt.length && cost >= 0; k++) {
          var c = tokenCost(qt[k], e.t, k === qt.length - 1);
          cost = c < 0 ? -1 : cost + c;
        }
        if (cost < 0) continue;
        tier = 3 + cost;
      }
      hits.push([tier, e.artist ? 0 : 1, e.n.length, e]);
    }
    hits.sort(function (a, b) { return a[0] - b[0] || a[1] - b[1] || a[2] - b[2]; });
    return hits.slice(0, MAX).map(function (h) { return h[3]; });
  }

  function render() {
    list.innerHTML = "";
    active = -1;
    var q = input.value.trim();
    if (!q) { list.hidden = true; none.hidden = true; input.setAttribute("aria-expanded", "false"); return; }
    results = search(q);
    none.hidden = results.length > 0;
    list.hidden = results.length === 0;
    input.setAttribute("aria-expanded", results.length ? "true" : "false");
    results.forEach(function (e, i) {
      var li = document.createElement("li");
      li.id = "s" + i;
      li.setAttribute("role", "option");
      var a = document.createElement("a");
      a.href = e.url;
      a.textContent = e.label + " ";
      var k = document.createElement("span");
      k.className = "kind";
      k.textContent = "— " + e.kind;
      a.appendChild(k);
      li.appendChild(a);
      list.appendChild(li);
    });
  }

  function highlight(i) {
    var items = list.children;
    if (!items.length) return;
    if (active >= 0) items[active].removeAttribute("aria-selected");
    active = (i + items.length) % items.length;
    items[active].setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", items[active].id);
  }

  var timer;
  input.addEventListener("focus", load);
  input.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(function () { load().then(render); }, 80);
  });
  input.addEventListener("keydown", function (ev) {
    if (ev.key === "ArrowDown") { ev.preventDefault(); highlight(active + 1); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); highlight(active - 1); }
    else if (ev.key === "Escape") { input.value = ""; render(); }
    else if (ev.key === "Enter") {
      ev.preventDefault();
      load().then(function () {
        if (active < 0) { clearTimeout(timer); render(); }
        var r = results[active >= 0 ? active : 0];
        if (r) location.href = r.url;
      });
    }
  });
})();
