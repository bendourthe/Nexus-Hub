# Distribution Handbook Claim Review for v4.15.23

Reviewed 2026-12-06 for the usage guard change on `fix/usage-retire-stale-hold`. The v4.15.22 review remains the evidence for the installer version markers.

- `catalog/hooks/usage-guard.py` now retires an unanswered usage question once a fresh reading shows every questioned window below the clear line, and `nexus-hub usage status` applies the same rule.
- The handbook fingerprints the guard as a distributed input but makes no claim about its decision behavior. Where the guard is installed, how it is copied and which platforms receive it are unchanged.
- The rendered handbook digest is unchanged and remains the basis for the existing build and browser checks.
