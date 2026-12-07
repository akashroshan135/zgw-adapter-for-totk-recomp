# Changelog

This package: **v0.0.2**. Newest first.

## v0.0.2 - diagnose

- NEW `diagnose [--service-run]`: one zip with status files, ini, install state, the log tail, the adapter's build log, a mod summary and the sdcard listing; `--service-run` runs `totk.exe --plugin-init` once with the validator's environment and includes its record and log.

## v0.0.1 - Initial release

- ZGW Adapter for TotK Recomp: `install`, `check`, `restore`, `scan`, `selftest`.
- Anchored edits (no whole-file replacement, no hashes or build ids) of `recomp/gen.py`, `runtime/plugin_init.c`, `tools/exefs_plugins.py`, line endings preserved, all edits in memory first; `recomp/zgw_anchors.py` finds ZGW's trampoline, the two cache helpers and the AS accessor by instruction signature; the 0.5.1-only `unpatched_copy` edit is skipped on 0.5.2.
- TKMM conversion: `RomfsLiteEX/TKMM00N` merged into `romfs/` (hard links), shard folder renamed aside, `native-flat.flag` written; `totk.ini` mod order/enable; rebuild with the recomp's own installer (`lift`/`compile` steps cleared); plugin status read by the FNV key of `<mod folder>/exefs/subsdk1`.
- Backups under `Mod-Backups/zgw-adapter-<time>/` with a journal; `restore` undoes every install, newest first.
