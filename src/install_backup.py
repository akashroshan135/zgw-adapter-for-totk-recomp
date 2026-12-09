"""
The backup made by each install: copies of changed files plus journal.json, which lists every change.

`install` writes it and `restore` reads it. Do not rename the journal keys: older backups must stay restorable.
"""
import json
import shutil
import time

from game_folder import require_inside


class InstallBackup:
    """A new folder under <recomp>/Mod-Backups/ and the journal inside it."""

    def __init__(self, game, mod_name):
        """Create a uniquely named backup folder and an empty journal."""
        self.game = game
        timestamp = time.strftime('%Y%m%d-%H%M%S')
        self.folder = game / 'Mod-Backups' / f'zgw-adapter-{timestamp}'
        attempt = 1
        while self.folder.exists():   # two installs in one second
            attempt += 1
            self.folder = game / 'Mod-Backups' / f'zgw-adapter-{timestamp}-{attempt}'
        require_inside(self.folder, game)
        self.folder.mkdir(parents=True)
        self.journal = {'game': str(game), 'mod': mod_name, 'files': [], 'new_files': [], 'moves': [], 'created': [],
                        'result': 'in-progress'}

    def save(self):
        """Write the journal to disk."""
        (self.folder / 'journal.json').write_text(json.dumps(self.journal, indent=1))

    def keep(self, relative_path):
        """Call before changing a file: copy it, or note that it did not exist yet."""
        source = self.game / relative_path
        if source.exists():
            copy_path = self.folder / 'original' / relative_path
            copy_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copy_path)
            self.journal['files'].append(relative_path)
        else:
            self.journal['new_files'].append(relative_path)
        self.save()

    def finish(self, result):
        """Record how the install ended."""
        self.journal['result'] = result
        self.save()
