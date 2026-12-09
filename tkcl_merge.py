"""ZGW `.tkcl` archive extraction for the ZGW adapter.

A .tkcl is a TKMM (TotK Mod Manager) changelog used to distribute mods efficiently. It is not a set of finished files,
so it is merged against the game's own RomFS by `bin/totk_tkmerge.exe`, the helper bundled with the adapter (a TkSharp
program; its credits are in README.md and bin/THIRD_PARTY_NOTICES.md). This module asks the helper which archive holds ZGW,
runs the merge into a scratch folder and installs the result as `mods/<archive name>/{romfs,exefs,cheats}`, the layout
the rest of the adapter already reads. The scratch folder is swapped in only when the merge finished, so a failed merge
leaves the previous mod folder alone.

What the helper itself adds, as TKMM does (nothing here switches it on or off): TkSharp's default code patch (the 512
shop-parameter limit, written into exefs/<build id>.ips and attributed to the first archive), and UltraCam / WiiXLaunch
plugins left out of exefs.
"""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

STAMP = '.zgw-tkcl.json'
EXE_NAMES = ('totk_tkmerge.exe', 'totk_tkmerge')


class TkclError(RuntimeError):
    pass


def _sig(p):
    s = Path(p).stat()
    return {'size': s.st_size, 'mtime_ns': s.st_mtime_ns}


def safe_name(stem):
    return re.sub(r'[^A-Za-z0-9._ -]', '_', stem).strip(' .') or 'ZGW'


def find_merger(game, here, override=None):
    if override:
        p = Path(override)
        if p.is_file():
            return p
        raise TkclError(f'--tkmerge {override}: no such file')
    for base in (here / 'bin', here, game / 'bin'):
        for n in EXE_NAMES:
            if (base / n).is_file():
                return base / n
    return None


def require_romfs(game):
    if not ((game / 'romfs' / 'romfs.bin').is_file() or (game / 'romfs.bin').is_file()):
        raise TkclError('merging a .tkcl needs the recomp\'s indexed RomFS (romfs/romfs.bin, with its index) in the recomp '
                        f'folder, and {game / "romfs" / "romfs.bin"} does not exist. Is this the folder with totk.exe?')


