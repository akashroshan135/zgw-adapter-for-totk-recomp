# Changelog

This package: **v1.2.0**. Newest first.

## Unreleased

### Support for Game update 1.2.1

- NEW support for game update 1.2.1, alongside 1.4.3.
- NEW `check` and `install` print a warning when the game version is not 1.2.1 or 1.4.3 (native-flat handling stays off there). The install is not stopped.
- FIX the native-flat handling (`flat_info`) was enabled on 1.4.3 only.
- FIX ZGW's SDK file hooks are found by what changed, not by four fixed offsets that do not match 1.2.1's. The `sdk_restore` line in `native-flat.flag` is no longer read.
- FIX cache sync is now 1.4.3 only. On 1.2.1 it made the recomp refuse the plugin (`the trampoline ... starts with 0xd503201f`).
- CHANGE the comments in `cpu_and_lifter.py` (header) and in the `cpu.h` text the adapter writes into the build kit now say that cache sync does nothing outside 1.4.3. Comment text only; no code in the build kit changes.
- FIX `diagnose` wrote `zgw-summary.txt` once per ZGW mod folder under the same name, so two ZGW folders gave a zip with a duplicate entry. It is now `mods/<name>/zgw-summary.txt`.
- FIX `Install-ZGW.cmd` forwarded only four arguments after the command, which cut off long option lists (several `--tkcl`). It now forwards all of them.

## v1.2.0

### Fix: 15s plugin start-up

- FIX `cache_sync` published the whole alias on every cache-maintenance instruction, which for ZGW's 43.7 MiB main `.text` alias meant a full compare and snapshot copy about 4,900 times (~15 s; plugins took 15.4 s to start, the window opened after 19.7 s). It now publishes only the page the instruction addresses (`flush_page`); the full flush at unmap still publishes the rest. Measured: plugins on in 64 ms, window open after 4.5 s, still 146 hooks.

### Source reorganised and clean up

- CHANGE the scripts moved to `src/` and are split by function, with clearer names and comments. No change to what gets patched. Run `src\zgw_adapter.py` if you call Python yourself; `Install-ZGW.cmd` is used as before.
- REMOVED dead code: the `python zgw_anchors.py` entry point (use `zgw_adapter.py scan`), an unused `struct` import, the `quiet`/`say` options of `tkcl_plan`, `Edit(count=...)`, and a `LOOKUP_SYMBOL` line that was injected and then stripped again.
- NEW cleanup stage that runs last: `install` removes a merge scratch folder left by a failed merge, and `tkmerge.log` once the install succeeded (it is kept after a failure). `diagnose` removes `zgw-service-run` once its logs are in the zip, and deletes a half-written zip if collecting fails.
- REMOVED the unused `by` and `result` fields from the `.tkcl` stamp; existing stamps stay valid (only `sig` is read).
- FIX comments the adapter writes into the build kit no longer point to `tools/zgw_adapter.py`. Only comment text changes; no code is touched.
- CHANGE the adapter version marker now reads from `VERSION.txt`

### The ZGW `.tkcl` goes straight into `mods`: TKMM is no longer needed

