# Distribution Handbook Claim Review for v4.15.21

Reviewed December 4, 2026. The changed mapped inputs are the integration runner and both installers. Read its project discovery, contract filtering and verify output together with the handbook source and rendered verification composition.

- A project can be detected from a Git worktree marker on an ancestor or from a workspace file. Outside a project, verify skips project-scoped entries and prints a single explanatory line. Global checks continue to run and reachable project gaps still report NEEDS-ACTION. Both installers pass the explicitly requested integrations to verify. A standalone verify without a selection still checks all detected platforms.
- The handbook directs readers to inspect reported file actions, installed bytes and host behavior. This guidance still applies. The handbook does not prescribe a home-folder project check, assert that every consumer shares a project root, or enumerate the new explanatory line.
- Adapter file ownership, shared Claude instructions and install paths keep their documented behavior. The mapped handbook content, build recipe, and rendered output bytes retain their prior digests.
