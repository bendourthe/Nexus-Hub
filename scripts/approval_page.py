#!/usr/bin/env python3
"""Render the plain-language approval page, its chat summary and its one-line box question.

Installed at ~/.nexus-hub/scripts/approval_page.py beside approval_binding.py,
which imports it for the paste-line templates, and run_plan.py, which imports it
for the headless goal line. The page layout is documented in
catalog/skills/workflow/implement-phase/references/approval-page.md; the rule it
serves is the completion contract's "Approval origin" section.

    paste_set   the legacy line(s) of a round and every whole message that
                records the approval, chosen per platform from GOAL_CAPTURE;
                they stay accepted and are printed only by `--code-line`
    goal_line   the fixed-template /goal line (with or without the approval code)
    goal_text   the same goal as a plain sentence, for a platform with no goal command
    render_page the page text, built ONLY from the JSON `record render --json`
                prints, so the page and the bound data can never disagree:
                a summary, a one-line choice, then every detail collapsed
    summary_block  the part of that page above the details, which the agent
                prints whole in a chat message that asks nothing else
    question_data  the one-line box question, the summary, and how the round
                is answered (a typed word, or a click where one is verifiable)

Every paste line is built from a fixed template plus a validated version token,
a validated base32 code, and (for an answer) a blocker index. No plan title, plan
text, gap text, path, script name, or round nonce ever reaches a paste line.
Plan titles, plan goals, and gap titles appear only as quoted, escaped data in the
details list that follows the paste line. A field that fails validation renders
nothing: PageError is raised and the caller reports it.

    python approval_page.py render <file|->     print the page for that JSON
    python approval_page.py goal-line vX.Y[.Z]  print the goal line without a code
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass

SCOPE_RE = re.compile(r"^v\d+\.\d+(?:\.\d+)?\Z", re.ASCII)
MINOR_RE = re.compile(r"^v\d+\.\d+\Z", re.ASCII)
CODE_RE = re.compile(r"^[A-Z2-7]{8}\Z", re.ASCII)
GAP_ID_RE = re.compile(r"^v\d+\.\d+(?:\.\d+)?#[A-Z]{2,4}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\Z", re.ASCII)
VENDOR_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}\Z", re.ASCII)
AUTHORITY_BRIDGE_PROTOCOL = 1
PLAN_AMENDMENT_PROTOCOL = 1
REBIND_PROTOCOL = 1
ACTIONS = ("create", "answer", "pause", "resume", "retire", "add-class", "supplement-scope", "permit-manifest", "permit-outputs", "correct-ci-read", "amend-minor", "permit-member-execution-paths", "permit-member-paths", "correct-read", "withdraw-implementation", "defer-t027-unmeasured", "reconcile-member-checkpoint", "supplement-v415-authority", "amend-plan", "resolve-legacy-blocker", "add-plan-class", "name-gaps", "rebind")
# Actions whose box question carries the whole bound page as its action scope.
SCOPED_ACTIONS = ("amend-plan", "add-plan-class", "name-gaps", "rebind", "resolve-legacy-blocker", "supplement-scope", "permit-manifest", "permit-outputs", "correct-ci-read", "amend-minor", "permit-member-execution-paths", "permit-member-paths", "correct-read", "withdraw-implementation", "defer-t027-unmeasured", "reconcile-member-checkpoint", "supplement-v415-authority")
MAX_PASTE = 300
# The goal names every step of the run, so it needs more room than an approval line.
# Claude Code documents a 4,000-character /goal condition; no other platform in
# docs/policy/completion-levers.json documents a limit, so the cap stays well under it.
MAX_GOAL = 1000
DETAIL_MAX = 200
DETAIL_GAPS = 10
GOAL_CAPTURE_VALUES = ("verbatim", "not-captured", "no-goal", "unverified")

# Row -> (goal_capture value, the platform has a typed goal command). A copy of
# docs/policy/completion-levers.json, which is not installed; the drift test in
# tests/validators/test_approval_page.py fails when the two disagree. The second
# field is `native_goal.status == "VERIFIED"`, except copilot/vscode, whose goal
# lever is the Autopilot mode picker rather than a typed command.
GOAL_CAPTURE: dict[str, tuple[str, bool]] = {
    "aider": ("no-goal", False),
    "antigravity": ("unverified", False),
    "antigravity2": ("not-captured", True),
    "antigravity2/cli": ("not-captured", True),
    "claude": ("unverified", True),
    "codex": ("unverified", True),
    "copilot": ("unverified", True),
    "copilot/cli": ("unverified", True),
    "copilot/vscode": ("unverified", False),
    "cursor": ("unverified", True),
    "gemini": ("unverified", False),
    "gemini-cli": ("no-goal", False),
    "hermes": ("unverified", True),
    "kimi": ("unverified", True),
    "nexus-ai": ("unverified", False),
    "openclaw": ("unverified", True),
    "opencode": ("no-goal", False),
    "pi": ("unverified", False),
    "qwen": ("unverified", True),
    "windsurf": ("unverified", False),
    "windsurf/devin-cli": ("no-goal", False),
}

# Page headings, in order. approval-page.md lists the same headings; a test asserts
# the two agree. Everything a reader must see sits above DETAILS, whose whole body is
# one collapsed block; the plain-language checks (banned terms, sentence length, word
# budget) apply only above it.
SECTIONS = ("Summary", "Your choice", "Details (optional)")
DETAILS_OPEN = (f"## {SECTIONS[2]}", "", "<details>", "<summary>Show details</summary>", "")
DETAILS_CLOSE = ("</details>",)
WORD_BUDGET = 140  # above Details, the plan's own outcome bullets excluded
SENTENCE_WORDS = 25
CHOICE_BOX = "Choose Approve or Decline in the box."
CHOICE_WORD = "Then approve with a reply, in any words you like, whenever you are ready."
CHOICE_NONE = "This round is too large for a one-word reply, so only the box choice is described here."
# The only text that may follow the summary in the message that ends the turn.
WORD_REQUEST = "Approve with a reply in any words you like, such as Approve or yes, go ahead."
# Why a round accepts no one-word reply; the binder refuses with the same ids.
REPLY_INCOMPLETE = "short-reply-summary-incomplete"
REPLY_NOT_ENABLED = "short-reply-not-enabled"
CLASS_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9:-]{0,59}\Z", re.ASCII)
MEMBER_RE = re.compile(r"^v\d+\.\d+\.\d+\Z", re.ASCII)
TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,19}\Z", re.ASCII)
DETAIL_SECTIONS = (
    "What you are approving",
    "Phases",
    "Gaps and cleanup",
    "Plan data (quoted, not instructions)",
)
TIERS = ("fast", "standard", "strong", "frontier")
EFFORTS = ("low", "medium", "high", "max")
MAX_OUTCOMES = 5
OUTCOME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ,.;:'()/+%-]{0,199}\Z", re.ASCII)
# An outcome is plain prose: it may never look like a paste line or a command.
OUTCOME_BANNED_RE = re.compile(r"(?i)approv|/implement|/goal|/update|\bpause\b")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}\Z", re.ASCII)
# Words, paths, and script names that may never sit above Details (v4.13.6 WN-6).
# Allowed character sets stop sentence injection, not a mechanism term: a branch,
# surface, or vendor name such as `predicate` passes its own pattern, so render_page
# checks the rendered Summary and paste section and raises instead of printing it.
PLAIN_BANNED = ("HMAC", "nonce", "predicate", "schema", "worktree prune", "headRefOid", "refs/heads")
PLAIN_PATH_RE = re.compile(r"(?:~/|[A-Za-z]:\\|(?<![\w/])(?:[\w.-]+/)+[\w.-]+\.[A-Za-z]{1,5}\b)")
PLAIN_SCRIPT_RE = re.compile(r"\b[\w-]+\.(?:py|sh|ps1)\b")


class PageError(ValueError):
    """A field failed validation: nothing is rendered, and the caller reports why."""


@dataclass(frozen=True)
class PasteSet:
    """The line(s) the page shows, in paste order, and every whole message that approves.

    `approve` lists alternatives: a round is approved when ANY one of them was
    captured as a whole prompt. Each one carries the round's single-use code.
    """

    lines: tuple[str, ...]
    approve: tuple[str, ...]
    shape: str  # "goal" (one /goal line), "together" (two lines, one message), or "plain"
    native: bool = False  # line 2 is a /goal command the platform runs only at a message start


# --------------------------------------------------------------------------- lines


def _check(scope: str, code: str | None) -> None:
    if not isinstance(scope, str) or not SCOPE_RE.match(scope):
        raise PageError("scope must be a version token such as v1.2 or v1.2.3")
    if code is not None and (not isinstance(code, str) or not CODE_RE.match(code)):
        raise PageError("code must be 8 base32 characters")


def _fits(line: str, limit: int = MAX_PASTE) -> str:
    if len(line) >= limit:
        raise PageError(f"paste line is {len(line)} characters; the limit is {limit - 1}")
    return line


def plain_line(action: str, scope: str, code: str, blocker: int | None = None) -> str:
    """The plain approval line: the one template for every action."""
    if action not in ACTIONS:
        raise PageError(f"unknown approval action: {action}")
    _check(scope, code)
    if action == "supplement-v415-authority":
        if scope != "v4.15":
            raise PageError("the fixed authority supplement belongs only to v4.15")
        return _fits(f"Approve only the displayed v4.15 authority supplement (approval {code})")
    if action == "amend-plan":
        return _fits(f"Approve the displayed plan amendment for /implement {scope} (approval {code})")
    if action == "add-plan-class":
        return _fits(f"Approve the displayed closing approvals for /implement {scope} (approval {code})")
    if action == "name-gaps":
        return _fits(f"Approve naming the displayed gaps for carrying in /implement {scope} (approval {code})")
    if action == "rebind":
        return _fits(f"Approve the displayed run rebind for /implement {scope} (approval {code})")
    if action == "resolve-legacy-blocker":
        if not isinstance(blocker, int) or isinstance(blocker, bool) or blocker < 0:
            raise PageError("a legacy blocker resolution names a non-negative blocker index")
        return _fits(f"Confirm the displayed evidence closes blocker {blocker} in /implement {scope} (approval {code})")
    if action == "reconcile-member-checkpoint":
        if scope != "v4.15":
            raise PageError("checkpoint reconciliation belongs only to v4.15")
        import completion_minor as declaration_owner
        return _fits(f"Accept current {declaration_owner.T027_MEMBER} checkpoint and prospective T020 file (approval {code})")
    if action == "defer-t027-unmeasured":
        import completion_minor as declaration_owner
        if scope != "v4.15":
            raise PageError("the unmeasured T027 disposition belongs only to v4.15")
        return _fits(f"Defer only {declaration_owner.T027_MEMBER} T027 as unmeasured (approval {code})")
    if action == "create":
        return _fits(f"Approve /implement {scope} (approval {code})")
    if action == "answer":
        if not isinstance(blocker, int) or isinstance(blocker, bool) or blocker < 0:
            raise PageError("an answer names a non-negative blocker index")
        return _fits(f"Continue /implement {scope} past blocker {blocker} (approval {code})")
    if action == "amend-minor":
        if not MINOR_RE.match(scope):
            raise PageError("membership is amended only for a minor run")
        return _fits(f"Approve the displayed added plans in /implement {scope} (approval {code})")
    if action == "correct-ci-read":
        if scope != "v4.15":
            raise PageError("the reviewed read correction belongs only to minor v4.15")
        return _fits(f"Correct the one-file CI read reservation in /implement {scope} (approval {code})")
    if action == "correct-read":
        if not MINOR_RE.match(scope):
            raise PageError("a read reservation is corrected only for a minor run")
        return _fits(f"Correct the displayed one-file read reservation in /implement {scope} (approval {code})")
    if action == "withdraw-implementation":
        if not MINOR_RE.match(scope):
            raise PageError("implementation claims are withdrawn only for a minor run")
        return _fits(f"Withdraw the displayed member implementation claims in /implement {scope} (approval {code})")
    if action == "permit-member-execution-paths":
        if scope != "v4.15":
            raise PageError("typed execution permission belongs only to v4.15")
        return _fits(f"Permit the displayed member execution paths in /implement {scope} (approval {code})")
    if action == "permit-member-paths":
        if not MINOR_RE.match(scope):
            raise PageError("member write paths are permitted only for a minor run")
        return _fits(f"Permit the displayed member write paths in /implement {scope} (approval {code})")
    if action == "permit-outputs":
        if scope != "v4.15":
            raise PageError("the reviewed output permission belongs only to minor v4.15")
        return _fits(f"Permit the displayed publication outputs in /implement {scope} (approval {code})")
    if action == "permit-manifest":
        if not MINOR_RE.match(scope):
            raise PageError("the manifest duty is permitted only for a minor run")
        return _fits(f"Permit the publication manifest in /implement {scope} (approval {code})")
    if action == "supplement-scope":
        if not MINOR_RE.match(scope):
            raise PageError("historical scope is supplemented only for a minor run")
        return _fits(f"Approve exact historical scope in /implement {scope} (approval {code})")
    if action == "add-class":
        if not MINOR_RE.match(scope):
            raise PageError("a class is added only to a minor run")
        # The one class a running minor may gain (completion_minor.ADDABLE_CLASSES).
        return _fits(f"Archive each released plan early in /implement {scope} (approval {code})")
    return _fits(f"{action.capitalize()} /implement {scope} (approval {code})")


def _goal_body(scope: str, code: str | None) -> str:
    """The run's steps and its done condition: one fixed template, no plan text."""
    _check(scope, code)
    approval = f" (approval {code})" if code else ""
    if MINOR_RE.match(scope):
        done = f"starts with MINOR COMPLETE {scope}"
        steps = (
            f"1) implement every task in every phase of every {scope} plan; "
            "2) add or update the tests and CI/CD the work needs, and make both pass on the final tree; "
            "3) fix the open known gaps; "
            "4) run /update release for each plan; "
            "5) merge every pull request, then delete the merged branches, worktrees, and their local copies; "
            "6) move every gap still open to the next minor's known-gaps file; "
            f"7) archive the {scope} folder (where approved, each plan's own documents right after its release) "
            "and delete any folder left empty."
        )
    else:
        done = f"starts with PLAN COMPLETE followed by the {scope} plan file"
        steps = (
            "1) implement every task in every phase of the plan; "
            "2) add or update the tests and CI/CD the work needs, and make both pass on the final tree; "
            "3) fix the open known gaps; "
            "4) run /update release; "
            "5) merge every pull request, then delete the merged branches, worktrees, and their local copies; "
            "6) record every gap still open in the next version's known-gaps section; "
            "7) when this is the last plan in its version folder, archive that folder and delete any folder left empty."
        )
    return (
        f"Finish /implement {scope}{approval}. Do every step: {steps} "
        f"Done only when the completion check's first output line {done}; "
        "stop and report when it starts with BLOCKED or PAUSED."
    )


def goal_line(scope: str, code: str | None = None) -> str:
    """The native goal line. With a code it is also an approval line; without one
    (a runner-launched session, which is never captured) it only sets the goal.

    The condition names the completion check's verdict line (`MINOR COMPLETE vX.Y
    <head> <nonce>`, or `PLAN COMPLETE <plan file> <head> <nonce>`), never a string
    the agent could simply print, because the goal evaluator reads the transcript.
    The numbered steps restate what the run must do; the checker, not the goal,
    decides whether it is done.
    """
    return _fits("/goal " + _goal_body(scope, code), MAX_GOAL)


