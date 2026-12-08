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

| Edit                                                                                 | Why                                                                                                                                                                                                                       |
| ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| GetInfo 18 answered (`PROGRAM_ID`), table 18 -> 19, record loop                      | same query at run time                                                                                                                                                                                                    |
| `LookupSymbol` host override + `prepare_lookup_symbols`                              | answers the import from the loaded modules and the host function table                                                                                                                                                    |
| Plugin callbacks outside the init: GetInfo 18 answered, first use of each SVC logged | the plugin's callbacks call it on game threads. The log line `native-flat plugin callback uses svc ...` shows new SVC use in a future release                                                                             |
| `flat_info` (reads `native-flat.flag`, caches per plugin label)                      | replaces the hardcoded `"ZGW - Tears of Ecstasy"` label and path; TKMM's folder is called `TKMM`                                                                                                                          |
| `zgw_native_files` after each init                                                   | takes back the SDK file hooks RomFsLiteEx installs (sdk offsets `0xaabb0 0xab0a0 0xab3b0 0xefb60`; overridable by an `sdk_restore` line in the flag file) so the host's RomFS overlay serves the flat files               |
| `rt_plugin_cache_sync`                                                               | publishes alias writes when the plugin's cache helpers run. The old page-offset filter (`0x69000`/`0x6c000`, `main+0xcf9000`) is gone: it flushes any live one-page alias of the plugin or `main` that overlaps the range |
| `rt_zgw_as_owner`                                                                    | 1.4.3's AS callback gets the component, whose owner is at `+0x18` (vtable `main+0x3678648`, a game constant)                                                                                                              |
| `traced[]` 64 -> 512                                                                 | more hook entries than 64                                                                                                                                                                                                 |

Dropped from the old adapter: `TOTK_ZGW_BOOTSTRAP_TRACE`, `TOTK_ZGW_REF_TRACE` and `zgw_boot_probe` (diagnostics with
offsets hardcoded to one build).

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

Edits to `gen.py`: the import; the trampoline replacement at the top of `function()`; the two `enter` injections.
Plus one that applies only to 0.5.1: the `unpatched_copy` change that stops an original-trampoline copy from
re-entering code overlays (0.5.2 rewrote that function with its own `orig_copy`, so the edit is skipped there).

## Still version-specific (game 1.4.3, not ZGW)

`rt_game_version == 143`, the AS vtable offset, the default four SDK offsets, the ProgramId. These are properties of
the game build and the SDK module, shared by every ZGW release so far.

## When it will need work

- A ZGW release that changes the trampoline/cache/AS code shape: the build log prints `zgw_anchors: partial match`.
- A ZGW release that hooks another SDK function through RomFsLiteEx: the validator refuses it as a write outside `main`
  (put the offset in an `sdk_restore` line in the flag file).
- A recomp release that rewrites any anchored lines: the install stops and names the edit.
- A new SVC in the plugin's callbacks: see the `native-flat plugin callback uses svc` log line.
