"""
Edits for build-kit/runtime/plugin_init.c (the runtime side of plugin support).

The C_* strings below are C source inserted into that file.
"""
from config import MARK, VERSION
from patch_engine import Edit


# Injected C functions:
#   cache_sync()       copies writes between a memory alias and its source when the plugin flushes the cache.
#   rt_zgw_as_owner()  game 1.4.3 only: swaps an AS component argument for its owning Actor.
C_CACHE_AND_AS = r'''// ---- native-flat plugins (zgw_adapter.py)
void (*rt_plugin_cache_sync)(uint64_t addr);

// A process alias is a copy here: publish its writes when the plugin runs cache maintenance, so a hook written through
// the alias reads back as installed while the alias is still mapped.  Any size of alias, either side of it: the page
// the instruction addresses is published.
// Publishes one page of an alias, exactly as flush() does for the whole alias: the words that differ from the snapshot
// are written into the source (sealed pages are unsealed for the copy), then the snapshot of that page is refreshed.
// Everything else in the alias keeps its snapshot, so the final flush at unmap still publishes it.
static void flush_page(Alias *al, uint64_t off) {
    const RtLoaded *m = module_holding(al->src + off, PAGE);
    if (!m) { flush(al); return; }
    const uint8_t *now = (const uint8_t *)(uintptr_t)al->dst;
    if (!memcmp(now + off, al->snap + off, PAGE)) return;
    uint64_t page = al->src + off;
    int sealed = page - m->base < m->data_off;
    if (sealed && !plat_mem_protect(page, PAGE, PLAT_PROT_RW)) rt_fatal("plugin-init: cannot unseal %#llx", (unsigned long long)page);
    for (uint64_t w = 0; w < PAGE; w += 4)
        if (memcmp(now + off + w, al->snap + off + w, 4)) memcpy((void *)(uintptr_t)(page + w), now + off + w, 4);
    if (sealed && !plat_mem_protect(page, PAGE, PLAT_PROT_READ)) rt_fatal("plugin-init: cannot seal %#llx", (unsigned long long)page);
    memcpy(al->snap + off, now + off, PAGE);
}

// Only the page the instruction addresses is published (a whole-alias flush of main's 43.7 MiB .text cost ~3 ms a call).
static void cache_sync(uint64_t addr) {
    for (int i = 0; i < naliases; i++) {
        Alias *al = &aliases[i];
        if (!al->live) continue;
        uint64_t off;
        if (addr >= al->dst && addr < al->dst + al->size) off = (addr - al->dst) & ~(uint64_t)(PAGE - 1);
        else if (addr >= al->src && addr < al->src + al->size) off = (addr - al->src) & ~(uint64_t)(PAGE - 1);
        else continue;
        flush_page(al, off);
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

# Injected C functions:
#   flat_info()        reads a plugin's native-flat.flag (and its sdk_restore list) and caches the result.
#   flat_plugin_at()   returns that information for the plugin containing a given address.
#   zgw_native_files() after the plugin's init, undoes its SDK file hooks so the host serves the files.
C_FLAT = r'''// ---- native flat RomFS (zgw_adapter.py)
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

# Syscall handler: also serve syscalls made by ZGW callbacks after init has finished.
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

# GetInfo syscall: answer query 18 (the game's ProgramId).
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

# Injected C functions:
#   prepare_lookup_symbols() builds the table of host functions that can be found by name.
#   plugin_lookup_symbol()   the host version of nn::ro::LookupSymbol.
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
         f"// {MARK} {VERSION}\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n"),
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
    Edit('cache sync on', "    rt_process_memory = process_memory;\n",
         "    rt_process_memory = process_memory;\n    rt_plugin_cache_sync = cache_sync;\n"),
    Edit('cache sync off (no plugin runs)', "        rt_process_memory = NULL;\n        return 0;\n",
         "        rt_process_memory = NULL;\n        rt_plugin_cache_sync = NULL;\n        return 0;\n"),
    Edit('cache sync off (after init)', "    rt_process_memory = NULL; // a callback",
         "    rt_plugin_cache_sync = NULL;\n    rt_process_memory = NULL; // a callback"),
    Edit('trace table size', "traced[64];", "traced[512];"),
    Edit('trace loop bound', "i < NROOTS && ntraced < 64;", "i < NROOTS && ntraced < 512;"),
]
