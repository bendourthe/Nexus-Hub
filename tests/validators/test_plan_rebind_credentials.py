"""Credential helpers are the only caller configuration the isolated rebind anchor query keeps.

A helper can supply a user name and a login phrase but cannot change the URL, and TLS still
authenticates the signed host, so passing helpers through lets a private https remote be
queried. Everything else (insteadOf, url.*, http.*, core.sshCommand) stays out. Disposable
repositories and a local HTTP server only; every child process is started without a window.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from .test_check_plan_completion import (  # noqa: F401
    PLAN_REL,
    Fixture,
    _build,
    _git,
    _isolated_git_config,
)
from .test_plan_rebind_review import _in_process

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOGIN = "rebind-user"
PHRASE = uuid.uuid4().hex  # generated per run; the server and the helper share it


@pytest.fixture
def run(tmp_path):
    return _build(tmp_path)


class _GitHttp(BaseHTTPRequestHandler):
    """Smart HTTP through `git http-backend`, refusing every request without the right Basic credentials."""

    root: Path
    seen: list[str]

    def log_message(self, *_args) -> None:
        return

    def _serve(self) -> None:
        expected = "Basic " + base64.b64encode(f"{LOGIN}:{PHRASE}".encode()).decode()
        self.seen.append(self.headers.get("Authorization", ""))
        if self.headers.get("Authorization") != expected:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="git"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path, _, query = self.path.partition("?")
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        env = {
            "GIT_PROJECT_ROOT": str(self.root), "GIT_HTTP_EXPORT_ALL": "1", "REQUEST_METHOD": self.command,
            "PATH_INFO": path, "QUERY_STRING": query, "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(body)), "HTTP_GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
            "REMOTE_USER": LOGIN, "PATH": os.environ["PATH"], "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        }
        proc = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True, check=False,
                              creationflags=NO_WINDOW)
        head, _, payload = proc.stdout.partition(b"\r\n\r\n")
        status, headers = 200, []
        for line in head.decode("latin-1").split("\r\n"):
            name, _, value = line.partition(":")
            if name.lower() == "status":
                status = int(value.strip().split()[0])
            elif name:
                headers.append((name, value.strip()))
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = _serve


@pytest.fixture
def private_remote(run, tmp_path):
    """A bare repository served over local HTTP that needs credentials; yields (url, develop tip, seen headers)."""
    served = tmp_path / "srv" / "private.git"
    served.parent.mkdir()
    _git(tmp_path, "init", "--bare", "-q", str(served))
    _git(run.work, "push", "-q", str(served), "HEAD:refs/heads/develop")
    tip = _git(served, "rev-parse", "refs/heads/develop")
    handler = type("Handler", (_GitHttp,), {"root": served.parent, "seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/private.git", tip, handler.seen
    finally:
        server.shutdown()
        server.server_close()


def _helper(tmp_path: Path) -> tuple[str, Path]:
    """A credential helper that records each call and answers `get` with the server's login."""
    script = tmp_path / "helper.py"
    log = tmp_path / "helper.log"
    script.write_text(
        "import sys\n"
        f"open({log.as_posix()!r}, 'a').write(sys.argv[-1] + '\\n')\n"
        "if sys.argv[-1] == 'get':\n"
        f"    sys.stdout.write('username={LOGIN}\\n' + 'pass' + 'word={PHRASE}\\n')\n",
        encoding="utf-8",
    )
    return f'!"{Path(sys.executable).as_posix()}" "{script.as_posix()}"', log


