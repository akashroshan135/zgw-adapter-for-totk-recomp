"""
Applies the adapter's text edits to the recomp's build kit.

An edit is "find this exact text, replace it with that". If the text is not found the expected number of times,
nothing is written: this is how the adapter notices that a recomp update changed the code.
The edits themselves live in the kit_patches/ folder.
"""
from pathlib import Path

from config import MARK


class PatchError(Exception):
    """A patch or mod conversion cannot be done safely."""


class Edit:
    """Replace `old` (which must occur exactly `count` times) with `new`."""

    def __init__(self, name, old, new, count=1):
        self.name, self.old, self.new, self.count = name, old, new, count

    def apply(self, text, relative_path):
        """Return `text` with this edit made, or raise PatchError if the anchor does not match."""
        found = text.count(self.old)
        if found != self.count:
            raise PatchError(f'{relative_path}: edit "{self.name}": its anchor occurs {found} times, expected {self.count}. '
                             f'This recomp version changed that code; the adapter needs a new anchor for it.')
        return text.replace(self.old, self.new)


def to_lf(text):
    """Convert Windows line endings to LF, so anchors match either style."""
    return text.replace('\r\n', '\n')


def apply_edits(relative_path, raw_bytes, edits, optional_edit_names=()):
    """
    Apply edits to one file's contents, keeping its line endings.

    An edit named in `optional_edit_names` is skipped if its anchor is absent.
    Returns (new bytes, names applied, names skipped).
    """
    text = raw_bytes.decode('utf-8')
    uses_crlf = '\r\n' in text
    text = to_lf(text)
    applied, skipped = [], []
    for edit in edits:
        if edit.name in optional_edit_names and text.count(edit.old) == 0:
            skipped.append(edit.name)
            continue
        text = edit.apply(text, relative_path)
        applied.append(edit.name)
    if uses_crlf:
        text = text.replace('\n', '\r\n')
    return text.encode('utf-8'), applied, skipped


def patch_tree(root, write=True):
    """
    Patch every build-kit file under `root` (a build kit or a source tree).

    All edits are made in memory first: nothing is written unless every edit applies.
    Returns ({path: (applied, skipped)}, {path: new bytes}).
    """
    from kit_patches import ALL_EDITS   # imported here because kit_patches imports Edit from this module

    results, patched_files = {}, {}
    for relative_path, (edits, optional_edit_names) in ALL_EDITS.items():
        raw_bytes = (Path(root) / relative_path).read_bytes()
        text = raw_bytes.decode('utf-8')
        if MARK in text:
            raise PatchError(f'{relative_path} is already patched by this adapter (restore it first)')
        if 'native-flat.flag' in text and 'ZGW - Tears of Ecstasy' in text:
            raise PatchError(f'{relative_path} holds an older ZGW adapter\'s patch. Restore the official build kit first '
                             f'(the old installer\'s --restore, or re-extract the recomp release), then run this again.')
        new_bytes, applied, skipped = apply_edits(relative_path, raw_bytes, edits, optional_edit_names)
        if relative_path.endswith('.py'):
            compile(to_lf(new_bytes.decode('utf-8')), relative_path, 'exec')   # a patched Python file must at least parse
        patched_files[relative_path] = new_bytes
        results[relative_path] = (applied, skipped)
    if write:
        for relative_path, new_bytes in patched_files.items():
            (Path(root) / relative_path).write_bytes(new_bytes)
    return results, patched_files
