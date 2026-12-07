# Changelog

This package: **v0.0.1**. Newest first.

## v0.0.1 - Initial release

- ZGW Adapter for TotK Recomp: `install`, `check`, `restore`, `scan`, `selftest`.
- Anchored edits (no whole-file replacement, no hashes or build ids) of `recomp/gen.py`, `runtime/plugin_init.c`, `tools/exefs_plugins.py`, line endings preserved, all edits in memory first; `recomp/zgw_anchors.py` finds ZGW's trampoline, the two cache helpers and the AS accessor by instruction signature; the 0.5.1-only `unpatched_copy` edit is skipped on 0.5.2.
- TKMM conversion: `RomfsLiteEX/TKMM00N` merged into `romfs/` (hard links), shard folder renamed aside, `native-flat.flag` written; `totk.ini` mod order/enable; rebuild with the recomp's own installer (`lift`/`compile` steps cleared); plugin status read by the FNV key of `<mod folder>/exefs/subsdk1`.
- Backups under `Mod-Backups/zgw-adapter-<time>/` with a journal; `restore` undoes every install, newest first.
