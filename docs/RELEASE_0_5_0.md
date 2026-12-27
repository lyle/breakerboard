# v0.5.0 release checklist — do not publish before review

This is a feature branch for the physical-breaker and persistent-area upgrade.
The existing automated release workflow owns the product version numbers.
Do not merge to main until the maintainer explicitly approves the release:
a normal main merge can trigger an automatic patch release.

## Changes

- Lyle Troxell (@lyle), PR #10 and issue #11: original persistent area IDs,
  migration and frontend-cache work, and physical breaker design proposal.
  Keep the original PR commits by merging this branch **without squashing**.
- Schema v3 hardware model, lossless v1/v2 migration, private rollback copy.
- Standard, tandem and quad handles, hardware part numbers/notes, optional
  realistic appearance, explicit conversion and tied-circuit consolidation.
- Regression tests: locale-area links, in-session rename, stale edits, verified
  circuit preservation, restart before save, photo backup, size parity, overlap,
  IDs, available handle assignment, hardware metadata, tied pair conversion.

## Release gate

1. Wait for all Checks jobs: unit/ZIP, browser, runtime HA 2025.4.4 and
   2026.12.0, hassfest, HACS.
2. Review a disposable Home Assistant migration from an exported or synthetic
   v1/v2 directory. Verify restore, labels, fixtures, devices/entities, photos
   and monitors before using real household data.
3. Get maintainer approval. Merge with a merge-commit message containing
   `[skip release]` so the automatic patch workflow does not publish v0.4.4.
4. After main Checks pass, run **Auto release → Run workflow → minor** to
   produce v0.5.0, verify the installed ZIP and release notes, and confirm the
   HACS update. The version bump script synchronizes all frontend cache keys.
5. Never treat recorded circuit assignments as electrical safety verification.