def _run_json(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        raise TkclError(f'{Path(cmd[0]).name} {cmd[1]} failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-800:]}')
    i = r.stdout.find('{')
    if i < 0:
        raise TkclError(f'{Path(cmd[0]).name} {cmd[1]} printed no JSON: {r.stdout.strip()[-400:]}')
    return json.loads(r.stdout[i:])


def inspect(merger, game, archives):
    cmd = [str(merger), 'inspect', '--romfs', str(game)]
    for a in archives:
        cmd += ['--mod', str(a)]
    return _run_json(cmd)


def _holds_zgw(m):
    return any(p.get('kind') == 'Zgw' for p in m.get('subsdk_plugins', []))


def read_stamp(folder):
    try:
        return json.loads((folder / STAMP).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def plan(game, here, tkcl=(), tkmerge=None, existing=(), quiet=False):
    """None when there is nothing to do (no .tkcl, none with ZGW, or the folder already matches), else the plan dict.
    `existing`: the names of the mod folders that already hold a ZGW subsdk."""
    say = (lambda *a: None) if quiet else print
    mods = game / 'mods'
    explicit = [Path(p).resolve() for p in tkcl]
    for p in explicit:
        if not p.is_file():
            raise TkclError(f'--tkcl {p}: no such file')
    found = sorted(p.resolve() for p in mods.glob('*.tkcl') if p.is_file()) if mods.is_dir() else []
    archives = explicit or found
    if not archives:
        return None
    merger = find_merger(game, here, tkmerge)
    if merger is None:
        msg = (f'{len(archives)} .tkcl file(s) in mods/, but {EXE_NAMES[0]} was not found in {here / "bin"}. It ships with the '
               'adapter: extract the whole package again, or pass --tkmerge PATH.')
        if explicit:
            raise TkclError(msg)
        say('  note: ' + msg)
        return None
    require_romfs(game)
    info = inspect(merger, game, archives)
    byname = {Path(m['path']).resolve(): m for m in info['mods']}
    zgw = [a for a in archives if _holds_zgw(byname.get(a, {}))]
    if not zgw:
        if explicit:
            raise TkclError('none of the --tkcl archives holds a ZGW plugin (subsdk).')
        say(f'  note: {len(found)} .tkcl file(s) in mods/, none with a ZGW plugin; they are not merged here.')
        return None
    if len(zgw) > 1:
        raise TkclError('more than one .tkcl holds ZGW (' + ', '.join(a.name for a in zgw) + '): pass the one to use with --tkcl.')
    z = zgw[0]
    ordered = [z] + [a for a in archives if a != z]   # highest priority first: ZGW's archive carries the default code patch
    if not explicit:
        ordered = [z]
        extra = [a for a in found if a != z]
        if extra:
            say(f'  note: {len(extra)} other .tkcl file(s) in mods/ are not merged (add them with --tkcl, ZGW\'s archive stays first): '
                + ', '.join(a.name for a in extra))
    name = safe_name(z.stem)
    sig = {'archives': [{'name': safe_name(a.stem), **_sig(a)} for a in ordered], 'merger': _sig(merger),
           'game_version': info.get('game_version'), 'nso_build_id': info.get('nso_build_id')}
    target = mods / name
    st = read_stamp(target) if target.is_dir() else None
    fresh = bool(st) and st.get('sig') == sig and (target / 'romfs').is_dir() and (target / 'exefs').is_dir()
    if target.is_dir() and not st:
        raise TkclError(f'mods/{name} exists and was not made by this adapter. Move it away (or rename the .tkcl) so the merge '
                        'does not overwrite it, or run with --no-tkcl to keep using it.')
    remove = []
    for n in existing:
        if n == name:
            continue
        other = read_stamp(mods / n)
        if other and not (mods / (other['sig']['archives'][0]['name'] + '.tkcl')).is_file():
            remove.append(n)   # an earlier merge of an archive that is gone (an older ZGW release)
        else:
            raise TkclError(f'mods/{n} also holds ZGW. Remove it, or run with --no-tkcl to keep using it.')
    for m in info['mods']:
        if m.get('changelog_game_version') not in (None, 0, info.get('game_version')):
            say(f'  note: {Path(m["path"]).name} was made for game {m["changelog_game_version"]}, the install is {info.get("game_version")}: '
                'the merge converts what it can, but ZGW is made per game update.')
    return {'name': name, 'archives': [(safe_name(a.stem), a) for a in ordered], 'merger': merger, 'sig': sig,
            'fresh': fresh, 'remove': remove, 'info': info}


def describe(p, say=print):
    arch = ', '.join(a.name for _, a in p['archives'])
    state = 'up to date' if p['fresh'] and not p['remove'] else 'will be merged'
    say(f'  .tkcl: {arch} -> mods/{p["name"]} ({state}); game {p["info"].get("game_version")}, '
        f'build id {str(p["info"].get("nso_build_id"))[:12]}..., helper {p["merger"]}')
    for n in p['remove']:
        say(f'    mods/{n} (an earlier merge of an archive that is gone) will be removed')


def merge(game, p, journal, save, log_path):
    """Merge into build-cache/zgw-tkcl-merge, then swap the result in as mods/<name>."""
    mods = game / 'mods'
    tmp = game / 'build-cache' / 'zgw-tkcl-merge'
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    cmd = [str(p['merger']), 'merge', '--romfs', str(game), '--out', str(tmp), '--json-progress']
    for n, a in p['archives']:
        cmd += ['--mod', f'{n}={a}']
    print('Merging ' + ', '.join(a.name for _, a in p['archives']) + ' (about a minute for ZGW, up to a few GB of memory and disk)...')
    done, warnings, last = None, [], 0.0
    try:
        with Path(log_path).open('a', encoding='utf-8') as lf:
            lf.write('+ ' + ' '.join(cmd) + '\n')
            lf.flush()
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=lf, text=True, encoding='utf-8', errors='replace')
            for line in proc.stdout:
                line = line.strip()
                if not line.startswith('{'):
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                t = ev.get('type')
                if t == 'progress' and time.monotonic() - last >= 1.0:
                    last = time.monotonic()
                    tb = ev.get('total_bytes') or 0
                    print(f'\r  merging: {100 * ev.get("done_bytes", 0) // tb if tb else 0:3d}% ({ev.get("done_items", 0)} files)', end='', flush=True)
                elif t == 'warning':
                    warnings.append(ev)
                elif t == 'done':
                    done = ev
            rc = proc.wait()
        print()
        if rc or done is None:
            raise TkclError(f'the merge failed (exit {rc}); see {log_path}\n' + Path(log_path).read_text(encoding='utf-8', errors='replace')[-800:])
        zname = p['archives'][0][0]
        ex = tmp / 'extracted' / zname
        if not (tmp / 'romfs').is_dir():
            raise TkclError('the merge wrote no romfs folder.')
        if not (ex / 'exefs').is_dir() or not any((ex / 'exefs').glob('subsdk*')):
            raise TkclError('the merge extracted no ZGW subsdk from the archive.')
        for sub in ('exefs', 'cheats'):
            if (ex / sub).is_dir():
                shutil.move(str(ex / sub), str(tmp / sub))
        for n, _ in p['archives'][1:]:   # the other archives: their cheats ride along, their code is not installed
            oex = tmp / 'extracted' / n
            if (oex / 'cheats').is_dir():
                (tmp / 'cheats').mkdir(exist_ok=True)
                for f in (oex / 'cheats').iterdir():
                    if not (tmp / 'cheats' / f.name).exists():
                        shutil.move(str(f), str(tmp / 'cheats' / f.name))
            if (oex / 'exefs').is_dir() and any((oex / 'exefs').iterdir()):
                print(f'  note: {n} has ExeFS files (plugin or code patch); the adapter installs ZGW\'s only, so they are left out.')
        shutil.rmtree(tmp / 'extracted')
        if not (tmp / 'exefs' / 'main.npdm').is_file():
            print('  note: no exefs/main.npdm in the merge output (TKMM\'s export has one); check that the plugin is accepted below.')
        (tmp / STAMP).write_text(json.dumps({'sig': p['sig'], 'by': 'zgw-adapter', 'result': {
            k: done.get(k) for k in ('written_files', 'written_bytes', 'kept_plugins', 'kept_ips', 'kept_cheats')}}, indent=1),
            encoding='utf-8', newline='')
        target = mods / p['name']
        for n in p['remove'] + ([p['name']] if target.exists() else []):
            shutil.rmtree(mods / n)   # derived data of an archive that is still there (or gone): the merge rebuilds it
            print(f'  removed the earlier merge mods/{n}')
        mods.mkdir(exist_ok=True)
        shutil.move(str(tmp), str(target))
        journal['created'].append(str(target))
        save()
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    for w in warnings:
        print(f'  filtered: {w.get("mod")}/{w.get("file")} ({w.get("reason")}), a Switch-only plugin')
    print(f'  merged: {done.get("written_files")} files, {done.get("written_bytes", 0) / 1e9:.2f} GB in {done.get("total_s")} s; '
          f'kept {done.get("kept_plugins")} plugin(s), {done.get("kept_ips")} code patch(es) (incl. the 512 shop-limit patch), '
          f'{done.get("kept_cheats")} cheat file(s)')