def goal_text(scope: str, code: str | None = None) -> str:
    """The same goal as a plain sentence, for a platform without a goal command."""
    return _fits("Goal: " + _goal_body(scope, code), MAX_GOAL)


def _together(first: str, second: str) -> tuple[str, str]:
    """Both orders of a two-line message; a capture compares whitespace-normalized text."""
    return f"{first}\n{second}", f"{second}\n{first}"


def platform_capture(platform: str | None) -> tuple[str, bool]:
    """(goal_capture, has a goal command); an unknown platform is `unverified`."""
    return GOAL_CAPTURE.get(platform or "", ("unverified", False))


def paste_set(
    action: str,
    scope: str,
    code: str,
    blocker: int | None = None,
    platform: str | None = None,
) -> PasteSet:
    """The exact paste line(s) for a round. Only a create round sets a goal.

    A create round always shows the goal, and one pasted message always approves,
    on every platform. Where the hook sees a typed /goal (`verbatim`) the /goal line
    alone is the paste. Everywhere else the page shows two lines to paste together
    as one ordinary message, which every hook captures: the approval line, then the
    /goal line (or the goal as a sentence, where there is no goal command). Pasting
    either line alone, or both together, also approves, so a user who sends them as
    two messages or as one is never refused. The /goal line alone is not accepted
    where the hook cannot see it (`not-captured`), because it can never arrive there.
    """
    plain = plain_line(action, scope, code, blocker)
    if action != "create":
        return PasteSet((plain,), (plain,), "plain")
    capture, has_goal = platform_capture(platform)
    if capture == "verbatim":
        goal = goal_line(scope, code)
        return PasteSet((goal,), (goal, plain, *_together(plain, goal)), "goal")
    second = goal_line(scope, code) if has_goal else goal_text(scope, code)
    accepted = (plain, *_together(plain, second))
    if capture != "not-captured":
        accepted += (second,)
    return PasteSet((plain, second), accepted, "together", native=has_goal)


# --------------------------------------------------------------------------- page

# Strict shapes for every bound value the page states in words. A value outside
# them renders nothing (PageError), so no approvals-file text reaches the page.
BRANCH_RE = re.compile(r"^(?!refs/)(?!-)(?!.*\.\.)(?!.*//)(?!.*\.lock$)[A-Za-z0-9][A-Za-z0-9._/-]{0,99}(?<![./])\Z", re.ASCII)
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}\Z", re.ASCII)
REMOTE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}\Z", re.ASCII)
SURFACE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}\Z", re.ASCII)
GAP_TYPES = ("NI", "DF", "BG", "MT", "WN", "QG")
MAX_BOUND_COUNT = 20


def quoted(value: object) -> str:
    """Untrusted text as one inert quoted token: JSON-escaped, capped, and with
    backticks and tildes escaped, so it can never open or close a code fence."""
    text = " ".join(str(value).split())
    if len(text) > DETAIL_MAX:
        text = text[: DETAIL_MAX - 3] + "..."
    return json.dumps(text, ensure_ascii=True).replace("`", "\\u0060").replace("~", "\\u007e")


