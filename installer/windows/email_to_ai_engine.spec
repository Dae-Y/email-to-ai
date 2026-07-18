# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# SPECPATH is a global set by PyInstaller containing the directory of this spec file.
spec_dir = SPECPATH
repo_root = os.path.abspath(os.path.join(spec_dir, '..', '..'))
src_dir = os.path.join(repo_root, 'src')

# Add the repository src directory to sys.path so PyInstaller can resolve the email_to_ai import.
sys.path.insert(0, src_dir)

block_cipher = None

# We collect submodules of ebcdic because ebcdic/__init__.py dynamically registers
# its cpXXX codecs at runtime using __import__() which PyInstaller's static analyzer cannot trace.
hidden_imports = collect_submodules('ebcdic')

# We collect data files for extract_msg because extract_msg/utils.py dynamically loads
# its default logging config JSON files from extract_msg/data/logging-config at runtime.
datas = collect_data_files('extract_msg')

a = Analysis(
    [os.path.join(spec_dir, 'engine_entry.py')],
    pathex=[src_dir],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Exclude development/UI-only utilities that are definitely not needed by the bridge.
    excludes=['streamlit', 'pytest', 'ipython', 'notebook', 'black', 'mypy', 'ruff'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='email-to-ai-engine',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # Disable UPX compression to focus on build reliability
    console=True,       # Must be console=True for Tauri stdio pipes to read JSON responses
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='email-to-ai-engine',
)
