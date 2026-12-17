# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['DPrint.py'],
    pathex=[],
    binaries=[],
    datas=[('DPrint.ico', '.'), ('VERSAO_DPRINT.txt', '.'), ('DPrint.png', '.'), ('tkinterdnd2', 'tkinterdnd2')],
    hiddenimports=['tkinterdnd2'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tensorflow', 'keras', 'tensorboard', 'tensorflow_intel'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='DPrint_20261217_152935_274',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['DPrint.ico'],
)
