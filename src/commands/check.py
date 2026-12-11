"""`check`: report what `install` would do, changing nothing."""
import tkcl_plan
from config import ROOT_DIR, SHARD_DIR
from game_folder import file_sha256, find_kit_python, plugin_status, read_install_state, unsupported_version_warning
from mod_convert import inspect_mod_layout
from mod_discovery import find_zgw_mods
from patch_engine import PatchError, patch_tree


def _report_build_kit(game):
    """Try every edit in memory and print the outcome."""
    try:
        results, _ = patch_tree(game / 'build-kit', write=False)
        print('  build kit: every edit applies')
        for relative_path, (applied, skipped) in results.items():
            print(f'    {relative_path}: {len(applied)} edits'
                  + (f', skipped (not needed here): {", ".join(skipped)}' if skipped else ''))
    except PatchError as error:
        print(f'  !! build kit: {error}')
    except FileNotFoundError as error:
        print(f'  !! build kit file missing: {error}')


def _report_mod(game, mod_dir, subsdk_file, build_id, anchors):
    """Print what is known about one ZGW mod folder."""
    layout = inspect_mod_layout(mod_dir)
    print(f'  mod "{mod_dir.name}": {subsdk_file.relative_to(mod_dir).as_posix()} sha256 {file_sha256(subsdk_file)[:16]}..., '
          f'build id {build_id[:16]}...')
    print(f'    anchors: trampoline {anchors.trampoline:#x} -> {anchors.target:#x} slot {anchors.slot:#x}, cache helpers '
          f'{", ".join(hex(x) for x in anchors.cache_helpers)}, AS accessor {anchors.as_accessor:#x}')
    print(f'    layout: {len(layout["shards"])} {SHARD_DIR} shards, romfs {"present" if layout["romfs"] else "absent"}, '
          f'flag {"present" if layout["flag"] else "absent"}')
    kind, note = plugin_status(game, mod_dir, subsdk_file)
    print(f'    last build: {kind or "?"}: {note}')


def run(game, args):
    """Report on the recomp release, the build kit, any .tkcl and each ZGW mod."""
    state = read_install_state(game)
    print(f'Recomp folder: {game}')
    print(f'  release {state.get("release")}, game {state.get("version")}')
    version_warning = unsupported_version_warning(state)
    if version_warning:
        print(f'  !! {version_warning}')
    if not find_kit_python(game):
        print('  !! no build-kit python: install the recomp with its build kit first')
    _report_build_kit(game)
    mods = find_zgw_mods(game)
    try:
        merge_plan = None
        if not args.no_tkcl:
            merge_plan = tkcl_plan.plan(game, ROOT_DIR, args.tkcl, args.tkmerge, [m[0].name for m in mods])
        if merge_plan:
            tkcl_plan.describe(merge_plan)
    except tkcl_plan.TkclError as error:
        print(f'  !! .tkcl: {error}')
        merge_plan = None
    if not mods and not merge_plan:
        print('  !! no mod with a ZGW subsdk found under mods/ (a ZGW .tkcl in mods/, or TKMM output: mods/<name>/exefs/subsdk1)')
    for mod in mods:
        _report_mod(game, *mod)
    return 0
