"""Turns a mod folder into the flat layout the recomp reads, and switches the mod on in totk.ini."""
import os
import re
import shutil
import time

from config import FLAG, SHARD_DIR
from patch_engine import PatchError

INI_LIST_KEYS = ('mods_order', 'mods_disabled', 'mods_no_code')


def inspect_mod_layout(mod_dir):
    """Report what the mod folder holds: its RomfsLiteEX shards, whether romfs/ has files, whether it is flagged."""
    shard_root = mod_dir / SHARD_DIR
    shards = sorted(p for p in shard_root.iterdir() if p.is_dir()) if shard_root.is_dir() else []
    has_romfs = (mod_dir / 'romfs').is_dir() and any((mod_dir / 'romfs').iterdir())
    return dict(shards=shards, romfs=has_romfs, flag=(mod_dir / FLAG).is_file())


def _merge_shards(shards, destination, copy):
    """Hard-link (or copy) every file of every shard into `destination`. The first shard wins a name clash."""
    counts = dict(files=0, links=0, copies=0, clashes=0)
    for shard in shards:
        for source in shard.rglob('*'):
            target = destination / source.relative_to(shard)
            if source.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            counts['files'] += 1
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                counts['clashes'] += 1
                continue
            if not copy:
                try:
                    os.link(source, target)
                    counts['links'] += 1
                    continue
                except OSError:
                    pass   # hard links not possible here: copy instead
            shutil.copy2(source, target)
            counts['copies'] += 1
    return counts


def convert_mod(mod_dir, journal, copy=False):
    """
    Make the mod folder ready for the recomp. Every change is noted in `journal` so `restore` can undo it.

    TKMM's RomfsLiteEX/<shard>/... becomes <mod>/romfs/..., the original folder is renamed aside,
    exefs is kept, and native-flat.flag is written.
    """
    layout = inspect_mod_layout(mod_dir)
    exefs_dir = mod_dir / 'exefs'
    nested_exefs = mod_dir / 'romfs' / 'exefs'
    if not exefs_dir.is_dir() and nested_exefs.is_dir():
        shutil.move(str(nested_exefs), str(exefs_dir))
        journal['moves'].append([str(exefs_dir), str(nested_exefs)])
        print('  moved romfs/exefs up to exefs')

    if layout['shards']:
        romfs_dir = mod_dir / 'romfs'
        if layout['romfs']:
            raise PatchError(f'{mod_dir.name}: has both romfs/ and {SHARD_DIR}/; remove one and run again.')
        started = time.time()
        counts = _merge_shards(layout['shards'], romfs_dir, copy)
        romfs_dir.mkdir(exist_ok=True)
        set_aside = mod_dir / (SHARD_DIR + '.tkmm-original')
        if set_aside.exists():
            raise PatchError(f'{set_aside} already exists')
        (mod_dir / SHARD_DIR).rename(set_aside)
        journal['moves'].append([str(set_aside), str(mod_dir / SHARD_DIR)])
        journal['created'].append(str(romfs_dir))
        print(f'  romfs: {counts["files"]} files from {len(layout["shards"])} shards ({counts["links"]} linked, '
              f'{counts["copies"]} copied, {counts["clashes"]} name clashes kept first) in {time.time() - started:.0f} s; '
              f'{SHARD_DIR} kept as {set_aside.name}')
    elif not layout['romfs']:
        print('  note: the mod folder has neither romfs/ nor RomfsLiteEX/; only its exefs is used')

    if not layout['flag']:
        (mod_dir / FLAG).write_text('# Written by zgw_adapter.py: this mod\'s files are served flat by the host (native flat RomFS).\n'
                                    '# Optional: sdk_restore 0xaabb0 0xab0a0 ...   (sdk-module offsets to restore after the init)\n',
                                    encoding='utf-8', newline='')
        journal['created'].append(str(mod_dir / FLAG))
    return layout


def update_ini(text, mod_name):
    """Return totk.ini text with the mod enabled, its code allowed, and its name in the load order."""
    def read_list(key):
        """Find `key = a|b|c` and return (regex match, list of values)."""
        match = re.search(r'^[ \t]*' + key + r'[ \t]*=([^\r\n]*)', text, re.M | re.I)
        values = match.group(1).split('|') if match else []
        return match, [value.strip() for value in values if value.strip()]

    for key in INI_LIST_KEYS:
        match, values = read_list(key)
        if key == 'mods_order':
            if mod_name in values:
                continue
            values = [mod_name] + values   # add it to the front of the order
        elif mod_name in values:
            values = [value for value in values if value != mod_name]   # remove it from the "off" lists
        else:
            continue
        line = f'{key} = ' + '|'.join(values)
        if match:
            text = re.sub(r'^[ \t]*' + key + r'[ \t]*=[^\r\n]*', lambda _match: line, text, count=1, flags=re.M | re.I)
        else:
            text += ('' if text.endswith('\n') or not text else '\n') + line + '\n'
    return text
