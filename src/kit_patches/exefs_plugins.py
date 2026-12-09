"""
Edits for build-kit/tools/exefs_plugins.py.

This is the recomp's plugin checker. It decides whether a plugin is safe enough to be enabled. The edits teach it
the things ZGW does (extra syscalls and imports, other ways of relocating hooked instructions).
"""
from config import MARK, VERSION
from patch_engine import Edit


# Injected helpers:
#   native_flat(p)        True if plugin p comes from a mod folder holding native-flat.flag.
#   any_native_flat(mods) True if any mod folder holds that flag.
EXEFS_HELPERS = '''

LOOKUP_SYMBOL = '_ZN2nn2ro12LookupSymbolEPmPKc'
# A mod folder with native-flat.flag (written by zgw_adapter.py) is a plugin whose files are served flat by the host
# (its RomFsLiteEx hooks are taken back at start, runtime/plugin_init.c): it may reach the wider kernel surface ZGW's
# own threads, sessions and handles need.  Memory-map calls stay fatal outside the init (runtime/svc.c).
FLAT_SVCS = {0x06, 0x08, 0x09, 0x16, 0x18, 0x21, 0x29, 0x40, 0x74, 0x75}


def native_flat(p):
    """The plugin record p comes from a mod folder that holds native-flat.flag (<mod>/exefs/subsdk1 -> <mod>)."""
    return bool(p.get('file')) and (Path(p['file']).parent.parent / 'native-flat.flag').is_file()


def any_native_flat(mods):
    mods = Path(mods)
    return mods.is_dir() and any((d / 'native-flat.flag').is_file() for d in mods.iterdir() if d.is_dir())
'''

# Injected helpers:
#   wide_value(word, at)       decodes a movz/movk sequence that builds a 64-bit constant.
#   direct_relocated_return()  accepts a relocated branch that never needs a jump back to the hook site.
EXEFS_RELOC = '''def wide_value(word, at):
    """(register, value, end) of a movz + up to three movk building a 64-bit constant at `at`, else None."""
    first = word(at)
    if first is None or first & 0xFF800000 != 0xD2800000:
        return None
    reg = first & 31
    value = ((first >> 5) & 0xFFFF) << (16 * ((first >> 21) & 3))
    end = at + 4
    for _ in range(3):
        w = word(end)
        if w is None or w & 0xFF80001F != 0xF2800000 | reg:
            break
        shift = 16 * ((w >> 21) & 3)
        value = (value & ~(0xFFFF << shift)) | (((w >> 5) & 0xFFFF) << shift)
        end += 4
    return reg, value, end


def direct_relocated_return(word, orig, site, at):
    """A relocated `b` / `bl` that never falls through to a jump back (a bl sets x30 to site + 4 itself)."""
    rel = pc_relative(orig, site)
    if rel is None or rel[0][0] != 'b':
        return False
    if not orig >> 31:
        return True   # an unconditional branch never falls through
    value = wide_value(word, at)
    return value is not None and value[:2] == (30, site + 4) and branch_target(word(value[2]), value[2]) == rel[1]


'''

# Injected into relocation_end(): more instruction shapes that count as a valid relocation.
EXEFS_RELOC_FORMS = '''    wide = wide_value(word, at)
    if kind in ('adr', 'adrp') and wide is not None and wide[:2] == (orig & 31, target):
        return wide[2]   # movz/movk of the value, the way exlaunch's older builds relocate adr/adrp
    if kind == 'b' and orig >> 31 and wide is not None and wide[:2] == (30, site + 4):
        branch = word(wide[2])   # bl: x30 = site + 4 by movz/movk, then b <target>
        if branch is not None and branch >> 26 == 5 and branch_target(branch, wide[2]) == target:
            return wide[2] + 4
    if kind in ('b.cond', 'cbz', 'tbz') and pc_relative(w0, at) == (rel[0], at + 8):
        back, forward = word(at + 4), word(at + 8)   # the branch over a b to site + 4 and a b to the target
        if (back is not None and forward is not None and back >> 26 == 5 and forward >> 26 == 5
                and branch_target(back, at + 4) == site + 4 and branch_target(forward, at + 8) == target):
            return at + 4
'''

