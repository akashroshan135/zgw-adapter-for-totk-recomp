#!/usr/bin/env python3
"""ZGW Adapter for TotK Recomp.

Makes ZGW (an exlaunch mod with its own exefs/subsdk1) run on a stock TotK Recomp by patching the recomp's build kit,
and turns TKMM's RomfsLiteEX output into the flat romfs the recomp reads.  Nothing is keyed to a recomp release, a ZGW
version, a build id or a file hash: the build kit is patched by anchored edits (an edit whose anchor is missing or
ambiguous stops the install with the name of the edit), and ZGW's code anchors are found by instruction signature
(zgw_anchors.py) while the recomp lifts the plugin.

Run it with the recomp's own Python:   build-kit\\python\\python.exe zgw_adapter.py <command> --game <recomp folder>

  install   patch the build kit, convert the mod folder, rebuild, report whether the plugin was accepted
  check     change nothing; report what install would do
  photo-check  compile-check the Photo Mode sources against this install's headers with the build kit's clang
  diagnose  zip up what is needed to see why a built plugin stays off at play (--service-run adds a fresh service run)
  restore   put back what the last install changed (build-kit files, mod folder, ini, install state)
  scan      print the anchors of a subsdk NSO:   zgw_adapter.py scan path\\to\\subsdk1
  selftest  apply the patches to a source tree (the three files) and syntax-check the result
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True   # never leave __pycache__ folders in the build kit
HERE = Path(__file__).resolve().parent
MARK = 'ZGW-ADAPTER-FOR-TOTK-RECOMP'
VERSION = 'v1.0.0'
KIT_FILES = ('recomp/gen.py', 'runtime/plugin_init.c', 'tools/exefs_plugins.py')
KIT_NEW = ('recomp/zgw_anchors.py',)
FLAG = 'native-flat.flag'
SHARD_DIR = 'RomfsLiteEX'


class PatchError(Exception):
    pass


# ======================================================================================= text patching
class Edit:
    """Replace `old` (which must occur exactly `count` times) with `new`."""

    def __init__(self, name, old, new, count=1):
        self.name, self.old, self.new, self.count = name, old, new, count

    def apply(self, text, rel):
        found = text.count(self.old)
        if found != self.count:
            raise PatchError(f'{rel}: edit "{self.name}": its anchor occurs {found} times, expected {self.count}. '
                             f'This recomp version changed that code; the adapter needs a new anchor for it.')
        return text.replace(self.old, self.new)


def lf(text):
    return text.replace('\r\n', '\n')


def apply_edits(rel, raw, edits, optional=()):
    """Edits applied to the bytes of one file, its line endings kept.  Returns (new bytes, names applied, skipped)."""
    text = raw.decode('utf-8')
    crlf = '\r\n' in text
    text = lf(text)
    done, skipped = [], []
    for e in edits:
        if e.name in optional_names(optional):
            found = text.count(e.old)
            if found == 0:
                skipped.append(e.name)
                continue
        text = e.apply(text, rel)
        done.append(e.name)
    return (text.replace('\n', '\r\n') if crlf else text).encode('utf-8'), done, skipped


def optional_names(optional):
    return set(optional)


# ---------------------------------------------------------------------------------- tools/exefs_plugins.py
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

# ------------------------------------------------------------------------------------- recomp/gen.py
GEN_TRAMPOLINE = '''        # A native-flat ZGW plugin (tools/zgw_adapter.py; anchors found by signature, recomp/zgw_anchors.py).  ZGW rebases
        # LR from a slot before tail-entering its callback.  A lifted C return cannot express that guest continuation:
        # run it explicitly after the callback, which completes the caller's frame and restores callee-saved registers.
        zgw = zgw_anchors.for_module(mod)
        if zgw and entry - mod.base == zgw.trampoline and self.copying is None:
            target = mod.base + zgw.target
            slot = mod.base + zgw.slot
            return ([f'void {fname(entry)}(Cpu *c) {{',
                     f'    c->x[16] = {hx(slot)};',
                     '    uint64_t continuation = lda64(c->x[16]);',
                     '    c->x[30] = continuation;',
                     f'    {fname(target)}(c);',
                     '    c->pc = continuation;',
                     f'    {MUSTTAIL} rt_dispatch(c);',
                     '}'], {target})
'''
GEN_ENTER = '''        # ZGW's cache flush/invalidate helpers must publish process-alias writes before its AINB factory validates the
        # original address.  The runtime limits this to the init.
        if zgw and entry - mod.base in zgw.cache_helpers:
            enter += ['    { extern void rt_plugin_cache_sync(uint64_t, uint64_t); rt_plugin_cache_sync(c->x[0], c->x[1]); }']
        # 1.4.3's AS callback payload is the component itself, not the legacy event wrapper.
        if zgw and entry - mod.base == zgw.as_accessor:
            enter += ['    { extern int rt_zgw_as_owner(Cpu *); if (rt_zgw_as_owner(c)) return; }']
'''
GEN_LEGACY_ORIG_OLD = '''        kept = self.patched
        self.patched = {a: alts for a, alts in kept.items() if not entry <= a < end}
        try:
            lines, r = self.function(entry, end)
        finally:
            self.patched = kept
'''
GEN_LEGACY_ORIG_NEW = '''        kept, kept_copies = self.patched, self.copies
        self.patched = {a: alts for a, alts in kept.items() if not entry <= a < end}
        # An original trampoline must bypass whole-function code overlays too.  Otherwise a competing far-jump hook
        # re-enters the current hook forever.  (Recomp 0.5.2 handles this itself, with orig_copy: this edit is then skipped.)
        self.copies = {a: ks for a, ks in kept_copies.items() if not entry <= a < end}
        try:
            lines, r = self.function(entry, end)
        finally:
            self.patched, self.copies = kept, kept_copies
'''
GEN_EDITS = [
    Edit('import', "import vlocals  # noqa: E402\n", f"import vlocals  # noqa: E402\nimport zgw_anchors  # noqa: E402  # {MARK} v{VERSION}\n"),
    Edit('trampoline', "        mod, starts = self.mod, self.starts\n", "        mod, starts = self.mod, self.starts\n" + GEN_TRAMPOLINE),
    Edit('cache and AS hooks', "        if self.copying is None and entry in self.copies:\n",
         GEN_ENTER + "        if self.copying is None and entry in self.copies:\n"),
    Edit('legacy original copy', GEN_LEGACY_ORIG_OLD, GEN_LEGACY_ORIG_NEW),
]
GEN_OPTIONAL = ('legacy original copy',)

# ------------------------------------------------------------------------------- runtime/plugin_init.c
C_CACHE_AND_AS = r'''// ---- native-flat plugins (tools/zgw_adapter.py)
// Synchronizes the writable process aliases a plugin's init holds at its guest cache maintenance (the generator calls
// this from the plugin's own flush/invalidate helpers): the words written through an alias reach their source while the
// alias is still mapped, before the plugin's code reads them back.
void rt_plugin_cache_sync(uint64_t address, uint64_t size) {
    if (!running || rt_game_version != 143 || !size || size > UINT64_MAX - address) return;
    uint64_t end = address + size;
    for (int i = 0; i < naliases; i++) {
        Alias *al = &aliases[i];
        if (!al->live || al->size != PAGE) continue;
        const RtLoaded *m = module_holding(al->src, al->size);
        if (!m || !(m->plugin || !strcmp(m->name, "main"))) continue;
        if ((address < al->src + al->size && end > al->src) || (address < al->dst + al->size && end > al->dst)) flush(al);
    }
}

// ZGW's AS callback receives game::component::AS in 1.4.3. Its owning Actor is at +0x18; the legacy nested +8 accessor
// dereferences the component's debug name instead. Consumers expect Actor+0x228.
#define ZGW_AS_VTABLE_143 0x3678648ull   // main-relative vtable of game::component::AS in game 1.4.3
int rt_zgw_as_owner(Cpu *c) {
    if (rt_game_version != 143) return 0;
    uint64_t component = c->x[0];
    if (!component) return 0;
    uint64_t vtable = LD64(component);
    const RtLoaded *type_module = module_holding(vtable, 8);
    // This accessor is shared with AINB nodes. Their original nested layout stays valid; only the native AS component
    // requires the 1.4.3 owner adapter.
    if (!type_module || strcmp(type_module->name, "main") || vtable - type_module->base != ZGW_AS_VTABLE_143) return 0;
    c->x[0] = LD64(component + 0x18);
    static int reported;
    if (!reported) {
        reported = 1;
        rt_log("native-flat plugin: AS owner adapter 1.4.3 used (component=%#llx, actor=%#llx)",
               (unsigned long long)component, (unsigned long long)c->x[0]);
    }
    return 1;
}

'''

C_FLAT = r'''// ---- native flat RomFS (tools/zgw_adapter.py)
// A mod folder with native-flat.flag has its files served by the host's RomFS overlay, so the SDK file hooks a RomFsLiteEx
// plugin installs in its init are taken back right after it (zgw_native_files). The flag may carry a line
//   sdk_restore 0xaabb0 0xab0a0 ...
// naming the sdk-module offsets to restore; without one the four ZGW has hooked in every release so far are used.
#define PROGRAM_ID UINT64_C(0x0100F2C0115B6000)   // this runtime is exclusively TotK
typedef struct { const char *label; int flat, nsdk; uint64_t sdk[16]; } FlatInfo;
static FlatInfo flat_tab[16];
static int flat_n;
static char flat_lock;
static uint64_t flat_callback_svcs[0x80];

// label: "plugin<N> (<mod folder>)" (loader.c). Cached by label pointer; a plugin is flat when its mod folder holds the flag.
static const FlatInfo *flat_info(const char *label) {
    int n = __atomic_load_n(&flat_n, __ATOMIC_ACQUIRE);
    for (int i = 0; i < n; i++)
        if (flat_tab[i].label == label) return &flat_tab[i];
    FlatInfo f = {label, 0, 0, {0}};
    const char *open = strstr(label, " ("), *close = strrchr(label, ')');
    const char *dir = mods_dir();
    if (rt_game_version == 143 && dir && open && close && close > open + 2) {
        char name[256], path[PLAT_PATH_MAX];
        size_t len = (size_t)(close - (open + 2));
        if (len < sizeof name) {
            memcpy(name, open + 2, len);
            name[len] = 0;
            snprintf(path, sizeof path, "%s/%s/native-flat.flag", dir, name);
            FILE *fp = fopen(path, "rb");
            if (fp) {
                f.flat = 1;
                char line[512];
                while (fgets(line, sizeof line, fp)) {
                    if (strncmp(line, "sdk_restore", 11)) continue;
                    char *p = line + 11, *e;
                    f.nsdk = 0;
                    for (;;) {
                        uint64_t v = strtoull(p, &e, 0);
                        if (e == p || f.nsdk >= 16) break;
                        f.sdk[f.nsdk++] = v;
                        p = e;
                    }
                }
                fclose(fp);
                if (!f.nsdk) {
                    static const uint64_t def[] = {0xaabb0, 0xab0a0, 0xab3b0, 0xefb60};
                    for (unsigned j = 0; j < sizeof def / sizeof *def; j++) f.sdk[f.nsdk++] = def[j];
                }
            }
        }
    }
    while (__atomic_test_and_set(&flat_lock, __ATOMIC_ACQUIRE)) {}
    n = flat_n;
    for (int i = 0; i < n; i++)
        if (flat_tab[i].label == label) {
            __atomic_clear(&flat_lock, __ATOMIC_RELEASE);
            return &flat_tab[i];
        }
    if (n == 16) {
        __atomic_clear(&flat_lock, __ATOMIC_RELEASE);
        return NULL;
    }
    flat_tab[n] = f;
    __atomic_store_n(&flat_n, n + 1, __ATOMIC_RELEASE);
    __atomic_clear(&flat_lock, __ATOMIC_RELEASE);
    return &flat_tab[n];
}

static const FlatInfo *flat_plugin_at(uint64_t a) {
    int is_plugin = 0;
    const char *label = ldr_label(a, &is_plugin);
    return is_plugin && label ? flat_info(label) : NULL;
}

// After a native-flat plugin's init: the sdk file hooks it wrote are taken back, in the module and in any alias of it.
static void zgw_native_files(const RtLoaded *plugin) {
    const FlatInfo *fi = flat_plugin_at(plugin->base);
    if (!fi || !fi->flat) return;
    for (int i = 0; i < naliases; i++) if (aliases[i].live) flush(&aliases[i]);
    int restored = 0;
    for (int k = 0; k < ldr_count(); k++) {
        const RtLoaded *sdk = ldr_module(k);
        if (strcmp(sdk->name, "sdk") || !pre || !pre[k]) continue;
        for (int j = 0; j < fi->nsdk; j++) {
            uint64_t off = fi->sdk[j], address = sdk->base + off, page = address & ~(PAGE - 1);
            if (off + 4 > sdk->text_end) rt_fatal("native flat files: SDK entry %#llx out of range", (unsigned long long)off);
            if (memcmp((void *)(uintptr_t)address, pre[k] + off, 4)) {
                if (!plat_mem_protect(page, PAGE, PLAT_PROT_RW)) rt_fatal("native flat files: unseal failed");
                memcpy((void *)(uintptr_t)address, pre[k] + off, 4);
                if (!plat_mem_protect(page, PAGE, PLAT_PROT_READ)) rt_fatal("native flat files: seal failed");
                restored++;
            }
            for (int i = 0; i < naliases; i++)
                if (aliases[i].live && address >= aliases[i].src && address + 4 <= aliases[i].src + aliases[i].size) {
                    uint64_t a = address - aliases[i].src;
                    memcpy((void *)(uintptr_t)(aliases[i].dst + a), pre[k] + off, 4);
                    memcpy(aliases[i].snap + a, pre[k] + off, 4);
                }
        }
    }
    rt_log("native flat RomFS: %d SDK file hooks replaced by host I/O", restored);
}

'''

C_SVC_OLD = "    if (!running) return 0;\n    svc_count[imm & 0x7F]++;\n"
C_SVC_NEW = r'''    if (!running) {
        // A native-flat plugin's callbacks run on the game's threads after the init.
        const FlatInfo *fi = play ? flat_plugin_at(pc) : NULL;
        if (fi && fi->flat) {
            if (__atomic_fetch_add(&flat_callback_svcs[imm & 0x7f], 1, __ATOMIC_RELAXED) == 0)
                rt_log("native-flat plugin callback uses svc %#x at %#llx", imm, (unsigned long long)pc);
            if (imm == 0x29 && c->x[1] == 18) {
                c->x[0] = 0;
                c->x[1] = PROGRAM_ID;
                return 1;
            }
        }
        return 0;
    }
    svc_count[imm & 0x7F]++;
'''
C_INFO18_OLD = "        if (id == 65001) {\n            info_65001++;\n"
C_INFO18_NEW = r'''        // GetInfo(ProgramId): the SVC ABI returns Result in x0 and the queried u64 in x1.
        if (id == 18) {
            info_count[18]++;
            c->x[0] = 0;
            c->x[1] = PROGRAM_ID;
            return 1;
        }
        if (id == 65001) {
            info_65001++;
'''
C_LOOKUP = r'''// nn::ro::LookupSymbol for plugins (ZGW resolves game functions by name): names are looked up in the modules already
// loaded by the host and in the host function table. No module loading.
static struct { const char *name; uint64_t address; } lookup_symbols[4096];
static int lookup_symbol_count;
static void prepare_lookup_symbols(void) {
    if (lookup_symbol_count) return;
    for (int i = 0;; i++) {
        const char *name = hostfn_table_name(0, i);
        if (!name) break;
        GuestFn fn = hostfn_override(name);
        if (!fn) continue;
        if (lookup_symbol_count >= 4096) rt_fatal("plugin symbol map capacity exceeded");
        lookup_symbols[lookup_symbol_count++] = (typeof(lookup_symbols[0])){name, hostfn_register(name, fn)};
    }
}
static void plugin_lookup_symbol(Cpu *c) {
    uint64_t *out = (uint64_t *)(uintptr_t)c->x[0];
    const char *name = (const char *)(uintptr_t)c->x[1];
    uint64_t address = ldr_symbol(name);
    if (!address)
        for (int i = 0; i < lookup_symbol_count; i++)
            if (!strcmp(name, lookup_symbols[i].name)) { address = lookup_symbols[i].address; break; }
    *out = address;
    c->x[0] = address ? 0 : R_NOT_IMPLEMENTED;
    if (!address) rt_log("plugin symbol lookup unresolved: %s", name);
}
HOST_OVERRIDE("_ZN2nn2ro12LookupSymbolEPmPKc", plugin_lookup_symbol);

'''
C_EDITS = [
    Edit('marker', "#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n",
         f"// {MARK} v{VERSION}\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n"),
    Edit('GetInfo table size', "static uint64_t svc_count[0x80], info_count[18], info_65001;",
         "static uint64_t svc_count[0x80], info_count[19], info_65001;"),
    Edit('GetInfo record loop', "    for (int i = 0; i < 18; i++)\n        if (info_count[i])", "    for (int i = 0; i < 19; i++)\n        if (info_count[i])"),
    Edit('cache sync and AS owner', "static uint32_t process_memory(int unmap,", C_CACHE_AND_AS + "static uint32_t process_memory(int unmap,"),
    Edit('flat RomFS', "// ---- svcs and imports\nstatic void write_record(const char *refused);\n",
         C_FLAT + "// ---- svcs and imports\nstatic void write_record(const char *refused);\n"),
    Edit('svc callbacks', C_SVC_OLD, C_SVC_NEW),
    Edit('GetInfo 18', C_INFO18_OLD, C_INFO18_NEW),
    Edit('LookupSymbol', "// Every JUMP_SLOT import of a plugin binds here", C_LOOKUP + "// Every JUMP_SLOT import of a plugin binds here"),
    Edit('LookupSymbol import', "    uint64_t outer = import_lr;   // an import that calls back into the plugin, which imports again\n",
         "    if (!strcmp(name, \"_ZN2nn2ro12LookupSymbolEPmPKc\")) {\n        plugin_lookup_symbol(c);\n        return;\n    }\n"
         "    uint64_t outer = import_lr;   // an import that calls back into the plugin, which imports again\n"),
    Edit('symbols at setup', "static void environment(void) {\n    ldr_plugin_import = plugin_import;\n",
         "static void environment(void) {\n    prepare_lookup_symbols();\n    ldr_plugin_import = plugin_import;\n"),
    Edit('flat files after the service init', "        running = 0;\n        rt_log(\"plugin-init: %s DT_INIT returned\", m->name);\n",
         "        running = 0;\n        zgw_native_files(m);\n        rt_log(\"plugin-init: %s DT_INIT returned\", m->name);\n"),
    Edit('flat files after the start init', "        running = 0;\n        if (failed[0]) snprintf(why[i]",
         "        running = 0;\n        zgw_native_files(m);\n        if (failed[0]) snprintf(why[i]"),
    Edit('trace table size', "traced[64];", "traced[512];"),
    Edit('trace loop bound', "i < NROOTS && ntraced < 64;", "i < NROOTS && ntraced < 512;"),
]

ALL_EDITS = {'recomp/gen.py': (GEN_EDITS, GEN_OPTIONAL), 'runtime/plugin_init.c': (C_EDITS, ()),
             'tools/exefs_plugins.py': (EXEFS_EDITS, ())}


def patch_tree(root, write=True, source_of=None):
    """Patch the three files under `root` (a build-kit or a source tree).  Returns {rel: (applied, skipped)}.
    All edits are made in memory first: nothing is written unless every edit applies."""
    out, new = {}, {}
    for rel, (edits, optional) in ALL_EDITS.items():
        raw = (source_of(rel) if source_of else (Path(root) / rel).read_bytes())
        text = raw.decode('utf-8')
        if MARK in text:
            raise PatchError(f'{rel} is already patched by this adapter (restore it first)')
        if 'native-flat.flag' in text and 'ZGW - Tears of Ecstasy' in text:
            raise PatchError(f'{rel} holds an older ZGW adapter\'s patch. Restore the official build kit first '
                             f'(the old installer\'s --restore, or re-extract the recomp release), then run this again.')
        data, done, skipped = apply_edits(rel, raw, edits, optional)
        if rel.endswith('.py'):
            compile(lf(data.decode('utf-8')), rel, 'exec')   # a patched Python file must at least parse
        new[rel] = data
        out[rel] = (done, skipped)
    if write:
        for rel, data in new.items():
            (Path(root) / rel).write_bytes(data)
    return out, new


# ======================================================================================= game folder
def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


def fnv(data):
    h = 0x811C9DC5
    for b in data:
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return f'{h:08X}'


def read_state(game):
    p = game / 'totk-install.json'
    if not p.is_file():
        raise SystemExit(f'{game} is not a recomp install folder (no totk-install.json).')
    return json.loads(p.read_text(encoding='utf-8-sig'))


def kit_python(game):
    for rel in ('build-kit/python/python.exe', 'build-kit/python/bin/python3', 'build-kit/python/bin/python'):
        if (game / rel).is_file():
            return game / rel
    return None


def nso_anchors(path):
    """Anchors of a subsdk NSO through the recomp's own NSO loader (build-kit/recomp/nso.py), or None."""
    return _anchors_of(path)


