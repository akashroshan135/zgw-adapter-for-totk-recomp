"""
`install`: patch the build kit, prepare the mod folder, update totk.ini and rebuild the recomp.

Order of steps (see run): merge the .tkcl if needed, back up, patch, convert the mod, edit the ini,
rebuild, then a cleanup stage that always runs last.
"""
import json
import os
import shutil
import subprocess

import tkcl_merge
import tkcl_plan
from config import KIT_FILES, KIT_NEW, MARK, ROOT_DIR, SRC_DIR
from game_folder import find_kit_python, plugin_status, read_install_state, unsupported_version_warning
from install_backup import InstallBackup
from mod_convert import convert_mod, update_ini
from mod_discovery import find_zgw_mods
from patch_engine import patch_tree


def _announce(mod_dir, subsdk_file, build_id):
    """Print which ZGW mod is being installed."""
    print(f'ZGW found: mods/{mod_dir.name} ({subsdk_file.relative_to(mod_dir).as_posix()}, build id {build_id[:12]}...)')


def _plan_tkcl(game, args, mods):
    """The .tkcl merge to do, or None if there is none or it is already up to date."""
    if args.no_tkcl:
        return None
    merge_plan = tkcl_plan.plan(game, ROOT_DIR, args.tkcl, args.tkmerge, [m[0].name for m in mods])
    if merge_plan:
        tkcl_plan.describe(merge_plan)
        if merge_plan['fresh'] and not merge_plan['remove']:
            return None   # mods/<name> is already the merge of these archives
    return merge_plan


def _choose_mod(mods, requested_name):
    """Return the single ZGW mod to install, honouring --mod."""
    if requested_name:
        mods = [m for m in mods if m[0].name == requested_name]
    if not mods:
        raise SystemExit('No mod with a ZGW subsdk found under mods/. Put the ZGW .tkcl in mods/ (with totk_tkmerge available), '
                         'or install ZGW with TKMM first (or pass --mod NAME).')
    if len(mods) > 1:
        raise SystemExit('More than one ZGW mod folder: ' + ', '.join(m[0].name for m in mods) + '. Pass --mod NAME.')
    return mods[0]


def _backup_originals(game, backup):
    """Back up every file that the install or the rebuild may change."""
    for relative_path in KIT_FILES + KIT_NEW:
        backup.keep('build-kit/' + relative_path)
    backup.keep('totk.ini')
    backup.keep('totk-install.json')
    for cache_file in (game / 'build-cache').glob('*'):
        if cache_file.is_file():
            backup.keep(cache_file.relative_to(game).as_posix())


def _patch_build_kit(kit):
    """Patch the build kit, always starting from the official files, and add zgw_anchors.py."""
    originals = kit / '.zgw-originals'
    for relative_path in KIT_FILES:
        original = originals / relative_path
        if original.is_file() and MARK in (kit / relative_path).read_text(encoding='utf-8'):
            shutil.copy2(original, kit / relative_path)   # reinstall: start from the official file again
    results, _ = patch_tree(kit, write=False)   # a dry run: fail before anything is written
    for relative_path in KIT_FILES:   # keep the official files for the next reinstall (refreshed: a recomp update changes them)
        original = originals / relative_path
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kit / relative_path, original)
    patch_tree(kit, write=True)
    shutil.copy2(SRC_DIR / 'zgw_anchors.py', kit / 'recomp' / 'zgw_anchors.py')
    for relative_path, (applied, skipped) in results.items():
        print(f'  patched build-kit/{relative_path}: {len(applied)} edits'
              + (f' (skipped, not needed: {", ".join(skipped)})' if skipped else ''))


def _enable_in_ini(game, mod_name):
    """Switch the mod on in totk.ini."""
    ini_file = game / 'totk.ini'
    text = ini_file.read_bytes().decode('utf-8-sig') if ini_file.exists() else ''   # bytes: line endings stay as they are
    new_text = update_ini(text, mod_name)
    if new_text != text:
        ini_file.write_bytes(new_text.encode('utf-8'))
        print(f'  totk.ini: "{mod_name}" on, with its code, in the order list')


