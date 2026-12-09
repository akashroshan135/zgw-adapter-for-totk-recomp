"""Finds which folder under `mods/` contains ZGW, by looking at the code and not at names or hashes."""
import sys

from config import SRC_DIR
from nso_reader import MiniNso


def read_anchors(path, recomp_dir=None):
    """
    Return (build id, anchors or None) for a subsdk NSO.

    Uses the build kit's NSO reader (recomp_dir/nso.py) when it can be imported, else MiniNso.
    """
    added = [str(SRC_DIR)] + ([str(recomp_dir)] if recomp_dir else [])
    for entry in reversed(added):   # zgw_anchors from here first, nso.py from the build kit's recomp folder
        sys.path.insert(0, entry)
    try:
        import zgw_anchors
        try:
            from nso import Nso
        except ImportError:
            Nso = MiniNso
        nso = Nso(str(path))
        return nso.build_id, zgw_anchors.find(nso.image, nso.text[0], nso.text[1])
    finally:
        for entry in added:
            sys.path.remove(entry)


def find_zgw_mods(game):
    """List the mods whose subsdk is ZGW, as (mod folder, subsdk file, build id, anchors)."""
    matches = []
    mods_dir = game / 'mods'
    mod_dirs = sorted(p for p in mods_dir.iterdir() if p.is_dir()) if mods_dir.is_dir() else []
    for mod_dir in mod_dirs:
        for exefs_path in ('exefs', 'romfs/exefs'):
            exefs_dir = mod_dir / exefs_path
            for subsdk_file in sorted(exefs_dir.glob('subsdk*')) if exefs_dir.is_dir() else []:
                try:
                    build_id, anchors = read_anchors(subsdk_file, game / 'build-kit' / 'recomp')
                except Exception as error:   # not an NSO, or lz4 missing
                    print(f'  {subsdk_file}: not read as an NSO ({error})')
                    continue
                if anchors:
                    matches.append((mod_dir, subsdk_file, build_id, anchors))
    return matches