def _anchors_of(path, recomp_dir=None):
    added = [str(HERE)] + ([str(recomp_dir)] if recomp_dir else [])
    for a in reversed(added):   # zgw_anchors from here first, nso.py from the build kit's recomp folder
        sys.path.insert(0, a)
    try:
        import zgw_anchors
        try:
            from nso import Nso
        except ImportError:
            Nso = _MiniNso
        n = Nso(str(path))
        return n.build_id, zgw_anchors.find(n.image, n.text[0], n.text[1])
    finally:
        for a in added:
            sys.path.remove(a)


class _MiniNso:
    """Just enough of recomp/nso.py (image, text, build_id) for `scan` outside a build kit."""

    def __init__(self, path):
        import struct
        import lz4.block
        raw = Path(path).read_bytes()
        assert raw[:4] == b'NSO0', path
        flags = struct.unpack_from('<I', raw, 0xC)[0]
        self.build_id = raw[0x40:0x60].rstrip(b'\0').hex()
        segs = []
        for i in range(3):
            off, mem, size = struct.unpack_from('<III', raw, 0x10 + i * 16)
            csz = struct.unpack_from('<I', raw, 0x60 + i * 4)[0]
            d = raw[off:off + csz]
            segs.append((mem, lz4.block.decompress(d, uncompressed_size=size) if flags & (1 << i) else d))
        bss = struct.unpack_from('<I', raw, 0x3C)[0]
        self.text = (segs[0][0], len(segs[0][1]))
        end = segs[2][0] + len(segs[2][1]) + bss
        img = bytearray((end + 0xFFF) & ~0xFFF)
        for off, d in segs:
            img[off:off + len(d)] = d
        self.image = img


