/* APPLN settings window: every change is saved and applied at once. */
(function () {
  "use strict";
  const TOKEN = document.querySelector('meta[name="appln-token"]').content;
  const form = document.getElementById("f");

  async function call(path, body) {
    const opts = { headers: { "X-APPLN-Token": TOKEN } };
    if (body) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const r = await fetch(path, opts);
    return r.json();
  }

  function show(s) {
    form.theme.value = s.theme === "dark" ? "dark" : "light";
    form.notifications.checked = !!s.notifications;
    form.show_news.checked = !!s.show_news;
    document.documentElement.dataset.theme = form.theme.value;
  }

  async function refreshState() {
    try { show((await call("/api/state")).settings); } catch (e) { /* server gone */ }
  }

  form.addEventListener("change", async () => {
    const s = await call("/api/settings", {
      theme: form.theme.value,
      notifications: form.notifications.checked,
      show_news: form.show_news.checked,
    });
    show(s);
    document.getElementById("saved").textContent = "Saved.";
    setTimeout(() => { document.getElementById("saved").textContent = ""; }, 1500);
  });
  document.getElementById("close").addEventListener("click", () => window.close());

  window.APPLN = { refreshState };
  refreshState();
})();
