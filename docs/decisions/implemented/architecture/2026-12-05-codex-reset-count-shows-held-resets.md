# Decision: The Codex monitor shows held resets and separates zero from unknown

Status: implemented - amends the reset mapping in `docs/archives/v4/v4.13/development/v4.13.7-decisions.md` ("Usage-limit resets"), which preferred `applicable_available_count`

## Problem

On 2026-12-05 the ChatGPT usage page showed the owner two available full resets while the Codex usage monitor said "No reset available" and disabled its Open reset page button. The v4.13.7 mapping showed `applicable_available_count` whenever that key was present, on the assumption that it was a stricter version of the same count. That assumption came from one capture in which the account was at 100% and both counts were 1. A read-only request to `wham/usage` on 2026-12-05, after the owner used one reset, served `available_count: 1` and `applicable_available_count: 0` with weekly usage at 11% and `limit_reached: false`. The applicable count therefore describes whether a held reset is usable right now, not how many the account holds. A missing reset field also produced no row at all, so a user could not tell "none" from "not reported".

## Decision

- **Show the held count.** The row shows `available_count`. When `applicable_available_count` is 0 and resets are held, the row adds "ChatGPT marks none as usable right now."
- **Separate zero from unknown.** A served zero reads "No reset available". A missing or malformed field reads "Reset availability unknown. Check the ChatGPT usage page." A malformed value in either key is treated as unknown and logged once; a count is never guessed. When only one key is served it stands for both.
- **Keep the page reachable.** The Open reset page button is enabled in every state, and the panel's message handler opens the page for every state. It opens `https://chatgpt.com/settings/usage?tab=overview` only. The monitor never applies a reset.

## Alternatives considered

- **Keep preferring the applicable count.** Rejected: it produced the reported false "No reset available" while a reset was held and usable from ChatGPT's page.
- **Show the larger of the two counts.** Rejected: it hides the distinction the vendor serves, and the larger count is always the held count in every observed response anyway.
- **Hide the row when the field is absent.** Rejected: absence then reads the same as zero to a user glancing at the panel, and it removed the only link to the reset page.
- **Disable the button at zero.** Rejected: the user may still want to confirm on ChatGPT's page, and the zero may be momentarily out of date.

## Consequences

- The meaning of `applicable_available_count` is inferred from two responses, both read with the owner's authorization. If a later response contradicts it, the row text is the only thing to change; the held count stays the headline figure.
- The status bar and hover do not show reset counts, so they are unaffected.
