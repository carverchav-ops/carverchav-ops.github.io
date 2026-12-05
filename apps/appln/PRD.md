# PRD: APPLN

## Goal
A free, local, Windows desktop market-analysis terminal in the spirit of Bloomberg, built on OpenBB and styled like a late-90s / early-2010s plain HTML page (like carver.click). Analysis only — no trading.

## Features
- Name: APPLN, after Apollon (Apollo)
- Logo: original line-drawn lyre (U-shaped body, scrolled horns, crossbar with pegs, 7 strings, small leaf sprig at the base), top-left, ~62×68 px inline SVG; stroke uses the theme's text color so it works in Light and Dark
- Header also has: "APPLN" name, "a market terminal" tagline, command bar, settings button; no help link, data-provider credit or website link anywhere in the UI
- Command bar: `<TICKER> <FUNC>` syntax — `GP` chart, `Q` quote, `FA` fundamentals, `N` news, `OMON` options, `ALRT` alerts; global: `W` watchlist, `EQS` screener, `ECO` macro, `HELP` (lists commands)
- Command bar: case-insensitive; unknown command shows "UNKNOWN COMMAND — type HELP"
- Watchlist: symbol, last, change, % change, volume, last-updated time
- Watchlist: default AAPL, MSFT, NVDA, SPY, QQQ, BTC-USD, ETH-USD, EURUSD=X, ES=F, CL=F; max 30 symbols; refresh every 15 s
- Charts: candlesticks + volume; ranges 1D, 5D, 1M, 6M, 1Y (default), 5Y
- Charts: indicators SMA(20/50/200), EMA(12/26), RSI(14), MACD(12,26,9), Bollinger(20,2); all off by default
- News: 20 latest headlines, per ticker or market-wide, newest first, links open in default browser
- Fundamentals: income statement, balance sheet, cash flow, key ratios, earnings history, SEC filings list; annual, last 5 years; toggle to quarterly
- Screener: filters market cap, P/E, sector, % change, volume; top 50 results; sortable columns
- Macro: fed funds, CPI, unemployment, GDP, Treasury yield curve (1M–30Y)
- Options chain: calls/puts side by side; strike, bid, ask, volume, OI, IV; nearest expiry default; ±10 strikes around spot
- Crypto / FX / futures: same quote + chart views as stocks
- Alerts: price above X, price below X, daily % change ≥ X; max 50 active
- Alerts: fire a Windows toast notification and append to an in-app alert log; checked only while APPLN runs; one-shot (disabled after firing)
- Settings: "settings" button opens a separate small window (420×380, not a page or popup inside the main window)
- Settings: Theme — Light (default) / Dark
- Settings: Desktop notifications for alerts — on (default) / off; when off, alerts still go to the alert log
- Settings: Show news — on (default) / off; when off, the news column is hidden and the chart widens
- Settings: changes apply immediately to the main window and persist locally
- Dark theme: same old-HTML layout, black background, light-gray text, light-blue links; all text ≥ 4.5:1 contrast

## Behaviour
- Data: free OpenBB providers only — yfinance, FRED, SEC, CBOE; no paid keys
- FRED key: optional; Macro page shows a "paste your free FRED key" box until set; rest of app works without it
- Every quote shows a last-updated timestamp; quotes older than 15 min (during market hours) are labelled DELAYED
- Provider error / rate limit: panel shows "DATA UNAVAILABLE — retrying" and retries with backoff; never crashes the app
- Cache TTLs: quotes 15 s, charts 5 min, news 5 min, fundamentals 24 h, macro 24 h
- Only the visible page fetches data; independent fetches run concurrently
- Performance: cold start < 3 s after first install; cached page render < 1 s; idle RAM < 300 MB
- Watchlist, alerts and settings persist locally between sessions
- Layout: main screen fits a 1280×800 window without scrolling — three columns (watchlist + alerts | chart | news); stacks to one column below ~900 px wide
- Aesthetic: browser-default look — white background, serif body text, blue underlined links, `<hr>` dividers, plain `<table border>` tables, breadcrumb line under header; no gradients, shadows, rounded corners or icon fonts
- Distribution: single `APPLN-Setup.exe` (target < 150 MB) with Start Menu shortcut and uninstaller; opens in its own window, not a browser tab
- Distribution: hosted on GitHub Releases, linked from carver.click; download page explains the SmartScreen warning

## Out of Scope (for now)
- Real-time streaming feeds (paid providers, Kalshi, Kalshi perps)
- Any trading: orders, broker connections, paper trading
- Portfolio / position tracking
- Accounts, logins, cloud sync
- Mac and Linux builds
- Code signing
- AI features (chat, summaries)
- Backtesting
- Multiple windows or draggable/custom panel layouts
