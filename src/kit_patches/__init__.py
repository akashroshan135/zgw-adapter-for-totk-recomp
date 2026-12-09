"""
All edits made to the recomp's build kit, one module per area.

ALL_EDITS maps a build-kit file to (its edits, names of the edits that are allowed to be skipped).
"""
from .cpu_and_lifter import CPU_H_EDITS, LIFTER_EDITS
from .exefs_plugins import EXEFS_EDITS
from .generator import GEN_EDITS, GEN_OPTIONAL
from .plugin_init import C_EDITS

ALL_EDITS = {
    'recomp/gen.py': (GEN_EDITS, GEN_OPTIONAL),
    'recomp/lifter.py': (LIFTER_EDITS, ()),
    'runtime/cpu.h': (CPU_H_EDITS, ()),
    'runtime/plugin_init.c': (C_EDITS, ()),
    'tools/exefs_plugins.py': (EXEFS_EDITS, ()),
}
