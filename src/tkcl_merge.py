"""
Runs the merge planned by tkcl_plan.py and installs the result as `mods/<archive name>/{romfs,exefs,cheats}`.

The merge is written to a scratch folder and swapped in only when it finished, so a failed merge leaves the
previous mod folder alone.
"""
import json
import shutil
import subprocess
import time
from pathlib import Path

from tkcl_plan import STAMP, TkclError


def _run_merger(command, log_path):
    """Run totk_tkmerge, showing progress. Returns (exit code, final "done" event or None, warning events)."""
    done_event, warnings, last_print = None, [], 0.0
    with Path(log_path).open('a', encoding='utf-8') as log_file:
        log_file.write('+ ' + ' '.join(command) + '\n')
        log_file.flush()
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log_file, text=True, encoding='utf-8', errors='replace')
        for line in process.stdout:   # the helper prints one JSON event per line
            line = line.strip()
            if not line.startswith('{'):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            event_type = event.get('type')
            if event_type == 'progress' and time.monotonic() - last_print >= 1.0:
                last_print = time.monotonic()
                total_bytes = event.get('total_bytes') or 0
                percent = 100 * event.get('done_bytes', 0) // total_bytes if total_bytes else 0
                print(f'\r  merging: {percent:3d}% ({event.get("done_items", 0)} files)', end='', flush=True)
            elif event_type == 'warning':
                warnings.append(event)
            elif event_type == 'done':
                done_event = event
        exit_code = process.wait()
    print()
    return exit_code, done_event, warnings


def _arrange_output(scratch_dir, merge_plan):
    """Move exefs/ and cheats/ out of the helper's extracted/ folder into the mod folder layout."""
    zgw_name = merge_plan['archives'][0][0]
    zgw_extracted = scratch_dir / 'extracted' / zgw_name
    if not (scratch_dir / 'romfs').is_dir():
        raise TkclError('the merge wrote no romfs folder.')
    if not (zgw_extracted / 'exefs').is_dir() or not any((zgw_extracted / 'exefs').glob('subsdk*')):
        raise TkclError('the merge extracted no ZGW subsdk from the archive.')
    for folder_name in ('exefs', 'cheats'):
        if (zgw_extracted / folder_name).is_dir():
            shutil.move(str(zgw_extracted / folder_name), str(scratch_dir / folder_name))
    for archive_name, _ in merge_plan['archives'][1:]:   # the other archives: their cheats ride along, their code is not installed
        extracted = scratch_dir / 'extracted' / archive_name
        if (extracted / 'cheats').is_dir():
            (scratch_dir / 'cheats').mkdir(exist_ok=True)
            for cheat_file in (extracted / 'cheats').iterdir():
                if not (scratch_dir / 'cheats' / cheat_file.name).exists():
                    shutil.move(str(cheat_file), str(scratch_dir / 'cheats' / cheat_file.name))
        if (extracted / 'exefs').is_dir() and any((extracted / 'exefs').iterdir()):
            print(f'  note: {archive_name} has ExeFS files (plugin or code patch); the adapter installs ZGW\'s only, so they are left out.')
    shutil.rmtree(scratch_dir / 'extracted')
    if not (scratch_dir / 'exefs' / 'main.npdm').is_file():
        print('  note: no exefs/main.npdm in the merge output (TKMM\'s export has one); check that the plugin is accepted below.')


def merge(game, merge_plan, journal, save_journal, log_path):
    """Merge into build-cache/zgw-tkcl-merge, then swap the result in as mods/<name>."""
    mods_dir = game / 'mods'
    scratch_dir = game / 'build-cache' / 'zgw-tkcl-merge'
    shutil.rmtree(scratch_dir, ignore_errors=True)
    scratch_dir.mkdir(parents=True)
    command = [str(merge_plan['merger']), 'merge', '--romfs', str(game), '--out', str(scratch_dir), '--json-progress']
    for archive_name, archive in merge_plan['archives']:
        command += ['--mod', f'{archive_name}={archive}']
    print('Merging ' + ', '.join(a.name for _, a in merge_plan['archives'])
          + ' (about a minute for ZGW, up to a few GB of memory and disk)...')
    try:
        exit_code, done_event, warnings = _run_merger(command, log_path)
        if exit_code or done_event is None:
            raise TkclError(f'the merge failed (exit {exit_code}); see {log_path}\n'
                            + Path(log_path).read_text(encoding='utf-8', errors='replace')[-800:])
        _arrange_output(scratch_dir, merge_plan)
        result_keys = ('written_files', 'written_bytes', 'kept_plugins', 'kept_ips', 'kept_cheats')
        stamp = {'sig': merge_plan['sig'], 'by': 'zgw-adapter', 'result': {key: done_event.get(key) for key in result_keys}}
        (scratch_dir / STAMP).write_text(json.dumps(stamp, indent=1), encoding='utf-8', newline='')
        target = mods_dir / merge_plan['name']
        for mod_name in merge_plan['remove'] + ([merge_plan['name']] if target.exists() else []):
            shutil.rmtree(mods_dir / mod_name)   # derived data of an archive that is still there (or gone): the merge rebuilds it
            print(f'  removed the earlier merge mods/{mod_name}')
        mods_dir.mkdir(exist_ok=True)
        shutil.move(str(scratch_dir), str(target))
        journal['created'].append(str(target))
        save_journal()
    except BaseException:
        shutil.rmtree(scratch_dir, ignore_errors=True)
        raise
    for warning in warnings:
        print(f'  filtered: {warning.get("mod")}/{warning.get("file")} ({warning.get("reason")}), a Switch-only plugin')
    print(f'  merged: {done_event.get("written_files")} files, {done_event.get("written_bytes", 0) / 1e9:.2f} GB in '
          f'{done_event.get("total_s")} s; kept {done_event.get("kept_plugins")} plugin(s), {done_event.get("kept_ips")} '
          f'code patch(es) (incl. the 512 shop-limit patch), {done_event.get("kept_cheats")} cheat file(s)')