def find_zgw_mods(game):
    """[(mod folder, subsdk file, build id, anchors)] of the mods whose subsdk is ZGW (by signature)."""
    out = []
    mods = game / 'mods'
    for d in sorted(p for p in mods.iterdir() if p.is_dir()) if mods.is_dir() else []:
        for sub in ('exefs', 'romfs/exefs'):
            ex = d / sub
            for f in sorted(ex.glob('subsdk*')) if ex.is_dir() else []:
                try:
                    bid, a = _anchors_of(f, game / 'build-kit' / 'recomp')
                except Exception as e:   # not an NSO, or lz4 missing
                    print(f'  {f}: not read as an NSO ({e})')
                    continue
                if a:
                    out.append((d, f, bid, a))
    return out


def flat_state(mod):
    shards = sorted(p for p in (mod / SHARD_DIR).iterdir() if p.is_dir()) if (mod / SHARD_DIR).is_dir() else []
    return dict(shards=shards, romfs=(mod / 'romfs').is_dir() and any((mod / 'romfs').iterdir()), flag=(mod / FLAG).is_file())


def convert_mod(mod, journal, copy=False):
    """TKMM's RomfsLiteEX/<shard>/... into <mod>/romfs/... (hard links, else copies), the original folder renamed
    aside (reversible), exefs kept, native-flat.flag written."""
    st = flat_state(mod)
    ex = mod / 'exefs'
    if not ex.is_dir() and (mod / 'romfs' / 'exefs').is_dir():
        shutil.move(str(mod / 'romfs' / 'exefs'), str(ex))
        journal['moves'].append([str(ex), str(mod / 'romfs' / 'exefs')])
        print('  moved romfs/exefs up to exefs')
    if st['shards']:
        dest = mod / 'romfs'
        if st['romfs']:
            raise PatchError(f'{mod.name}: has both romfs/ and {SHARD_DIR}/; remove one and run again.')
        files = links = copies = clashes = 0
        t0 = time.time()
        for shard in st['shards']:
            for src in shard.rglob('*'):
                rel = src.relative_to(shard)
                tgt = dest / rel
                if src.is_dir():
                    tgt.mkdir(parents=True, exist_ok=True)
                    continue
                files += 1
                tgt.parent.mkdir(parents=True, exist_ok=True)
                if tgt.exists():
                    clashes += 1
                    continue
                if not copy:
                    try:
                        os.link(src, tgt)
                        links += 1
                        continue
                    except OSError:
                        pass
                shutil.copy2(src, tgt)
                copies += 1
        dest.mkdir(exist_ok=True)
        aside = mod / (SHARD_DIR + '.tkmm-original')
        if aside.exists():
            raise PatchError(f'{aside} already exists')
        (mod / SHARD_DIR).rename(aside)
        journal['moves'].append([str(aside), str(mod / SHARD_DIR)])
        journal['created'].append(str(dest))
        print(f'  romfs: {files} files from {len(st["shards"])} shards ({links} linked, {copies} copied, {clashes} name clashes '
              f'kept first) in {time.time() - t0:.0f} s; {SHARD_DIR} kept as {aside.name}')
    elif not st['romfs']:
        print('  note: the mod folder has neither romfs/ nor RomfsLiteEX/; only its exefs is used')
    if not st['flag']:
        (mod / FLAG).write_text('# Written by zgw_adapter.py: this mod\'s files are served flat by the host (native flat RomFS).\n'
                                '# Optional: sdk_restore 0xaabb0 0xab0a0 ...   (sdk-module offsets to restore after the init)\n',
                                encoding='utf-8', newline='')
        journal['created'].append(str(mod / FLAG))
    return st


