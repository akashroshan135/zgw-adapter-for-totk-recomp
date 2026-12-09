"""Names and paths shared by all the adapter's scripts."""
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent   # the folder holding these scripts
ROOT_DIR = SRC_DIR.parent                   # the adapter folder: Install-ZGW.cmd, bin/, the .md files

MARK = 'ZGW-ADAPTER-FOR-TOTK-RECOMP'        # written into patched files, so they can be recognised
VERSION = 'v1.1.0'

# Build-kit files the adapter edits, and files it adds. Paths are relative to <recomp>/build-kit.
KIT_FILES = ('recomp/gen.py', 'recomp/lifter.py', 'runtime/cpu.h', 'runtime/plugin_init.c', 'tools/exefs_plugins.py')
KIT_NEW = ('recomp/zgw_anchors.py',)

FLAG = 'native-flat.flag'                   # marks a mod folder whose files the host serves directly
SHARD_DIR = 'RomfsLiteEX'                   # the folder TKMM exports the mod's files into
