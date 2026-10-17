# Issue tracker: External Local Markdown

Tracker root: `<absolute-external-tracker-root>`.

Issues and specs live below the tracker root, outside the Git repository.

## Conventions

- One feature per directory: `<tracker-root>/<feature-slug>/`
- Spec: `<tracker-root>/<feature-slug>/spec.md`
- Tickets: `<tracker-root>/<feature-slug>/issues/<NN>-<slug>.md`, one file per ticket, numbered from `01`
- Triage state: a `Status:` line near the top of each issue file
- Comments: append under `## Comments`

## Publishing and fetching

Publish new files below `<tracker-root>/<feature-slug>/`. Fetch the exact referenced file. Never resolve a relative tracker path against the repository.

## Wayfinding operations

- **Map**: `<tracker-root>/<effort>/map.md`
- **Child ticket**: `<tracker-root>/<effort>/issues/NN-<slug>.md`
- **Blocking**: `Blocked by: NN, NN`
- **Frontier**: first numbered open, unblocked, unclaimed ticket
- **Claim**: set `Status: claimed` before work
- **Resolve**: append `## Answer`, set `Status: resolved`, and add a summary link to the map
