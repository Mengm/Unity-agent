# Windows x64 build procedure

## Inventory

Collect these inputs when present:

- Player directory: `Game.exe`, `UnityPlayer.dll`, `GameAssembly.dll`, `baselib.dll`.
- Generated tree: `BackUpThisFolder_ButDontShipItWithYourGame/il2cppOutput`.
- Original `GameAssembly.pdb` and `BuildPlayer*.log`.
- Candidate UnityBuild: `WindowsEditor/Data/il2cpp/build/deploy/il2cpp.exe` or a source build's `WindowsEditor/x64/Release/Data/...`, plus `WindowsStandaloneSupport/Variations/<variation>`.

Search the build log for `il2cpp.exe @`, `WinPlayerBuildProgram`, `DevelopmentBuild`, `GameAssembly.dll`, and `baselib`. A Development Player can still compile GameAssembly with native `Release`; recover the recorded configuration rather than deriving it from the player label.

Record, but do not gate on, package and candidate `UnityPlayer.dll` product versions and SHA-256 hashes. Also record the original GameAssembly linker version with `dumpbin /headers` when available.

## Safe edit surface

Suitable changes alter control flow, constants, or calls within an existing generated method and reference only symbols already present in generated headers/metadata. Rendering fixes commonly bind an existing RDG resource on the same command buffer as its consuming draw.

Switch to the normal C# build if the change needs new managed metadata, generic sharing, type layout, serialization layout, or registration tables.

## Compile-only build

Use `il2cpp.exe --compile-cpp` against the edited generated tree. Reconstruct flags from the original log and response file when possible. Representative shape:

```powershell
& <UnityBuild>/WindowsEditor/Data/il2cpp/build/deploy/il2cpp.exe `
  --compile-cpp `
  --platform=WindowsDesktop `
  --architecture=x64 `
  --configuration=<native-configuration> `
  --generatedcppdir=<backup>/il2cppOutput `
  --outputpath=<staging>/GameAssembly.dll `
  --cachedirectory=<staging>/cache `
  --baselib-directory=<UnityBuild>/WindowsStandaloneSupport/Variations/<variation> `
  --avoid-dynamic-library-copy `
  --dont-deploy-baselib
```

Preserve original null/bounds checks, debugger/profiler settings, additional C++ sources, and compiler options where evidence exists. The command above is a template, not a claim that every build uses those flags.

If Visual Studio discovery selects an installed directory without `cl.exe`, first try environment/toolchain configuration. If the IL2CPP driver ignores it, a staging-only Bee graph may be cloned and mechanically redirected to a complete installed MSVC toolset. Preserve the original graph, validate every old path was replaced, and mark the result experimental until runtime-tested. Do not modify protected Visual Studio installation files.

## Static checks

- `dumpbin /headers`: verify PE32+ x64 and record linker/section differences.
- `dumpbin /exports`: compare exported names and count.
- `dumpbin /imports` and `/dependents`: compare native dependency surfaces.
- Confirm the edited generated source compiled successfully and the final link node exited zero.
- Hash the original and staged DLL/PDB.

Size or section-layout differences require explanation but are not automatic failures.

## Runtime checks

Test in a recoverable player copy or keep a verified original DLL beside the replacement. Exercise the exact defect trigger, then observe long enough to cover scene entry, shader warmup, network startup, and steady-state rendering.

Capture process exit, `Responding`, log timestamps, private/working-set memory, Windows Application Error/Hang events, and D3D/GPU messages. For a hang, take a non-invasive all-thread stack with the staged PDB. Compare the same trigger using the original DLL before assigning causality.
