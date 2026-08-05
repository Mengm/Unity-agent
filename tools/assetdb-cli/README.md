# assetdb-cli

Standalone Unity AssetDatabase snapshot CLI. It does not start Unity Editor.

```powershell
$ASSETDB = "G:\workflow\Unity-agent\tools\assetdb-cli\assetdb.cmd"

& $ASSETDB --json index  <project>
& $ASSETDB --json search <project> "rock" --type mat --folder Assets
& $ASSETDB --json doctor <project>
& $ASSETDB --json refs   <project> "Assets/Path/Asset.prefab"
& $ASSETDB --json resolve <project> "Assets/Path/Model.fbx"
& $ASSETDB --json inspect <project> "Assets/Path/Model.fbx"
```

`resolve`, binary `refs`, and `inspect` need the LMDB dumper:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  G:\workflow\Unity-agent\tools\assetdb-cli\bin\build-lmdb-dump.ps1 `
  -UnitySourceRoot G:\agents-source
```

Core lookup chain:

```text
.meta guid
  -> nibble-swap per byte
  -> Library/ArtifactDB CurrentRevisions current artifactID
  -> ArtifactIDToArtifactMetaInfo producedFiles[].contentHash
  -> Library/Artifacts/<contentHash[0:2]>/<contentHash>
```

For Agent usage, prefer `--json` and consume `ok`, `error.code`, and command-specific result fields.
