"""`restore`: undo installs using the journals in <recomp>/Mod-Backups/."""
import json
import shutil
from pathlib import Path

from game_folder import require_inside


def _read_journal(backup_dir):
    """Load a backup's journal.json."""
    return json.loads((backup_dir / 'journal.json').read_text())


def restore_one(game, backup_dir):
    """Undo one install: move things back, delete what it created, copy the saved files back."""
    journal = _read_journal(backup_dir)
    require_inside(backup_dir, game / 'Mod-Backups')
    for current, original in reversed(journal['moves']):   # moved/renamed: put back
        if Path(current).exists() and not Path(original).exists():
            Path(original).parent.mkdir(parents=True, exist_ok=True)
            Path(current).rename(original)
    for created in journal['created']:   # created by the install (the flat romfs holds links only; the shards are back in place)
        path = Path(created)
        require_inside(path, game)
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    for relative_path in journal['files']:
        shutil.copy2(backup_dir / 'original' / relative_path, game / relative_path)
    for relative_path in journal['new_files']:
        path = game / relative_path
        if path.is_file():
            path.unlink()
    shutil.rmtree(game / 'build-kit' / '.zgw-originals', ignore_errors=True)
    journal['result'] = 'restored'
    (backup_dir / 'journal.json').write_text(json.dumps(journal, indent=1))
    print(f'Restored from {backup_dir.name}')


def run(game, args):
    """Restore every install not yet restored (or only the one given with --backup)."""
    backups_root = game / 'Mod-Backups'
    candidates = []
    if backups_root.is_dir():
        candidates = sorted(p for p in backups_root.glob('zgw-adapter-*') if (p / 'journal.json').is_file())
    if args.backup:
        candidates = [Path(args.backup)]
    candidates = [c for c in candidates if _read_journal(c).get('result') != 'restored']
    if not candidates:
        raise SystemExit('No install of this adapter left to restore.')
    for backup_dir in reversed(candidates):   # newest first, back to the state before the first install
        restore_one(game, backup_dir)
    print("Done. Run the recomp's own rebuild to regenerate its code without the plugin.")
    return 0
