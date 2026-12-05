# APPLN

A free, local market-analysis terminal for Windows, built on OpenBB's free
providers (yfinance, FRED, SEC, CBOE). Plain late-90s HTML look. Analysis
only, no trading. The spec is in [PRD.md](PRD.md); the download page is
[carver.click/appln](https://carver.click/appln/).

## Layout

```
appln/app.py       desktop shell: local server + pywebview windows (main 1280×800, settings 420×380)
appln/server.py    127.0.0.1 HTTP server: the UI and a small JSON API (per-run token on every call)
appln/data.py      OpenBB fetchers, cache TTLs, backoff, DELAYED logic, chart ranges
appln/store.py     watchlist / alerts / settings in %APPDATA%\APPLN\state.json
appln/alerts.py    15-second alert checker, one-shot, Windows toast + alert log
appln/demo.py      offline made-up data (APPLN_DEMO=1 or --demo)
appln/web/         index.html, settings.html, app.js, chart.js (canvas candlesticks + indicators), style.css
packaging/         PyInstaller spec, Inno Setup script, icon
tests/             unit tests (python -m unittest discover tests)
```

## Run from source

```
cd apps/appln
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python -m appln                 # desktop window
python -m appln --demo          # made-up data, no network
python -m appln --serve         # no window; prints a URL to open in a browser
```

Provider models are imported one by one, not through the full `obb` app,
which keeps start-up quick and the installer small.

## Release

`.github/workflows/appln-release.yml` builds on a Windows runner: unit tests,
PyInstaller (one-folder), a self-test of the frozen app that imports every
provider model and fetches live data, a start-up timing, Inno Setup, and a
150 MB size check. Every run uploads `APPLN-Setup.exe` as a build artifact.

To publish, push a tag:

```
git tag appln-v0.1.0
git push origin appln-v0.1.0
```

The workflow attaches `APPLN-Setup.exe` to a GitHub Release of that name, and
the download page links to `releases/latest/download/APPLN-Setup.exe`.