def _rebuild(game, kit_python, log_path):
    """Run the recomp's own installer, forcing its lift and compile steps to run again."""
    environment = {k: v for k, v in os.environ.items() if not k.startswith('TOTK_')}
    state_file = game / 'totk-install.json'
    state = json.loads(state_file.read_text(encoding='utf-8-sig'))
    for step in ('lift', 'compile'):
        state.get('steps', {}).pop(step, None)
    state_file.write_text(json.dumps(state, indent=1), encoding='utf-8', newline='')
    print(f'Rebuilding the recomp with the plugin (this can take several minutes). Log: {log_path}')
    kit = game / 'build-kit'
    with log_path.open('a', encoding='utf-8') as log_file:
        result = subprocess.run([str(kit_python), '-B', '-m', 'installer', '--dest', str(game), '--root', str(kit)], cwd=kit,
                                env=environment, stdout=log_file, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f'the recomp\'s installer failed (exit {result.returncode}); see {log_path}')


TKMERGE_LOG = 'tkmerge.log'


def _cleanup(game, backup):
    """
    Last stage, whatever happened: remove what only the running install needed.

    Kept on purpose: journal.json and the original files (restore needs them), build.log (diagnose collects it) and
    build-kit/.zgw-originals (a reinstall starts from it).
    """
    shutil.rmtree(game / 'build-cache' / tkcl_merge.SCRATCH_NAME, ignore_errors=True)   # only left over by a failed merge
    if backup.journal['result'] in ('installed', 'patched-no-build'):
        (backup.folder / TKMERGE_LOG).unlink(missing_ok=True)   # kept after a failure, to read why


def run(game, args):
    """Install ZGW into the recomp folder. Returns the exit code."""
    state = read_install_state(game)   # stops here if this is not a recomp folder
    version_warning = unsupported_version_warning(state)
    if version_warning:
        print(f'Warning: {version_warning}')
    kit_python = find_kit_python(game)
    if not kit_python:
        raise SystemExit('No build-kit python found: install the recomp with its build kit first.')
    if shutil.disk_usage(game).free < 8 * 1024 ** 3:
        raise SystemExit('At least 8 GiB of free disk space is needed for the rebuild and backups.')

    mods = find_zgw_mods(game)
    merge_plan = _plan_tkcl(game, args, mods)
    if merge_plan:
        mod_name = merge_plan['name']   # the mod folder is created by the merge below
    else:
        mod_dir, subsdk_file, build_id, _ = _choose_mod(mods, args.mod)
        mod_name = mod_dir.name
        _announce(mod_dir, subsdk_file, build_id)

    backup = InstallBackup(game, mod_name)
    try:
        # 0) a ZGW .tkcl in mods/: merged into mods/<name> (romfs, exefs, cheats), then handled like any converted mod
        if merge_plan:
            tkcl_merge.merge(game, merge_plan, backup.journal, backup.save, backup.folder / TKMERGE_LOG)
            found = [m for m in find_zgw_mods(game) if m[0].name == merge_plan['name']]
            if not found:
                raise RuntimeError(f'mods/{merge_plan["name"]} holds no ZGW subsdk after the merge')
            mod_dir, subsdk_file, build_id, _ = found[0]
            _announce(mod_dir, subsdk_file, build_id)
        # 1) the build kit
        _backup_originals(game, backup)
        _patch_build_kit(game / 'build-kit')
        # 2) the mod folder
        print(f'Converting mods/{mod_dir.name}...')
        convert_mod(mod_dir, backup.journal, copy=args.copy)
        backup.save()
        # 3) ini
        if not args.no_ini:
            _enable_in_ini(game, mod_dir.name)
        # 4) rebuild, then confirm the recomp accepted the plugin
        if args.no_build:
            print('Skipping the rebuild (--no-build): run the recomp\'s own rebuild, or this again without it.')
            backup.finish('patched-no-build')
            return 0
        log_path = backup.folder / 'build.log'
        _rebuild(game, kit_python, log_path)
        kind, note = plugin_status(game, mod_dir, subsdk_file)
        backup.journal['plugin_status'] = [kind, note]
        if kind != 'plugin':
            raise RuntimeError(f'the plugin was not accepted: {kind}: {note}\n  Full log: {log_path}\n'
                               '  Service-run logs: build-cache/work/plugins (if kept)')
        print(f'Plugin accepted: {note}')
        backup.finish('installed')
        print(f'Done. Start the game normally. Backup / undo: {backup.folder}')
        return 0
    except BaseException as error:   # includes Ctrl+C, so the journal is always saved
        backup.finish('failed')
        print(f'\nInstall did not finish: {error}')
        if not isinstance(error, KeyboardInterrupt):
            print('Nothing is undone automatically so you can read the build log; run "restore" to put everything back. '
                  f'Backup: {backup.folder}')
        return 1
    finally:
        _cleanup(game, backup)