INI_LIST_KEYS = ('mods_order', 'mods_disabled', 'mods_no_code')


def update_ini(text, name):
    """The mod on, with its code, and in the order list."""
    def get(key):
        m = re.search(r'^[ \t]*' + key + r'[ \t]*=([^\r\n]*)', text, re.M | re.I)
        return m, [v.strip() for v in (m.group(1).split('|') if m else []) if v.strip()]

    for key in INI_LIST_KEYS:
        m, vals = get(key)
        if key == 'mods_order':
            if name in vals:
                continue
            vals = [name] + vals
        elif name in vals:
            vals = [v for v in vals if v != name]
        else:
            continue
        line = f'{key} = ' + '|'.join(vals)
        if m:
            text = re.sub(r'^[ \t]*' + key + r'[ \t]*=[^\r\n]*', lambda _m: line, text, count=1, flags=re.M | re.I)
        else:
            text += ('' if text.endswith('\n') or not text else '\n') + line + '\n'
    return text


def plugin_status(game, mod, sub):
    """(kind, note) of the plugin's line in build-cache/plugins.status, or (None, why)."""
    f = game / 'build-cache' / 'plugins.status'
    if not f.is_file():
        return None, 'build-cache/plugins.status was not written'
    key = fnv(f'{mod.name}/{sub.relative_to(mod).as_posix()}'.encode())
    for line in f.read_text(encoding='utf-8', errors='replace').splitlines():
        p = line.split('\t')
        if p and p[0] == key and len(p) >= 3:
            return p[2], p[-1] if len(p) > 4 else ''
    return None, f'no line for {key} in plugins.status'


