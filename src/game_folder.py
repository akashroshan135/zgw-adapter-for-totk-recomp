"""Small helpers for reading the recomp's install folder."""
import hashlib
import json
from pathlib import Path

from config import SUPPORTED_GAME_VERSIONS


def file_sha256(path):
    """SHA-256 of a file, read in 4 MB blocks so large files do not fill memory."""
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        while block := handle.read(1 << 22):
            digest.update(block)
    return digest.hexdigest()


def fnv1a_32(data):
    """32-bit FNV-1a hash as 8 hex digits: the key format used in plugins.status."""
    value = 0x811C9DC5
    for byte in data:
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return f'{value:08X}'


def read_install_state(game):
    """Load totk-install.json; exit with a message if this is not a recomp folder."""
    state_file = game / 'totk-install.json'
    if not state_file.is_file():
        raise SystemExit(f'{game} is not a recomp install folder (no totk-install.json).')
    return json.loads(state_file.read_text(encoding='utf-8-sig'))


def unsupported_version_warning(state):
    """A one-line warning if the game version in totk-install.json is not one the adapter handles, else None."""
    version = str(state.get('version') or '').strip().lstrip('v')
    if version in SUPPORTED_GAME_VERSIONS:
        return None
    shown = f'game {version}' if version else 'the game version (not recorded in totk-install.json)'
    return (f'{shown} is not one of {" or ".join(SUPPORTED_GAME_VERSIONS)}: the runtime leaves native-flat handling off for it, '
            'so the mod\'s files are not served natively and the plugin may stay off.')


def find_kit_python(game):
    """Path of the Python shipped with the build kit, or None."""
    for relative_path in ('build-kit/python/python.exe', 'build-kit/python/bin/python3', 'build-kit/python/bin/python'):
        if (game / relative_path).is_file():
            return game / relative_path
    return None


def plugin_status(game, mod_dir, subsdk_file):
    """What the last build decided about this plugin: (kind, note), or (None, reason) if unknown."""
    status_file = game / 'build-cache' / 'plugins.status'
    if not status_file.is_file():
        return None, 'build-cache/plugins.status was not written'
    key = fnv1a_32(f'{mod_dir.name}/{subsdk_file.relative_to(mod_dir).as_posix()}'.encode())
    for line in status_file.read_text(encoding='utf-8', errors='replace').splitlines():
        fields = line.split('\t')
        if fields and fields[0] == key and len(fields) >= 3:
            return fields[2], fields[-1] if len(fields) > 4 else ''
    return None, f'no line for {key} in plugins.status'


def require_inside(path, parent):
    """Safety check before writing or deleting: stop if `path` is outside `parent`."""
    if not Path(path).resolve().is_relative_to(Path(parent).resolve()):
        raise SystemExit(f'Unsafe path: {path}')
