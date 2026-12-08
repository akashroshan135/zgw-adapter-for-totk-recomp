# Changelog

This package: **v1.0.0**. Newest first.

## v1.0.0 - Fix: plugin refused at play (142 vs 143 hooks)

- FIX `zgw_anchors.for_module` treats any module named `plugin<N>` as a plugin, not only modules with the `plugin` flag. The first lift (which builds the exe of the plugin service run) opens modules in worker processes without that flag, so the ZGW cache-sync / AS injections were missing in the service run: ZGW's AINB hook did not install there (`not installed feature=AinbNodeRegistration`, 142 hooks), but did at play, so the recomp refused the plugin (`its init wrote 4 words the build did not record`). The working 0.5.1 install records 143 hooks.
- DOC `HOW-IT-WORKS.md` explains the failure.

## v0.0.4 - photo-check

- NEW `photo-check`: compile-checks the Photo Mode sources against the install's own headers with the build kit's clang (`-fsyntax-only`, the `rtflags` of `build.ninja`, or flags rebuilt from the kit); `diagnose` runs it too (`--photo-src`, `--no-photo-check`).
- NEW `photomode/` with the 1.0.5 adapter's Photo Mode sources (forks of `freecam.c`, `input.c`, `menu_native.cpp` and the five new files) for that check.

## v0.0.3 - Update to deeper diagnosis

- CHANGE `diagnose` is a full comparison bundle that also works on installs made by other adapters: versions and SHA-256 of `totk.exe`/ini/build-kit files, the three patched build-kit files themselves, mod folders (exefs hashes, romfs/RomfsLiteEX file names and sizes), `profile/sdcard` (ZGW's config), the plugin records and service run logs under `build-cache/work/plugins`, the newest logs, `build.ninja` lines Photo Mode's relink reads, backups' journals and build logs.

## v0.0.2 - Add diagnostics tool

- NEW `diagnose [--service-run]`: one zip with status files, ini, install state, the log tail, the adapter's build log, a mod summary and the sdcard listing; `--service-run` runs `totk.exe --plugin-init` once with the validator's environment and includes its record and log.

## v0.0.1 - Initial release

- ZGW Adapter for TotK Recomp: `install`, `check`, `restore`, `scan`, `selftest`.
- Anchored edits (no whole-file replacement, no hashes or build ids) of `recomp/gen.py`, `runtime/plugin_init.c`, `tools/exefs_plugins.py`, line endings preserved, all edits in memory first; `recomp/zgw_anchors.py` finds ZGW's trampoline, the two cache helpers and the AS accessor by instruction signature; the 0.5.1-only `unpatched_copy` edit is skipped on 0.5.2.
- TKMM conversion: `RomfsLiteEX/TKMM00N` merged into `romfs/` (hard links), shard folder renamed aside, `native-flat.flag` written; `totk.ini` mod order/enable; rebuild with the recomp's own installer (`lift`/`compile` steps cleared); plugin status read by the FNV key of `<mod folder>/exefs/subsdk1`.
- Backups under `Mod-Backups/zgw-adapter-<time>/` with a journal; `restore` undoes every install, newest first.