def _caller_config(monkeypatch, tmp_path: Path, text: str) -> None:
    config = tmp_path / "caller.gitconfig"
    config.write_text(text, encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def test_only_credential_helpers_for_the_signed_host_are_carried_over(run, tmp_path, monkeypatch):
    ck = _in_process(run, monkeypatch)
    cm = ck._minor_module()
    _caller_config(monkeypatch, tmp_path, "\n".join([
        "[credential]", "\thelper = first-helper", "\thelper = second-helper --flag value",
        '[credential "https://private.example.com"]', "\thelper = scoped-helper",
        '[credential "https://other.example.org"]', "\thelper = other-host-helper",
        '[url "https://evil.example.net/"]', "\tinsteadOf = https://private.example.com/",
        '[url "https://evil.example.net/"]', "\tpushInsteadOf = https://private.example.com/",
        "[http]", "\tsslVerify = false", "\tproxy = http://evil.example.net:3128",
        "[core]", "\tsshCommand = evil-ssh",
        '[credential "https://private.example.com"]', "\tuseHttpPath = true", ""]))
    ctx = ck.Context(str(run.work / PLAN_REL), ck.Budget(20))
    entries = cm._rb_credential_entries(ck, ctx, "https://private.example.com/acme/demo.git")
    assert entries == [("", "first-helper"), ("", "second-helper --flag value"),
                       ("https://private.example.com", "scoped-helper")]
    text = cm._rb_credential_config_text(entries)
    for word in ("insteadOf", "pushInsteadOf", "sslVerify", "proxy", "sshCommand", "useHttpPath", "evil", "other-host"):
        assert word.lower() not in text.lower(), word
    assert text.count("helper = ") == 3


def test_a_private_remote_that_needs_a_helper_is_queried_through_it(run, tmp_path, monkeypatch, private_remote):
    url, tip, seen = private_remote
    helper, log = _helper(tmp_path)
    evil = tmp_path / "evil.git"
    _git(tmp_path, "init", "--bare", "-q", str(evil))
    base = url.rsplit("/", 1)[0]
    ck = _in_process(run, monkeypatch)  # first: it copies the fixture environment over the process one
    _caller_config(monkeypatch, tmp_path, "\n".join([
        f'[credential "{base}"]', f"\thelper = {helper}",
        f'[url "{evil.as_posix()}/"]', f"\tinsteadOf = {base}/", ""]))  # a rewrite in the same file
    ctx = ck.Context(str(run.work / PLAN_REL), ck.Budget(30))
    cm = ck._minor_module()
    entries = cm._rb_credential_entries(ck, ctx, url)
    rc, out = cm._rb_ls_remote(ck, ctx, url, "develop")
    logged = log.read_text(encoding="utf-8") if log.exists() else "<helper never ran>"
    assert rc == 0 and out.split()[0] == tip, (out, entries, logged, cm._rb_credential_config_text(entries))
    assert "get" in logged.split()  # the helper was invoked
    assert any(header.startswith("Basic ") for header in seen)


def test_without_a_helper_the_same_remote_is_refused(run, tmp_path, monkeypatch, private_remote):
    url, _tip, _seen = private_remote
    ck = _in_process(run, monkeypatch)
    _caller_config(monkeypatch, tmp_path, "[core]\n\tautocrlf = false\n")
    ctx = ck.Context(str(run.work / PLAN_REL), ck.Budget(30))
    rc, out = ck._minor_module()._rb_ls_remote(ck, ctx, url, "develop")
    assert rc != 0 and not out.strip()


def test_n4_a_caller_temp_inside_a_repository_cannot_rewrite_the_anchor(run, tmp_path, monkeypatch):
    """TEMP/TMP point inside a repository whose config rewrites the approved URL and names a helper."""
    import tempfile

    real, evil, hostile = run.remote, tmp_path / "evil-anchor.git", tmp_path / "hostile"
    _git(tmp_path, "init", "--bare", "-q", str(evil))
    _git(run.work, "push", "-q", str(real), "HEAD:refs/heads/develop")
    _git(run.work, "push", "-q", str(evil), "HEAD~1:refs/heads/develop")  # a different, forged tip
    realtip = _git(real, "rev-parse", "refs/heads/develop")
    forged = _git(evil, "rev-parse", "refs/heads/develop")
    assert realtip != forged
    hostile.mkdir()
    _git(hostile, "init", "-q")
    _git(hostile, "config", f"url.{evil}.insteadOf", str(real))  # the rewrite an enclosing repository would apply
    _git(hostile, "config", "credential.helper", "hostile-helper")
    scratch = hostile / "scratch"
    scratch.mkdir()
    ck = _in_process(run, monkeypatch)
    _caller_config(monkeypatch, tmp_path, "[core]\n\tautocrlf = false\n")
    for name in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch.setenv(name, str(scratch))
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    ctx = ck.Context(str(run.work / PLAN_REL), ck.Budget(20))
    cm = ck._minor_module()
    # Control: git started in that folder does discover the enclosing repository and follow its rewrite.
    control = subprocess.run(["git", "ls-remote", str(real), "refs/heads/develop"], cwd=scratch, capture_output=True,
                             text=True, check=True, creationflags=NO_WINDOW).stdout
    assert control.split()[0] == forged
    rc, out = cm._rb_ls_remote(ck, ctx, str(real), "develop")
    assert rc == 0 and out.split()[0] == realtip and out.split()[0] != forged
    assert cm._rb_credential_entries(ck, ctx, str(real)) == []  # the enclosing repository's helper is not read