def _joined(items: list[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _order(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.lstrip("v").split("."))


def _next_minor(scope: str) -> str:
    major, minor = scope.lstrip("v").split(".")[:2]
    return f"v{int(major)}.{int(minor) + 1}"


def _classes(page: dict) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for entry in page.get("classes") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("class"), str):
            raise PageError("an approval class is not a named object")
        found[entry["class"]] = entry
    return found


def _minor_token(token: str) -> str:
    """`vX.Y` for a version token of either length."""
    return "v" + ".".join(token.lstrip("v").split(".")[:2])


def _scope_token(page: dict) -> str:
    scope = page.get("scope") or {}
    token = scope.get("minor") if scope.get("kind") == "minor" else scope.get("version")
    if not isinstance(token, str) or not SCOPE_RE.match(token):
        raise PageError("the page scope is not a version token")
    return token


def _versions(page: dict) -> list[str]:
    found = []
    for release in page.get("releases") or []:
        version = str((release or {}).get("version", ""))
        if not SCOPE_RE.match(version):
            raise PageError("a release version is not a version token")
        found.append(version)
    if not found:
        raise PageError("the page lists no release")
    return found


def _branch(value: object) -> str:
    if not isinstance(value, str) or not BRANCH_RE.match(value):
        raise PageError("a branch name is not a plain ref name")
    return value


def _repo(page: dict) -> str:
    repo = page.get("repo")
    if not isinstance(repo, str) or not REPO_RE.match(repo):
        raise PageError("the repository is not owner/name")
    return repo


def _bound_count(entry: dict, default: int | None = None) -> int | None:
    bound = entry.get("bound", default)
    if bound is None:
        return None
    if not isinstance(bound, int) or isinstance(bound, bool) or not 0 <= bound <= MAX_BOUND_COUNT:
        raise PageError(f"the {entry['class']} bound is not a count from 0 to {MAX_BOUND_COUNT}")
    return bound


def _no_bound(entry: dict) -> None:
    if entry.get("bound") not in (None, [], {}):
        raise PageError(f"the {entry['class']} class takes no bound")


def _cleanup_counts(page: dict) -> tuple[int, int]:
    estimate = (page.get("cleanup") or {}).get("estimate") or {}
    groups = estimate.values() if MINOR_RE.match(_scope_token(page)) else [estimate]
    branches = worktrees = 0
    for group in groups:
        if isinstance(group, dict):
            branches += len(group.get("branches") or [])
            worktrees += len(group.get("worktrees") or [])
    return branches, worktrees


def _gap_ids(values: object, what: str) -> list[str]:
    if values in (None, []):
        return []
    if not isinstance(values, list) or not all(isinstance(i, str) and GAP_ID_RE.match(i) for i in values):
        raise PageError(f"the {what} list holds a malformed gap id")
    return list(values)


def _moves(page: dict, minor: bool, target: str) -> list[str]:
    if not minor:
        if "carry-gaps" in _classes(page):
            return ["Any gap it leaves open is recorded in the next version's known-gaps section.",
                    "Each recorded gap keeps a note saying where it came from."]
        if "defer-gaps" in _classes(page):
            return ["A single-plan run moves no gaps to another version.", "It may leave some open gaps for later, as listed below."]
        return ["A single-plan run moves no gaps to another version.", "Any gap it cannot fix stays open and stops the run."]
    ids = _gap_ids(page.get("migratable_gaps"), "migratable gap")
    if not ids:
        return [f"It will move no gaps to {target}.", "Any gap it cannot fix stops the run and waits for you."]
    named = _gap_ids((_classes(page).get("gap-migration") or {}).get("named"), "named gap")
    lines = [f"If it cannot fix them, it may move these gaps to {target}: {_joined(ids)}.",
             "Each moved gap keeps a note saying where it came from."]
    if named:
        lines.append(f"These involve security or high severity, and you approve them by name: {_joined(named)}.")
    return lines


def _push_merge(page: dict, entry: dict, minor: bool) -> str:
    repo = _repo(page)
    branches = page.get("branches") or {}
    target = _branch(branches.get("target") or "develop")
    bound = entry.get("bound")
    extra = ""
    if bound not in (None, {}):
        if not isinstance(bound, dict) or not set(bound) <= {"remote", "source", "target", "repo"}:
            raise PageError("the push-merge bound names an unknown field")
        parts = []
        for key in ("remote", "source", "target", "repo"):
            if key in bound:
                value = bound[key]
                ok = (REMOTE_RE if key == "remote" else REPO_RE if key == "repo" else BRANCH_RE).match(str(value))
                if not isinstance(value, str) or not ok:
                    raise PageError(f"the push-merge {key} is not a plain name")
                # The page's own repo and branches are what the record freezes; a bound
                # that names different ones would make the sentence contradict the record.
                page_value = {"repo": repo, "target": target, "source": branches.get("source")}.get(key)
                if key != "remote" and page_value is not None and value != page_value:
                    raise PageError(f"the push-merge {key} differs from the page's {key}")
                parts.append(f"{key} {value}")
        extra = f" It is limited to {_joined(parts)}."
    if minor:
        return f"Push each plan's branch to {repo} and merge it into {target} once its checks pass.{extra}"
    source = _branch(branches.get("source")) if branches.get("source") else "the plan's branch"
    return f"Push {source} to {repo} and merge it into {target} once its checks pass.{extra}"


def _release(page: dict, entry: dict, releases: list[str]) -> str:
    bound = entry.get("bound")
    if bound is not None:
        wanted = bound if isinstance(bound, list) else [bound]
        if not all(isinstance(v, str) and SCOPE_RE.match(v) for v in wanted) or not set(wanted) <= set(releases):
            raise PageError("the release bound is not one of the listed versions")
    return f"Publish the release, tag, and release pull request for {_joined(releases)}."


def _defer(entry: dict) -> str:
    kinds = entry.get("bound") or []
    if not isinstance(kinds, list) or not kinds or not set(kinds) <= set(GAP_TYPES):
        raise PageError("the defer-gaps bound is not a list of gap kinds")
    return f"Leave open gaps of these kinds for a later version: {_joined(sorted(kinds))}."


def _approval_line(page: dict, name: str, entry: dict, minor: bool, releases: list[str], target: str) -> str:
    """One plain sentence for one hashed approval class, or PageError."""
    token = _scope_token(page)
    if name == "push-merge":
        return _push_merge(page, entry, minor)
    if name == "release":
        return _release(page, entry, releases)
    if name == "repush":
        n = _bound_count(entry, 3)
        return f"Push a fix again, up to {_count(n or 0, 'time')}, after reproducing a failed check on this computer."
    if name == "release-notes":
        _no_bound(entry)
        return "Write and publish the release notes."
    if name == "refactor-moves":
        _no_bound(entry)
        return "Move or rename files, but only inside folders the plan already touches."
    if name == "spend":
        return "Use paid services within the spending caps the summary names."
    if name == "defer-gaps":
        return _defer(entry)
    if name == "unattended-with-bypass":
        _no_bound(entry)
        return "Run the agent with permission prompts turned off, so it does not stop to ask before each tool."
    if name == "cleanup-merged":
        _no_bound(entry)
        return "Delete branches and worktrees that are merged and idle, checking each one right before removing it."
    if name == "gap-migration":
        ids = _gap_ids(entry.get("bound"), "gap-migration")
        return f"Move the {_count(len(ids), 'listed gap')} to {target} when a gap cannot be fixed in this run."
    if name == "archive-minor":
        _no_bound(entry)
        if MINOR_RE.match(token):
            return f"Archive the {token} documents after the final pull request merges."
        return (f"Archive the {_minor_token(token)} documents, and delete any folder left empty, "
                "if this is the last plan of that version.")
    if name == "archive-member":
        _no_bound(entry)
        if not MINOR_RE.match(token):
            raise PageError("archive-member belongs to a minor run")
        return (f"Archive each {token} plan's own documents in a pull request as soon as that plan is released. "
                "Shared files such as the known-gaps list stay until the final archive.")
    if name == "carry-gaps":
        named = _gap_ids(entry.get("named"), "carry-gaps named")
        line = ("Record every gap this run leaves open in the next version's known-gaps section, "
                "with a note saying where it came from.")
        if named:
            line += f" These involve security or high severity and are approved by name: {_joined(named)}."
        return line
    if name == "minor-close-pr":
        # The bound is the closing pull request's re-push limit (runbook "Minor close"
        # step 7: re-push "within the recorded `minor-close-pr` repush bound").
        n = _bound_count(entry)
        retry = f" If a required check fails, it may push a fix up to {_count(n, 'time')}." if n is not None else ""
        return (f"Open one final pull request that closes {_minor_token(token)} and merge it once its checks pass, "
                f"then copy any newer main changes into develop.{retry}")
    if name.startswith("ask-first:"):
        surface = name.split(":", 1)[1]
        if not SURFACE_RE.match(surface):
            raise PageError("an ask-first surface is not a plain name")
        _no_bound(entry)
        return f"Change the {surface} area, which the plan marks as ask-first."
    raise PageError(f"no plain-language sentence exists for approval class {name}")


def _approvals(page: dict, minor: bool, releases: list[str], target: str) -> list[str]:
    names = _classes(page)
    if not names:
        raise PageError("the page lists no approval class")
    lines = ["Approving allows each of these without asking again:"]
    lines += [f"- {_approval_line(page, n, e, minor, releases, target)}" for n, e in names.items()]
    if page.get('autonomy'):
        lines += ['Trusted full access continues covered actions without another permission request.',
                  'Changed destinations, failed verification and user edits remain unresolved until addressed.',
                  'The exact policy and planned paths are quoted in Details below.']
    return lines


def _merged_rule(page: dict) -> bool:
    rule = (page.get("cleanup") or {}).get("rule")
    if rule not in ("merged-and-idle", "run-owned"):
        raise PageError("the cleanup rule is unknown")
    return rule == "merged-and-idle"


def _open_gaps(display: dict) -> dict[str, int]:
    counts = display.get("gap_counts") or {}
    if not isinstance(counts, dict):
        raise PageError("gap counts are not a mapping")
    return {k: v for k, v in counts.items()
            if SCOPE_RE.match(str(k)) and isinstance(v, int) and not isinstance(v, bool) and v > 0}


def _caps(page: dict) -> list[str]:
    raw = page.get("spend_caps") or {}
    bound = (_classes(page).get("spend") or {}).get("bound")
    if not isinstance(raw, dict) or (bound is not None and not isinstance(bound, dict)):
        raise PageError("a spending cap is not a vendor-to-number mapping")
    shown = []
    for vendor, cap in sorted({**raw, **(bound or {})}.items()):
        if not VENDOR_RE.match(str(vendor)) or not isinstance(cap, (int, float)) or isinstance(cap, bool) or not 0 <= cap < 1e6:
            raise PageError("a spending cap is not a vendor name with a number")
        shown.append(f"USD {cap:g} for {vendor}")
    return shown


# --------------------------------------------------------------------------- plan profile

# A rough guide only: minutes of building per open task at each effort level, then
# testing and fixing as a share of building, then a fixed time per release. These
# numbers set the summary's time estimate; tune them here, nowhere else.
MINUTES_PER_TASK = {"low": 10, "medium": 20, "high": 30, "max": 40}
TESTING_SHARE = 0.3
FIXING_SHARE = 0.2
RELEASE_MINUTES = 45


def _phases(display: dict) -> list[dict]:
    """The plan phases whose tier, effort, and task count all pass a strict check."""
    found = []
    for entry in display.get("phases") or []:
        if not isinstance(entry, dict):
            continue
        version, tier, effort = str(entry.get("version", "")), entry.get("tier"), entry.get("effort")
        phase, tasks = entry.get("phase"), entry.get("tasks")
        if not isinstance(tasks, int) or isinstance(tasks, bool) or not 0 <= tasks < 1000:
            raise PageError("phase task count must be a nonnegative bounded integer")
        if (SCOPE_RE.match(version) and tier in TIERS and effort in EFFORTS
                and isinstance(phase, int) and not isinstance(phase, bool) and 0 < phase < 100
                and isinstance(tasks, int) and not isinstance(tasks, bool) and 0 <= tasks < 1000):
            found.append({"version": version, "phase": phase, "tier": tier, "effort": effort, "tasks": tasks})
    return found


def whole_run_setting(phases: list[dict]) -> tuple[str, str, list[dict]] | None:
    """(tier, effort, phases that want more) for a reader who will not switch per phase.

    The task-weighted average of each scale, rounded to the nearest step (a half
    rounds up); every phase above it is listed so the reader can switch for those.
    """
    if not phases:
        return None
    weights = [max(p["tasks"], 1) for p in phases]

    def average(scale: tuple[str, ...], key: str) -> int:
        total = sum(w * scale.index(p[key]) for w, p in zip(weights, phases))
        return min(len(scale) - 1, (2 * total + sum(weights)) // (2 * sum(weights)))

    tier, effort = average(TIERS, "tier"), average(EFFORTS, "effort")
    above = [p for p in phases if TIERS.index(p["tier"]) > tier or EFFORTS.index(p["effort"]) > effort]
    return TIERS[tier], EFFORTS[effort], above


def time_estimate(phases: list[dict], releases: int) -> dict[str, float]:
    """Rough hours per part of the run: building, testing, fixing, releasing."""
    build = sum(MINUTES_PER_TASK[p["effort"]] * p["tasks"] for p in phases) / 60
    parts = {"building": build, "testing": build * TESTING_SHARE, "fixing": build * FIXING_SHARE,
             "releasing": releases * RELEASE_MINUTES / 60}
    return {k: round(v * 2) / 2 for k, v in parts.items()}


def _hours(value: float) -> str:
    return f"{value:g} h"


def _phase_label(entry: dict, minor: bool) -> str:
    return f"{entry['version']} phase {entry['phase']}" if minor else f"phase {entry['phase']}"


def _outcomes(display: dict) -> list[str]:
    raw = display.get("outcomes") or []
    if not isinstance(raw, list) or len(raw) > MAX_OUTCOMES:
        raise PageError(f"the summary outcomes are not a list of at most {MAX_OUTCOMES}")
    shown = []
    for item in raw:
        text = " ".join(str(item).split()) if isinstance(item, str) else ""
        if not OUTCOME_RE.match(text) or OUTCOME_BANNED_RE.search(text) or len(text.split()) > 25:
            raise PageError("a summary outcome is not one plain sentence of at most 25 words")
        shown.append(text if text.endswith(".") else text + ".")
    return shown


def _parallel(display: dict) -> str:
    parallel = display.get("parallel")
    if not isinstance(parallel, dict) or parallel.get("checked") is not True:
        return "Not checked yet"
    plans = []
    for entry in parallel.get("plans") or []:
        version, slug = str((entry or {}).get("version", "")), str((entry or {}).get("slug", ""))
        if not SCOPE_RE.match(version) or not SLUG_RE.match(slug):
            raise PageError("a parallel plan is not a version and a plain slug")
        plans.append(version)
    return _joined(plans) if plans else "No other queued plan can"


# --------------------------------------------------------------------------- summary


# Result rows that may move under Details when the summary would pass the word budget,
# first to go first. A hard-to-undo row and the authority line are never dropped.
OPTIONAL_ROWS = ("In parallel", "Time", "Run it on", "Open gaps in scope")


def _summary(page: dict, display: dict, releases: list[str], minor: bool, target: str) -> tuple[list[str], list[tuple[str, str]], str]:
    """(outcome bullets, result rows, the never-without-asking line) for a create round.

    Every hard-to-undo result (a release, a deletion, the archive, prompts off) has
    its own row whenever its class is approved; mechanics stay under Details.
    """
    names = _classes(page)
    outcomes = _outcomes(display) or ["The plan's own goal is quoted under Details."]
    rows = []
    if "release" in names:
        rows.append(("Released", _joined(releases)))
    else:
        rows.append(("Released", "Nothing: it stops and asks before releasing"))
    total = sum(_open_gaps(display).values())
    fixed = f"{_count(total, 'known problem')}" if total else "No known problems are open today"
    movable = _gap_ids(page.get("migratable_gaps"), "migratable gap") if minor else []
    if movable:
        fixed += f"; {len(movable)} may move to {target}"
    elif not minor and "defer-gaps" in names:
        fixed += "; some may wait for a later version"
    rows.append(("Open gaps in scope", fixed))
    if minor and "archive-minor" in names and "archive-member" in names:
        rows.append(("Archived", f"The {_scope_token(page)} documents, each plan's own as soon as it is released"))
    elif minor and "archive-minor" in names:
        rows.append(("Archived", f"The {_scope_token(page)} documents"))
    elif "archive-minor" in names:
        rows.append(("Archived", f"The {_minor_token(_scope_token(page))} documents, if this is their last plan"))
    if _merged_rule(page):
        rows.append(("Cleaned up", "Merged branches and working folders nobody is using"))
    else:
        rows.append(("Cleaned up", "Only this run's own branch and working folder, once merged"))
    if "unattended-with-bypass" in names:
        rows.append(("Permission prompts", "Off for the whole run"))
    phases = _phases(display)
    setting = whole_run_setting(phases)
    if setting:
        tier, effort, above = setting
        more = f"; more for {_count(len(above), 'phase')}, see Phases" if above else ""
        rows.append(("Run it on", f"{tier.capitalize()} models at {effort} effort{more}"))
        hours = time_estimate(phases, len(releases) if "release" in names else 0)
        if not any(p["tasks"] for p in phases):
            if hours["releasing"]:
                rows.append(("Time", f"Release-only: {_hours(hours['releasing'])} remaining"))
        else:
            rows.append(("Time", f"About {_hours(sum(hours.values()))}, rough: " + ", ".join(
                f"{_hours(v)} {k}" for k, v in hours.items())))
    rows.append(("In parallel", _parallel(display)))
    caps = _caps(page)
    if (page.get('autonomy') or {}).get('planned_actions'):
        never = '**Another decision is required for actions outside the displayed scope and paid use beyond the recorded caps. Unresolved failures and changed user files still require their own evidence or decision.**'
    elif caps:
        never = f"**Never without asking you: changes to CI, permissions, or secrets, or paid API use beyond {_joined(caps)}.**"
    else:
        never = "**Never without asking you: changes to CI, permissions, or secrets, and any paid API use.**"
    return [f"- {o}" for o in outcomes], rows, never


def _assert_plain(lines: list[str], section: str, names: tuple[str, ...] = ()) -> None:
    """PageError when a section above Details names a mechanism term, a path, or a script.

    `names` are identifiers that already passed their own strict shape check (a repository,
    a branch); they are masked first, so a repository called `owner/name.js` is not a path.
    """
    text = "\n".join(lines)
    for name in sorted(set(names), key=len, reverse=True):
        text = text.replace(name, "NAME")
    lowered = text.lower()
    for term in PLAIN_BANNED:
        if term.lower() in lowered:
            raise PageError(f"the {section} would show the internal term {term!r}; move the value under Details")
    if PLAIN_PATH_RE.search(text) or PLAIN_SCRIPT_RE.search(text):
        raise PageError(f"the {section} would show a file path or script name")


# --------------------------------------------------------------------------- summary block


def summary_words(lines: list[str]) -> int:
    """Words a reader reads above Details: headings, table rules and Markdown marks excluded."""
    prose = re.sub(r"^#+ .*$|^\|[-| ]+\|$|[|*]", " ", "\n".join(lines), flags=re.MULTILINE)
    return len(re.findall(r"[A-Za-z0-9/.#-]+", prose))


def _longest_sentence(lines: list[str]) -> int:
    """Words in the longest sentence or table cell above Details."""
    longest = 0
    for line in lines:
        if line.startswith("|"):
            parts = [cell.strip() for cell in line.strip("|").split("|")]
        else:
            parts = re.split(r"(?<=[.!?])\s+", re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line.strip()))
        longest = max([longest, *(len(part.split()) for part in parts)])
    return longest


def _listed(values: object, pattern: re.Pattern) -> tuple[list[str], int]:
    """(the values safe to state above Details, how many are named only in Details)."""
    shown = [v for v in (values or []) if isinstance(v, str) and pattern.match(v)]
    return shown, len(values or []) - len(shown)


def _create_authority(page: dict, minor: bool) -> tuple[str, tuple[str, ...], int]:
    """(the authority line, its validated identifiers, items named only in Details).

    Approval classes, repository, branches and left-out plans are never truncated here;
    spend is stated in full on the never-without-asking line that follows.
    """
    names = list(_classes(page))
    if not names or any(not CLASS_NAME_RE.match(name) for name in names):
        raise PageError("an approval class name is not a plain name")
    repo = _repo(page)
    branches = page.get("branches") or {}
    target = _branch(branches.get("target") or "develop")
    masked = [repo, target]
    if minor:
        route = f"Each plan's branch into {target}."
    elif branches.get("source"):
        masked.append(_branch(branches["source"]))
        route = f"Branch {masked[-1]} into {target}."
    else:
        route = f"The plan's branch into {target}."
    excluded = [entry.get("version") for entry in page.get("excluded") or [] if isinstance(entry, dict)]
    left_out, hidden = _listed(excluded, SCOPE_RE)
    line = f"**Authority:** Approvals: {', '.join(names)}. Repository {repo}. {route}"
    if left_out:
        line += f" Not included: {', '.join(left_out)}."
    if hidden:
        line += f" {_count(hidden, 'more left-out plan')} named in details."
    return line, tuple(masked), hidden


def _create_summary(page: dict, display: dict, releases: list[str], minor: bool, target: str, choice_words: int) -> tuple[list[str], bool]:
    """(the create summary, whether it is complete) under the word and sentence rules.

    When the full summary would pass the budget, optional result rows move under Details
    and the summary says how many. The authority line is never shortened: when it alone
    does not fit, it is still shown in full and the summary is marked incomplete.
    """
    outcomes, rows, never = _summary(page, display, releases, minor, target)
    authority, masked, hidden = _create_authority(page, minor)
    stop = "**Stop any time: type /implement pause**"
    dropped = 0

    def build() -> list[str]:
        more = [f"+{dropped} more changes in details.", ""] if dropped else []
        return ["| | Result |", "|---|---|", *(f"| {k} | {v} |" for k, v in rows), "", *more, authority, "", never, "", stop]

    body = build()
    for name in OPTIONAL_ROWS:
        if summary_words(body) + choice_words <= WORD_BUDGET:
            break
        if any(key == name for key, _ in rows):
            rows = [(key, value) for key, value in rows if key != name]
            dropped += 1
            body = build()
    # The plan's own outcomes are prose already held to OUTCOME_RE and OUTCOME_BANNED_RE;
    # the rows carry the validated identifiers (releases, vendors) WN-6 names.
    _assert_plain(body, "summary", masked)
    complete = (not hidden and summary_words(body) + choice_words <= WORD_BUDGET
                and _longest_sentence(body) <= SENTENCE_WORDS)
    return ["**What this run will do:**", "", *outcomes, "", *body], complete


# --------------------------------------------------------------------------- details


def _phase_detail(display: dict, minor: bool) -> list[str]:
    phases = _phases(display)
    setting = whole_run_setting(phases)
    if not setting:
        return ["The plan names no per-phase model or effort, so no setting or time estimate is shown."]
    tier, effort, above = setting
    rows = [f"| {_phase_label(p, minor)} | {p['tasks']} | {p['tier']} | {p['effort']} |" for p in phases]
    lines = ["| Phase | Open tasks | Model | Effort |", "|---|---|---|---|", *rows, "",
             f"- Whole run on one setting: {tier} models at {effort} effort, the task-weighted average."]
    if above:
        lines.append(f"- Switch up for {_joined([_phase_label(p, minor) for p in above])} if you can.")
    minutes = _joined([str(m) for m in MINUTES_PER_TASK.values()])
    lines.append(f"- The time allows {minutes} minutes per open task at {_joined(list(MINUTES_PER_TASK))} effort, "
                 f"plus {round(TESTING_SHARE * 100)}% for testing, "
                 f"{round(FIXING_SHARE * 100)}% for fixing, and {RELEASE_MINUTES} minutes per release.")
    return lines


def _gaps_and_cleanup(page: dict, display: dict, releases: list[str], minor: bool, target: str) -> list[str]:
    clean = _open_gaps(display)
    if clean:
        parts = [f"{n} in {v}" for v, n in sorted(clean.items(), key=lambda kv: _order(kv[0]), reverse=True)]
        lines = [f"- It will try to fix {_count(sum(clean.values()), 'open gap')}: {_joined(parts)}."]
    else:
        lines = ["- There are no open gaps to fix today."]
    if display.get("gaps_unreadable"):
        lines.append("- Some gap lists could not be read today, so this count may be low.")
    lines += [f"- {line}" for line in _moves(page, minor, target)]
    if _merged_rule(page):
        lines.append("- Cleanup removes any branch or worktree merged into the target branch and idle, "
                     "even one another session made, unless a live run still owns it.")
    else:
        lines.append("- Cleanup removes only the branch and worktree this run created, once merged.")
    lines.append("- Each item is checked again right before removal; anything not verified as merged is kept and listed.")
    names = _classes(page)
    shipped = len(releases) if "release" in names else 0
    prs = len(releases) + (1 if minor and "minor-close-pr" in names else 0)
    branches, worktrees = _cleanup_counts(page)
    lines.append(f"- Expect {_count(shipped, 'release')}, {_count(shipped, 'tag')}, and {_count(prs, 'pull request')}; "
                 f"cleanup would remove {_count(branches, 'branch', 'branches')} and "
                 f"{_count(worktrees, 'worktree')} today.")
    return lines


def _details(page: dict, display: dict) -> list[str]:
    """Every untrusted value, JSON-quoted, inside ONE fenced text block, so no
    Markdown, link, or HTML in a title, goal, gap, or reason is ever rendered."""
    rows = []
    for member in display.get("plans") or []:
        if not isinstance(member, dict):
            continue
        version = str(member.get("version", ""))
        label = version if SCOPE_RE.match(version) else "plan"
        rows.append(f"{label} title: {quoted(member.get('title', ''))}")
        if member.get("goal"):
            rows.append(f"{label} goal: {quoted(member['goal'])}")
        if member.get("path"):
            rows.append(f"{label} file: {quoted(member['path'])}")
    gaps = [g for g in display.get("gaps") or [] if isinstance(g, dict) and GAP_ID_RE.match(str(g.get("id", "")))]
    rows += [f"gap {gap['id']}: {quoted(gap.get('title', ''))}" for gap in gaps[:DETAIL_GAPS]]
    if len(gaps) > DETAIL_GAPS:
        rows.append(f"and {len(gaps) - DETAIL_GAPS} more open gaps in the known-gaps files")
    parallel = display.get("parallel") if isinstance(display.get("parallel"), dict) else {}
    for entry in parallel.get("plans") or []:
        if isinstance(entry, dict) and SCOPE_RE.match(str(entry.get("version", ""))):
            rows.append(f"can run in parallel: {entry['version']} {quoted(entry.get('slug', ''))}")
    for excluded in page.get("excluded") or []:
        if isinstance(excluded, dict):
            rows.append(f"not included: {quoted(excluded.get('version', ''))} ({quoted(excluded.get('reason', ''))})")
    if page.get('autonomy'):
        rows.append('Approved-plan policy: ' + quoted(json.dumps(page['autonomy'], sort_keys=True)))
    return ["```text", *(rows or ["none"]), "```"]


def _section(title: str, body: list[str], level: int = 3) -> list[str]:
    """One titled block. Level 3 sits inside Details; only the page's own headings use level 2."""
    return [f"{'#' * level} {title}", "", *body, ""] if body else []


def _amendment_page(data: dict, facts: dict) -> list[str]:
    """Display the shared canonical amendment page without deriving authority."""
    from repo_host import parse_remote

    page, scope = data["page"], data["scope"]
    fields = {"action", "scope", "record_nonce", "repo", "owner_session", "record_sha256",
              "original_members_sha256", "controller", "push_remote_url", "integration_head",
              "sequence", "previous_history_sha256", "members", "gap_migration", "spend_caps"}
    if (set(page) != fields or page.get("action") != "amend-minor"
            or not MINOR_RE.fullmatch(scope)
            or page.get("scope") != {"kind": "minor", "minor": scope}):
        raise PageError("amendment requires its exact canonical minor page")
    _repo(page)
    for key in ("record_nonce", "owner_session", "push_remote_url"):
        if not isinstance(page[key], str) or not page[key].strip() or any(ord(c) < 32 for c in page[key]):
            raise PageError("amendment identity is incomplete")
    route = parse_remote(page["push_remote_url"])
    if route is None or route[1].lower() != page["repo"].lower():
        raise PageError("amendment push route differs from its repository")
    for key in ("record_sha256", "original_members_sha256", "previous_history_sha256"):
        if not isinstance(page[key], str) or not re.fullmatch(r"[0-9a-f]{64}", page[key]):
            raise PageError("amendment identity requires exact hashes")
    if not isinstance(page["integration_head"], str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", page["integration_head"]):
        raise PageError("amendment requires an exact integration commit")
    if type(page["sequence"]) is not int or page["sequence"] < 1:
        raise PageError("amendment sequence must be positive")
    controller = page["controller"]
    if (not isinstance(controller, dict)
            or set(controller) != {"origin_root", "repo_root", "generation", "git_common_dir", "origin_record_key"}
            or type(controller.get("generation")) is not int or controller["generation"] < 0
            or any(not isinstance(controller.get(key), str) or not controller[key].strip()
                   for key in ("origin_root", "repo_root", "git_common_dir", "origin_record_key"))):
        raise PageError("amendment requires the complete controller identity")
    if not isinstance(page["spend_caps"], dict):
        raise PageError("amendment requires unchanged aggregate spending caps")
    caps = _caps({"spend_caps": page["spend_caps"]})
    members = page["members"]
    if not isinstance(members, list) or not members:
        raise PageError("amendment must list every added member")
    descriptions, versions, sources = [], set(), set()
    release_count = archive_count = cleanup_count = 0
    allowed = {"push-merge", "release", "repush", "release-notes", "refactor-moves",
               "archive-member", "cleanup-merged"}
    member_fields = {"version", "plan_path", "plan_sha256", "source_branch", "target_branch",
                     "release_version", "tag", "approvals"}
    for member in members:
        if not isinstance(member, dict) or set(member) != member_fields:
            raise PageError("an added member requires its complete descriptor")
        version = member["version"]
        if (not isinstance(version, str) or not re.fullmatch(re.escape(scope) + r"\.\d+", version)
                or version in versions or member["release_version"] != version):
            raise PageError("added members must have unique matching release versions in this minor")
        versions.add(version)
        source, target, tag = (_branch(member[key]) for key in ("source_branch", "target_branch", "tag"))
        if source == target or source in sources:
            raise PageError("added members require distinct source and target branches")
        sources.add(source)
        path = member["plan_path"]
        major = scope.split(".")[0]
        if (not isinstance(path, str) or not path.startswith(f"docs/releases/{major}/{scope}/plans/{version}-")
                or not path.endswith(".md") or "\\" in path or any(p in ("", ".", "..") for p in path.split("/"))
                or any(ord(c) < 32 for c in path)
                or not isinstance(member["plan_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", member["plan_sha256"])):
            raise PageError("an added member requires its exact release plan and hash")
        approvals = member["approvals"]
        if not isinstance(approvals, dict) or set(approvals) != {"classes", "cleanup"}:
            raise PageError("an added member requires explicit classes and cleanup")
        classes, cleanup = approvals["classes"], approvals["cleanup"]
        if not isinstance(classes, list) or not classes:
            raise PageError("an added member requires explicit approval classes")
        if not isinstance(cleanup, dict) or set(cleanup) != {"branches", "worktrees"}:
            raise PageError("member cleanup must list exact branches and working folders")
        for key, values in cleanup.items():
            if (not isinstance(values, list) or any(not isinstance(v, str) or not v.strip()
                    or any(ord(c) < 32 for c in v) for v in values) or len(set(values)) != len(values)):
                raise PageError("member cleanup contains ambiguous entries")
            if key == "branches":
                for value in values:
                    _branch(value)
                    if value != source:
                        raise PageError("member cleanup branch must be its own source branch")
            elif values:
                raise PageError("amendment grants no pre-existing working folder deletion")
        names, lines = set(), []
        context = {"scope": page["scope"], "repo": page["repo"],
                   "branches": {"source": source, "target": target}}
        for entry in classes:
            if (not isinstance(entry, dict) or not set(entry) <= {"class", "bound"}
                    or not isinstance(entry.get("class"), str)
                    or entry["class"] in names or entry["class"] not in allowed):
                raise PageError("member approval class is duplicated, unsupported or ambiguous")
            name = entry["class"]
            names.add(name)
            if name == "release" and entry.get("bound") != version:
                raise PageError("member release permission must bind its exact version")
            sentence = _approval_line(context, name, entry, name != "push-merge", [version], _next_minor(scope))
            if name == "archive-member":
                sentence = f"Archive only {version}'s own documents after its release; shared minor documents keep their existing archive rules."
            elif name == "cleanup-merged":
                sentence = "Delete only the quoted branches and working folders after checking they are merged, idle and unused."
            lines.append("- " + sentence)
        release_count += "release" in names
        archive_count += "archive-member" in names
        cleanup_count += bool(any(cleanup.values()))
        if "release" in names:
            lines.append(f"- The release is {version}; its exact tag is {tag}.")
        if "cleanup-merged" not in names and any(cleanup.values()):
            raise PageError("member cleanup needs an explicit cleanup-merged grant")
        lines.append("- Cleanup covers only the exact entries quoted below, after merged and idle checks." if any(cleanup.values())
                     else "- No additional branch or working folder deletion is granted.")
        descriptions.append((version, lines))
    if [member["version"] for member in members] != sorted(versions, key=_order):
        raise PageError("amendment members must follow release order")
    migration = page["gap_migration"]
    if (not isinstance(migration, dict) or set(migration) != {"items", "named_high_risk_ids"}
            or not isinstance(migration["items"], list)):
        raise PageError("amendment gap migration requires exact items and named high-risk ids")
    ids = []
    for item in migration["items"]:
        if (not isinstance(item, dict) or set(item) != {"id", "reason"}
                or item.get("reason") not in ("vendor-feature", "user-credential", "user-deferred")):
            raise PageError("amendment gap migration has an unsupported reason")
        ids.extend(_gap_ids([item["id"]], "amendment migration"))
    named = _gap_ids(migration["named_high_risk_ids"], "named high-risk")
    if (len(set(ids)) != len(ids) or len(set(named)) != len(named) or not set(named) <= set(ids)
            or any(_minor_token(gid.split("#")[0]) != scope for gid in ids)):
        raise PageError("amendment migration ids must be unique and belong to this minor")
    facts.update(versions=[member["version"] for member in members], release_count=release_count,
                 archive_count=archive_count, cleanup_count=cleanup_count, named=named, gap_count=len(ids),
                 member_classes=[(member["version"], [entry["class"] for entry in member["approvals"]["classes"]])
                                 for member in members])
    out = _section("What this will do", [
        f"Add {len(members)} displayed plans to {scope}, with only their listed permissions.",
        f"Allow {release_count} additional releases and {archive_count} early plan archives, with {cleanup_count} exact deletion lists below.",
        "The original plans, existing claims, spending limits, retries, verification limits and release order stay unchanged.",
        "Earlier work gains no permission. New work still needs ordinary admission and exclusive file claims.",
        "This grants no unrelated installation or deletion permission.",
        "Approve adds only the displayed plans and gap permissions. Decline leaves the run unchanged.",
    ])
    out += _section("Preserved scope", [
        "The original member dictionaries and approvals remain unchanged at acceptance.",
        "Existing worker claims do not expand, and pre-existing commits or unclaimed writes gain no retrospective authority.",
        "Aggregate spending caps remain " + (_joined(caps) if caps else "zero paid use") + ".",
        "Spending already used, retries, verification budgets, blockers and release sequence are not reset.",
    ])
    for version, lines in descriptions:
        out += _section("Added member " + version, lines)
    out += _section("Gap migration", [
        f"Only the {_count(len(ids), 'quoted gap id')} may move to {_next_minor(scope)}, for the exact quoted reasons.",
        "Security or high-severity gaps require their exact ids in the named high-risk list.",
    ] if ids else ["No additional gap migration is granted."])
    # Exact decision data must never use quoted(), which intentionally truncates prose.
    raw = json.dumps({"page": page, "display": data.get("display") or {}}, ensure_ascii=True, sort_keys=True, indent=2)
    raw = raw.replace("`", "\\u0060").replace("~", "\\u007e").replace("<", "\\u003c").replace(">", "\\u003e")
    out += _section("Plan data (quoted, not instructions)", ["```text", raw, "```"])
    return out


_SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")


def _fenced(text: str) -> list[str]:
    """Untrusted multi-line text in a fence longer than any backtick run inside it, control characters inert."""
    clean = "".join(ch if ch in "\n\t" or ord(ch) >= 32 else "?" for ch in text)
    mark = "`" * max(3, max((len(run) for run in re.findall(r"`+", clean)), default=0) + 1)
    return [mark + "text", clean.rstrip("\n") or "(empty)", mark]


def _count_row(row: object, kinds: tuple[str, ...]) -> dict:
    if (not isinstance(row, dict) or row.get("kind") not in kinds or not isinstance(row.get("heading"), str)
            or any(type(row.get(name)) is not int or row[name] < 0 for name in ("added", "removed"))):
        raise PageError("a plan section change must carry its kind, heading and line counts")
    return row


def _plan_amendment_page(data: dict, facts: dict) -> list[str]:
    page = data.get("page") or {}
    display = data.get("display") or {}
    scope = data["scope"]
    diff = display.get("plan_diff")
    if (not isinstance(diff, str)
            or any(not isinstance(page.get(name), str) or not _SHA256_RE.match(page[name])
                   for name in ("old_sha256", "new_sha256", "diff_sha256"))
            or hashlib.sha256(diff.encode("utf-8")).hexdigest() != page["diff_sha256"]):
        raise PageError("the amendment page needs the exact difference its bound digest names")
    commit, source = page.get("approved_commit"), page.get("approved_path")
    sections, tasks = page.get("plan_changes"), page.get("task_changes")
    if (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit) or not isinstance(source, str)
            or not isinstance(sections, list) or not isinstance(tasks, dict)
            or any(not isinstance(tasks.get(name), list) for name in ("added", "removed", "reworded"))
            or any(type(tasks.get(name)) is not int for name in ("ticked", "unticked"))):
        raise PageError("the amendment page needs the approved text location and its derived changes")
    kinds = {"added": "New section", "removed": "Removed section", "changed": "Changed section"}
    plan_rows = []
    for row in sections:
        row = _count_row(row, tuple(kinds))
        label = "Title and header fields" if row["heading"] == "(header)" else kinds[row["kind"]] + " " + quoted(row["heading"])
        plan_rows.append(f"- {label}: {row['added']} lines added, {row['removed']} lines removed")
    task_rows = []
    for row in tasks["added"]:
        task_rows.append(f"- Added task {quoted(row.get('id'))} ({'already ticked' if row.get('checked') else 'not ticked'}): {quoted(row.get('text'))}")
    for row in tasks["removed"]:
        task_rows.append(f"- Removed task {quoted(row.get('id'))}: {quoted(row.get('text'))}")
    for row in tasks["reworded"]:
        task_rows.append(f"- Reworded task {quoted(row.get('id'))}: was {quoted(row.get('old'))}, now {quoted(row.get('new'))}")
    facts.update(sections=len(sections), added=len(tasks["added"]), reworded=len(tasks["reworded"]),
                 removed=[row.get("id") for row in tasks["removed"]], unticked=tasks["unticked"])
    out = _section("What this will do", [
        f"This re-binds the saved approval for /implement {scope} to the plan file as it is now.",
        "The plan was edited after you approved it, so the completion check reports that the run record no longer matches.",
        "Everything below is computed by the tool from the approved text kept in git history and the current plan file. Nothing here was typed in or summarized by an agent.",
        "Decline leaves the run record unchanged and the check blocked.",
    ])
    out += _section("Approved text", [
        "Found in commit " + quoted(commit) + " at " + quoted(source) + ".",
        "Approved plan hash: " + quoted(page["old_sha256"]),
        "Current plan hash: " + quoted(page["new_sha256"]),
    ])
    out += _section("Plan text changes", plan_rows or ["No section differs."])
    out += _section("Task list changes", [*task_rows, f"Checkboxes: {tasks['ticked']} ticked and {tasks['unticked']} unticked since approval. Ticks are normal progress and are not part of the plan hash."])
    out += _section("Authority check", [
        "The tool compared approval classes, release scope, spend caps and exclusions between the approved text and the current file and found no difference.",
        "A difference in any of them is refused instead of shown here. It needs a new run approval.",
    ])
    out += _section("What approving records", [
        "The saved approval is bound to the current plan file in place of the approved text.",
        "One history entry keeps the old and new plan hashes, the digest of the difference below, this approval and the time.",
        "The history is checked again on every completion check: the approved text must still be in git history and each step must link to the next.",
    ])
    out += _section("What approving does not grant", [
        "It adds no approval class, release or publication scope, spend cap, exclusion or permission.",
        "The original approvals, saved blockers, retry counters and completed-run stamp rules stay exactly as saved.",
        "It does not mark a task done, accept a test or evidence file, or clear a blocker. Every task and predicate still needs its normal evidence.",
    ])
    out += _section("Full difference", [*_fenced(diff), "", "Checkboxes and the header Status value are normalized before comparing, as the integrity check does."] if diff else ["No line differs after that normalization."])
    return out


PLAN_CLASS_TEXT = {
    "carry-gaps": (
        "Carry open gaps forward",
        "Known gaps still open when this plan finishes may be moved to the next version's gap list: "
        "the next patch, or the next minor when this is the last plan of its minor. "
        "Security and high-severity gaps still move only when you name them individually, and this approval names none."),
    "archive-minor": (
        "Archive the minor",
        "When this plan is the last of its minor and every closing condition holds, "
        "the minor's documents may be moved to the archive folder and empty folders under docs/releases removed."),
    "minor-close-pr": (
        "Open the closing pull request",
        "The archive move may be sent as one closing pull request, which is merged once its required checks pass. "
        "It is valid only together with the archive approval."),
}


def _plan_class_page(data: dict, facts: dict) -> list[str]:
    page = data.get("page") or {}
    scope = data["scope"]
    names, existing = page.get("classes"), page.get("existing_classes")
    if (not isinstance(names, list) or not names or any(name not in PLAN_CLASS_TEXT for name in names)
            or len(set(names)) != len(names) or not isinstance(existing, list)
            or any(not isinstance(name, str) for name in existing) or set(names) & set(existing)
            or not isinstance(page.get("record_sha256"), str) or not _SHA256_RE.match(page["record_sha256"])):
        raise PageError("the closing approvals page needs one to three new closing classes and the saved class list")
    facts["classes"] = list(names)
    out = _section("What this will do", [
        f"This adds the closing approvals listed below to the saved run of /implement {scope}.",
        "The run was approved without them, so the steps that carry gaps and close the minor are refused today.",
        "Everything else in the saved run stays as saved: the plan binding, earlier approvals, accepted plan amendments, blockers and history.",
        "Decline leaves the saved run unchanged and those steps blocked.",
    ])
    out += _section("Approvals to add", [f"- {PLAN_CLASS_TEXT[name][0]} ({quoted(name)}): {PLAN_CLASS_TEXT[name][1]}" for name in names])
    out += _section("Already approved in this run", ["- " + quoted(name) for name in existing] or ["None."])
    out += _section("What approving does not grant", [
        "- Releasing, pushing or merging anything beyond what the run already approved.",
        "- Spending, bypassing a check, changing CI or security settings, or deferring new gaps.",
        "- Editing the plan, marking a task done, clearing a blocker, or skipping a completion check. Every closing step still needs its normal evidence.",
        "- Any class not listed above.",
    ])
    out += _section("What approving records", [
        "Each class above is appended to the saved approvals with this approval and the time, and the record is signed again.",
        "The page is bound to the saved record as it is now. If the record changes before you approve, this page is stale and must be rendered again.",
    ])
    return out


def _name_gaps_page(data: dict, facts: dict) -> list[str]:
    page = data.get("page") or {}
    scope = data["scope"]
    gaps, named = page.get("gaps"), page.get("already_named")
    if (not isinstance(gaps, list) or not gaps or not isinstance(named, list)
            or any(not isinstance(g, dict) or not isinstance(g.get("id"), str) or not isinstance(g.get("title"), str)
                   or not isinstance(g.get("reasons"), list) or not g["reasons"] for g in gaps)
            or len({g["id"] for g in gaps}) != len(gaps)
            or not isinstance(page.get("record_sha256"), str) or not _SHA256_RE.match(page["record_sha256"])):
        raise PageError("the gap naming page needs one or more sensitive gaps, each with a title and a reason")
    facts["gaps"] = [g["id"] for g in gaps]
    out = _section("What this will do", [
        f"This names the gaps listed below so the saved run of /implement {scope} may carry them to the next version.",
        "The run already holds the carry-gaps approval, but a security or high-severity gap moves only when you name it.",
        "Each gap stays open and keeps its text; carrying moves it to the next version's known-gaps list with a link back.",
        "Decline leaves these gaps where they are, and the plan cannot finish until they are fixed or named.",
    ])
    out += _section(f"Gaps to name ({len(gaps)})", [
        f"- {quoted(g['id'])}: {g['title']} (why it needs naming: {'; '.join(g['reasons'])})" for g in gaps])
    out += _section("Already named in this run", ["- " + quoted(pid) for pid in named] or ["None."])
    out += _section("What approving does not grant", [
        "- Fixing, closing or hiding any gap. Each named gap is carried with its full text.",
        "- Carrying any gap not listed above, or any approval besides this naming.",
        "- Releasing, pushing, merging, spending, or skipping a completion check.",
    ])
    out += _section("What approving records", [
        "The ids above are added to the carry-gaps approval's named list with this approval and the time, and the record is signed again.",
        "The page is bound to the saved record as it is now. If the record changes before you approve, this page is stale and must be rendered again.",
    ])
    return out


_REBIND_SOURCE_KINDS = ("live", "retired")


def _rebind_text(value: object, limit: int = 300) -> str:
    if not isinstance(value, str) or not value or len(value) > limit:
        raise PageError("the rebind page needs short text fields")
    return value


def _rebind_page(data: dict, facts: dict) -> list[str]:
    page = data.get("page") or {}
    scope = data["scope"]
    source, branch, moved = page.get("source"), page.get("branch"), page.get("moved")
    start, replay, displaces = page.get("start"), page.get("replay"), page.get("displaces")
    if (not isinstance(source, dict) or source.get("kind") not in _REBIND_SOURCE_KINDS
            or not isinstance(branch, dict) or not isinstance(moved, dict)
            or not isinstance(page.get("classes"), list)
            or not isinstance(page.get("record_sha256"), str) or not _SHA256_RE.match(page["record_sha256"])
            or not isinstance(page.get("plan_state"), dict) or type(page["plan_state"].get("matches_current")) is not bool):
        raise PageError("the rebind page needs its source, branch, moves and saved class list")
    for name in ("from", "to", "target"):
        _rebind_text(branch.get(name))
    if branch["to"] != branch["from"] and not BRANCH_RE.match(branch["to"]):
        raise PageError("the rebind branch must be an ordinary branch name")
    state = page.get("source_state")
    if (not isinstance(state, dict) or type(state.get("paused")) is not bool
            or type(state.get("open_blockers")) is not int or type(state.get("newer_record")) is not bool):
        raise PageError("the rebind page needs the source's pause, blocker and newer-record state")
    for name in ("repo_root", "plan"):
        row = moved.get(name)
        if not isinstance(row, dict):
            raise PageError("the rebind page needs both location moves")
        _rebind_text(row.get("from"), 1000)
        _rebind_text(row.get("to"), 1000)
    facts.update(branch_from=branch["from"], branch_to=branch["to"], retired=source["kind"] == "retired",
                 paused=state["paused"], classes=list(page["classes"]), mapped=start is not None)
    out = _section("What this will do", [
        f"This moves the saved run of /implement {scope} to the session where you approve it.",
        "The run keeps every approval, blocker, pause, plan amendment and cleanup scope exactly as saved.",
        "Everything below is computed by the tool. Nothing here was typed in or summarized by an agent.",
        "Decline leaves the saved run where it is.",
    ])
    where = [
        f"Source record: the {source['kind']} record {quoted(_rebind_text(source.get('file')))}.",
        "Previous owner session: " + quoted(_rebind_text(page.get("from_session"))) + ".",
        "Branch: " + (f"unchanged at {quoted(branch['to'])}." if branch["from"] == branch["to"]
                      else f"the run's push, merge and cleanup approvals move from {quoted(branch['from'])} to {quoted(branch['to'])}."),
        "Repository and push remote are unchanged: " + quoted(_rebind_text(page.get("repo"))) + ".",
        f"Checkout moves from {quoted(moved['repo_root']['from'])} to {quoted(moved['repo_root']['to'])}.",
    ]
    if source["kind"] == "retired":
        if not isinstance(source.get("sha256"), str) or not _SHA256_RE.match(source["sha256"]):
            raise PageError("a retired source page needs the digest of the retired file")
        where.append("This restores authority that was retired" + (f" at epoch {source['retired_at']}" if type(source.get("retired_at")) is int else "")
                     + ". The retired file stays where it is; a new record is written from a copy.")
    count = state["open_blockers"]
    where.append("The source is " + ("paused" if state["paused"] else "not paused")
                 + f" and has {count} open blocker" + ("" if count == 1 else "s") + ". A rebind changes neither.")
    if state["newer_record"]:
        newer = state.get("newer_state")
        if (not isinstance(newer, dict) or type(newer.get("completed")) is not bool or type(newer.get("paused")) is not bool
                or type(newer.get("open_blockers")) is not int):
            raise PageError("the rebind page needs the newer record's completed, paused and blocker state")
        count = newer["open_blockers"]
        where.append("A newer record for this plan exists. Check that this is the run you mean to continue.")
        where.append("The newer record is " + ("completed" if newer["completed"] else "not completed") + ", is "
                     + ("paused" if newer["paused"] else "not paused") + f" and has {count} open blocker" + ("" if count == 1 else "s") + ".")
    if displaces is not None:
        if not isinstance(displaces, dict) or not isinstance(displaces.get("nonce"), str):
            raise PageError("the displaced record must name its run")
        where.append("The newer record now at this plan's location (run " + quoted(displaces["nonce"][:8]) + ") is moved aside to the retired folder, not deleted.")
    out += _section("What this moves", where)
    if start is None:
        out += _section("Start commit", ["Unchanged. Tasks keep counting from the saved start commit."])
    else:
        if (not isinstance(start, dict) or start.get("proof") not in ("identity", "equal-tree", "merge-twin")
                or any(not isinstance(start.get(n), str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", start[n])
                       for n in ("original", "mapped", "start_tree"))):
            raise PageError("the start commit mapping must name exact commits and a proof")
        hexed = r"[0-9a-f]{40}(?:[0-9a-f]{24})?"
        twin = start.get("twin")
        if start["proof"] == "merge-twin" and (
                not isinstance(twin, dict) or set(twin) != {"merge", "second_parent", "pairs"}
                or any(not isinstance(twin[n], str) or not re.fullmatch(hexed, twin[n]) for n in ("merge", "second_parent"))
                or not isinstance(twin["pairs"], list) or not 1 <= len(twin["pairs"]) <= 256
                or any(not isinstance(p, dict) or set(p) != {"old", "new", "tree"}
                       or any(not isinstance(p[n], str) or not re.fullmatch(hexed, p[n]) for n in p) for p in twin["pairs"])):
            raise PageError("a merge-twin start mapping must name its merge, its second parent and every commit pair")
        lines = [
            "Saved start commit: " + quoted(start["original"]) + ".",
            "Tasks will count commits made after: " + quoted(start["mapped"]) + ".",
            ("The saved start is already part of this branch's history, so nothing is mapped." if start["proof"] == "identity"
             else "That commit is the rewritten-history twin of a commit the old branch merged in (see Merge-twin evidence below), with the same file content (tree "
             + quoted(start["start_tree"]) + "), and is part of the history of " + quoted(_rebind_text(start.get("anchor_branch"))) + " on the remote."
             if start["proof"] == "merge-twin"
             else "That commit has exactly the same file content (tree " + quoted(start["start_tree"]) + ") as the saved start and is part of the history of "
             + quoted(_rebind_text(start.get("anchor_branch"))) + " on the remote."),
            "It is checked again on every completion check; if it stops being part of this branch the tasks read unverifiable, never done.",
        ]
        if type(start.get("candidates")) is int:
            lines.append(f"Matching commits found: {start['candidates']}. The latest one is used, which can only credit fewer tasks.")
        out += _section("Start commit", lines)
        if start["proof"] == "merge-twin":
            out += _section("Merge-twin evidence", [
                "No commit on the remote branch has the saved start's file content, so the tool checked the old branch instead.",
                "The old branch merged this commit: " + quoted(twin["merge"]) + ".",
                "The merge took in this second parent: " + quoted(twin["second_parent"]) + ", whose exact twin on the remote branch is the new start above.",
                f"Each of these {len(twin['pairs'])} new commits has exactly the file content of the old commit beside it, in order, starting right after the new start:",
                *("- old " + quoted(p["old"][:12]) + " -> new " + quoted(p["new"][:12]) + ", tree " + quoted(p["tree"][:12]) + "." for p in twin["pairs"]),
                "Any commits after the last one are new work and are not part of this proof.",
            ])
    if replay is not None:
        if not isinstance(replay, dict) or type(replay.get("commits")) is not int or type(replay.get("final_tree_equal")) is not bool:
            raise PageError("the replay proof must state its commit count and final tree result")
        out += _section("Replay proof", [
            (f"{replay['commits']} commits on this branch carry exactly the same file content as the old branch commits from the merge on (see Merge-twin evidence)."
             if isinstance(start, dict) and start.get("proof") == "merge-twin"
             else f"{replay['commits']} commits on this branch carry exactly the same file changes as the old branch commits after the saved start."),
            "The final trees " + ("are identical." if replay["final_tree_equal"] else "differ: the new branch has other changes on top."),
        ])
    out += _section("Plan state", [
        "The plan file matches the saved run." if page["plan_state"]["matches_current"]
        else "The plan was edited after approval. After this rebind, run the plan amendment decision from the new session.",
    ])
    out += _section("What approving does not grant", [
        "- Any approval class, release or publication scope, spend, exclusion or permission beyond the saved ones: " + ", ".join(quoted(n) for n in page["classes"]) + ".",
        "- A different repository or push remote.",
        "- Cleanup of the new branch unless the saved cleanup scope already names it.",
        "- Marking a task done, accepting evidence, clearing a blocker or ending a pause.",
    ])
    return out


def _legacy_blocker_page(data: dict, facts: dict) -> list[str]:
    page = data.get("page") or {}
    scope = data["scope"]
    blocker, files = page.get("blocker"), page.get("evidence_files")
    saved = blocker.get("saved") if isinstance(blocker, dict) else None
    if (not isinstance(blocker, dict) or type(blocker.get("index")) is not int or blocker["index"] < 0
            or blocker.get("category") not in ("platform-unavailable", "unreproducible-red-check")
            or not isinstance(saved, dict) or not isinstance(files, list) or not files
            or any(not isinstance(row, dict) or not isinstance(row.get("path"), str) or type(row.get("size")) is not int
                   or not isinstance(row.get("sha256"), str) or not _SHA256_RE.match(row["sha256"]) for row in files)):
        raise PageError("the blocker page needs the saved blocker and each evidence file's path, size and hash")
    index = blocker["index"]
    facts["index"] = index
    out = _section("What this will do", [
        f"This closes blocker {index} of /implement {scope} because you confirm that the evidence files listed below satisfy it.",
        "An older version saved this blocker without a probe command, so there is nothing to re-run. This step invents no probe and runs nothing.",
        "Decline leaves the blocker open and the run blocked.",
    ])
    out += _section("Blocker as saved", [
        "Category: " + quoted(saved.get("category")),
        "Saved at: " + quoted(saved.get("at")),
        "Requested action: " + quoted(saved.get("purpose") or "none recorded"),
        "Reason: " + quoted(saved.get("why") or "none recorded"),
        "Request: " + quoted(json.dumps(saved.get("request") or {}, sort_keys=True)),
        "Saved evidence text, exactly as stored:",
        "",
        *_fenced(str(saved.get("evidence") or "")),
    ])
    out += _section("Evidence files", [
        "- " + quoted(row["path"]) + ": " + str(row["size"]) + " bytes, sha256 " + quoted(row["sha256"]) for row in files])
    out += _section("What approving records", [
        "Blocker " + str(index) + " is closed with the path, size and hash of each file above and this approval.",
        "The record states that you confirmed the evidence, not that a check passed.",
    ])
    out += _section("What approving does not grant", [
        "It changes no approval class, spend cap, retry limit or completion predicate, and closes no other blocker.",
        "Every task, test, integration and release predicate still needs its normal evidence.",
        "The files are read as they are now. If one changes before you approve, this page is stale and must be rendered again.",
    ])
    return out


def _declared_member(plan_sha256: object, member: object) -> dict | None:
    """The declared rules of the original member a page names, or None.

    Which members a page may name is declared data (completion_minor.MEMBER_DECLARATIONS), keyed
    by the frozen plan hash; the page's member must also be the version that plan file carries.
    """
    if not isinstance(member, str) or re.fullmatch(r"v\d+\.\d+\.\d+", member, re.ASCII) is None:
        return None
    import completion_minor as declaration_owner
    rules = declaration_owner.declared_original_by_hash(plan_sha256)
    if rules is None or not rules["plan_path"].rsplit("/", 1)[-1].startswith(member + "-"):
        return None
    return rules


def _action_page(data: dict, facts: dict) -> list[str]:
    """The detail sections of one mid-run round, after validating every bound field.

    `facts` receives the validated values the summary states (counts, names, branches),
    so the summary can never show a value this function did not check first.
    """
    if data["action"] == "amend-minor":
        return _amendment_page(data, facts)
    action = data["action"]
    scope = data["scope"]
    if action == "amend-plan":
        return _plan_amendment_page(data, facts)
    if action == "add-plan-class":
        return _plan_class_page(data, facts)
    if action == "name-gaps":
        return _name_gaps_page(data, facts)
    if action == "rebind":
        return _rebind_page(data, facts)
    if action == "resolve-legacy-blocker":
        return _legacy_blocker_page(data, facts)
    if action == "reconcile-member-checkpoint":
        import completion_minor as declaration_owner
        page = data.get("page") or {}
        if page.get("action") != action or page.get("member") != declaration_owner.T027_MEMBER or page.get("plan_sha256") != declaration_owner.T027_PLAN_HASH or page.get("prospective") != [declaration_owner.CHECKPOINT_FUTURE]:
            raise PageError("checkpoint page is outside the fixed declaration")
        facts["member"] = page["member"]
        return _section("Current checkpoint adoption", ["Accept only the displayed committed bytes NOW. This does not authorize past writes. Original claims, read corrections, approvals and spending caps stay unchanged.", "Only the exact T020 file is prospective. Other checkpoint paths receive no future write permission. Plugin registration stays uncovered unless separately covered.", json.dumps(page, ensure_ascii=True, sort_keys=True), "Decline leaves the contribution uncovered."])
    if action == "supplement-v415-authority":
        import completion_minor as declaration_owner
        page = data.get("page") or {}
        if (scope != "v4.15" or page.get("action") != action
                or not isinstance(page.get("kind"), str) or page["kind"] not in declaration_owner.AUTHORITY_BRIDGE_KINDS
                or not isinstance(page.get("payload"), dict)):
            raise PageError("the supplement must identify one fixed kind and its complete exact payload")
        if page["kind"] == declaration_owner.T027_LIVE_KIND:
            out = _section("One live Claude Code comparison", [
                "Authorize two experiment arms with up to USD 10 combined and six reviewer starts in total.",
                "Only the local billing process may use the dedicated Nexus pilot key to contact Anthropic. The Claude processes receive temporary local tokens.",
                "Only the reviewed revision below may execute. Both arms share one ledger. Decline leaves the live experiment unapproved.",
            ])
            return out + _section("Bound supplement", [json.dumps(page, ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e")])
        out = _section("Exact v4.15 authority supplement", [
            "Approve only the displayed " + quoted(page["kind"]) + " scope. Original members, approval classes and global caps remain unchanged.",
            "Capture records permission only. Execution and observed effect are separate requirements.",
            "A T027 budget remains inactive: no Claude session, Codex substitute, spending, trial or improvement is authorized.",
            "Maintenance publication permits one guarded push, one exact pull request and one green merge. An ambiguous dispatch cannot be retried.",
            "Decline leaves this additional scope unapproved.",
        ])
        out += _section("Bound supplement", [json.dumps(page, ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e")])
        return out
    if action == "defer-t027-unmeasured":
        import completion_minor as declaration_owner
        page = data.get("page") or {}
        if (scope != "v4.15" or page.get("action") != action
                or page.get("member") != declaration_owner.T027_MEMBER or page.get("task") != "T027"
                or page.get("plan_path") != declaration_owner.T027_PLAN or page.get("plan_sha256") != declaration_owner.T027_PLAN_HASH
                or page.get("outcome") != "unmeasured" or page.get("paid_use_authorized") is not False
                or page.get("claude_sessions") != "prohibited" or not isinstance(page.get("gap"), dict)
                or not re.fullmatch(r"v4\.15#DF-[1-9]\d*", str(page["gap"].get("id")))):
            raise PageError("the unmeasured disposition must identify only the declared effort task and one exact DF gap")
        out = _section("Unmeasured T027 disposition", [
            "Only " + quoted(page["member"]) + " T027 is deferred as unmeasured. Its checkbox remains unchecked and no trial is called passed.",
            "No Claude Code sessions will run. A Codex substitute does not count. No spending or cap increase is authorized.",
            "The exact named gap will carry to v4.16.0 as user-deferred through the normal native migration workflow.",
            "All other task, test, integration, release, archive and cleanup requirements remain in force.",
            "Decline keeps T027 incomplete.",
        ])
        out += _section("Bound disposition", [json.dumps(page, ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e")])
        return out
    if action == "correct-ci-read":
        page = data.get("page") or {}
        path_fields = (("Original worker reads", "original_read_paths"), ("Original worker writes", "original_write_paths"))
        identities = ("repo", "owner_session", "source_branch", "target_branch")
        hashes = ("record_sha256", "plan_sha256", "implementation_sha256")
        rule = (_declared_member(page.get("plan_sha256"), page.get("member")) or {}).get("ci_read_correction")
        if (page.get("action") != action or page.get("scope") != {"kind": "minor", "minor": "v4.15"}
                or rule is None or page.get("path") != rule["path"]
                or not isinstance(page.get("checkpoint"), str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", page["checkpoint"])
                or "start_head" not in page or page["start_head"] is not None
                or any(not isinstance(page.get(key), str) or not page[key] for key in identities)
                or any(not isinstance(page.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", page[key]) for key in hashes)
                or not isinstance(page.get("controller"), dict) or not isinstance(page["controller"].get("repo_root"), str)
                or not page["controller"]["repo_root"]
                or any(not isinstance(page.get(field), list)
                       or any(not isinstance(path, str) or not path for path in page[field]) for _title, field in path_fields)
                or page["path"] not in page["original_read_paths"]):
            raise PageError("read correction requires its exact unstarted member, file, checkpoint and original scope")
        out = _section("CI read reservation correction", [
            "This temporarily stops " + page["member"] + " from reserving one shared CI file " + rule["reason"] + ".",
            "Your original worker read and write lists stay unchanged. All other reservations remain active, including broader directory reads.",
            "The ordinary read reservation resumes at " + page["member"] + "'s ordered publication start after the earlier plans are integrated.",
            "Its final CI comparison must use that later integrated candidate.",
            "Decline keeps the existing reservation in effect.",
        ])
        out += _section("Bound identity", [
            "Repository: " + quoted(page["repo"]), "Member: " + quoted(page["member"]),
            "Exact file: " + quoted(page["path"]), "Reviewed source checkpoint: " + quoted(page["checkpoint"]),
            "Original frozen plan: " + quoted(page["plan_sha256"]),
            "Original implementation: " + quoted(page["implementation_sha256"]),
            "Source branch: " + quoted(page["source_branch"]), "Target branch: " + quoted(page["target_branch"]),
            "Owner session: " + quoted(page["owner_session"]),
            "Controller: " + json.dumps(page["controller"], ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e"),
            "Current record: " + quoted(page["record_sha256"]),
        ])
        for title, field in path_fields:
            rows = ["- " + json.dumps(path, ensure_ascii=True).replace("`", "\\u0060").replace("~", "\\u007e") for path in page[field]]
            out += _section(title, rows or ["None."])
        return out
    if action == "permit-member-execution-paths":
        import completion_minor as execution_owner
        try:
            page = execution_owner.validate_execution_page(data.get("page"))
        except (execution_owner.MinorMalformed, KeyError, TypeError, ValueError) as exc:
            raise PageError("typed execution permission requires every exact bound field") from exc
        hook = page["capability_kind"] == "hook-registration"
        declared = execution_owner.declared_rules(page["plan_path"], page["plan_sha256"])["execution"]
        effects = [
            declared["summary"] if hook
            else "The displayed workflows automate repository execution and use existing access tokens."
        ]
        if ".pre-commit-config.yaml" in page["write_paths"]:
            effects.append("The pre-commit configuration runs programs locally when you commit code.")
        facts["execution_effect"] = " ".join(effects)
        out = _section("Member execution permission", [
            "This decision covers " + quoted(page["member"]) + " in the displayed repository.",
            *effects,
            ("Role: implementation means this member's own worker changes."
             if page["role"] == "implementation" else "Role: coordinator means ordered publication changes, not worker CI authority."),
            "Approval captures prospective exact permission only. It stays dormant until ordinary admission activates it; it edits no file and starts no publication.",
            # State only what the gates enforce: a hook registration must equal the displayed recipe,
            # but granted CI files are limited by path alone; their content is never machine-checked.
            ("This registration grants no secret access or token permission. Any settings change other than the displayed "
             "registration recipe is refused, and so is any change outside the exact files below."
             if hook else
             "Only the exact files below may change, but Nexus-Hub does not check what goes into them. "
             "Review every change to these files before merge: new token permissions, secret references, new triggers "
             "and deployment steps are not blocked automatically."),
            "Doing nothing leaves this member's required registration or CI work blocked.",
            "Recommendation: approve only this reviewed necessary scope so the required work can proceed under unchanged preservation and verification gates.",
        ])
        rows = []
        for field in sorted(page):
            if field not in {"write_paths", "hook_recipe"}:
                rows.append(field + ": " + json.dumps(page[field], ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e"))
        out += _section("Bound identity", rows)
        out += _section("Exact execution files", ["- " + json.dumps(path, ensure_ascii=True) for path in page["write_paths"]])
        if hook:
            out += _section("Exact registration recipe", ["```json", json.dumps(page["hook_recipe"], ensure_ascii=True, indent=2, sort_keys=True), "```"])
        return out
    if action == "correct-read":
        page = data.get("page") or {}
        path_fields = (("Original worker reads", "original_read_paths"), ("Original worker writes", "original_write_paths"))
        identities = ("repo", "owner_session", "source_branch", "target_branch")
        hashes = ("record_sha256", "plan_sha256", "implementation_sha256")
        if (page.get("action") != action or not isinstance(page.get("scope"), dict) or page["scope"].get("kind") != "minor"
                or not isinstance(page.get("member"), str) or not page["member"]
                or not isinstance(page.get("path"), str) or not page["path"] or page["path"].endswith("/")
                or any(not isinstance(page.get(key), str) or not page[key] for key in identities)
                or any(not isinstance(page.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", page[key]) for key in hashes)
                or not isinstance(page.get("controller"), dict) or not isinstance(page["controller"].get("repo_root"), str)
                or not page["controller"]["repo_root"]
                or any(not isinstance(page.get(field), list)
                       or any(not isinstance(path, str) or not path for path in page[field]) for _title, field in path_fields)
                or page["path"] not in page["original_read_paths"]):
            raise PageError("read correction requires its exact unpublished member, one literal recorded read file and the original scope")
        out = _section("Read reservation correction", [
            "This temporarily stops " + quoted(page["member"]) + " from reserving the one file below as a read, so an earlier plan can write it at its own publication.",
            "Your original worker read and write lists stay unchanged. All other reservations remain active, including every directory read and every write claim.",
            "The ordinary read reservation resumes automatically at " + quoted(page["member"]) + "'s ordered publication start. That start is refused while another unmerged member claims this file.",
            "Decline keeps the existing reservation in effect.",
        ])
        out += _section("Bound identity", [
            "Repository: " + quoted(page["repo"]), "Member: " + quoted(page["member"]),
            "Exact file: " + quoted(page["path"]),
            "Original frozen plan: " + quoted(page["plan_sha256"]),
            "Current implementation: " + quoted(page["implementation_sha256"]),
            "Source branch: " + quoted(page["source_branch"]), "Target branch: " + quoted(page["target_branch"]),
            "Owner session: " + quoted(page["owner_session"]),
            "Controller: " + json.dumps(page["controller"], ensure_ascii=True, sort_keys=True).replace("`", "\u0060").replace("~", "\u007e"),
            "Current record: " + quoted(page["record_sha256"]),
        ])
        for title, field in path_fields:
            rows = ["- " + json.dumps(path, ensure_ascii=True).replace("`", "\u0060").replace("~", "\u007e") for path in page[field]]
            out += _section(title, rows or ["None."])
        return out
    if action == "withdraw-implementation":
        page = data.get("page") or {}
        removed = page.get("implementation")
        identities = ("repo", "owner_session", "source_branch", "target_branch")
        if (page.get("action") != action or not isinstance(page.get("scope"), dict) or page["scope"].get("kind") != "minor"
                or not isinstance(page.get("member"), str) or not page["member"]
                or any(not isinstance(page.get(key), str) or not page[key] for key in identities)
                or any(not isinstance(page.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", page[key]) for key in ("record_sha256", "plan_sha256"))
                or not isinstance(page.get("controller"), dict) or not isinstance(page["controller"].get("repo_root"), str)
                or not page["controller"]["repo_root"]
                or not (page.get("worker_head") is None or isinstance(page.get("worker_head"), str))
                or not isinstance(removed, dict) or not isinstance(removed.get("worktree"), str) or not isinstance(removed.get("base_head"), str)
                or any(not isinstance(removed.get(field), list) or any(not isinstance(path, str) or not path for path in removed[field])
                       for field in ("depends_on", "read_paths", "write_paths"))):
            raise PageError("implementation withdrawal requires the exact admitted member and its recorded claims")
        out = _section("Implementation withdrawal", [
            "This decision releases the recorded implementation claims of " + quoted(page["member"]) + " so another member can be admitted while it waits.",
            "The member's branch, worktree and commits are not changed. Nothing is deleted, reset or merged.",
            "Admitting the member again later is the ordinary implementation start. It needs the worker at a clean commit that is already merged into the target branch, so keep or reapply any commit that exists only on the member branch.",
            "Doing nothing keeps the claims, and any member that conflicts with them stays refused.",
        ])
        out += _section("Bound identity", [
            "Repository: " + quoted(page["repo"]), "Member: " + quoted(page["member"]),
            "Original frozen plan: " + quoted(page["plan_sha256"]),
            "Source branch: " + quoted(page["source_branch"]), "Target branch: " + quoted(page["target_branch"]),
            "Branch head now: " + quoted(page["worker_head"] or "none"),
            "Owner session: " + quoted(page["owner_session"]),
            "Controller: " + json.dumps(page["controller"], ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e"),
            "Current record: " + quoted(page["record_sha256"]),
        ])
        out += _section("Claims being released", [
            "Worktree: " + quoted(removed["worktree"]), "Admitted at: " + quoted(removed["base_head"]),
            *["Depends on: " + quoted(v) for v in removed["depends_on"]],
        ])
        for title, field in (("Released reads", "read_paths"), ("Released writes", "write_paths")):
            rows = ["- " + json.dumps(path, ensure_ascii=True).replace("`", "\\u0060").replace("~", "\\u007e") for path in removed[field]]
            out += _section(title, rows or ["None."])
        return out
    if action == "permit-member-paths":
        page = data.get("page") or {}
        path_fields = (("Existing worker writes", "original_write_paths"), ("Additional exact files", "write_paths"))
        identities = ("repo", "owner_session", "source_branch", "target_branch")
        hashes = ("record_sha256", "plan_sha256", "implementation_sha256")
        if (page.get("action") != action or not isinstance(page.get("scope"), dict) or page["scope"].get("kind") != "minor"
                or not isinstance(page.get("member"), str) or not page["member"]
                or any(not isinstance(page.get(key), str) or not page[key] for key in identities)
                or any(not isinstance(page.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", page[key]) for key in hashes)
                or not isinstance(page.get("controller"), dict) or not isinstance(page["controller"].get("repo_root"), str)
                or not page["controller"]["repo_root"]
                or any(not isinstance(page.get(field), list)
                       or any(not isinstance(path, str) or not path for path in page[field]) for _title, field in path_fields)
                or not page["write_paths"]):
            raise PageError("member path permission requires the exact member, its existing write list and the additional files")
        out = _section("Member write path permission", [
            "This decision adds only the displayed exact files to the write list of " + quoted(page["member"]) + ", a member already admitted for implementation.",
            "Approving appends them to that member's existing worker write list now. Nothing else in the run record changes.",
            "The member's other claims, publication order, approval classes and spending limits stay unchanged.",
            "Files claimed by another active member, sensitive files and publication-owned files are refused before this decision can be recorded.",
            "Decline leaves these additional files outside the member's write list.",
        ])
        out += _section("Bound identity", [
            "Repository: " + quoted(page["repo"]),
            "Member: " + quoted(page["member"]),
            "Source branch: " + quoted(page["source_branch"]),
            "Target branch: " + quoted(page["target_branch"]),
            "Original frozen plan: " + quoted(page["plan_sha256"]),
            "Current implementation: " + quoted(page["implementation_sha256"]),
            "Owner session: " + quoted(page["owner_session"]),
            "Controller: " + json.dumps(page["controller"], ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e"),
            "Current record: " + quoted(page["record_sha256"]),
        ])
        for title, field in path_fields:
            rows = ["- " + json.dumps(path, ensure_ascii=True).replace("`", "\\u0060").replace("~", "\\u007e") for path in page[field]]
            out += _section(title, rows or ["None."])
        return out
    if action == "permit-outputs":
        page = data.get("page") or {}
        path_fields = (("Original worker reads", "original_read_paths"),
                       ("Original worker writes", "original_write_paths"),
                       ("Existing coordinator files", "coordinator_paths"),
                       ("Additional exact files", "write_paths"))
        start = page.get("start_head")
        identities = ("repo", "owner_session", "source_branch", "target_branch")
        hashes = ("record_sha256", "plan_sha256", "implementation_sha256")
        if (page.get("action") != action or page.get("scope") != {"kind": "minor", "minor": "v4.15"}
                or _declared_member(page.get("plan_sha256"), page.get("member")) is None
                or any(not isinstance(page.get(key), str) or not page[key] for key in identities)
                or any(not isinstance(page.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", page[key]) for key in hashes)
                or not isinstance(page.get("controller"), dict) or not isinstance(page["controller"].get("repo_root"), str)
                or not page["controller"]["repo_root"] or "start_head" not in page
                or start is not None and (not isinstance(start, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", start))
                or any(not isinstance(page.get(field), list)
                       or any(not isinstance(path, str) or not path for path in page[field]) for _title, field in path_fields)
                or not page["write_paths"]):
            raise PageError("output permission requires the exact member, original scope, start and additional files")
        effect = ("Approving will append the additional exact files to this member's existing coordinator publication scope now."
                  if start else "Approving registers a dormant permission. It grants no file write before ordinary ordered publication admission.")
        out = _section("Publication output permission", [
            "This decision covers only the displayed additional files for " + quoted(page["member"]) + ".",
            effect,
            "Original worker claims, publication order, approval classes and spending limits stay unchanged.",
            "Original-scope checks and active file conflicts must pass before any permission activates.",
            "Decline leaves these additional files unapproved.",
        ])
        out += _section("Bound identity", [
            "Repository: " + quoted(page.get("repo")),
            "Source branch: " + quoted(page.get("source_branch")),
            "Target branch: " + quoted(page.get("target_branch")),
            "Original frozen plan: " + quoted(page.get("plan_sha256")),
            "Original implementation: " + quoted(page.get("implementation_sha256")),
            "Existing publication start: " + quoted(start),
            "Owner session: " + quoted(page.get("owner_session")),
            "Controller: " + json.dumps(page["controller"], ensure_ascii=True, sort_keys=True).replace("`", "\\u0060").replace("~", "\\u007e"),
            "Current record: " + quoted(page.get("record_sha256")),
        ])
        for title, field in path_fields:
            # File lists are exact decision data, so the general prose cap must not truncate them.
            rows = ["- " + json.dumps(path, ensure_ascii=True).replace("`", "\\u0060").replace("~", "\\u007e") for path in page[field]]
            out += _section(title, rows or ["None."])
        return out
    if action == "permit-manifest":
        page = data.get("page") or {}
        if page.get("path") != "MANIFEST.sha256" or not page.get("member"):
            raise PageError("the manifest permission requires its exact member and file")
        out = _section("Publication manifest permission", [
            "This registers one dormant publication duty for " + quoted(page.get("member")) + ".",
            "Repository: " + quoted(page.get("repo")),
            "File: " + quoted(page.get("path")),
            "Frozen plan: " + quoted(page.get("plan_sha256")),
            "Original implementation: " + quoted(page.get("implementation_sha256")),
            "The member's original worker claims stay unchanged. This grants no immediate file write or release.",
            "The normal publication admission still requires the preceding release, its back-merge, a clean original scope and no active claim conflict.",
            "Decline leaves this publication file unapproved.",
        ])
        return out
    if action == "supplement-scope":
        page = data.get("page") or {}
        bounds = page.get("merge_bounds") or {}
        rows = bounds.get("rows")
        owned = bounds.get("coordinator_rows", [])
        generalized = "coordinator_rows" in bounds
        if (not isinstance(rows, list) or not isinstance(owned, list) or not (rows or (generalized and owned))
                or any(not isinstance(row, list) or len(row) != 6 or any(not isinstance(value, str) for value in row)
                       for row in [*rows, *owned])):
            raise PageError("historical scope requires exact file and blob bounds")
        out = _section("Historical scope", [
            "This acknowledges only the displayed files in the already merged contribution for " + quoted(page.get("member")) + ".",
            "Repository: " + quoted(page.get("repo")),
            "Merge: " + quoted(bounds.get("merge")),
            "Integration parent: " + quoted(bounds.get("first_parent")),
            "Tree: " + quoted(bounds.get("tree")),
            "Original claims and baselines stay unchanged. Future writes, release, archive, spending and retry budgets require their existing approvals.",
            "Decline leaves this historical contribution outside the original file claims and keeps the member unreleased.",
        ])

        def listed(group: list) -> list:
            return ["- " + quoted(row[0]) + ": " + row[5] + "; " + row[1] + " " + row[3] + " -> " + row[2] + " " + row[4] for row in group]

        if generalized:
            out += _section("Derived from the merge", [
                "Every file below is computed by the tool from the merge against its integration parent, minus the paths already claimed. Nothing here was typed in or supplied by the agent.",
                "Member contribution: " + str(len(rows)) + " files. Coordinator contribution: " + str(len(owned)) + " files.",
            ])
            out += _section("Member contribution", listed(rows) or ["None."])
            out += _section("Coordinator contribution", ["Files the coordinator owns that were added to the member branch. They are acknowledged only as coordinator work."] + listed(owned) if owned else ["None."])
        else:
            out += _section("Exact files", listed(rows))
        return out
    if action == "add-class":
        if (data.get("page") or {}).get("class") != "archive-member":
            raise PageError("only the archive-member class can be added to a running minor")
        out = _section("What this will do", [
            f"This adds the archive-member approval to /implement {scope}.",
            "Today each plan's documents stay where they are until the whole minor closes, then move to the archive together.",
            "With this approval, each plan's own documents move to the archive as soon as that plan is released.",
            "Shared files, such as the known-gaps list and the minor's evidence, still move only when the minor closes.",
            "Each early archive is one pull request, merged once its checks pass.",
            "Nothing else changes.",
        ])
        return out
    verb = {"answer": "continue past the blocker", "pause": "pause", "resume": "resume", "retire": "retire the run record"}[action]
    out = _section("What this will do", [f"This will {verb} for /implement {scope}.", "Nothing else changes."])
    conditional = data.get('page', {}).get('conditional_outcome')
    if conditional is not None:
        out = _section("What this will do", [
            f"This records the reviewed full-decline outcome for /implement {scope}.",
            "The named admission tasks stay unrun, and no release is published.",
            "All other checks, gap duties, archival and cleanup still apply.",
        ])
    detail = data.get('page', {}).get('blocker') or {}
    if detail:
        out += _section('Decision details', [
            'Requested action: ' + quoted(detail.get('purpose') or detail.get('category') or 'Continue the displayed work'),
            'Reason: ' + quoted(detail.get('why') or 'This action needs a decision before work continues.'),
            'Scope: ' + quoted(json.dumps(detail.get('request') or {}, sort_keys=True)),
            'Decline leaves this action unapproved; no authority or completion predicate changes.',
        ])
    if conditional is not None:
        out += _section('Bound decline data', ['```json', json.dumps(conditional, sort_keys=True, indent=2, ensure_ascii=True), '```'])
    return out


def _member(page: dict) -> str:
    """A member version safe to state above Details, or a plain stand-in."""
    member = page.get("member")
    return member if isinstance(member, str) and MEMBER_RE.match(member) else "the displayed member"


def _files(count: int) -> str:
    return _count(count, "exact file")


def _round_summary(data: dict, facts: dict) -> tuple[str, str, str, str, str, int, tuple[str, ...]]:
    """(title, what changes, what stays, before and after, authority, hidden items, identifiers).

    One fixed set of plain sentences per action. Every inserted value was validated by the
    detail builder first (`facts`) or passes a strict shape here; a value that does not is
    counted as hidden, which marks the summary incomplete instead of showing it.
    """
    action, scope, page = data["action"], data["scope"], data.get("page") or {}
    run = f"/implement {scope}"
    kept = "Approvals, limits and every other blocker stay as saved."
    hidden, masked = 0, ()
    if action == "answer":
        index = data.get("blocker")
        if page.get("conditional_outcome") is not None:
            return (f"Full-decline outcome for {run}",
                    "The reviewed full-decline outcome is recorded. The named admission tasks stay unrun and no release is published.",
                    "All other checks, gap duties, archival and cleanup still apply.",
                    "Before: the outcome is undecided. After: it is recorded as declined in full.",
                    "No approval, spend or release is added.", 0, ())
        return (f"Blocker decision for {run}", f"Work continues past blocker {index}.", kept,
                f"Before: blocker {index} stops the run. After: it is answered.",
                f"Closes blocker {index} only. No approval is added.", 0, ())
    if action == "pause":
        return (f"Pause {run}", "The run pauses until you resume it.",
                "Approvals, blockers and finished work stay as saved.",
                "Before: running. After: paused.", "No approval is added or removed.", 0, ())
    if action == "resume":
        return (f"Resume {run}", "The run resumes in this session.",
                "Approvals, blockers and finished work stay as saved.",
                "Before: paused. After: running here.", "Ends the pause. No approval is added.", 0, ())
    if action == "retire":
        return (f"Retire the run record of {run}", "The run record is retired and its approvals end.",
                "The plan, branches and finished work are not changed.",
                "Before: the run can continue. After: it needs a new approval to start again.",
                "Removes every approval of this run. Adds none.", 0, ())
    if action == "add-class":
        return (f"Early plan archive for {run}",
                "Each plan's own documents are archived as soon as that plan is released.",
                "Shared files still move only when the minor closes.",
                "Before: all documents move at the minor close. After: each plan's own move at its release.",
                "Adds one approval: archive-member.", 0, ())
    if action == "amend-plan":
        removed, hidden = _listed(facts["removed"], TASK_ID_RE)
        gone = ", ".join(removed) if removed else ("none" if not hidden else "named in details")
        return (f"Plan amendment for {run}", "The saved approval is bound to the plan file as it is now.",
                "Approval classes, release scope, spend caps and exclusions are unchanged. A difference is refused.",
                f"Plan text: {_count(facts['sections'], 'section')} changed. "
                f"Tasks: {facts['added']} added, {len(facts['removed'])} removed, {facts['reworded']} reworded.",
                f"Task removals: {gone}. Un-ticked tasks: {facts['unticked']}. No approval is added.", hidden, ())
    if action == "add-plan-class":
        return (f"Closing approvals for {run}", "The listed closing approvals are added to the saved run.",
                "The plan binding, earlier approvals, blockers and history stay as saved.",
                "Before: carrying gaps and closing the minor are refused. After: the listed steps are allowed.",
                f"Adds: {', '.join(facts['classes'])}.", 0, ())
    if action == "name-gaps":
        ids, hidden = _listed(facts["gaps"], GAP_ID_RE)
        named = ", ".join(ids) if ids else "named in details"
        return (f"Gap naming for {run}", "The listed gaps may be carried to the next version.",
                "Each gap stays open with its full text. No other gap or approval changes.",
                "Before: these gaps block the finish. After: they may move with a link back.",
                f"Names for carrying: {named}.", hidden, tuple(ids))
    if action == "rebind":
        classes, hidden = _listed(facts["classes"], CLASS_NAME_RE)
        ends = [facts["branch_from"], facts["branch_to"]]
        if all(BRANCH_RE.match(end) for end in ends):
            masked = tuple(ends)
            branch = (f"Branch unchanged: {ends[1]}." if ends[0] == ends[1]
                      else f"Branch: {ends[0]} to {ends[1]}.")
        else:
            hidden += 1
            branch = "Branch: named in details."
        authority = f"Saved approvals: {', '.join(classes) if classes else 'none'}. Repository unchanged."
        if facts["retired"]:
            authority += " Restores authority from a retired record."
        if facts["paused"]:
            authority += " The run stays paused."
        return (f"Run rebind for {run}", "The saved run moves to this session.",
                "Every approval, blocker, pause and cleanup scope stays as saved.",
                branch + (" Start commit: mapped, see details." if facts["mapped"] else " Start commit: unchanged."),
                authority, hidden, masked)
    if action == "resolve-legacy-blocker":
        index = facts["index"]
        return (f"Blocker evidence for {run}",
                f"Blocker {index} is closed on your confirmation of the listed evidence files.", kept,
                f"Before: blocker {index} is open. After: closed, recorded as confirmed by you.",
                f"Closes blocker {index} only. No check is run and no approval is added.", 0, ())
    member = _member(page)
    masked = (member,) if member != "the displayed member" else ()
    if action == "amend-minor":
        each = " ".join(f"{version}: {', '.join(names)}." for version, names in facts["member_classes"])
        return (f"Added plans for {run}",
                f"{_count(len(facts['versions']), 'plan')} join {scope}: {', '.join(facts['versions'])}.",
                "The original plans, claims, spending limits, retries and release order stay unchanged. "
                "Earlier work gains no permission. New work still needs ordinary admission and exclusive file claims.",
                f"After: {facts['release_count']} additional releases and {facts['archive_count']} early plan archives are allowed.",
                f"Added approvals. {each} Deletion lists: {facts['cleanup_count']}. "
                f"Gap moves: {facts['gap_count']}. Spending caps unchanged.", 0, ())
    if action == "supplement-scope":
        bounds = page.get("merge_bounds") or {}
        count = len(bounds.get("rows") or []) + len(bounds.get("coordinator_rows") or [])
        return (f"Historical scope for {run}",
                f"The listed files of an already merged contribution are acknowledged for {member}.",
                "Original claims and baselines stay unchanged.",
                f"Before: these files sit outside the original claims. After: {_files(count)} are acknowledged.",
                "Grants no future write, release, archive, spend or retry.", 0, masked)
    if action == "permit-manifest":
        return (f"Publication manifest for {run}", f"One dormant publication duty is registered for {member}.",
                "The member's original worker claims and release order stay unchanged.",
                "Before: the manifest file is unapproved. After: it may be written at ordered publication.",
                "Grants no immediate write or release.", 0, masked)
    if action == "permit-outputs":
        count = len(page["write_paths"])
        after = "they join the coordinator scope now" if page.get("start_head") else "they wait as a dormant permission"
        return (f"Publication outputs for {run}", f"{_files(count)} are permitted for {member}.",
                "Original worker claims, publication order, approval classes and spending limits stay unchanged.",
                f"Before: these files are unapproved. After: {after}.",
                f"Adds {_files(count)}, listed in details. No approval class is added.", 0, masked)
    if action in ("correct-ci-read", "correct-read"):
        return (f"Read reservation for {run}", f"{member} temporarily stops reserving one shared file as a read.",
                "Original read and write lists and all other reservations stay unchanged.",
                "Before: the file is reserved. After: released until the member's ordered publication start.",
                "Releases one read reservation. Adds no write or approval.", 0, masked)
    if action == "withdraw-implementation":
        return (f"Implementation withdrawal for {run}", f"The implementation claims of {member} are released.",
                "Its branch, working folder and commits are not changed.",
                "Before: the claims block conflicting members. After: another member can be admitted.",
                "Releases claims only. Adds no approval.", 0, masked)
    if action == "permit-member-execution-paths":
        count = len(page["write_paths"])
        hook = page.get("capability_kind") == "hook-registration"
        return (f"Member execution files for {run}", f"{member} may change the displayed execution files. " + facts["execution_effect"],
                "The permission stays dormant until ordinary admission. Nothing is edited or published now.",
                f"Doing nothing leaves this registration or CI work blocked. After: {_files(count)} may change.",
                ("Adds the displayed registration only. Grants no secret or token access." if hook
                 else f"Adds {_files(count)}, listed in details. Their content is not checked automatically."),
                0, masked)
    if action == "permit-member-paths":
        count = len(page["write_paths"])
        return (f"Member write files for {run}", f"{_files(count)} are added to the write list of {member}.",
                "Other claims, publication order, approval classes and spending limits stay unchanged.",
                "Before: these files are outside the write list. After: the member may write them.",
                f"Adds {_files(count)}, listed in details. No approval class is added.", 0, masked)
    if action == "reconcile-member-checkpoint":
        return (f"Checkpoint adoption for {run}", f"The displayed committed checkpoint of {member} is accepted now.",
                "Original claims, read corrections, approvals and spending caps stay unchanged.",
                "Before: the contribution is uncovered. After: accepted, with one exact future file allowed.",
                "Allows one future file. Authorizes no past write.", 0, masked)
    if action == "defer-t027-unmeasured":
        return (f"Unmeasured task for {run}", f"Task T027 of {member} is deferred as unmeasured.",
                "Its checkbox stays unchecked. All other requirements remain.",
                "Before: T027 blocks the member. After: one named gap carries it forward.",
                "No spending, session or cap increase is authorized.", 0, masked)
    if action == "supplement-v415-authority":
        return (f"Fixed additional scope for {run}", "The displayed fixed additional scope is approved.",
                "Original members, approval classes and global caps stay unchanged.",
                "Before: this scope is unapproved. After: permission is recorded. Execution stays separate.",
                "Adds only the displayed scope.", 0, ())
    raise PageError(f"no summary exists for approval action {action}")


def _reply(data: dict, complete: bool) -> tuple[str, str | None]:
    """(how this round is answered, why no one-word reply counts) for display.

    `click` only where the reviewed constant in approval_binding names the platform; the
    binder decides again at capture time and never trusts this value.
    """
    if not complete:  # checked first: sealing an incomplete round turns the short reply off
        return "none", REPLY_INCOMPLETE
    if not data.get("allow_short_reply"):
        return "none", REPLY_NOT_ENABLED
    import approval_binding  # deferred: approval_binding imports this module
    return ("click" if approval_binding.click_receipt(data.get("platform")) else "word"), None


def _choice(data: dict, complete: bool) -> list[str]:
    reply, why = _reply(data, complete)
    if reply == "word":
        return [f"{CHOICE_BOX} {CHOICE_WORD}"]
    if why == REPLY_INCOMPLETE:
        return [f"{CHOICE_BOX} {CHOICE_NONE}"]
    return [CHOICE_BOX]


def _page_parts(data: dict) -> tuple[list[str], bool, list[str]]:
    """(summary lines, whether the summary is complete, detail lines). Raises PageError, never partial."""
    if not isinstance(data, dict):
        raise PageError("render data must be a JSON object")
    action, scope, code = data.get("action"), data.get("scope"), data.get("code")
    page, display = data.get("page"), data.get("display") or {}
    if not isinstance(page, dict) or not isinstance(display, dict):
        raise PageError("render data needs a page object")
    paste = paste_set(str(action), str(scope), str(code), data.get("blocker"), data.get("platform"))
    # The lines the binding stored must be exactly the lines rebuilt from validated fields.
    # They stay the round's accepted legacy messages and are never printed on the page.
    if list(paste.lines) != list(data.get("paste") or []):
        raise PageError("the stored paste lines do not match the validated template")
    # The longest choice line, so the same round is complete whichever way it is answered.
    choice_words = summary_words([f"{CHOICE_BOX} {CHOICE_WORD}"])
    if action != "create":
        facts: dict = {}
        details = _action_page(data, facts)
        title, changes, stays, compare, authority, hidden, masked = _round_summary(data, facts)
        summary = [f"**{title}**", "", f"- **What changes:** {changes}", f"- **What stays the same:** {stays}",
                   f"- **Before and after:** {compare}", f"- **Authority:** {authority}"]
        if hidden:
            summary += ["", f"+{hidden} more changes in details."]
        _assert_plain(summary, "summary", masked)
        complete = (not hidden and summary_words(summary) + choice_words <= WORD_BUDGET
                    and _longest_sentence(summary) <= SENTENCE_WORDS)
        return summary, complete, details
    if _scope_token(page) != scope:
        raise PageError("the page scope does not match the paste scope")
    minor = bool(MINOR_RE.match(scope))
    releases = _versions(page)
    target = _next_minor(scope)
    details: list[str] = []
    for title, body in zip(DETAIL_SECTIONS, (
            _approvals(page, minor, releases, target),
            _phase_detail(display, minor),
            _gaps_and_cleanup(page, display, releases, minor, target),
            _details(page, display))):
        details += _section(title, body)
    summary, complete = _create_summary(page, display, releases, minor, target, choice_words)
    return summary, complete, details


def _block(summary: list[str], choice: list[str]) -> str:
    return "\n".join(_section(SECTIONS[0], summary, level=2) + _section(SECTIONS[1], choice, level=2)).rstrip()


def summary_block(data: dict) -> tuple[str, bool]:
    """(the summary to print whole in a chat message that asks nothing else, whether it is complete).

    The text is everything a page shows above its collapsed details. Two calls for the same
    round return the same text, so the binder can seal it and the turn-end observer can
    recognize it. An incomplete summary shows every authority item but passed the word or
    sentence rule (or names an item only in details), so no one-word reply counts for it.
    """
    summary, complete, _details_lines = _page_parts(data)
    return _block(summary, _choice(data, complete)), complete


def render_page(data: dict) -> str:
    """The page for one `record render --json` object. Raises PageError, never partial.

    The summary block first, then every detail inside one collapsed block. A host that does
    not render the block shows the details expanded, which stays readable.
    """
    summary, complete, details = _page_parts(data)
    body = "\n".join(details).rstrip()
    # No detail text may close the collapsed block and continue as page text.
    body = re.sub(r"(?i)</(details|summary)", r"&lt;/\1", body)
    return "\n".join([_block(summary, _choice(data, complete)), "", *DETAILS_OPEN, body, "", *DETAILS_CLOSE]) + "\n"


# --------------------------------------------------------------------------- record render output


def render_data(pending: dict, *, scope: str, blocker: int | None, display: dict | None) -> dict:
    """The canonical JSON `record render --json` prints, and the only input of render_page.

    `page` is the hashed page the code is derived from; `display` holds what the
    page shows beside it without binding it (plan titles and goals, gap counts and
    titles), so a changed title never refuses a paste.
    """
    return {
        "action": pending["action"],
        "scope": scope,
        "code": pending["code"],
        "blocker": blocker,
        "platform": pending.get("platform"),
        "shape": pending.get("shape"),
        "challenge": pending['nonce'],
        "allow_short_reply": pending.get('allow_short_reply', False),
        "paste": list(pending["paste_lines"]),
        "page": pending["page"],
        "display": display or {},
    }



def question_effect(data: dict) -> str:
    """The plain effect a box question names for this round's action."""
    action = data['action']
    effect = {
        'create': 'Start the displayed plan and carry out its listed approvals',
        'pause': 'Pause this run until you choose to resume it',
        'resume': 'Resume this run in the current session',
        'retire': 'Retire this run record and its authority',
        'amend-plan': 'Re-bind the saved run approval to the displayed plan changes without adding any authority',
        'add-plan-class': 'Add only the displayed closing approvals to this saved run without changing anything else',
        'name-gaps': 'Allow only the displayed security or high-severity gaps to be carried to the next version',
        'rebind': 'Move this saved run to the current session (and the displayed branch and start commit) without adding any approval',
        'resolve-legacy-blocker': 'Close only the displayed saved blocker on your confirmation of the displayed evidence files',
        'supplement-scope': 'Acknowledge only the displayed exact files in the reviewed historical merge',
        'permit-manifest': 'Register only the displayed dormant member publication manifest duty',
        'permit-outputs': 'Permit only the displayed exact additional publication output files',
        'permit-member-execution-paths': 'Permit only the displayed exact member execution capability',
        'permit-member-paths': 'Add only the displayed exact files to the displayed member write list',
        'correct-ci-read': 'Temporarily release only the displayed one-file read reservation',
        'correct-read': 'Temporarily release only the displayed exact read file of the displayed member',
        'reconcile-member-checkpoint': 'Accept the displayed committed checkpoint now and only the exact prospective T020 file',
        'defer-t027-unmeasured': 'Defer only the declared effort trial as unmeasured without running Claude or granting spending',
        'supplement-v415-authority': 'Approve only the displayed fixed additional scope while preserving existing approvals and global caps',
        'withdraw-implementation': 'Release only the displayed implementation claims of the displayed member without changing its branch or worktree',
        'amend-minor': 'Add only the displayed plans and exact permissions while preserving the existing run limits',
        'add-class': ("Archive each plan's own documents as soon as that plan is released, "
                      "instead of all at once when the minor closes"),
    }.get(action)
    blocker = data.get('page', {}).get('blocker') or {}
    if action == 'answer':
        effect = {
            'approval-not-covered': 'Allow the displayed action that needs your decision',
            'ci-security-change': 'Allow the displayed pipeline or security change',
            'user-edit-guard': 'Allow work to continue after reviewing the changed file',
            'destructive-outside-approval': 'Allow the displayed destructive action',
            'unreproducible-red-check': 'Decide whether work may continue after the reported failed check',
            'platform-unavailable': 'Continue after the reported platform availability issue',
            'no-progress': 'Continue the reported stalled work',
            'record-tampered': 'Review the run integrity problem before continuing',
        }.get(blocker.get('category'), 'Review the displayed issue before continuing')
    if data.get('page', {}).get('conditional_outcome') is not None:
        effect = 'Confirm the displayed full-decline outcome without a release'
    if not isinstance(effect, str):
        raise PageError(f"no question exists for approval action {action}")
    return effect


def question_data(data: dict) -> dict:
    """The one-line box question, the chat summary shown before it, and how the round is answered.

    The box is descriptive: nothing here is an invented host approval callback, and the
    page is never put inside the box.
    """
    action = data['action']
    scope = data['scope']
    effect = question_effect(data)
    blocker = data.get('page', {}).get('blocker') or {}
    conditional = data.get('page', {}).get('conditional_outcome')
    text, complete = summary_block(data)
    reply, why = _reply(data, complete)
    capture = {'reply': reply, 'direct_question_callback_supported': reply == 'click',
               'requires_genuine_prompt_submit': reply != 'click',
               'fallback': ('The click in the box records the decision.' if reply == 'click'
                            else WORD_REQUEST if reply == 'word'
                            else 'No one-word reply counts for this round.')}
    if why is not None:
        capture['reason'] = why
    value = {'header': 'Approval', 'question': question_line(effect, scope, data['challenge']),
             'challenge': data['challenge'], 'round': round_id(data['challenge']),
             'options': [{'label': 'Approve', 'description': 'Continue only with the displayed scope.'},
                         {'label': 'Decline', 'description': 'Leave the pending action unapproved.'}],
             # Most host boxes add their own free-text choice. Add this one only on a host that does not.
             'other_option': {'label': 'Other', 'description': 'Grants nothing. The round stays open.'},
             'chat_summary': text, 'summary_complete': complete}
    if action == 'create' and reply != 'none':
        shown = paste_set(action, scope, str(data.get('code')), platform=data.get('platform'))
        if shown.native or shown.shape == 'goal':
            # Optional, and only after the approval is recorded: the goal line carries no approval code.
            value['after_approval'] = {'start_goal_tracker': goal_line(scope)}
    return {**value,
            'action_scope': (conditional.get('request') if conditional is not None
                             else data.get('page', {}) if action in SCOPED_ACTIONS
                             else blocker.get('request') or {}),
            'purpose': blocker.get('purpose'), 'why': blocker.get('why'),
            'capture': capture}


def round_id(challenge: object) -> str:
    """The short round id a box question carries: the first 12 characters of the challenge."""
    if not isinstance(challenge, str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}", challenge, re.ASCII):
        raise PageError("the round challenge is not a plain id")
    return challenge[:12]


def question_line(effect: str, scope: str, challenge: object) -> str:
    """The one-line box question: the action, its scope, and the round id that binds it."""
    return f"{effect} for {scope}? (round {round_id(challenge)})"


def emit(data: dict, mode: str) -> int:
    """Print `record render` output: `question`, `json`, `page`, or (`--code-line`) the bare legacy line(s).

    Returns 0, or 2 after reporting a PageError with nothing on stdout.
    """
    if mode in ('question', 'question-unbound'):
        try:
            value = question_data(json.loads(json.dumps(data)))
        except PageError as exc:
            print(f"approval page not rendered: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(value, sort_keys=True))
        if mode == 'question-unbound':
            print('short replies are not enabled: pass --session <your session id> (not auto) to render this decision for a short reply', file=sys.stderr)
        return 0
    if mode == "json":
        print(json.dumps(data, sort_keys=True))
        return 0
    if mode == "page":
        try:
            text = render_page(json.loads(json.dumps(data)))
        except PageError as exc:
            print(f"approval page not rendered: {exc}", file=sys.stderr)
            return 2
        sys.stdout.write(text)
        return 0
    for line in data["paste"]:
        print(line)
    return 0


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="approval_page.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    render = sub.add_parser("render", help="print the page for a `record render --json` object")
    render.add_argument("source", help="a JSON file, or - for stdin")
    goal = sub.add_parser("goal-line", help="print the goal line without an approval code")
    goal.add_argument("scope")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "goal-line":
            print(goal_line(args.scope))
            return 0
        if args.source == "-":
            raw = sys.stdin.read()
        else:
            with open(args.source, encoding="utf-8") as handle:
                raw = handle.read()
        sys.stdout.write(render_page(json.loads(raw)))
        return 0
    except (OSError, ValueError) as exc:
        # PageError is a ValueError; so is a JSON decode error. Nothing was printed.
        print(f"approval page not rendered: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
