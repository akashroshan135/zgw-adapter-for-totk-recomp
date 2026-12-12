"""
Decides whether a ZGW `.tkcl` archive needs to be merged, and how. Nothing is changed here.

A `.tkcl` is a TKMM (TotK Mod Manager) changelog used to distribute mods efficiently. It is not a set of finished files,
so it is merged against the game's own RomFS by `bin/totk_tkmerge.exe`, the helper bundled with the adapter (a TkSharp
program; its credits are in README.md and bin/THIRD_PARTY_NOTICES.md). This module asks the helper which archive holds ZGW;
tkcl_merge.py then does the merge.

What the helper itself adds, as TKMM does (nothing here switches it on or off): TkSharp's default code patch (the 512
shop-parameter limit, written into exefs/<build id>.ips and attributed to the first archive), and UltraCam / WiiXLaunch
plugins left out of exefs.
"""
import json
import re
import subprocess
from pathlib import Path

STAMP = '.zgw-tkcl.json'   # left in a merged mod folder to record what it was made from
EXE_NAMES = ('totk_tkmerge.exe', 'totk_tkmerge')


class TkclError(RuntimeError):
    """A .tkcl cannot be inspected or merged."""


def _file_signature(path):
    """Size and modification time, used to notice that a file has changed."""
    info = Path(path).stat()
    return {'size': info.st_size, 'mtime_ns': info.st_mtime_ns}


def safe_name(stem):
    """Turn an archive name into a name that is safe to use as a folder."""
    return re.sub(r'[^A-Za-z0-9._ -]', '_', stem).strip(' .') or 'ZGW'


def find_merger(game, adapter_dir, override=None):
    """Locate totk_tkmerge: --tkmerge if given, else the adapter's bin/, its root, or <recomp>/bin."""
    if override:
        path = Path(override)
        if path.is_file():
            return path
        raise TkclError(f'--tkmerge {override}: no such file')
    for folder in (adapter_dir / 'bin', adapter_dir, game / 'bin'):
        for exe_name in EXE_NAMES:
            if (folder / exe_name).is_file():
                return folder / exe_name
    return None


def require_romfs(game):
    """Stop early if the recomp folder has no romfs.bin to merge against."""
    if not ((game / 'romfs' / 'romfs.bin').is_file() or (game / 'romfs.bin').is_file()):
        raise TkclError('merging a .tkcl needs the recomp\'s indexed RomFS (romfs/romfs.bin, with its index) in the recomp '
                        f'folder, and {game / "romfs" / "romfs.bin"} does not exist. Is this the folder with totk.exe?')


def _run_json(command):
    """Run the helper and return the JSON object it prints."""
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
    if result.returncode:
        raise TkclError(f'{Path(command[0]).name} {command[1]} failed (exit {result.returncode}): '
                        f'{(result.stderr or result.stdout).strip()[-800:]}')
    json_start = result.stdout.find('{')
    if json_start < 0:
        raise TkclError(f'{Path(command[0]).name} {command[1]} printed no JSON: {result.stdout.strip()[-400:]}')
    return json.loads(result.stdout[json_start:])


def inspect(merger, game, archives):
    """Ask the helper what each archive contains."""
    command = [str(merger), 'inspect', '--romfs', str(game)]
    for archive in archives:
        command += ['--mod', str(archive)]
    return _run_json(command)


def _holds_zgw(mod_info):
    """True if the helper's report for an archive lists a ZGW plugin."""
    return any(plugin.get('kind') == 'Zgw' for plugin in mod_info.get('subsdk_plugins', []))