def inside(p, parent):
    if not Path(p).resolve().is_relative_to(Path(parent).resolve()):
        raise SystemExit(f'Unsafe path: {p}')


def cmd_check(game, args):
    state = read_state(game)
    print(f'Recomp folder: {game}')
    print(f'  release {state.get("release")}, game {state.get("version")}')
    if not kit_python(game):
        print('  !! no build-kit python: install the recomp with its build kit first')
    try:
        _, new = patch_tree(game / 'build-kit', write=False)
        print('  build kit: every edit applies')
        for rel, (done, skipped) in _.items():
            print(f'    {rel}: {len(done)} edits' + (f', skipped (not needed here): {", ".join(skipped)}' if skipped else ''))
    except PatchError as e:
        print(f'  !! build kit: {e}')
    except FileNotFoundError as e:
        print(f'  !! build kit file missing: {e}')
    mods = find_zgw_mods(game)
    if not mods:
        print('  !! no mod with a ZGW subsdk found under mods/ (TKMM output: mods/<name>/exefs/subsdk1)')
    for d, f, bid, a in mods:
        st = flat_state(d)
        print(f'  mod "{d.name}": {f.relative_to(d).as_posix()} sha256 {sha(f)[:16]}..., build id {bid[:16]}...')
        print(f'    anchors: trampoline {a.trampoline:#x} -> {a.target:#x} slot {a.slot:#x}, cache helpers '
              f'{", ".join(hex(x) for x in a.cache_helpers)}, AS accessor {a.as_accessor:#x}')
        print(f'    layout: {len(st["shards"])} {SHARD_DIR} shards, romfs {"present" if st["romfs"] else "absent"}, '
              f'flag {"present" if st["flag"] else "absent"}')
        kind, note = plugin_status(game, d, f)
        print(f'    last build: {kind or "?"}: {note}')
    return 0


def cmd_install(game, args):
    state = read_state(game)
    py = kit_python(game)
    if not py:
        raise SystemExit('No build-kit python found: install the recomp with its build kit first.')
    if shutil.disk_usage(game).free < 8 * 1024 ** 3:
        raise SystemExit('At least 8 GiB of free disk space is needed for the rebuild and backups.')
    mods = find_zgw_mods(game)
    if args.mod:
        mods = [m for m in mods if m[0].name == args.mod]
    if not mods:
        raise SystemExit('No mod with a ZGW subsdk found under mods/. Install ZGW with TKMM first (or pass --mod NAME).')
    if len(mods) > 1:
        raise SystemExit('More than one ZGW mod folder: ' + ', '.join(m[0].name for m in mods) + '. Pass --mod NAME.')
    mod, sub, bid, anchors = mods[0]
    print(f'ZGW found: mods/{mod.name} ({sub.relative_to(mod).as_posix()}, build id {bid[:12]}...)')
    kit = game / 'build-kit'
    stamp = time.strftime('%Y%m%d-%H%M%S')
    backup = game / 'Mod-Backups' / f'zgw-adapter-{stamp}'
    n = 1
    while backup.exists():   # two installs in one second
        n += 1
        backup = game / 'Mod-Backups' / f'zgw-adapter-{stamp}-{n}'
    inside(backup, game)
    backup.mkdir(parents=True)
    journal = {'game': str(game), 'mod': mod.name, 'files': [], 'new_files': [], 'moves': [], 'created': [], 'result': 'in-progress'}

    def save():
        (backup / 'journal.json').write_text(json.dumps(journal, indent=1))

    def keep(rel):
        p = game / rel
        if p.exists():
            (backup / 'original' / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, backup / 'original' / rel)
            journal['files'].append(rel)
        else:
            journal['new_files'].append(rel)
        save()

    pristine = game / 'build-kit' / '.zgw-originals'
    try:
        # 1) the build kit: patched from the official files (an earlier install of this adapter is undone first)
        for rel in KIT_FILES:
            keep('build-kit/' + rel)
        for rel in KIT_NEW:
            keep('build-kit/' + rel)
        keep('totk.ini')
        keep('totk-install.json')
        for p in (game / 'build-cache').glob('*'):
            if p.is_file():
                keep(p.relative_to(game).as_posix())
        for rel in KIT_FILES:
            o = pristine / rel
            if o.is_file() and MARK in (kit / rel).read_text(encoding='utf-8'):
                shutil.copy2(o, kit / rel)   # reinstall: start from the official file again
        res, _ = patch_tree(kit, write=False)
        for rel in KIT_FILES:   # keep the official files for the next reinstall (first install only)
            o = pristine / rel
            if not o.is_file():
                o.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(kit / rel, o)
        patch_tree(kit, write=True)
        shutil.copy2(HERE / 'zgw_anchors.py', kit / 'recomp' / 'zgw_anchors.py')
        for rel, (done, skipped) in res.items():
            print(f'  patched build-kit/{rel}: {len(done)} edits' + (f' (skipped, not needed: {", ".join(skipped)})' if skipped else ''))
        # 2) the mod folder
        print(f'Converting mods/{mod.name}...')
        convert_mod(mod, journal, copy=args.copy)
        save()
        # 3) ini
        if not args.no_ini:
            ini = game / 'totk.ini'
            text = ini.read_bytes().decode('utf-8-sig') if ini.exists() else ''   # bytes: line endings stay as they are
            new = update_ini(text, mod.name)
            if new != text:
                ini.write_bytes(new.encode('utf-8'))
                print(f'  totk.ini: "{mod.name}" on, with its code, in the order list')
        # 4) rebuild
        if args.no_build:
            print('Skipping the rebuild (--no-build): run the recomp\'s own rebuild, or this again without it.')
            journal['result'] = 'patched-no-build'
            save()
            return 0
        env = {k: v for k, v in os.environ.items() if not k.startswith('TOTK_')}
        sp = game / 'totk-install.json'
        st = json.loads(sp.read_text(encoding='utf-8-sig'))
        for step in ('lift', 'compile'):
            st.get('steps', {}).pop(step, None)
        sp.write_text(json.dumps(st, indent=1), encoding='utf-8', newline='')
        log = backup / 'build.log'
        print(f'Rebuilding the recomp with the plugin (this can take several minutes). Log: {log}')
        with log.open('a', encoding='utf-8') as f:
            r = subprocess.run([str(py), '-B', '-m', 'installer', '--dest', str(game), '--root', str(kit)], cwd=kit, env=env,
                               stdout=f, stderr=subprocess.STDOUT)
        if r.returncode:
            raise RuntimeError(f'the recomp\'s installer failed (exit {r.returncode}); see {log}')
        kind, note = plugin_status(game, mod, sub)
        journal['plugin_status'] = [kind, note]
        if kind != 'plugin':
            raise RuntimeError(f'the plugin was not accepted: {kind}: {note}\n  Full log: {log}\n  Service-run logs: build-cache/work/plugins (if kept)')
        print(f'Plugin accepted: {note}')
        journal['result'] = 'installed'
        save()
        print(f'Done. Start the game normally. Backup / undo: {backup}')
        return 0
    except BaseException as e:
        journal['result'] = 'failed'
        save()
        print(f'\nInstall did not finish: {e}')
        if not isinstance(e, KeyboardInterrupt):
            print(f'Nothing is undone automatically so you can read the build log; run "restore" to put everything back. Backup: {backup}')
        return 1


