#!/usr/bin/env python3
"""
ZGW Adapter for TotK Recomp.

Makes ZGW (an exlaunch mod with its own exefs/subsdk1) run on a stock TotK Recomp by patching the recomp's build kit,
and turns either a ZGW .tkcl archive in mods/ (merged by totk_tkmerge; see bin/THIRD_PARTY_NOTICES.md)
or TKMM's RomfsLiteEX output into the flat romfs the recomp reads.  Nothing is keyed to a recomp release, a ZGW
version, a build id or a file hash: the build kit is patched by anchored edits (an edit whose anchor is missing or
ambiguous stops the install with the name of the edit), and ZGW's code anchors are found by instruction signature
(zgw_anchors.py) while the recomp lifts the plugin.

This file only reads the command line. Where the work happens:
  commands/          one module per command below
  kit_patches/       the edits made to the build kit (patch_engine.py applies them)
  mod_discovery.py   finds the ZGW mod folder (zgw_anchors.py, nso_reader.py)
  mod_convert.py     makes the mod folder flat and switches it on in totk.ini
  tkcl_plan.py       decides whether a .tkcl needs merging; tkcl_merge.py merges it
  install_backup.py  the backup and journal that `restore` reads
  game_folder.py     small helpers for the recomp folder; config.py holds shared names

Run it with the recomp's own Python:   build-kit\\python\\python.exe src\\zgw_adapter.py <command> --game <recomp folder>

  install   patch the build kit, merge the .tkcl / convert the mod folder, rebuild, report whether the plugin was accepted
  check     change nothing; report what install would do
  diagnose  zip up what is needed to see why a built plugin stays off at play (--service-run adds a fresh service run)
  restore   put back what the last install changed (build-kit files, mod folder, ini, install state)
  scan      print the anchors of a subsdk NSO:   zgw_adapter.py scan path\\to\\subsdk1
  selftest  apply the patches to a source tree (the files it edits) and syntax-check the result
"""
import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True   # never leave __pycache__ folders in the build kit
sys.path.insert(0, str(Path(__file__).resolve().parent))   # the kit's embedded Python may not add this itself

from commands import check, developer, diagnose, install, restore   # noqa: E402
from config import KIT_FILES   # noqa: E402
from patch_engine import PatchError   # noqa: E402

GAME_COMMANDS = {'install': install.run, 'check': check.run, 'restore': restore.run, 'diagnose': diagnose.run}


def build_parser():
    """Describe the commands and their options."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    subparsers = parser.add_subparsers(dest='cmd', required=True)
    for name in ('install', 'check', 'restore', 'diagnose'):
        command = subparsers.add_parser(name)
        command.add_argument('--game', type=Path, default=Path('.'), help='the recomp folder (the one with totk.exe); default: here')
        if name in ('install', 'check'):
            command.add_argument('--tkcl', action='append', default=[], metavar='FILE', help='merge this .tkcl (repeat for more; ZGW\'s archive goes first). Default: the .tkcl in mods/ that holds ZGW')
            command.add_argument('--tkmerge', metavar='EXE', help='the totk_tkmerge helper (default: the adapter\'s bin/, or <recomp>/bin)')
            command.add_argument('--no-tkcl', action='store_true', help='ignore .tkcl files; use the mod folder as it is')
        if name == 'install':
            command.add_argument('--mod', help='the mod folder name when more than one holds ZGW')
            command.add_argument('--no-build', action='store_true', help='patch and convert, do not rebuild')
            command.add_argument('--no-ini', action='store_true', help='leave totk.ini alone')
            command.add_argument('--copy', action='store_true', help='copy the romfs files instead of hard-linking them')
        if name == 'diagnose':
            command.add_argument('--service-run', action='store_true', help='also run the plugin service run once with the installed totk.exe and include its record and log')
        if name == 'restore':
            command.add_argument('--backup', help='a specific Mod-Backups/zgw-adapter-* folder')
    scan_command = subparsers.add_parser('scan')
    scan_command.add_argument('files', nargs='+')
    selftest_command = subparsers.add_parser('selftest')
    selftest_command.add_argument('source', help='a tree holding ' + ', '.join(KIT_FILES))
    selftest_command.add_argument('--out', help='write the patched files under this folder')
    return parser


def main():
    """Run the chosen command and return the exit code."""
    args = build_parser().parse_args()
    try:
        if args.cmd == 'scan':
            return developer.scan(args)
        if args.cmd == 'selftest':
            return developer.selftest(args)
        return GAME_COMMANDS[args.cmd](args.game.resolve(), args)
    except (PatchError, RuntimeError) as error:
        print('ERROR: ' + str(error))
        return 1


if __name__ == '__main__':
    sys.exit(main())
