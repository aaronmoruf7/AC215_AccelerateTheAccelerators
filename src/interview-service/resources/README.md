# Versioned application resources

These files ship with the interview-service code and are required inputs to its
Docker build and default local demo:

- `corpus/sources.yaml`: public URLs, source identities, collection/selection
  configuration and interpretation limits. It contains no downloaded articles.
- `corpus/cards/*.yaml`: project-authored interview guidance, labeled as derived
  development material with source references. These are not applicant records
  or an institution's private rubric.

Edit these resources in the same branch as the code that uses them. Git retains
their versions, and source exports include them. A clean checkout needs no manual
ZIP transfer or files copied into `data/` to supply these two build inputs.

Downloaded originals, normalized documents, model caches, frozen corpus snapshots,
release manifests and interview databases remain in ignored `data/` or an external
approved location. Do not put them here. Source collection still requires network
access; reproducing an existing frozen corpus still requires its matching external
manifest and snapshot tree. Resource inclusion alone does not verify Docker or
live Gemini execution.

The default resource loaders prefer this tracked directory to stale copies in
the checkout's `data/`. Explicit inventory/card arguments and inputs in a separate
custom data directory remain supported. Older asset roots without `resources/`
can still use their legacy `data/sources.yaml` and `data/cards/` layout. Frozen
release contents and their hashes are unaffected by this source layout change.