- NEW `.tkcl` merging (`tkcl_merge.py`): put the ZGW archive in `mods/` and `install` merges it with `totk_tkmerge` into `mods/<archive name>/{romfs,exefs,cheats}`, then continues as before. The merge carries TKMM's extras: the 512 shop-limit code patch, and UltraCam / WiiXLaunch left out. An unchanged archive is not merged twice; an older merge is replaced. `check` reports the plan. Options `--tkcl`, `--tkmerge`, `--no-tkcl`.
- NEW `bin/totk_tkmerge.exe`, the `.tkcl` merger, included in the package so nothing else needs installing. It is built from the `tools/tkmerge` sources of [EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS](https://github.com/EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS) with [TkSharp](https://github.com/TKMM-Team/TkSharp); `bin/totk_tkmerge.build.txt` records the TkSharp commit and SDK. Credits and the MIT licence notices it requires are in the new `THIRD_PARTY_NOTICES.md`, which must stay with the exe.
- UNCHANGED TKMM output still installs when there is no `.tkcl`; nothing after the merge was touched.

## v1.1.0 - Fix: hooks written through process aliases were missed

- FIX every IC IVAU / DC CVAC / DC CVAU / DC CIVAC now reaches the runtime (`recomp/lifter.py` emits `rt_cache_sync`, declared in `runtime/cpu.h`). While plugins start, `cache_sync` in `runtime/plugin_init.c` flushes any live alias covering the address, so ZGW reads its hooks back as installed. Ported from [EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS PR #18](https://github.com/EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS/pull/18), which reports 146 hooks (was 142).
- REMOVED the `rt_plugin_cache_sync` injection into ZGW's two cache helpers in `recomp/gen.py`, which only flushed one-page aliases. The AS accessor injection is unchanged.
- CHANGE the adapter now edits five build-kit files, adding `recomp/lifter.py` and `runtime/cpu.h`; both are backed up, restored and included in `diagnose` like the others. Patch marker version is now 2.
- FIX the saved official build-kit files are refreshed on every install, so a reinstall after a recomp update no longer risks copying old files back.
- DOC `README.md` and `HOW-IT-WORKS.md` updated for the new files and cache sync.

## v1.0.1 - Pure adapter

- REMOVED the `photo-check` command, `diagnose --photo-src` / `--no-photo-check` and the `photomode/` folder; `diagnose` and every other command are otherwise unchanged. The patches and install logic are not touched.

## v1.0.0 - Fix: plugin refused at play (142 vs 143 hooks)

- FIX `zgw_anchors.for_module` treats any module named `plugin<N>` as a plugin, not only modules with the `plugin` flag. The first lift (which builds the exe of the plugin service run) opens modules in worker processes without that flag, so the ZGW cache-sync / AS injections were missing in the service run: ZGW's AINB hook did not install there (`not installed feature=AinbNodeRegistration`, 142 hooks), but did at play, so the recomp refused the plugin (`its init wrote 4 words the build did not record`). The working 0.5.1 install records 143 hooks.
- DOC `HOW-IT-WORKS.md` explains the failure.

## v0.0.3 - Update to deeper diagnosis

- CHANGE `diagnose` is a full comparison bundle that also works on installs made by other adapters: versions and SHA-256 of `totk.exe`/ini/build-kit files, the three patched build-kit files themselves, mod folders (exefs hashes, romfs/RomfsLiteEX file names and sizes), `profile/sdcard` (ZGW's config), the plugin records and service run logs under `build-cache/work/plugins`, the newest logs, backups' journals and build logs.

## v0.0.2 - Add diagnostics tool

- NEW `diagnose [--service-run]`: one zip with status files, ini, install state, the log tail, the adapter's build log, a mod summary and the sdcard listing; `--service-run` runs `totk.exe --plugin-init` once with the validator's environment and includes its record and log.

## v0.0.1 - Initial release

- ZGW Adapter for TotK Recomp: `install`, `check`, `restore`, `scan`, `selftest`.
- Anchored edits (no whole-file replacement, no hashes or build ids) of `recomp/gen.py`, `runtime/plugin_init.c`, `tools/exefs_plugins.py`, line endings preserved, all edits in memory first; `recomp/zgw_anchors.py` finds ZGW's trampoline, the two cache helpers and the AS accessor by instruction signature; the 0.5.1-only `unpatched_copy` edit is skipped on 0.5.2.
- TKMM conversion: `RomfsLiteEX/TKMM00N` merged into `romfs/` (hard links), shard folder renamed aside, `native-flat.flag` written; `totk.ini` mod order/enable; rebuild with the recomp's own installer (`lift`/`compile` steps cleared); plugin status read by the FNV key of `<mod folder>/exefs/subsdk1`.
- Backups under `Mod-Backups/zgw-adapter-<time>/` with a journal; `restore` undoes every install, newest first.
