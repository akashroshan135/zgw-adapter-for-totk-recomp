# Third-party notices

This repository includes or uses software from third-party projects. Their respective copyrights and licence terms remain with their original authors and contributors.

## totk_tkmerge — TotK Recomp SLOPPY ADDITIONS

- **Project:** https://github.com/EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS
- **Source directory:** `tools/tkmerge`
- **Source files:** `Program.cs`, `RecompTkRom.cs`, `TkclArchiveSource.cs`, `ProgressModWriter.cs`, `PluginClassifier.cs`, `totk_tkmerge.csproj`, `rd.xml`, and `app.manifest`.
- **Licence:** MIT
- **Fork commit:** `2dbd12b1aa5688162807d4df3d1a6b5a67687149`

The `totk_tkmerge.exe` executable is compiled from this project's helper source using .NET NativeAOT.

The executable also incorporates AGPL-3.0-or-later libraries, so it is distributed as a whole under the AGPL-3.0-or-later (see `bin/THIRD_PARTY_NOTICES.md`).

Corresponding source code for the executable, matching the exact build, is available here: [tools/tkmerge at commit 2dbd12b](https://github.com/EmperorRK/totk-pc-recomp-SLOPPY-ADDITIONS/tree/2dbd12b1aa5688162807d4df3d1a6b5a67687149/tools/tkmerge)

## TkSharp

- **Project:** https://github.com/TKMM-Team/TkSharp
- **Licence:** MIT
- **Commit:** `7e90148826d293cd79d92bdcc8decb7beb078cb7`

TkSharp provides the underlying merge engine, resource processing, and related functionality used by `totk_tkmerge.exe`.

The following projects are incorporated:

- `TkSharp.Core`
- `TkSharp.Merging`
- `TkSharp.Data.Embedded`
- `TkSharp`

The corresponding source is available at: [TkSharp at commit 7e90148](https://github.com/TKMM-Team/TkSharp/tree/7e90148826d293cd79d92bdcc8decb7beb078cb7)

## totk_tkmerge third-party dependencies

The compiled executable incorporates additional third-party libraries, including MIT- and AGPL-licensed software.

Their individual copyright notices, licence information, and applicable licence texts are provided separately in:

[`bin/THIRD_PARTY_NOTICES.md`](bin/THIRD_PARTY_NOTICES.md)

That file is part of the executable distribution and should be retained alongside `totk_tkmerge.exe`.

## .NET

The executable is built using .NET 10 NativeAOT.

- **Project:** https://github.com/dotnet/runtime
- **Licence:** MIT
- **Copyright:** .NET Foundation and Contributors.

Additional .NET runtime third-party notices are available from the .NET runtime distribution.

## Other projects

Any other third-party projects used by this repository retain their respective original licences and copyrights. See their original repositories for applicable terms.

---

This repository does not claim ownership of third-party software incorporated into its tools or dependencies.
