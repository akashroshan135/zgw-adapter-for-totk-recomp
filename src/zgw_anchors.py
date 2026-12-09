"""
Finds ZGW's build-specific code anchors by instruction signature, so no offset or build id is hardcoded.

Keep this file self-contained (no imports from the other adapter scripts): it is
shipped into <recomp>/build-kit/recomp/ by zgw_adapter.py and used by the patched gen.py.  Everything is read from the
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


def _sign_extend(value, bits):
    """Read the low `bits` bits of value as a signed number."""
    return value - (1 << bits) if value >> (bits - 1) & 1 else value


def _adrp_add_address(adrp_word, add_word, pc):
    """Absolute address built by `adrp x16, page; add x16, x16, #lo` at pc (adrp's address), else None."""
    if adrp_word & 0x9F00001F != 0x90000010 or add_word & 0xFFC003FF != 0x91000210:
        return None
    page_offset = _sign_extend((adrp_word >> 5 & 0x7FFFF) << 2 | (adrp_word >> 29 & 3), 21)
    return (pc & ~0xFFF) + (page_offset << 12) + (add_word >> 10 & 0xFFF)


def _find_trampolines(words, word_at, text_offset):
    """Every `adrp; add; ldar x30; b` sequence, as (address, branch target, slot address)."""
    found = []
    for index in np.flatnonzero(words == LDAR_X30_X16):
        index = int(index)
        adrp_word, add_word, branch_word = word_at(index - 2), word_at(index - 1), word_at(index + 1)
        if adrp_word is None or branch_word is None or branch_word >> 26 != 5:   # 5 = unconditional `b`
            continue
        start = text_offset + (index - 2) * 4
        slot = _adrp_add_address(adrp_word, add_word, start)
        if slot is None:
            continue
        branch_address = text_offset + (index + 1) * 4
        found.append((start, branch_address + _sign_extend(branch_word & 0x3FFFFFF, 26) * 4, slot))
    return found


def _find_cache_helpers(words, word_at, text_offset):
    """Start addresses of the functions beginning `add x1,x1,x0; mrs x8,ctr_el0`."""
    return [text_offset + (int(i) - 1) * 4 for i in np.flatnonzero(words == MRS_X8_CTR)
            if int(i) >= 1 and word_at(int(i) - 1) == ADD_X1_X1_X0]


def _find_as_accessors(words, word_at, text_offset):
    """Start addresses of the pointer-chain accessor (three loads, each guarded by cbz, then ret)."""
    found = []
    for index in np.flatnonzero((words & 0xFF00001F) == CBZ_X0):
        index = int(index)
        if (word_at(index + 1) == LDR_X0_X0_8 and word_at(index + 3) == LDR_X0_X0_8
                and word_at(index + 5) == LDR_X0_X0_1F8 and word_at(index + 6) == RET
                and (word_at(index + 2) & 0xFF00001F) == CBZ_X0 and (word_at(index + 4) & 0xFF00001F) == CBZ_X0):
            found.append(text_offset + index * 4)
    return found


def find(image, text_offset, text_size):
    """Anchors of an NSO image (its .text at text_offset, text_size bytes) or None.  Offsets are relative to the module."""
    words = np.frombuffer(image, dtype='<u4', count=text_size // 4, offset=text_offset)   # one per ARM instruction
    word_count = len(words)

    def word_at(index):
        """The instruction at `index`, or None outside .text."""
        return int(words[index]) if 0 <= index < word_count else None

    trampolines = _find_trampolines(words, word_at, text_offset)
    cache_helpers = _find_cache_helpers(words, word_at, text_offset)
    accessors = _find_as_accessors(words, word_at, text_offset)

    if len(trampolines) == 1 and len(cache_helpers) == 2 and len(accessors) == 1:
        trampoline, target, slot = trampolines[0]
        return Anchors(trampoline, target, slot, tuple(cache_helpers), accessors[0])
    if trampolines or accessors:   # looks like it could be ZGW, but not exactly: say so, once, in the build log
        print(f'zgw_anchors: partial match, plugin left alone: trampolines={len(trampolines)} (want 1), '
              f'cache helpers={len(cache_helpers)} (want 2), AS accessors={len(accessors)} (want 1)', file=sys.stderr)
    return None


def for_module(module):
    """Anchors of a lifted recomp/module.py Module, or None (cached on the module).  Plugins only."""
    cached = getattr(module, '_zgw_anchors', 0)   # 0 = not searched yet (None is a valid cached answer)
    if cached != 0:
        return cached
    anchors = None
    # Not only module.plugin: the lift's worker processes open a module without that flag (recomp/gen.py _emitter), and the
    # first lift (the one the plugin service run's totk.exe is built from) has no `plugin` line in its patch table yet.
    # A plugin is a module named plugin<N> by the layout (recomp/layout.py).
    if getattr(module, 'plugin', False) or str(getattr(module, 'name', '')).startswith('plugin'):
        nso = module.nso
        anchors = find(nso.image, nso.text[0], nso.text[1])
    module._zgw_anchors = anchors
    return anchors


if __name__ == '__main__':   # python zgw_anchors.py <subsdk NSO>...
    sys.path.insert(0, __file__.rsplit('/', 1)[0] if '/' in __file__ else '.')
    from nso import Nso   # recomp/nso.py (run this from the build-kit/recomp folder)
    for path in sys.argv[1:]:
        nso = Nso(path)
        anchors = find(nso.image, nso.text[0], nso.text[1])
        print(path, nso.build_id, anchors and {name: (hex(value) if isinstance(value, int) else [hex(x) for x in value])
                                               for name, value in anchors._asdict().items()})
