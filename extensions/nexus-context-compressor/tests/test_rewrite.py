"""Command-rewrite decision contract (0 allow / 1 passthrough / 2 deny / 3 ask)."""

from __future__ import annotations

import json
from pathlib import Path

from nexus_context_compressor.rewrite import (
    ALLOW,
    ASK,
    DENY,
    PASSTHROUGH,
    ADVICE,
    HostPermissions,
    advise,
    decide,
    load_host_permissions,
    split_segments,
)


def test_default_with_a_proposed_rewrite_is_ask_never_allow() -> None:
    code, stdout = decide("echo hi", proposed="echo hello")
    assert code == ASK
    assert code != ALLOW
    assert stdout == "echo hello"


def test_no_proposed_rewrite_is_passthrough() -> None:
    code, stdout = decide("git status")
    assert code == PASSTHROUGH
    assert stdout == ""


def test_host_deny_beats_allow() -> None:
    perms = HostPermissions(deny=("rm",), allow=("rm",))
    code, _ = decide("rm -rf /tmp/x", perms, proposed="rm -rf /tmp/x")
    assert code == DENY


def test_compound_command_requires_every_segment_allowed() -> None:
    perms = HostPermissions(allow=("echo",))
    code, _ = decide("echo a && rm -rf /tmp/x", perms, proposed="echo a")
    assert code == ASK
    code, _ = decide("echo a && echo b", perms, proposed="echo a && echo b")
    assert code == ALLOW


def test_split_ignores_pipes_inside_quotes() -> None:
    parts = split_segments('echo "a | b" && true')
    assert parts == ['echo "a | b"', "true"]


def test_bash_wrapped_host_deny_wins() -> None:
    perms = HostPermissions(deny=("Bash(curl *)",), allow=("Bash(curl *)",))
    code, _ = decide("curl https://example.invalid", perms, proposed="curl https://example.invalid")
    assert code == DENY


def test_load_host_permissions_from_json(tmp_path: Path) -> None:
    path = tmp_path / "perms.json"
    path.write_text(
        json.dumps({"permissions": {"deny": ["curl"], "ask": ["git push"], "allow": ["git status"]}}),
        encoding="utf-8",
    )
    perms = load_host_permissions(path)
    assert perms.deny == ("curl",)
    assert decide("curl https://example.invalid", perms)[0] == DENY


def test_advise_fires_for_a_raw_page_fetch_and_never_names_the_url() -> None:
    for command in (
        "curl https://example.org/?token=CANARY",
        "curl -sSL https://example.org",
        "wget -qO- https://example.org/?token=CANARY",
        "wget -O - https://example.org",
        "echo hi && curl https://example.org",
    ):
        text = advise(command)
        assert text == ADVICE, command
        assert "CANARY" not in text and "example.org" not in text and "http" not in text


def test_advise_is_silent_for_contained_or_non_fetch_commands() -> None:
    for command in (
        "curl https://example.org | head",
        "curl https://example.org | jq .",
        "curl -o page.html https://example.org",
        "curl -sSLo page.html https://example.org",
        "curl -O https://example.org/file",
        "curl https://example.org > page.html",
        "wget https://example.org/file.zip",
        "curl -X POST https://api.example.org",
        "curl -d a=b https://api.example.org",
        "curl ftp://example.org",
        "git status",
        "ls -la",
        "",
    ):
        assert advise(command) is None, command


def test_advise_does_not_change_the_decision() -> None:
    assert decide("curl https://example.org") == (PASSTHROUGH, "")
    perms = HostPermissions(deny=("curl",))
    assert decide("curl https://example.org", perms)[0] == DENY
