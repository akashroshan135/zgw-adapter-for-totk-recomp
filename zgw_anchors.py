"""Finds ZGW's build-specific code anchors by instruction signature, so no offset or build id is hardcoded.

Shipped into <recomp>/build-kit/recomp/ by zgw_adapter.py and used by the patched gen.py.  Everything is read from the
plugin's own .text, so a new ZGW build (a bugfix release that moves code around) needs no adapter change.

The anchors (all unique in 1.0.0, 1.0.5, 1.0.7 and 1.0.8):
  trampoline    adrp x16,<slot>; add x16,x16,#lo; ldar x30,[x16]; b <target>
                ZGW rebases LR from a slot before tail-entering its callback.
  cache_helpers the two functions that start  add x1,x1,x0; mrs x8,ctr_el0  (data/instruction cache maintenance).
  as_accessor   cbz x0; ldr x0,[x0,#8]; cbz; ldr x0,[x0,#8]; cbz; ldr x0,[x0,#0x1f8]; ret
                (the lookalike that continues on to #0x228 is not it: the ret must follow directly).
A plugin only counts as ZGW when all three kinds match exactly; a partial match is reported on stderr and ignored.
"""
import struct
import sys
from collections import namedtuple

import numpy as np

Anchors = namedtuple('Anchors', 'trampoline target slot cache_helpers as_accessor')

LDAR_X30_X16 = 0xC8DFFE00 | (16 << 5) | 30
MRS_X8_CTR = 0xD53B0028
ADD_X1_X1_X0 = 0x8B000021
CBZ_X0 = 0xB4000000
LDR_X0_X0_8 = 0xF9400400
LDR_X0_X0_1F8 = 0xF940FC00
RET = 0xD65F03C0


def _sext(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def _adrp_add(w_adrp, w_add, pc):
    """Absolute address built by `adrp x16, page; add x16, x16, #lo` at pc (adrp's address), else None."""
    if w_adrp & 0x9F00001F != 0x90000010 or w_add & 0xFFC003FF != 0x91000210:
        return None
    imm = _sext((w_adrp >> 5 & 0x7FFFF) << 2 | (w_adrp >> 29 & 3), 21)
    return (pc & ~0xFFF) + (imm << 12) + (w_add >> 10 & 0xFFF)


def find(image, text_off, text_size):
    """Anchors of an NSO image (its .text at text_off, text_size bytes) or None.  Offsets are relative to the module."""
    w = np.frombuffer(image, dtype='<u4', count=text_size // 4, offset=text_off)
    n = len(w)
    word = lambda i: int(w[i]) if 0 <= i < n else None

    tramp = []
    for i in np.flatnonzero(w == LDAR_X30_X16):
        i = int(i)
        wa, wd, wb = word(i - 2), word(i - 1), word(i + 1)
        if wa is None or wb is None or wb >> 26 != 5:
            continue
        slot = _adrp_add(wa, wd, text_off + (i - 2) * 4)
        if slot is None:
            continue
        pc = text_off + (i + 1) * 4
        tramp.append((text_off + (i - 2) * 4, pc + _sext(wb & 0x3FFFFFF, 26) * 4, slot))

    cache = [text_off + (int(i) - 1) * 4 for i in np.flatnonzero(w == MRS_X8_CTR) if int(i) >= 1 and word(int(i) - 1) == ADD_X1_X1_X0]

    acc = []
    for i in np.flatnonzero((w & 0xFF00001F) == CBZ_X0):
        i = int(i)
        if (word(i + 1) == LDR_X0_X0_8 and word(i + 3) == LDR_X0_X0_8 and word(i + 5) == LDR_X0_X0_1F8 and word(i + 6) == RET
                and (word(i + 2) & 0xFF00001F) == CBZ_X0 and (word(i + 4) & 0xFF00001F) == CBZ_X0):
            acc.append(text_off + i * 4)

    if len(tramp) == 1 and len(cache) == 2 and len(acc) == 1:
        return Anchors(tramp[0][0], tramp[0][1], tramp[0][2], tuple(cache), acc[0])
    if tramp or acc:   # looks like it could be ZGW, but not exactly: say so, once, in the build log
        print(f'zgw_anchors: partial match, plugin left alone: trampolines={len(tramp)} (want 1), '
              f'cache helpers={len(cache)} (want 2), AS accessors={len(acc)} (want 1)', file=sys.stderr)
    return None


def for_module(mod):
    """Anchors of a lifted recomp/module.py Module, or None (cached on the module).  Plugins only."""
    cached = getattr(mod, '_zgw_anchors', 0)
    if cached != 0:
        return cached
    r = None
    # Not only mod.plugin: the lift's worker processes open a module without that flag (recomp/gen.py _emitter), and the
    # first lift (the one the plugin service run's totk.exe is built from) has no `plugin` line in its patch table yet.
    # A plugin is a module named plugin<N> by the layout (recomp/layout.py).
    if getattr(mod, 'plugin', False) or str(getattr(mod, 'name', '')).startswith('plugin'):
        n = mod.nso
        r = find(n.image, n.text[0], n.text[1])
    mod._zgw_anchors = r
    return r


if __name__ == '__main__':   # python zgw_anchors.py <subsdk NSO>...
    sys.path.insert(0, __file__.rsplit('/', 1)[0] if '/' in __file__ else '.')
    from nso import Nso   # recomp/nso.py (run this from the build-kit/recomp folder)
    for p in sys.argv[1:]:
        n = Nso(p)
        a = find(n.image, n.text[0], n.text[1])
        print(p, n.build_id, a and {k: (hex(v) if isinstance(v, int) else [hex(x) for x in v]) for k, v in a._asdict().items()})