def restore_one(game, b):
    base = game / 'Mod-Backups'
    j = json.loads((b / 'journal.json').read_text())
    inside(b, base)
    for dst, src in reversed(j['moves']):   # moved/renamed: put back
        if Path(dst).exists() and not Path(src).exists():
            Path(src).parent.mkdir(parents=True, exist_ok=True)
            Path(dst).rename(src)
    for p in j['created']:   # created by the install (the flat romfs holds links only; the shards are back in place)
        p = Path(p)
        inside(p, game)
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    for rel in j['files']:
        shutil.copy2(b / 'original' / rel, game / rel)
    for rel in j['new_files']:
        p = game / rel
        if p.is_file():
            p.unlink()
    shutil.rmtree(game / 'build-kit' / '.zgw-originals', ignore_errors=True)
    j['result'] = 'restored'
    (b / 'journal.json').write_text(json.dumps(j, indent=1))
    print(f'Restored from {b.name}')


def cmd_restore(game, args):
    base = game / 'Mod-Backups'
    cands = sorted(p for p in base.glob('zgw-adapter-*') if (p / 'journal.json').is_file()) if base.is_dir() else []
    if args.backup:
        cands = [Path(args.backup)]
    cands = [c for c in cands if json.loads((c / 'journal.json').read_text()).get('result') != 'restored']
    if not cands:
        raise SystemExit('No install of this adapter left to restore.')
    for b in reversed(cands):   # newest first, back to the state before the first install
        restore_one(game, b)
    print("Done. Run the recomp's own rebuild to regenerate its code without the plugin.")
    return 0


PHOTO_SOURCES = ('freecam', 'input', 'photo', 'hud', 'game_hud', 'wheel', 'audio', 'menu_native')


def find_photo_src(game, given=None):
    for c in ([Path(given)] if given else []) + [game / 'PhotoMode-Source' / 'src', HERE / 'photomode' / 'src']:
        if (c / 'photo.c').is_file():
            return c
    return None


def clang_of(game):
    for rel in ('build-kit/llvm/bin/clang.exe', 'build-kit/llvm/bin/clang'):
        if (game / rel).is_file():
            return game / rel
    return None


def rt_flags(game):
    """The recomp's own compile flags for runtime sources: the rtflags line of the build file the installer made (what
    Photo Mode's build.py reads too), else rebuilt from the build kit's folders.  Returns (flags, where from)."""
    import shlex
    ninja = game / 'build-cache' / 'work' / 'build' / 'build.ninja'
    if ninja.is_file():
        m = re.search(r'^rtflags = (.+)$', ninja.read_text(encoding='utf-8', errors='replace'), re.M)
        if m:
            flags = re.sub(r'-fprofile-use=\S+', '', m.group(1))
            return shlex.split(flags, posix=False), 'build-cache/work/build/build.ninja'
    kit = game / 'build-kit'
    found = {}
    wanted = {'vk_mem_alloc.h': None, 'layout.h': None, 'romfs_config.h': None}
    for root in (game / 'build-cache', kit):
        if not root.is_dir():
            continue
        for f in root.rglob('*.h'):
            if f.name in wanted and wanted[f.name] is None and 'node_modules' not in f.parts:
                wanted[f.name] = f.parent
    inc = [kit / 'runtime', kit / 'runtime' / 'platform', kit / 'runtime' / 'third_party' / 'imgui']
    for d in wanted.values():
        if d:
            inc.append(d)
            if d.name == 'vma':
                inc.append(d.parent)
    for rel in ('deps/include', 'deps-mingw/include', 'toolchain/deps-mingw/include', 'llvm/include'):
        if (kit / rel).is_dir():
            inc.append(kit / rel)
    flags = ['-O0', '-fno-strict-aliasing', '-march=x86-64-v3', '-w']
    for d in inc:
        flags += ['-I', str(d)]
    return flags, 'rebuilt from the build kit (no build.ninja found): ' + ', '.join(str(d.relative_to(game)) if d.is_relative_to(game) else str(d) for d in inc)


def run_photo_check(game, src, per_file_timeout=240):
    """clang -fsyntax-only of Photo Mode's compiled sources against THIS install's headers (the build kit's own
    toolchain).  Returns (report text, number of failed files)."""
    clang = clang_of(game)
    if not clang:
        return 'No build-kit/llvm/bin/clang(.exe): cannot check.\n', -1
    flags, where = rt_flags(game)
    lines = [f'compiler: {clang}', f'sources: {src}', f'flags from: {where}', 'flags: ' + ' '.join(flags), '']
    bad = 0
    for name in PHOTO_SOURCES:
        f = src / (name + ('.cpp' if name in ('hud', 'menu_native') else '.c'))
        if not f.is_file():
            lines.append(f'{name}: source missing')
            bad += 1
            continue
        try:
            r = subprocess.run([str(clang), *flags, '-I', str(src), '-fsyntax-only', str(f)], cwd=game / 'build-kit',
                               capture_output=True, text=True, errors='replace', timeout=per_file_timeout)
            err = (r.stdout + r.stderr)
            n = len(re.findall(r'\berror:', err))
            lines.append(f'{name}: {"OK" if r.returncode == 0 else f"FAILED ({n} errors)"}')
            if r.returncode:
                bad += 1
                lines += ['    ' + l for l in [x for x in err.splitlines() if 'error' in x][:80]]   # the compiler's error lines
        except subprocess.TimeoutExpired:
            lines.append(f'{name}: timed out')
            bad += 1
    return '\n'.join(lines) + '\n', bad


