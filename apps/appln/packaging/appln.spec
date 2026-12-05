# PyInstaller spec for APPLN (Windows, one-folder build).
#   pyinstaller --noconfirm packaging/appln.spec
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = SPECPATH + "/.."

# Provider models are imported by name at run time (see appln/data.py), so
# list them here.
hidden = [
    "openbb_yfinance.models.equity_historical",
    "openbb_yfinance.models.company_news",
    "openbb_yfinance.models.income_statement",
    "openbb_yfinance.models.balance_sheet",
    "openbb_yfinance.models.cash_flow",
    "openbb_yfinance.models.key_metrics",
    "openbb_yfinance.models.historical_eps",
    "openbb_yfinance.models.equity_screener",
    "openbb_sec.models.company_filings",
    "openbb_cboe.models.options_chains",
    "openbb_yfinance.models.options_chains",
    "openbb_fred.models.series",
    "appln.selftest",
    "appln.uitest",
    "appln.demo",
    "windows_toasts",
]
hidden += collect_submodules("openbb_yfinance.utils")
hidden += collect_submodules("openbb_sec.utils")
hidden += collect_submodules("openbb_cboe.utils")
hidden += collect_submodules("openbb_fred.utils")

datas = [(ROOT + "/appln/web", "appln/web")]
for pkg in ("openbb_yfinance", "openbb_sec", "openbb_cboe", "openbb_fred", "openbb_core", "yfinance"):
    datas += collect_data_files(pkg)
for dist in ("openbb-core", "openbb-yfinance", "openbb-sec", "openbb-cboe", "openbb-fred", "yfinance"):
    try:
        datas += copy_metadata(dist)
    except Exception:
        pass
datas += collect_data_files("curl_cffi")
datas += collect_data_files("certifi")

excludes = [
    "tkinter", "matplotlib", "IPython", "jupyter", "notebook", "pytest",
    "plotly", "openbb_charting", "openbb_technical", "openbb_platform_api",
    "pywry", "pytauri", "pytauri_plugins", "scipy", "statsmodels", "sklearn", "uvicorn", "PyQt5", "PyQt6", "PySide2", "PySide6",
]

a = Analysis(
    [ROOT + "/run_appln.py"],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="APPLN",
    icon=ROOT + "/packaging/appln.ico",
    console=False,
    upx=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="APPLN")
