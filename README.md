# ZGW Adapter for TotK Recomp

Runs ZGW (an exlaunch mod with its own `exefs/subsdk1`) on TotK Recomp. It is designed to work with any ZGW
release and any recomp release whose build kit still has the code this adapter edits: nothing is keyed to a recomp
version, a ZGW version, a build id or a file hash. Game updates **1.2.1** and **1.4.3** are supported.

> [!NOTE]
> **Tested on Windows only. Steam Deck and Linux have not been verified.** See [Verified, and not](#verified-and-not) for the tested versions.

## Use

1. Place the ZGW `.tkcl` file directly into the recomp's `mods` folder (e.g. `mods/ZGW-1.0.8.tkcl`). The adapter will automatically merge it using `bin/totk_tkmerge.exe` and generate the required `mods/<name>/romfs` and `exefs` folders. **TKMM is not required.**

   **Already have ZGW installed through TKMM?** TKMM mod installations containing `mods/<name>/exefs` and `mods/<name>/RomfsLiteEX` are still supported. If no `.tkcl` file is found in `mods`, or if `--no-tkcl` is specified, the adapter will fall back to the older folder-based conversion method.

2. Open a terminal in the adapter folder and pass your recomp folder (the built recomp containing `totk.exe`) as the first argument:

```bat
Install-ZGW.cmd <recomp-folder> check
Install-ZGW.cmd <recomp-folder> install
```

For example:

```bat
Install-ZGW.cmd "D:\Games\TotK Recomp" install
```

| Command   | What it does                                        |
| --------- | --------------------------------------------------- |
| `check`   | Shows what would be done, without changing anything |
| `install` | Patches, converts, rebuilds and reports the result  |
| `restore` | Undoes every install made by this adapter           |

### Options

| Option          | Use                                                                                        |
| --------------- | ------------------------------------------------------------------------------------------ |
| `--mod NAME`    | Choose the mod folder, if several contain ZGW                                              |
| `--no-build`    | Skip the rebuild                                                                           |
| `--no-ini`      | Leave `totk.ini` unchanged                                                                 |
| `--copy`        | Copy `romfs` files instead of hard-linking them                                            |
| `--tkcl FILE`   | Merge this `.tkcl` (ZGW's mod archive path). Default: the `.tkcl` in `mods` that holds ZGW |
| `--tkmerge EXE` | Use this `totk_tkmerge` (default: the adapter's `bin/`, then `<recomp-folder>/bin`)        |
| `--no-tkcl`     | Ignore `.tkcl` files and use the mod folder as it is (TKMM output)                         |

### Running the script directly

From the adapter folder, use the Python bundled with the recomp:

```bat
"D:\Games\TotK Recomp\build-kit\python\python.exe" src\zgw_adapter.py install --game "D:\Games\TotK Recomp"
```

### Updating

After updating ZGW (drop the new `.tkcl` in `mods`; the old merge is replaced, or removed if its archive is gone) or updating the recomp, run `install` again. A `.tkcl` that has not changed is not merged twice. The adapter always patches from the official build-kit files.

## What it does

| Step        | What                                                                                                                                                                                                                                                                      |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Build kit   | Anchored edits to `recomp/gen.py`, `recomp/lifter.py`, `runtime/cpu.h`, `runtime/plugin_init.c`, `tools/exefs_plugins.py` + a new `recomp/zgw_anchors.py`. If an anchor is missing or ambiguous the install stops before writing anything and names the edit.             |
| ZGW anchors | Found by instruction signature while the recomp lifts the plugin (`zgw_anchors.py`): the LR-rebasing trampoline (`ldar x30,[x16]`), the two cache helpers (`mrs x8,ctr_el0`), the AS accessor. A partial match is reported in the build log and the plugin is left alone. |
| `.tkcl`     | `totk_tkmerge` merges the archive against the recomp's own RomFS into `mods/<archive name>/{romfs,exefs,cheats}`. As with TKMM, TkSharp's 512 shop-parameter limit patch is written into `exefs/<build id>.ips` and the UltraCam and WiiXLaunch plugins are left out.     |
| Mod folder  | (TKMM output only) `RomfsLiteEX/TKMM00N/*` merged into `romfs/` (hard links), the TKMM folder renamed `RomfsLiteEX.tkmm-original`. Always: `native-flat.flag` written.                                                                                                    |
| `totk.ini`  | The mod put first in `mods_order`; removed from `mods_disabled` / `mods_no_code`.                                                                                                                                                                                         |
| Rebuild     | Clears the `lift` and `compile` steps and runs the recomp's own installer, then reads `build-cache/plugins.status` for the mod's own line (key = FNV of `<mod folder>/exefs/subsdk1`).                                                                                    |

A cleanup step runs last and removes temporary files: a half-finished merge folder, and `tkmerge.log` after a successful install (kept after a failure).

Everything it changes is backed up in `Mod-Backups/zgw-adapter-<time>/`, and `restore` puts it all back.

See `HOW-IT-WORKS.md` for every edit and why it is there.

## Verified, and not

Testing covers the Windows build only.

### Verified

- All edits have been tested against recomp 0.5.1 (`889da4e7`) and 0.5.2 (`a08476d`), with both LF and CRLF line endings.
- The patched Python script parses successfully.
- The patched `plugin_init.c` compiles with clang (Windows target) against the recomp 0.5.1 and 0.5.2 sources.
- The anchor finder reproduces CALABRESO's hardcoded offsets for ZGW 1.0.0 and 1.0.5, and successfully locates the anchors in ZGW 1.0.7 and 1.0.8.
- Install, reinstall, and restore operations have been tested on a mock game directory and confirmed to round-trip byte-identically.
- Manual in-game testing was performed on the following configurations:

  | Recomp Version         | ZGW Version   | Game On Update |
  | ---------------------- | ------------- | -------------- |
  | 0.5.1 (`889da4e7`)     | 1.0.7 & 1.0.8 | 1.4.3          |
  | 0.5.2 (`a08476d`)      | 1.0.8         | 1.2.1 & 1.4.3  |
  | 0.5.3-rc2 (`54b60ad5`) | 1.0.8         | 1.2.1 & 1.4.3  |

  **Verified functionality:**
  - Intro sequence.
  - Most vanilla outfits and a few ZGW outfits using a 100% save file.
  - Custom menus for poses, expressions, and equipment hiding.
  - Mimic Chests ambush.

### Not Verified

- A complete playthrough or full-game testing.
- All outfits newly added by the mod.
- Compatibility with other recomp builds or mod versions.
- Steam Deck and Linux.

## Known limitations

- Merging the ZGW `.tkcl` takes about a minute and a few GB of memory and disk; only the archive holding ZGW is merged unless more are named with `--tkcl`, and the other mod's ExeFS plugins and code patches are not installed.
- ZGW's `Heap.ini` is not loaded.
- Only game updates 1.2.1 and 1.4.3 are handled. On another version (e.g. 1.1.0) `check` and `install` print a warning and the install goes on, but native-flat handling stays off, so the mod's files are not served natively and the plugin may stay off.
- New recomp builds or ZGW versions may still work, but can break the adapter depending on what changed in either. A missing build-kit anchor stops the install before anything is written, and a partial ZGW match is reported in the build log. An install can also succeed and still misbehave in game; restore undoes the adapter's changes.

## If the plugin is built but stays off at play

`plugins.status` says `plugin`, but the game log says `plugin0 stays off: its init wrote N words the build did not
record`. That means the plugin's init did something different at play than in the build's service run (the recomp
compares them word by word). Run:

```bat
Install-ZGW.cmd <recomp-folder> diagnose --service-run
```

and send the `zgw-diagnostics-*.zip` it writes in the recomp folder.

`diagnose` also works on a recomp folder that was set up by another adapter: it only reads. It collects versions and hashes,
the build kit's (patched) files, the mod folders (exefs file hashes, romfs file names and sizes), ZGW's configuration on the
virtual SD card, the plugin build record and service run logs the installer left behind, and the newest logs.

## Credits

- ZGW - Tears of Ecstasy: Studio Shigeki and original project contributors.
- TotK Recomp: valentderah and contributors [https://github.com/valentderah/totk-pc-recomp]. See `THIRD_PARTY_NOTICES.md`.
- CALABRESO for the ZGW v1.0.0 and ZGW v1.0.5 adapter for TotK Recomp Windows
- TotK Recomp — SLOPPY ADDITIONS: EmperorRK [https://github.com/EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS]. See `THIRD_PARTY_NOTICES.md`.
- `bin/totk_tkmerge.exe` (the `.tkcl` merger): built from the `tools/tkmerge` sources of TotK Recomp SLOPPY ADDITIONS by EmperorRK, with the TkSharp library. See `THIRD_PARTY_NOTICES.md`
- TkSharp: the TKMM Team and contributors [https://github.com/TKMM-Team/TkSharp]. See `THIRD_PARTY_NOTICES.md`.
