# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('C:/Users/ryanh/AppData/Local/Python/pythoncore-3.15-64/Lib/site-packages/customtkinter', 'customtkinter'), ('assets', 'assets'), ('shohoj_macro/gui/web', 'shohoj_macro/gui/web')]
binaries = []
hiddenimports = ['PIL', 'PIL._tkinter_finder', 'pynput', 'pynput.keyboard._win32', 'pynput.mouse._win32', 'cv2', 'numpy', 'customtkinter', 'openpyxl', 'playwright', 'playwright.sync_api', 'speech_recognition', 'pydub', 'httpx', 'pyautogui', 'webview', 'clr', 'gspread', 'google.oauth2', 'google.oauth2.service_account', 'shohoj_macro', 'shohoj_macro.ai', 'shohoj_macro.core', 'shohoj_macro.gui', 'shohoj_macro.utils']
tmp_ret = collect_all('shohoj_macro')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('playwright')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ShohojMacro',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['E:/shohojmacro/assets/icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ShohojMacro',
)
