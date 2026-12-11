"""
`diagnose`: zip up what is needed to see why a built plugin stays off at play.

Works on any recomp folder, with or without this adapter. Each _add_* function below fills one part of the zip.
`notes` collects remarks (missing or truncated files) that end up in notes.txt.
"""
import hashlib
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

from config import FLAG, KIT_FILES, KIT_NEW, MARK, SHARD_DIR, VERSION
from game_folder import file_sha256
from mod_discovery import find_zgw_mods


def _add_file(archive, notes, path, name_in_zip, limit=3_000_000, keep_end=False):
    """Put a file in the zip, cut to `limit` bytes (its end if keep_end, useful for logs)."""
    path = Path(path)
    if not path.is_file():
        notes.append(f'missing: {name_in_zip}')
        return
    data = path.read_bytes()
    if len(data) > limit:
        data = data[-limit:] if keep_end else data[:limit]
        notes.append(f'truncated: {name_in_zip}')
    archive.writestr(name_in_zip, data)


def _listing(root, max_rows=60000, skip_prefixes=()):
    """A "path<TAB>size" listing of a folder tree (names and sizes only, no contents)."""
    rows = []
    for path in sorted(Path(root).rglob('*')):
        relative_path = path.relative_to(root).as_posix()
        if any(relative_path.startswith(prefix) for prefix in skip_prefixes):
            continue
        try:
            rows.append(f'{relative_path}{"/" if path.is_dir() else ""}\t{"" if path.is_dir() else path.stat().st_size}')
        except OSError:
            pass
        if len(rows) >= max_rows:
            rows.append('... capped')
            break
    return '\n'.join(rows)


def _service_run(game, run_dir, notes):
    """Start totk.exe once in plugin-init mode and keep its output."""
    exe = game / ('totk.exe' if (game / 'totk.exe').is_file() else 'totk')
    if not exe.is_file():
        raise SystemExit('no totk.exe in the game folder')
    shutil.rmtree(run_dir, ignore_errors=True)
    run_dir.mkdir()
    environment = {k: v for k, v in os.environ.items() if not k.startswith('TOTK_')}
    environment.update(TOTK_MODS_DIR=str(game / 'mods'), TOTK_MODS_WITHOUT_CODE='1', TOTK_MODS_DISABLED='',
                       TOTK_BACKGROUND_WINDOW='1', TOTK_ASSUME_FOCUS='1')
    ini_file = game / 'totk.ini'
    match = None
    if ini_file.is_file():
        match = re.search(r'^mods_order\s*=\s*(.*)$', ini_file.read_text(encoding='utf-8-sig'), re.M)
    if match:
        environment['TOTK_MODS_ORDER'] = match.group(1).strip()
    print('Running the plugin service run once with the installed totk.exe (up to 5 minutes)...')
    try:
        result = subprocess.run([str(exe), '--plugin-init', str(run_dir)], cwd=game, env=environment, capture_output=True,
                                timeout=300)
        (run_dir / 'stdout-stderr.log').write_bytes(result.stdout + b'\n' + result.stderr)
        notes.append(f'service run exit code {result.returncode}')
    except subprocess.TimeoutExpired:
        notes.append('service run timed out')


def _add_versions_and_kit(archive, notes, game):
    """Hashes of the main files, and copies of the (possibly patched) build-kit files."""
    rows = []
    for relative_path in ('totk.exe', 'totk', 'totk.ini', 'totk-install.json', 'recomplauncher.json', 'VERSION'):
        path = game / relative_path
        if path.is_file():
            rows.append(f'{relative_path}\t{path.stat().st_size}\t{file_sha256(path)}')
    kit = game / 'build-kit'
    for relative_path in KIT_FILES + KIT_NEW + ('recomp/patches.py', 'tools/build_game.py', 'tools/exefs_patches.py'):
        path = kit / relative_path
        if path.is_file():
            data = path.read_bytes()
            rows.append(f'build-kit/{relative_path}\t{len(data)}\t{hashlib.sha256(data).hexdigest()}\tmarker={MARK.encode() in data}')
        else:
            rows.append(f'build-kit/{relative_path}\tmissing')
    archive.writestr('hashes.tsv', '\n'.join(rows))
    for relative_path in KIT_FILES + KIT_NEW:   # the real files: to diff a working install against this one
        _add_file(archive, notes, kit / relative_path, 'build-kit/' + relative_path, limit=2_000_000)


def _add_mods(archive, notes, game):
    """The game folder's top level, and for each mod: listings, hashes of its code, and its flag file."""
    top_level = '\n'.join(f'{p.name}{"/" if p.is_dir() else ""}\t{"" if p.is_dir() else p.stat().st_size}'
                          for p in sorted(game.iterdir()))
    archive.writestr('game-top-level.tsv', top_level)
    mods_dir = game / 'mods'
    mod_dirs = sorted(p for p in mods_dir.iterdir() if p.is_dir()) if mods_dir.is_dir() else []
    for mod_dir in mod_dirs:
        rows = []
        for path in sorted(mod_dir.iterdir()):
            entry_count = sum(1 for _ in path.rglob('*')) if path.is_dir() else 0
            rows.append(f'{path.name}{"/" if path.is_dir() else ""}\t{path.stat().st_size if path.is_file() else entry_count}')
        archive.writestr(f'mods/{mod_dir.name}/top-level.tsv', '\n'.join(rows))
        for folder in ('exefs', 'atmosphere', 'cheats'):
            if (mod_dir / folder).is_dir():
                rows = [f'{p.relative_to(mod_dir).as_posix()}\t{p.stat().st_size}\t{file_sha256(p)}'
                        for p in sorted((mod_dir / folder).rglob('*')) if p.is_file()]
                archive.writestr(f'mods/{mod_dir.name}/{folder}-files.tsv', '\n'.join(rows))
        _add_file(archive, notes, mod_dir / FLAG, f'mods/{mod_dir.name}/{FLAG}', limit=20_000)
        for folder in ('romfs', SHARD_DIR, SHARD_DIR + '.tkmm-original'):   # file names and sizes only
            if (mod_dir / folder).is_dir():
                archive.writestr(f'mods/{mod_dir.name}/{folder}-listing.tsv', _listing(mod_dir / folder, max_rows=200000))


