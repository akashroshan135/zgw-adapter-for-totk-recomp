"""
Edits for build-kit/recomp/lifter.py and build-kit/runtime/cpu.h.

Together they turn the ARM cache-maintenance instructions into a call to rt_cache_sync(), which the runtime uses to
publish memory the plugin wrote while installing its hooks.

The call is always emitted, but it only does something on game 1.4.3: plugin_init.c sets rt_plugin_cache_sync for
1.4.3 and leaves it NULL otherwise, so on 1.2.1 (and any other version) rt_cache_sync() does nothing. On 1.2.1 an early
publish makes the validator refuse the plugin; see "Why cache sync is off on game 1.2.1" in HOW-IT-WORKS.md.
"""
from config import MARK, VERSION
from patch_engine import Edit


# The cache-maintenance lowering of EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS PR #18 (commit 5d3d980).
LIFTER_EDITS = [
    Edit('cache maintenance', "            return Insn('op', '/* cache maintenance */')\n",
         f"            # {MARK} {VERSION}: IC IVAU, DC CVAC, DC CVAU, DC CIVAC\n"
         "            if not L and op1 == 3 and crn == 7 and op2 == 1 and crm in (5, 10, 11, 14):\n"
         "                return Insn('op', f'rt_cache_sync({X(rt)});')\n"
         "            return Insn('op', '/* cache maintenance */')\n"),
]

# Declares rt_cache_sync(): does nothing unless a plugin is starting on game 1.4.3.
CPU_H_EDITS = [
    Edit('cache sync', "uint64_t rt_ticks(void);\n",
         "uint64_t rt_ticks(void);\n"
         f"// {MARK} {VERSION}: no-op unless plugins are starting on game 1.4.3 (runtime/plugin_init.c cache_sync; on other versions it stays NULL).\n"
         "extern void (*rt_plugin_cache_sync)(uint64_t addr);\n"
         "static inline void rt_cache_sync(uint64_t addr) {\n"
         "    if (__builtin_expect(rt_plugin_cache_sync != NULL, 0)) rt_plugin_cache_sync(addr);\n"
         "}\n"),
]