def read_stamp(folder):
    """The record left by an earlier merge in `folder`, or None."""
    try:
        return json.loads((folder / STAMP).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _select_archives(archives, found, info, explicit):
    """
    Pick the archives to merge, ZGW's first. Returns [] if none of them holds ZGW.

    `found` is every .tkcl in mods/; `explicit` is the list given with --tkcl (may be empty).
    """
    info_by_path = {Path(m['path']).resolve(): m for m in info['mods']}
    zgw_archives = [a for a in archives if _holds_zgw(info_by_path.get(a, {}))]
    if not zgw_archives:
        if explicit:
            raise TkclError('none of the --tkcl archives holds a ZGW plugin (subsdk).')
        print(f'  note: {len(found)} .tkcl file(s) in mods/, none with a ZGW plugin; they are not merged here.')
        return []
    if len(zgw_archives) > 1:
        raise TkclError('more than one .tkcl holds ZGW (' + ', '.join(a.name for a in zgw_archives)
                        + '): pass the one to use with --tkcl.')
    zgw_archive = zgw_archives[0]
    if explicit:   # highest priority first: ZGW's archive carries the default code patch
        return [zgw_archive] + [a for a in archives if a != zgw_archive]
    others = [a for a in found if a != zgw_archive]
    if others:
        print(f'  note: {len(others)} other .tkcl file(s) in mods/ are not merged (add them with --tkcl, ZGW\'s archive stays first): '
            + ', '.join(a.name for a in others))
    return [zgw_archive]


def _outdated_merges(mods_dir, existing_mod_names, target_name):
    """Earlier merges to delete because their archive is gone. Stops if another ZGW mod would conflict."""
    outdated = []
    for mod_name in existing_mod_names:
        if mod_name == target_name:
            continue
        stamp = read_stamp(mods_dir / mod_name)
        if stamp and not (mods_dir / (stamp['sig']['archives'][0]['name'] + '.tkcl')).is_file():
            outdated.append(mod_name)   # an earlier merge of an archive that is gone (an older ZGW release)
        else:
            raise TkclError(f'mods/{mod_name} also holds ZGW. Remove it, or run with --no-tkcl to keep using it.')
    return outdated


def plan(game, adapter_dir, tkcl_files=(), tkmerge=None, existing_mod_names=()):
    """
    Work out what merging would do. Returns None if there is nothing to merge, else a plan dict.

    `existing_mod_names`: the mod folders that already hold a ZGW subsdk.
    Plan keys: name, archives, merger, sig, fresh (already merged), remove (old merges), info.
    """
    mods_dir = game / 'mods'
    explicit = [Path(p).resolve() for p in tkcl_files]
    for path in explicit:
        if not path.is_file():
            raise TkclError(f'--tkcl {path}: no such file')
    found = sorted(p.resolve() for p in mods_dir.glob('*.tkcl') if p.is_file()) if mods_dir.is_dir() else []
    archives = explicit or found
    if not archives:
        return None
    merger = find_merger(game, adapter_dir, tkmerge)
    if merger is None:
        message = (f'{len(archives)} .tkcl file(s) in mods/, but {EXE_NAMES[0]} was not found in {adapter_dir / "bin"}. It ships '
                   'with the adapter: extract the whole package again, or pass --tkmerge PATH.')
        if explicit:
            raise TkclError(message)
        print('  note: ' + message)
        return None
    require_romfs(game)
    info = inspect(merger, game, archives)
    ordered = _select_archives(archives, found, info, explicit)
    if not ordered:
        return None

    name = safe_name(ordered[0].stem)
    signature = {'archives': [{'name': safe_name(a.stem), **_file_signature(a)} for a in ordered],
                 'merger': _file_signature(merger),
                 'game_version': info.get('game_version'), 'nso_build_id': info.get('nso_build_id')}
    target = mods_dir / name
    stamp = read_stamp(target) if target.is_dir() else None
    fresh = bool(stamp) and stamp.get('sig') == signature and (target / 'romfs').is_dir() and (target / 'exefs').is_dir()
    if target.is_dir() and not stamp:
        raise TkclError(f'mods/{name} exists and was not made by this adapter. Move it away (or rename the .tkcl) so the merge '
                        'does not overwrite it, or run with --no-tkcl to keep using it.')
    outdated = _outdated_merges(mods_dir, existing_mod_names, name)
    for mod_info in info['mods']:
        if mod_info.get('changelog_game_version') not in (None, 0, info.get('game_version')):
            print(f'  note: {Path(mod_info["path"]).name} was packaged against game {mod_info["changelog_game_version"]}, '
                f'the install is {info.get("game_version")}: the merge converts it to your version. Check the mod in game.')
    return {'name': name, 'archives': [(safe_name(a.stem), a) for a in ordered], 'merger': merger, 'sig': signature,
            'fresh': fresh, 'remove': outdated, 'info': info}


def describe(merge_plan):
    """Print a plan in a readable form."""
    archive_names = ', '.join(a.name for _, a in merge_plan['archives'])
    status = 'up to date' if merge_plan['fresh'] and not merge_plan['remove'] else 'will be merged'
    print(f'  .tkcl: {archive_names} -> mods/{merge_plan["name"]} ({status}); game {merge_plan["info"].get("game_version")}, '
        f'build id {str(merge_plan["info"].get("nso_build_id"))[:12]}..., helper {merge_plan["merger"]}')
    for mod_name in merge_plan['remove']:
        print(f'    mods/{mod_name} (an earlier merge of an archive that is gone) will be removed')
