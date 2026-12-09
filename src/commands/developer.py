"""`scan` and `selftest`: developer tools that need no game folder."""
from pathlib import Path

from mod_discovery import read_anchors
from patch_engine import patch_tree


def scan(args):
    """Print the build id and anchors of each given subsdk file."""
    for path in args.files:
        build_id, anchors = read_anchors(path)
        print(path, '\n  build id', build_id)
        print('  anchors', anchors and {name: (hex(value) if isinstance(value, int) else [hex(x) for x in value])
                                        for name, value in anchors._asdict().items()})
    return 0


def selftest(args):
    """Apply all edits to a copy of the sources, without touching them; --out saves the result."""
    results, patched_files = patch_tree(Path(args.source), write=False)
    for relative_path, (applied, skipped) in results.items():
        print(f'{relative_path}: {len(applied)} edits applied' + (f', skipped: {", ".join(skipped)}' if skipped else ''))
    if args.out:
        for relative_path, data in patched_files.items():
            target = Path(args.out) / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        print(f'patched files written under {args.out}')
    return 0
