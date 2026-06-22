# PyInstaller spec — run: pyinstaller BurnNoteBot.spec

block_cipher = None

a = Analysis(
    ["bot.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[
        "app_paths",
        "incentive_monitor",
        "tao_client",
        "telegram",
        "telegram.ext",
        "telegram.ext._application",
        "telegram.ext._applicationbuilder",
        "telegram.request",
        "telegram.request._httpxrequest",
        "httpx",
        "httpcore",
        "certifi",
        "anyio",
        "dotenv",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="BurnNoteBot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