# Injected into the service run (the trial start of the plugin) so it can already see the flat mod files.
EXEFS_ENV = '''    native_mods = os.environ.get('TOTK_MODS_DIR')
    if native_mods and any_native_flat(native_mods):
        # The service run only: serve the flat files before the plugin has a validated build record.  This never turns
        # a plugin on for play, and no guest game code starts in this mode.
        env['TOTK_MODS_WITHOUT_CODE'] = '1'
        env['TOTK_MODS_DISABLED'] = ''
        ini = Path(native_mods).parent / 'totk.ini'
        if ini.is_file():
            match = re.search(r'^mods_order\\s*=\\s*(.*)$', ini.read_text(encoding='utf-8-sig'), re.M)
            if match:
                env['TOTK_MODS_ORDER'] = match.group(1).strip()
'''

# The edits, in the order they are applied.
EXEFS_EDITS = [
    Edit('marker', "import argparse\nimport hashlib\n", f"# {MARK} v{VERSION}\nimport argparse\nimport hashlib\n"),
    Edit('GetInfo 18 (ProgramId)', "ALLOWED_INFO = {2, 3, 4, 5, 6, 7, 12, 13, 14, 15, 16, 17, 65001}",
         "ALLOWED_INFO = {2, 3, 4, 5, 6, 7, 12, 13, 14, 15, 16, 17, 18, 65001}"),
    Edit('LookupSymbol constant', "SNPRINTF = '_ZN2nn4util8SNPrintfEPcmPKcz'\n",
         "SNPRINTF = '_ZN2nn4util8SNPrintfEPcmPKcz'\nLOOKUP_SYMBOL = '_ZN2nn2ro12LookupSymbolEPmPKc'\n"),
    Edit('LookupSymbol import', "ALLOWED_IMPORTS = SAFE_LIBC | {SNPRINTF,", "ALLOWED_IMPORTS = SAFE_LIBC | {LOOKUP_SYMBOL, SNPRINTF,"),
    Edit('LookupSymbol reach', "REACH_IMPORTS = SAFE_LIBC | {SNPRINTF} | OS_MUTEX",
         "REACH_IMPORTS = SAFE_LIBC | {SNPRINTF, LOOKUP_SYMBOL, '_ZN2nn2oe17GetDisplayVersionEPNS0_14DisplayVersionE'} | OS_MUTEX"),
    Edit('flat helpers', "def u(v):\n    return int(v, 16) if isinstance(v, str) else v\n",
         "def u(v):\n    return int(v, 16) if isinstance(v, str) else v\n" + EXEFS_HELPERS.replace("LOOKUP_SYMBOL = '_ZN2nn2ro12LookupSymbolEPmPKc'\n", '', 1)),
    Edit('relocation helpers', "def relocation_end(word, orig, site, at):", EXEFS_RELOC + "def relocation_end(word, orig, site, at):"),
    Edit('relocation forms', "    (kind, _), target = rel\n    if kind == 'ldr':\n",
         "    (kind, _), target = rel\n" + EXEFS_RELOC_FORMS + "    if kind == 'ldr':\n"),
    Edit('direct relocated return', "        elif not returns_to(word, end, site + 4):\n            back = word(end)",
         "        elif not direct_relocated_return(word, w['old'], site, tramp) and not returns_to(word, end, site + 4):\n            back = word(end)"),
    Edit('flat svcs', "        for imm in sorted(svcs - REACH_SVCS):\n",
         "        allowed_svcs = REACH_SVCS | FLAT_SVCS if native_flat(p) else REACH_SVCS\n        for imm in sorted(svcs - allowed_svcs):\n"),
    Edit('service run env', "               TOTK_BACKGROUND_WINDOW='1', TOTK_ASSUME_FOCUS='1')\n",
         "               TOTK_BACKGROUND_WINDOW='1', TOTK_ASSUME_FOCUS='1')\n" + EXEFS_ENV),
    Edit('mods dir for the service run', "    args = ap.parse_args()\n    sys.stdout.reconfigure(errors='replace')\n",
         "    args = ap.parse_args()\n    if args.mods:\n        os.environ['TOTK_MODS_DIR'] = str(args.mods.resolve())\n    sys.stdout.reconfigure(errors='replace')\n"),
]
