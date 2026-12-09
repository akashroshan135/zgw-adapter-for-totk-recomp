"""
Edits for build-kit/recomp/gen.py.

gen.py turns ARM instructions into C. The edits handle the ZGW code that a plain translation gets wrong.
"""
from config import MARK, VERSION
from patch_engine import Edit


# Emits a hand-written C body for ZGW's return-address trampoline (found by zgw_anchors.py).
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

# Adds a call to rt_zgw_as_owner() (see plugin_init.py) at the start of ZGW's AS accessor.
GEN_ENTER = '''        # 1.4.3's AS callback payload is the component itself, not the legacy event wrapper.
        if zgw and entry - mod.base == zgw.as_accessor:
            enter += ['    { extern int rt_zgw_as_owner(Cpu *); if (rt_zgw_as_owner(c)) return; }']
'''

# The original code to replace, and its replacement: keeps "call the original" from re-entering the hook.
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
    Edit('AS hook', "        if self.copying is None and entry in self.copies:\n",
         GEN_ENTER + "        if self.copying is None and entry in self.copies:\n"),
    Edit('legacy original copy', GEN_LEGACY_ORIG_OLD, GEN_LEGACY_ORIG_NEW),
]

# Edits that may be missing: newer recomp releases already do this themselves.
GEN_OPTIONAL = ('legacy original copy',)
