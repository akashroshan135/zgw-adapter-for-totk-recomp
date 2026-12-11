# How the adapter works

Derived by diffing the 1.0.5 adapter's three replacement files against upstream 0.5.1 (`889da4e7`) and the 1.0.0
adapter's against the 1.0.5 one. The whole difference between those two adapters was three gates: a build-id table in
`gen.py`, a second SHA-256 in `exefs_plugins.py`, and a second page offset in `plugin_init.c`. Everything else was already
generic. This adapter replaces each gate with a discovery.

## Why a stock recomp refuses ZGW

The validator (`tools/exefs_plugins.py`) runs the plugin's init in a service run and refuses it for what it does. On
0.5.2 with ZGW 1.0.7 and 1.0.8 the recorded reason is `GetInfo id 18 at plugin0 (TKMM)` (the ProgramId query). That is
only the first reason; the edits below cover the rest of what ZGW does.

## `tools/exefs_plugins.py` (validator)

| Edit                                                                                         | Why                                                                                                                                                                       |
| -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GetInfo 18` allowed                                                                         | ProgramId, answered by the runtime                                                                                                                                        |
| `nn::ro::LookupSymbol` allowed (init and reach) + `GetDisplayVersion` in reach               | ZGW resolves game functions by name                                                                                                                                       |
| `wide_value`, `direct_relocated_return`, three new forms in `relocation_end`                 | exlaunch builds that relocate adr/adrp/bl/b.cond with movz/movk instead of a `.quad` literal                                                                              |
| Wider SVC set `{0x06,0x08,0x09,0x16,0x18,0x21,0x29,0x40,0x74,0x75}` for code the hooks reach | ZGW's callbacks make threads, close handles, wait, and send sessions. **Gated by `native-flat.flag` in the mod folder only** (the old adapter also required two SHA-256s) |
| Service-run env (`TOTK_MODS_WITHOUT_CODE=1`, `MODS_DISABLED=`, `MODS_ORDER`)                 | serves the flat files before the plugin has a validated record; any mod folder with the flag, not a fixed name                                                            |

## `runtime/plugin_init.c` (runtime)

| Edit                                                                                  | Why                                                                                                                                                                                                                                                                      |
| ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| GetInfo 18 answered (`PROGRAM_ID`), table 18 -> 19, record loop                       | same query at run time                                                                                                                                                                                                                                                   |
| `LookupSymbol` host override + `prepare_lookup_symbols`                               | answers the import from the loaded modules and the host function table                                                                                                                                                                                                   |
| Plugin callbacks outside the init: GetInfo 18 answered, first use of each SVC logged  | the plugin's callbacks call it on game threads. The log line `native-flat plugin callback uses svc ...` shows new SVC use in a future release                                                                                                                            |
| `flat_info` (reads `native-flat.flag`, caches per plugin label; game 1.2.1 and 1.4.3) | replaces the hardcoded `"ZGW - Tears of Ecstasy"` label and path; TKMM's folder is called `TKMM`                                                                                                                                                                         |
| `zgw_native_files` after each init                                                    | takes back every word the plugin changed below the sdk module's data (RomFsLiteEx's file hooks) so the host's RomFS overlay serves the flat files. No offset table: the hooked functions differ per game update                                                          |
| `cache_sync` (game 1.4.3 only)                                                        | the lifter turns IC IVAU / DC CVAC / CVAU / CIVAC into `rt_cache_sync`; while plugins start it publishes the addressed page of any live alias (SLOPPY ADDITIONS PR [#18](https://github.com/EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS/pull/18)). Off on 1.2.1, see below |
| `rt_zgw_as_owner`                                                                     | 1.4.3's AS callback gets the component, whose owner is at `+0x18` (vtable `main+0x3678648`, a game constant)                                                                                                                                                             |
| `traced[]` 64 -> 512                                                                  | more hook entries than 64                                                                                                                                                                                                                                                |

Dropped from the old adapter: `TOTK_ZGW_BOOTSTRAP_TRACE`, `TOTK_ZGW_REF_TRACE` and `zgw_boot_probe` (diagnostics with
offsets hardcoded to one build).

### Why cache sync is off on game 1.2.1

On 1.2.1 ZGW writes a `nop` over a `bl` and then hooks the same word. Publishing the `nop` early makes the hook take it
for the original, and the validator refuses the plugin (`the trampoline ... starts with 0xd503201f`). Without the early
publish, the writes reach `main` when the alias is unmapped or the init returns. 1.4.3's hooks read their writes back
before the unmap, so it needs the early publish.

## `recomp/gen.py` (lifter) + `recomp/zgw_anchors.py`

`zgw_anchors.for_module(mod)` scans a plugin's `.text` once:

| Anchor           | Signature                                                          | 1.0.0             | 1.0.5 / 1.0.7     | 1.0.8             |
| ---------------- | ------------------------------------------------------------------ | ----------------- | ----------------- | ----------------- |
| Trampoline entry | `adrp x16; add x16; ldar x30,[x16]; b` (the only `ldar x30,[x16]`) | `0x76e50`         | `0x79e50`         | `0x7a110`         |
| Its target       | the `b`                                                            | `0x78670`         | `0x7b670`         | `0x7b930`         |
| Its slot         | the `adrp`+`add`                                                   | `0x1ed990`        | `0x1f1a10`        | `0x1f1a10`        |
| Cache helpers    | `add x1,x1,x0; mrs x8,ctr_el0` (exactly two)                       | `0x80244 0x80280` | `0x83244 0x83280` | `0x83244 0x83280` |
| AS accessor      | `cbz; ldr [x0,#8]; cbz; ldr [x0,#8]; cbz; ldr [x0,#0x1f8]; ret`    | `0x6a290`         | `0x6d290`         | `0x6d290`         |

A module counts as a plugin by its layout name (`plugin<N>`) as well as by its `plugin` flag: the lift workers open modules without the flag, and the first lift builds the exe the service run uses. ZGW counts only if all three kinds match exactly. 1.0.7's `subsdk1`, `main.npdm` and `.ips` are byte-identical to
1.0.5's; 1.0.8's `subsdk1` is a new build (different build id, trampoline moved by `0x2c0`), which a build-id table
would have missed.

Edits to `gen.py`: the import; the trampoline replacement at the top of `function()`; the AS accessor `enter` injection.
Plus one that applies only to 0.5.1: the `unpatched_copy` change that stops an original-trampoline copy from
re-entering code overlays (0.5.2 rewrote that function with its own `orig_copy`, so the edit is skipped there).

## Still version-specific (game, not ZGW)

Native-flat handling is enabled for game 1.2.1 and 1.4.3 (`rt_game_version` 121 or 143). Cache sync and the AS accessor
adapter (with its vtable offset) are 1.4.3 only. The ProgramId is the same on both.

The lifter emits `rt_cache_sync` for every game version; on anything but 1.4.3 `rt_plugin_cache_sync` stays NULL, so the
call does nothing. `check` and `install` print a warning when `totk-install.json` names another game version (for
example 1.1.0, which is untested and has native-flat handling off); the install carries on.

## When it will need work

- A ZGW release that changes the trampoline/cache/AS code shape: the build log prints `zgw_anchors: partial match`.
- A recomp release that rewrites any anchored lines: the install stops and names the edit.
- A new SVC in the plugin's callbacks: see the `native-flat plugin callback uses svc` log line.

## `.tkcl` merging (`src/tkcl_plan.py`, `src/tkcl_merge.py`)

A `.tkcl` is a TKMM changelog applied on top of the game's own files, so it cannot be unzipped into a `romfs`. `totk_tkmerge` (`bin/`)
runs it against the recomp's RomFS.

| Step    | What                                                                                                                                                                                                                                                                                                                                                                                 |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Find    | `mods/*.tkcl` (or `--tkcl`). `totk_tkmerge inspect` classifies each archive's subsdk; the one holding ZGW is merged. Other archives are listed and left alone unless named with `--tkcl`.                                                                                                                                                                                            |
| Merge   | `totk_tkmerge merge --romfs <game> --out build-cache/zgw-tkcl-merge --mod <name>=<file>`: `romfs/` plus `extracted/<name>/{exefs,cheats}`. ZGW's archive is first (highest priority), which is also the archive that carries TkSharp's default code patch (the 512 shop-parameter limit, written into `<build id>.ips`). UltraCam and WiiXLaunch plugins are left out by the helper. |
| Install | `exefs` and `cheats` move up beside `romfs/`; the folder is swapped in as `mods/<archive name>` only after the merge finished. The previous merge of the same archive (or of an archive that is gone) is deleted; a folder this adapter did not make is never overwritten. A `.zgw-tkcl.json` stamp (archive, helper, game build) makes an unchanged merge a no-op.                  |
| After   | An ordinary flat mod: `convert_mod` finds no `RomfsLiteEX` and only writes `native-flat.flag`; the build-kit patches, `totk.ini` and rebuild are unchanged. `restore` deletes the merged folder (the `.tkcl` is never touched).                                                                                                                                                      |

Limits: other archives' ExeFS (plugins, code patches) is not installed, only their cheats.

## Source layout

| File in `src/`                  | What it does                                                                                                     |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `zgw_adapter.py`                | Entry point: reads the command line and runs a command                                                           |
| `commands/`                     | `install.py`, `check.py`, `restore.py`, `diagnose.py`, and `developer.py` (`scan`, `selftest`)                   |
| `kit_patches/`                  | The edits to the build kit: `exefs_plugins.py`, `generator.py` (`gen.py`), `cpu_and_lifter.py`, `plugin_init.py` |
| `patch_engine.py`               | Applies those edits, all or nothing                                                                              |
| `mod_discovery.py`              | Finds the mod folder that holds ZGW                                                                              |
| `zgw_anchors.py`                | Finds ZGW's code by instruction signature; also copied into the build kit, so it stays self-contained            |
| `nso_reader.py`                 | Fallback NSO reader for use outside a build kit                                                                  |
| `mod_convert.py`                | Makes the mod folder flat and updates `totk.ini`                                                                 |
| `tkcl_plan.py`, `tkcl_merge.py` | Decide whether to merge a `.tkcl`, then merge it                                                                 |
| `install_backup.py`             | Backup folder and journal used by `restore`                                                                      |
| `game_folder.py`, `config.py`   | Shared helpers, names and paths                                                                                  |
