# Distribution Handbook Claim Review for v4.15.21

Reviewed December 4, 2026. The changed mapped inputs are the integration runner and both installers. Read its project discovery, contract filtering and verify output together with the handbook source and rendered verification composition.

- A project can be detected from a Git worktree marker on an ancestor or from a workspace file. Outside a project, verify skips project-scoped entries and prints a single explanatory line. Global checks continue to run and reachable project gaps still report NEEDS-ACTION. Both installers pass the explicitly requested integrations to verify. A standalone verify without a selection still checks all detected platforms.
- The handbook directs readers to inspect reported file actions, installed bytes and host behavior. This guidance still applies. The handbook does not prescribe a home-folder project check, assert that every consumer shares a project root, or enumerate the new explanatory line.
- Adapter file ownership, shared Claude instructions and install paths keep their documented behavior. The mapped handbook content, build recipe, and rendered output bytes retain their prior digests.

- This merge retains the v4.15.20 version markers in both installers. The reviewed version-only input change remains applicable alongside the platform selection review above. [v4.15.20 version review](../v4.15.20-handbooks/distribution-claim-review-v41520-version.md)
