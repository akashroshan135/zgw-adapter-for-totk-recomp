# ZGW Adapter for TotK Recomp

Runs ZGW (an exlaunch mod with its own `exefs/subsdk1`) on a stock TotK Recomp, for any ZGW release and any recomp
release whose build kit still has the code this adapter edits. Nothing is keyed to a recomp version, a ZGW version, a
build id or a file hash.

## Use

1.  Install ZGW with TKMM into the recomp's `mods` folder (it produces `mods/<name>/exefs` and `mods/<name>/RomfsLiteEX`).
2.  From the recomp folder (the one with `totk.exe`):

        Install-ZGW.cmd . check        <- changes nothing, tells you what it would do
        Install-ZGW.cmd . install      <- patch, convert, rebuild, report
        Install-ZGW.cmd . restore      <- undo every install of this adapter

    Or directly: `build-kit\python\python.exe zgw_adapter.py install --game <recomp folder>`.
    Options: `--mod NAME` (if several mod folders hold ZGW), `--no-build`, `--no-ini`, `--copy` (copy romfs files instead of hard-linking).

After a ZGW update through TKMM, or a recomp update, just run `install` again. It starts from the official build-kit
files each time.

## What it does

| Step        | What                                                                                                                                                                                                                                                                      |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Build kit   | Anchored edits to `recomp/gen.py`, `runtime/plugin_init.c`, `tools/exefs_plugins.py` + a new `recomp/zgw_anchors.py`. If an anchor is missing or ambiguous the install stops before writing anything and names the edit.                                                  |
| ZGW anchors | Found by instruction signature while the recomp lifts the plugin (`zgw_anchors.py`): the LR-rebasing trampoline (`ldar x30,[x16]`), the two cache helpers (`mrs x8,ctr_el0`), the AS accessor. A partial match is reported in the build log and the plugin is left alone. |
| Mod folder  | `RomfsLiteEX/TKMM00N/*` merged into `romfs/` (hard links), the TKMM folder renamed `RomfsLiteEX.tkmm-original`, `native-flat.flag` written.                                                                                                                               |
| `totk.ini`  | The mod put first in `mods_order`; removed from `mods_disabled` / `mods_no_code`.                                                                                                                                                                                         |
| Rebuild     | Clears the `lift` and `compile` steps and runs the recomp's own installer, then reads `build-cache/plugins.status` for the mod's own line (key = FNV of `<mod folder>/exefs/subsdk1`).                                                                                    |

Everything it changes is backed up in `Mod-Backups/zgw-adapter-<time>/`, and `restore` puts it all back.

See `HOW-IT-WORKS.md` for every edit and why it is there.

## Verified, and not

### Verified

- All edits have been tested against recomp 0.5.1 (`889da4e7`) and 0.5.2 (`a08476d`), with both LF and CRLF line endings.
- The patched Python script parses successfully.
- The patched `plugin_init.c` passes a GCC syntax check against the recomp 0.5.2 headers.
- The anchor finder reproduces CALABRESO's hardcoded offsets for ZGW 1.0.0 and 1.0.5, and successfully locates the anchors in ZGW 1.0.7 and 1.0.8.
- Install, reinstall, and restore operations have been tested on a mock game directory and confirmed to round-trip byte-identically.
- Manual in-game testing was performed on recomp 0.5.1 (`889da4e7`) and 0.5.2 (`a08476d`), with both ZGW 1.0.7 and 1.0.8. Testing covered the intro sequence and most vanilla outfits using a 100% save file.

### Not Verified

- A complete playthrough or full-game testing.
- All outfits newly added by the mod.
- Compatibility with older recomp builds or older mod versions.

## If the plugin is built but stays off at play

`plugins.status` says `plugin`, but the game log says `plugin0 stays off: its init wrote N words the build did not
record`. That means the plugin's init did something different at play than in the build's service run (the recomp
compares them word by word). Run:

    Install-ZGW.cmd . diagnose --service-run

and send the `zgw-diagnostics-*.zip` it writes in the recomp folder.

`diagnose` also works on a recomp folder that was set up by another adapter (for example a working 0.5.1 + ZGW 1.0.5
install): it only reads. It collects versions and hashes, the build kit's (patched) files, the mod folders (exefs file
hashes, romfs file names and sizes), ZGW's configuration on the virtual SD card, the plugin build record and service run
logs the installer left behind, the newest logs, and the lines of the build file Photo Mode's relink reads.

## Photo Mode

`photomode/` holds the Photo Mode sources of the 1.0.5 adapter (not wired into `install` yet). To see whether they
compile against an install's own headers, with the build kit's own clang:

    Install-ZGW.cmd . photo-check

It writes `photo-check-*.txt` (per file OK / the compiler's error lines). `diagnose` runs the same check and includes it.

## Credits

- ZGW - Tears of Ecstasy: Studio Shigeki and original project contributors.
- TotK Recomp: valentderah and contributors [https://github.com/valentderah/totk-pc-recomp]
- CALABRESO for the ZGW v1.0.0 and ZGW v1.0.5 support for TotK Recomp Windows

Full notices and licence text: [`photomode/THIRD-PARTY-NOTICES.txt`](photomode/THIRD-PARTY-NOTICES.txt).