def _add_build_results_and_logs(archive, notes, game):
    """Plugin status, service-run records, recent game logs and recent install journals."""
    for path in sorted((game / 'build-cache').glob('*')):
        if path.is_file() and path.stat().st_size < 3_000_000:
            _add_file(archive, notes, path, 'build-cache/' + path.name)
    work_dir = game / 'build-cache' / 'work'
    if work_dir.is_dir():
        archive.writestr('build-cache-work-top.tsv',
                         '\n'.join(f'{p.name}{"/" if p.is_dir() else ""}' for p in sorted(work_dir.iterdir())))
        for path in work_dir.glob('plugins/**/*'):
            if path.is_file() and path.name in ('record.json', 'run.log'):
                _add_file(archive, notes, path, 'build-cache/work/' + path.relative_to(work_dir).as_posix())
    logs_dir = game / 'logs'
    logs = sorted(logs_dir.glob('*.log'), key=lambda p: p.stat().st_mtime)[-3:] if logs_dir.is_dir() else []
    for path in logs:   # the three newest
        _add_file(archive, notes, path, 'logs/' + path.name, limit=500_000, keep_end=True)
    backups_root = game / 'Mod-Backups'
    for backup_dir in sorted(backups_root.iterdir())[-4:] if backups_root.is_dir() else []:
        _add_file(archive, notes, backup_dir / 'journal.json', f'Mod-Backups/{backup_dir.name}/journal.json', limit=500_000)
        _add_file(archive, notes, backup_dir / 'build.log', f'Mod-Backups/{backup_dir.name}/build.log',
                  limit=1_500_000, keep_end=True)


def _add_zgw_and_profile(archive, notes, game, run_dir):
    """The ZGW anchor summary, ZGW's settings on the virtual SD card, and the service-run output."""
    for mod_dir, subsdk_file, build_id, anchors in find_zgw_mods(game):
        archive.writestr(f'mods/{mod_dir.name}/zgw-summary.txt',
                         f'{mod_dir.name} {subsdk_file.relative_to(mod_dir).as_posix()} sha256 {file_sha256(subsdk_file)} '
                         f'build id {build_id}\nanchors {anchors}\n'
                         f'flag {(mod_dir / FLAG).is_file()} romfs {(mod_dir / "romfs").is_dir()}\n')
    sdcard = game / 'profile' / 'sdcard'
    if sdcard.is_dir():
        rows = []
        for path in sorted(sdcard.rglob('*')):
            if path.is_file():
                rows.append(f'{path.relative_to(sdcard).as_posix()}\t{path.stat().st_size}')
                if path.stat().st_size < 65536 and path.suffix.lower() in ('.ini', '.txt', '.json', '.toml', '.cfg'):
                    _add_file(archive, notes, path, 'sdcard/' + path.relative_to(sdcard).as_posix())
        archive.writestr('sdcard-listing.tsv', '\n'.join(rows[:20000]))
    else:
        notes.append('no profile/sdcard folder')
    profile = game / 'profile'
    if profile.is_dir():
        archive.writestr('profile-listing.tsv', _listing(profile, max_rows=4000, skip_prefixes=('sdcard/', 'shader', 'pipeline')))
    if run_dir.is_dir():
        for path in run_dir.rglob('*'):
            if path.is_file() and path.suffix != '.img':
                _add_file(archive, notes, path, 'service-run/' + path.relative_to(run_dir).as_posix())


def run(game, args):
    """Write zgw-diagnostics-<time>.zip into the recomp folder; the service-run scratch folder is removed afterwards."""
    timestamp = time.strftime('%Y%m%d-%H%M%S')
    zip_path = game / f'zgw-diagnostics-{timestamp}.zip'
    notes = []
    run_dir = game / 'zgw-service-run'
    try:
        if args.service_run:
            _service_run(game, run_dir, notes)
        print('Collecting (hashing totk.exe and listing the mod folders can take a minute)...')
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('adapter-version.txt', f'{MARK} {VERSION}\n')
            _add_versions_and_kit(archive, notes, game)
            _add_mods(archive, notes, game)
            _add_build_results_and_logs(archive, notes, game)
            _add_zgw_and_profile(archive, notes, game, run_dir)
            archive.writestr('notes.txt', '\n'.join(notes) + '\n')
    except BaseException:
        zip_path.unlink(missing_ok=True)   # no half-written zip
        raise
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)   # cleanup stage: its logs are in the zip now, the .img files are not needed
    print(f'Wrote {zip_path} ({zip_path.stat().st_size // 1024} KiB)')
    for note in notes:
        print('  ' + note)
    return 0
