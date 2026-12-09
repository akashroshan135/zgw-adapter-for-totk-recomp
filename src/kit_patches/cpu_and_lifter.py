"""
Edits for build-kit/recomp/lifter.py and build-kit/runtime/cpu.h.

Together they turn the ARM cache-maintenance instructions into a call to rt_cache_sync(), which the runtime uses to
publish memory the plugin wrote while installing its hooks.
"""
from config import MARK, VERSION
from patch_engine import Edit


# The cache-maintenance lowering of EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS PR #18 (commit 5d3d980).
LIFTER_EDITS = [
    Edit('cache maintenance', "            return Insn('op', '/* cache maintenance */')\n",
         f"            # {MARK} v{VERSION}: IC IVAU, DC CVAC, DC CVAU, DC CIVAC\n"
         "            if not L and op1 == 3 and crn == 7 and op2 == 1 and crm in (5, 10, 11, 14):\n"
         "                return Insn('op', f'rt_cache_sync({X(rt)});')\n"
         "            return Insn('op', '/* cache maintenance */')\n"),
]

# Declares rt_cache_sync(): does nothing unless a plugin is starting.
CPU_H_EDITS = [
    Edit('cache sync', "uint64_t rt_ticks(void);\n",
         "uint64_t rt_ticks(void);\n"
         f"// {MARK} v{VERSION}: no-op unless plugins are starting (runtime/plugin_init.c cache_sync).\n"
         "extern void (*rt_plugin_cache_sync)(uint64_t addr);\n"
         "static inline void rt_cache_sync(uint64_t addr) {\n"
         "    if (__builtin_expect(rt_plugin_cache_sync != NULL, 0)) rt_plugin_cache_sync(addr);\n"
         "}\n"),
]
