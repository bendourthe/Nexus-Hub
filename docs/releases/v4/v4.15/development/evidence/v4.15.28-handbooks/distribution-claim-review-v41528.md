# Distribution Handbook Claim Review for v4.15.28

Reviewed 2026-12-12 for `fix/v41528-approval-friction`. The v4.15.27 review remains the evidence for the installer version markers.

- `scripts/installer.sh` and `scripts/installer.ps1` now copy `scripts/git_guard_grant.py` by name, beside the completion gate. The handbook names `nexus_process.py` as a distributed helper and makes no claim about the full list of copied scripts, so no statement changes.
- `scripts/installer.sh` prints its status lines with `printf` instead of `echo -e`, so a Windows path is shown literally. The handbook makes no claim about installer message formatting.
- `catalog/hooks/usage-guard.py` now keeps usage answers in the platform's private state folder instead of the home folder, and moves a legacy answer once. The handbook's usage-recovery claim ("verify one genuine answer persists and subsequent Stop events stay quiet") is unchanged and still holds.
- Install routes, platform shapes, ownership and verification claims are unchanged. The rendered handbook digest is unchanged and remains the basis for the existing build and browser checks.