def cmd_photo_check(game, args):
    src = find_photo_src(game, args.photo_src)
    if not src:
        raise SystemExit('No Photo Mode sources found (PhotoMode-Source/src in the game folder or --photo-src).')
    text, bad = run_photo_check(game, src)
    out = game / f'photo-check-{time.strftime("%Y%m%d-%H%M%S")}.txt'
    out.write_text(text, encoding='utf-8')
    print(text if len(text) < 6000 else text[:6000] + f'\n... (see {out})')
    print(f'Report: {out}')
    return 1 if bad else 0


def cmd_diagnose(game, args):
    """One zip describing this install (works on any recomp folder, with or without this adapter): versions, the build
    kit's patched files, the mod folders, ZGW's configuration, the plugin build record, logs, Photo Mode parts."""
    import zipfile
    stamp = time.strftime('%Y%m%d-%H%M%S')
    out = game / f'zgw-diagnostics-{stamp}.zip'
    notes = []

    def add(zf, path, arc, limit=3_000_000, tail=False):
        path = Path(path)
        if not path.is_file():
            notes.append(f'missing: {arc}')
            return
        data = path.read_bytes()
        if len(data) > limit:
            data = data[-limit:] if tail else data[:limit]
            notes.append(f'truncated: {arc}')
        zf.writestr(arc, data)

    def listing(root, cap=60000, skip=()):
        rows = []
        for f in sorted(Path(root).rglob('*')):
            rel = f.relative_to(root).as_posix()
            if any(rel.startswith(x) for x in skip):
                continue
            try:
                rows.append(f'{rel}{"/" if f.is_dir() else ""}\t{"" if f.is_dir() else f.stat().st_size}')
            except OSError:
                pass
            if len(rows) >= cap:
                rows.append('... capped')
                break
        return '\n'.join(rows)

    run_dir = game / 'zgw-service-run'
    if args.service_run:
        exe = game / ('totk.exe' if (game / 'totk.exe').is_file() else 'totk')
        if not exe.is_file():
            raise SystemExit('no totk.exe in the game folder')
        shutil.rmtree(run_dir, ignore_errors=True)
        run_dir.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith('TOTK_')}
        env.update(TOTK_MODS_DIR=str(game / 'mods'), TOTK_MODS_WITHOUT_CODE='1', TOTK_MODS_DISABLED='',
                   TOTK_BACKGROUND_WINDOW='1', TOTK_ASSUME_FOCUS='1')
        ini = game / 'totk.ini'
        m = re.search(r'^mods_order\s*=\s*(.*)$', ini.read_text(encoding='utf-8-sig'), re.M) if ini.is_file() else None
        if m:
            env['TOTK_MODS_ORDER'] = m.group(1).strip()
        print('Running the plugin service run once with the installed totk.exe (up to 5 minutes)...')
        try:
            r = subprocess.run([str(exe), '--plugin-init', str(run_dir)], cwd=game, env=env, capture_output=True, timeout=300)
            (run_dir / 'stdout-stderr.log').write_bytes(r.stdout + b'\n' + r.stderr)
            notes.append(f'service run exit code {r.returncode}')
        except subprocess.TimeoutExpired:
            notes.append('service run timed out')
    print('Collecting (hashing totk.exe and listing the mod folders can take a minute)...')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('adapter-version.txt', f'zgw_adapter {VERSION}\n')
        # --- versions and hashes
        rows = []
        for rel in ('totk.exe', 'totk', 'totk.ini', 'totk-install.json', 'recomplauncher.json', 'VERSION'):
            f = game / rel
            if f.is_file():
                rows.append(f'{rel}\t{f.stat().st_size}\t{sha(f)}')
        kit = game / 'build-kit'
        for rel in KIT_FILES + KIT_NEW + ('runtime/freecam.c', 'runtime/input.c', 'runtime/ui/menu.cpp', 'recomp/patches.py',
                                         'tools/build_game.py', 'tools/exefs_patches.py'):
            f = kit / rel
            if f.is_file():
                text = f.read_bytes()
                rows.append(f'build-kit/{rel}\t{len(text)}\t{hashlib.sha256(text).hexdigest()}\tmarker={MARK.encode() in text}')
            else:
                rows.append(f'build-kit/{rel}\tmissing')
        zf.writestr('hashes.tsv', '\n'.join(rows))
        for rel in KIT_FILES + KIT_NEW:   # the real, possibly patched, files: to diff a working install against this one
            add(zf, kit / rel, 'build-kit/' + rel, limit=2_000_000)
        for rel in ('runtime/freecam.c', 'runtime/input.c'):
            add(zf, kit / rel, 'build-kit/' + rel, limit=400_000)
        # --- game folder, mods, Photo Mode
        zf.writestr('game-top-level.tsv', '\n'.join(f'{f.name}{"/" if f.is_dir() else ""}\t{"" if f.is_dir() else f.stat().st_size}'
                                                    for f in sorted(game.iterdir())))
        mods = game / 'mods'
        for d in sorted(p for p in mods.iterdir() if p.is_dir()) if mods.is_dir() else []:
            top = []
            for f in sorted(d.iterdir()):
                n = sum(1 for _ in f.rglob('*')) if f.is_dir() else 0
                top.append(f'{f.name}{"/" if f.is_dir() else ""}\t{f.stat().st_size if f.is_file() else n}')
            zf.writestr(f'mods/{d.name}/top-level.tsv', '\n'.join(top))
            for sub in ('exefs', 'atmosphere', 'cheats'):
                if (d / sub).is_dir():
                    rows = [f'{f.relative_to(d).as_posix()}\t{f.stat().st_size}\t{sha(f)}' for f in sorted((d / sub).rglob('*')) if f.is_file()]
                    zf.writestr(f'mods/{d.name}/{sub}-files.tsv', '\n'.join(rows))
            for flag in (FLAG,):
                add(zf, d / flag, f'mods/{d.name}/{flag}', limit=20_000)
            for sub in ('romfs', SHARD_DIR, SHARD_DIR + '.tkmm-original'):   # file names and sizes only
                if (d / sub).is_dir():
                    zf.writestr(f'mods/{d.name}/{sub}-listing.tsv', listing(d / sub, cap=200000))
        for d in ('PhotoMode-Source', 'PhotoMode-Assets'):
            if (game / d).is_dir():
                zf.writestr(f'{d}-listing.tsv', listing(game / d, cap=5000))
        # --- plugin build: status, records and the service run logs the installer left in build-cache/work
        for f in sorted((game / 'build-cache').glob('*')):
            if f.is_file() and f.stat().st_size < 3_000_000:
                add(zf, f, 'build-cache/' + f.name)
        work = game / 'build-cache' / 'work'
        if work.is_dir():
            zf.writestr('build-cache-work-top.tsv', '\n'.join(f'{f.name}{"/" if f.is_dir() else ""}' for f in sorted(work.iterdir())))
            for f in work.glob('plugins/**/*'):
                if f.is_file() and f.suffix != '.img' and f.name in ('record.json', 'run.log'):
                    add(zf, f, 'build-cache/work/' + f.relative_to(work).as_posix(), limit=3_000_000)
            nj = work / 'build' / 'build.ninja'
            if nj.is_file():   # only the lines Photo Mode's relink reads
                keep = [l[:6000] for l in nj.read_text(encoding='utf-8', errors='replace').splitlines()
                        if l.startswith(('rtflags =', 'libs =', 'cc =')) or (l.startswith('build ') and ': link' in l)]
                zf.writestr('build-ninja-extract.txt', '\n'.join(keep))
        # --- logs
        logs = sorted((game / 'logs').glob('*.log'), key=lambda f: f.stat().st_mtime)[-3:] if (game / 'logs').is_dir() else []
        for f in logs:
            add(zf, f, 'logs/' + f.name, limit=500_000, tail=True)
        base = game / 'Mod-Backups'
        for b in sorted(base.iterdir())[-4:] if base.is_dir() else []:
            add(zf, b / 'journal.json', f'Mod-Backups/{b.name}/journal.json', limit=500_000)
            add(zf, b / 'build.log', f'Mod-Backups/{b.name}/build.log', limit=1_500_000, tail=True)
        for d, f, bid, a in find_zgw_mods(game):
            zf.writestr('zgw-summary.txt', f'{d.name} {f.relative_to(d).as_posix()} sha256 {sha(f)} build id {bid}\n'
                        f'anchors {a}\nflag {(d / FLAG).is_file()} romfs {(d / "romfs").is_dir()}\n')
        # --- ZGW's own configuration lives on the virtual SD card
        sd = game / 'profile' / 'sdcard'
        if sd.is_dir():
            rows = []
            for f in sorted(sd.rglob('*')):
                if f.is_file():
                    rows.append(f'{f.relative_to(sd).as_posix()}\t{f.stat().st_size}')
                    if f.stat().st_size < 65536 and f.suffix.lower() in ('.ini', '.txt', '.json', '.toml', '.cfg'):
                        add(zf, f, 'sdcard/' + f.relative_to(sd).as_posix())
            zf.writestr('sdcard-listing.tsv', '\n'.join(rows[:20000]))
        else:
            notes.append('no profile/sdcard folder')
        prof = game / 'profile'
        if prof.is_dir():
            zf.writestr('profile-listing.tsv', listing(prof, cap=4000, skip=('sdcard/', 'shader', 'pipeline')))
        if run_dir.is_dir():
            for f in run_dir.rglob('*'):
                if f.is_file() and f.suffix != '.img':
                    add(zf, f, 'service-run/' + f.relative_to(run_dir).as_posix(), limit=3_000_000)
        src = find_photo_src(game, getattr(args, 'photo_src', None))
        if src and not args.no_photo_check:
            print(f'Compile-checking the Photo Mode sources ({src}) with the build kit\'s clang...')
            text, bad = run_photo_check(game, src)
            zf.writestr('photo-check.txt', text)
            notes.append(f'photo check: {"clang not found" if bad < 0 else f"{bad} of {len(PHOTO_SOURCES)} sources failed"}')
        zf.writestr('notes.txt', '\n'.join(notes) + '\n')
    print(f'Wrote {out} ({out.stat().st_size // 1024} KiB)')
    for n in notes:
        print('  ' + n)
    return 0


