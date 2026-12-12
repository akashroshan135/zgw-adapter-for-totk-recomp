"""Names and paths shared by all the adapter's scripts."""
from pathlib import Path


def _read_version():
    """The adapter's version from VERSION.txt, the only place it is set. Returned with a leading "v"."""
    version_file = ROOT_DIR / 'VERSION.txt'
    try:
        number = version_file.read_text(encoding='utf-8-sig').strip().lstrip('v')   # utf-8-sig: Notepad may add a BOM
    except FileNotFoundError:
        number = ''
    if not number:
        raise SystemExit(f'{version_file} is missing or empty: extract the whole adapter package again.')
    return f'v{number}'


SRC_DIR = Path(__file__).resolve().parent   # the folder holding these scripts
ROOT_DIR = SRC_DIR.parent                   # the adapter folder: Install-ZGW.cmd, bin/, the .md files

MARK = 'ZGW-ADAPTER-FOR-TOTK-RECOMP'        # written into patched files, so they can be recognised
VERSION = _read_version()

# Build-kit files the adapter edits, and files it adds. Paths are relative to <recomp>/build-kit.
KIT_FILES = ('recomp/gen.py', 'recomp/lifter.py', 'runtime/cpu.h', 'runtime/plugin_init.c', 'tools/exefs_plugins.py')
KIT_NEW = ('recomp/zgw_anchors.py',)

# Game versions the adapter handles; keep in step with `supported` in flat_info (kit_patches/plugin_init.py), which is
# what turns native-flat handling on. Any other version is only warned about.
SUPPORTED_GAME_VERSIONS = ('1.2.1', '1.4.3')

FLAG = 'native-flat.flag'                   # marks a mod folder whose files the host serves directly
SHARD_DIR = 'RomfsLiteEX'                   # the folder TKMM exports the mod's files into
