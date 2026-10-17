---
name: il2cpp-gameassembly-hotfix
description: Patch existing Unity IL2CPP-generated C/C++ and rebuild a Windows x64 GameAssembly.dll from BackUpThisFolder_ButDontShipItWithYourGame. Use for package-only emergency fixes and diagnostics; use the normal C# build when the change requires new IL2CPP metadata.
---

# IL2CPP GameAssembly Hotfix

Produce a staged `GameAssembly.dll` by editing C/C++ already generated for a Unity IL2CPP player, without rebuilding the Unity project.

## Applicability

Use this workflow when:

- The target is a Windows x64 IL2CPP standalone player.
- The package includes `BackUpThisFolder_ButDontShipItWithYourGame/il2cppOutput` from the target build.
- The requested behavior can be implemented inside existing generated functions using types, methods, metadata entries, and generic instantiations that IL2CPP already emitted.
- The user needs a local diagnostic DLL or an emergency package hotfix faster than the authoritative C# pipeline can produce one.

Unity revision, IL2CPP runtime, and MSVC differences are not blockers. Inspect and record them before compiling. A build made with mismatched components is experimental until it passes the target runtime scenario and soak checks.

## Hard boundaries

- Adding or removing managed fields, methods, types, generic instantiations, metadata tokens, P/Invokes, marshaling layouts, static-constructor contracts, or serialized layouts requires normal IL2CPP conversion and is outside this workflow.
- Missing generated C/C++ is a blocker. Recover it from the matching `BackUpThisFolder_ButDontShipItWithYourGame` archive or rebuild the project.
- Android, iOS, consoles, UWP, and non-x64 players require platform-specific build/link steps and are outside this skill.
- Binary code-cave injection into an existing DLL is a separate workflow.
- Signed or integrity-protected clients may reject a rebuilt DLL. Do not treat successful linking as authorization to bypass those controls.
- Keep the original DLL recoverable. Build into staging and do not overwrite the package unless the user explicitly asks.

## Workflow

1. Resolve supplied paths literally; chat formatting may display underscores as backslashes. Hash the original `GameAssembly.dll` and `UnityPlayer.dll`, inventory generated C++, PDBs, build logs, and available UnityBuilds.
2. Run [scripts/inspect_environment.ps1](scripts/inspect_environment.ps1) when a UnityBuild is available. Its comparison is diagnostic, not a gate.
3. Read [references/windows-x64-build.md](references/windows-x64-build.md). Recover the original native configuration, player variation, BaseLib path, compiler options, and IL2CPP flags from `BuildPlayer` logs or retained response files where possible.
4. Establish evidence for the requested defect, then map the managed method to its generated symbol and `.cpp` file. Prefer a minimal edit inside one existing function.
5. Patch generated C/C++ with `apply_patch`. Preserve generated layouts, registrations, declarations, calling conventions, and signatures. Do not rerun IL2CPP conversion after the edit because conversion overwrites generated code.
6. Compile the existing generated tree with an available IL2CPP compile toolchain. Put the DLL, PDB, cache, graph, and logs in a new staging directory. If tool discovery selects a missing compiler, repair only the staging build graph or use another installed toolset; preserve the generated graph used for audit.
7. Compare staged and original DLLs: x64 PE, exports, imports/dependencies, linker/configuration, file sections, and hashes. Explain material differences; do not equate matching exports with full runtime compatibility.
8. Runtime-test the exact trigger. Monitor exit, window responsiveness, logs, Windows Error Reporting, memory growth, and GPU/device errors. A launch that only reaches the first frame is not enough.
9. Hand off the staged DLL with its risk level:
   - `replacement-grade`: exact defect path passes and no new hang/crash appears during the agreed soak.
   - `experimental`: compile/static checks pass but toolchain differs or runtime validation is incomplete.
   - `rejected`: crash, hang, runaway memory, new device errors, or the original symptom remains.

## Failure handling

If the rebuilt DLL crashes or hangs, restore the original DLL first. Build a differential loop using the same trigger with original versus rebuilt DLL, then capture a dump or non-invasive all-thread stack. Rank generated-code logic, Unity/IL2CPP runtime drift, compiler drift, BaseLib/player-variation drift, and unrelated application behavior from the evidence; do not select one solely from version strings.

## Completion criteria

Finish only after producing a staged DLL and PDB, reporting hashes and exact build inputs, completing static comparison, assigning the correct risk level, and preserving a clear path back to the original package DLL. Claim the defect fixed only after the target runtime scenario passes.
