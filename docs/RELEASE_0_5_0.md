# v0.5.0 beta and stable release checklist

The beta is an opt-in GitHub prerelease; ordinary HACS installations stay on
the last stable release. Do not promote the beta to stable without an explicit
maintainer decision after the installation gates below.

## Changes

- Lyle Troxell (@lyle), PR #10 and issue #11: original persistent area IDs,
  migration and frontend-cache work, and physical breaker design proposal.
  Preserve his original commits by merging **without squashing**.
- Schema v3 hardware model, lossless v1/v2 migration, private rollback copy.
- Standard, tandem and quad handles, hardware part numbers/notes, optional
  realistic appearance, explicit conversion and tied-circuit consolidation.
- Regression tests: locale-area links, in-session rename, stale edits, verified
  circuit preservation, restart before save, photo backup, size parity, overlap,
  IDs, available handle assignment, hardware metadata, tied pair conversion.

## Beta gate

1. Prepare the exact version with `scripts/bump_version.py 0.5.0-beta.1`, including
   contributor credit and backup instructions in the changelog. For a later beta,
   use the next explicit beta number.
2. Checks must pass: unit/ZIP, browser, runtime HA 2025.4.4 and 2026.12.0,
   hassfest, HACS. Merge only with maintainer approval, preserving commits,
   and include `[publish beta] [skip release]` on the merge commit.
3. All Checks must pass again on main. Auto release tags the tested SHA, publishes
   a prerelease and attaches the exact-version install ZIP. Confirm GitHub's
   latest stable release remains unchanged and the beta is opt-in.
4. Ask beta testers to export the directory (including photos) and take a
   Home Assistant backup before upgrading. New schema 3 data is not readable by
   v0.4.x; downgrade using the pre-upgrade backup, not a v3 export.

## Stable gate

- [ ] Run the release ZIP upgrade rehearsal on disposable Home Assistant
  2025.4.4 and 2026.12.0 configurations. The real v0.4.3 and v0.5.0-beta.1
  packages and candidate ZIP are installed in independent processes; the lab
  tests the real stored directory, upgrade, restart and rollback.
- [ ] Confirm real-installation HACS update behavior when a household can test;
  explicitly disclose if the release gate uses isolated HA rather than live
  household data.
- [ ] Verify automatic v1/v2 migration, rollback copy, restart, and export/restore.
- [ ] Compare panel/circuit/fixture counts, IDs and labels with the prior backup.
- [ ] Check persistent area renames, missing HA areas, numbered and duplicated fixtures,
  device/entity links, photos, power/energy readings and verification.
- [ ] Exercise standard, tandem, quad, tied handles, hardware notes, realistic
  and compact display, conversion, edits, search, printing and mobile UI.
- [ ] Verify HACS update behavior and browser cache refresh after upgrading.
- [ ] Resolve beta regressions, verify all automated checks, and get explicit
  maintainer approval. Prepare `0.5.0` with the bump script's `stable` option
  and carry the release summary and contributor credit forward into its notes.
  Merge the tested version with `[publish stable] [skip release]` and wait for
  main Checks to pass before the stable release is published.

Never treat recorded breaker assignments as electrical safety verification.