def cmd_scan(args):
    for p in args.files:
        bid, a = _anchors_of(p)
        print(p, '\n  build id', bid)
        print('  anchors', a and {k: (hex(v) if isinstance(v, int) else [hex(x) for x in v]) for k, v in a._asdict().items()})
    return 0


def cmd_selftest(args):
    root = Path(args.source)
    res, new = patch_tree(root, write=False)
    for rel, (done, skipped) in res.items():
        print(f'{rel}: {len(done)} edits applied' + (f', skipped: {", ".join(skipped)}' if skipped else ''))
    if args.out:
        for rel, data in new.items():
            t = Path(args.out) / rel
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(data)
        print(f'patched files written under {args.out}')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('install', 'check', 'restore', 'diagnose'):
        p = sub.add_parser(name)
        p.add_argument('--game', type=Path, default=Path('.'), help='the recomp folder (the one with totk.exe); default: here')
        if name == 'install':
            p.add_argument('--mod', help='the mod folder name when more than one holds ZGW')
            p.add_argument('--no-build', action='store_true', help='patch and convert, do not rebuild')
            p.add_argument('--no-ini', action='store_true', help='leave totk.ini alone')
            p.add_argument('--copy', action='store_true', help='copy the romfs files instead of hard-linking them')
        if name == 'diagnose':
            p.add_argument('--photo-src', help='Photo Mode sources to compile-check (default: PhotoMode-Source/src, else the ones shipped here)')
            p.add_argument('--no-photo-check', action='store_true')
            p.add_argument('--service-run', action='store_true', help='also run the plugin service run once with the installed totk.exe and include its record and log')
        if name == 'restore':
            p.add_argument('--backup', help='a specific Mod-Backups/zgw-adapter-* folder')
    p = sub.add_parser('photo-check')
    p.add_argument('--game', type=Path, default=Path('.'))
    p.add_argument('--photo-src')
    p = sub.add_parser('scan')
    p.add_argument('files', nargs='+')
    p = sub.add_parser('selftest')
    p.add_argument('source', help='a tree holding recomp/gen.py, runtime/plugin_init.c, tools/exefs_plugins.py')
    p.add_argument('--out', help='write the patched files under this folder')
    args = ap.parse_args()
    try:
        if args.cmd == 'scan':
            return cmd_scan(args)
        if args.cmd == 'selftest':
            return cmd_selftest(args)
        game = args.game.resolve()
        return {'install': cmd_install, 'check': cmd_check, 'restore': cmd_restore, 'diagnose': cmd_diagnose, 'photo-check': cmd_photo_check}[args.cmd](game, args)
    except (PatchError, RuntimeError) as e:
        print('ERROR: ' + str(e))
        return 1


if __name__ == '__main__':
    sys.exit(main())
