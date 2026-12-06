"""Credential-free checks of the live T027 transport and one-shot reservation."""
import json

import pytest

from scripts.dev import t027_budget as budget, t027_live as live, t027_messages as messages
from scripts.dev import t027_provider as provider


def body():
    return {"model": messages.MODEL, "messages": [{"role": "user", "content": "fixture"}],
            "max_tokens": 512, "output_config": {"effort": "max"}}


def test_native_refusal_precedes_key_and_network(tmp_path, monkeypatch):
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    receipt = "b" * 64
    db = budget.experiment_ledger(receipt, budget.enroll_ledger())
    def denied(*_):
        raise budget.Refused("historical or foreign receipt")
    monkeypatch.setattr(live, "verify", denied)
    monkeypatch.setattr(provider.http.client, "HTTPSConnection", lambda *_a, **_kw: pytest.fail("network"))
    sender = provider.AnthropicSender(tmp_path, receipt)
    with pytest.raises(budget.Refused, match="foreign receipt"):
        messages.dispatch(db, "A", body(), sender)


@pytest.mark.parametrize("status", [200, 302, 429])
def test_fixed_destination_no_tls_keylog_or_redispatch(tmp_path, monkeypatch, status):
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    receipt = "c" * 64
    commitment = budget.enroll_ledger()
    db = budget.experiment_ledger(receipt, commitment)
    monkeypatch.setattr(live, "verify", lambda *_: {"ledger_commitment": commitment})
    monkeypatch.setenv(live.PILOT_KEY, "fixture-only")
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "never-create"))
    calls = []
    class Response:
        payload = None
        def read(self, maximum):
            if self.payload is not None:
                return json.dumps(self.payload).encode()
            return json.dumps({"model": messages.MODEL, "type": "message", "content": [],
                 "usage":{"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 0,
                          "cache_creation_input_tokens": 0, "service_tier": "standard"}}).encode()
    class Connection:
        def __init__(self, host, *, timeout, context):
            assert host == "api.anthropic.com" and timeout > 0
            assert context.check_hostname and context.keylog_filename is None
        def request(self, method, path, body, headers):
            assert method == "POST" and path in ("/v1/messages/count_tokens", "/v1/messages")
            assert headers["x-api-key"] == "fixture-only"
            sent = json.loads(body)
            if path.endswith("count_tokens"):
                assert set(sent) <= messages.COUNT_FIELDS and "max_tokens" not in sent
                assert sent["output_config"] == {"effort": "max"}
            else:
                assert sent["inference_geo"] == "global"
            calls.append(path)
            self.path = path
        def getresponse(self):
            response = Response()
            counting = self.path.endswith("count_tokens")
            response.status = 200 if counting else status
            response.payload = {"input_tokens": 5} if counting else None
            return response
        def close(self):
            pass
    monkeypatch.setattr(provider.http.client, "HTTPSConnection", Connection)
    sender = provider.AnthropicSender(tmp_path, receipt)
    if status == 200:
        messages.dispatch(db, "A", body(), sender)
    else:
        with pytest.raises(budget.Refused, match=str(status)):
            messages.dispatch(db, "A", body(), sender)
    with pytest.raises(budget.Refused):
        sender.send_reserved(db, "A", 1, messages.prepare(body()), 1)
    assert calls == ["/v1/messages/count_tokens", "/v1/messages"]
    with budget.transaction(db) as conn:
        reserved, = conn.execute("SELECT reserved FROM calls WHERE id=1").fetchone()
    assert reserved == messages.reservation(5, 512) < messages.reservation(None, 512)
    assert not (tmp_path / "never-create").exists()


def test_an_oversized_thinking_budget_is_refused_before_any_network(tmp_path, monkeypatch):
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    receipt = "d" * 64
    commitment = budget.enroll_ledger()
    db = budget.experiment_ledger(receipt, commitment)
    monkeypatch.setattr(live, "verify", lambda *_: {"ledger_commitment": commitment})
    monkeypatch.setenv(live.PILOT_KEY, "fixture-only")
    monkeypatch.setattr(provider.http.client, "HTTPSConnection", lambda *_a, **_kw: pytest.fail("network"))
    request = {**body(), "thinking": {"type": "enabled", "budget_tokens": 512}}
    with pytest.raises(budget.Refused, match="Thinking budget"):
        messages.dispatch(db, "A", request, provider.AnthropicSender(tmp_path, receipt))
    with budget.transaction(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM calls").fetchone() == (0,)


def _fake_verifier(tmp_path, monkeypatch, *, tracked, installed_override=None, old_verifier=False):
    """Run verify() against this checkout with a fake command runner; no native session is used."""
    receipt, head = "e" * 64, "a" * 40
    monkeypatch.setenv("CODEX_SESSION_ID", "s")
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    scripts = tmp_path / ".nexus-hub" / "scripts"
    scripts.mkdir(parents=True)
    for name in live.INSTALLED_VERIFIER:
        (scripts / name).write_bytes((installed_override or {}).get(name, (live.ROOT / "scripts" / name).read_bytes()))

    def fake(*command, binary=False):
        if "verify-t027-live" in command:
            if old_verifier:
                raise budget.Refused("Required local check failed: python -I")
            return json.dumps({"reviewed_head": head, "receipt": receipt, "ledger_commitment": "b" * 64})
        if "--show-toplevel" in command:
            return str(live.ROOT)
        if command[-2:] == ("rev-parse", "HEAD"):
            return head
        if "status" in command:
            return ""
        if "--name-only" in command:
            return "\n".join(tracked)
        if "ls-tree" in command:
            return "x" if command[-1] == "scripts/__init__.py" else ""
        if "cat-file" in command:
            return (live.ROOT / command[-1].split(":", 1)[1]).read_bytes()
        raise AssertionError(command)

    monkeypatch.setattr(live, "checked", fake)
    return lambda: live.verify(tmp_path, receipt)


TRACKED_ROOT = ["scripts", "tests", "catalog"]


def test_verify_accepts_the_reviewed_install(tmp_path, monkeypatch):
    assert _fake_verifier(tmp_path, monkeypatch, tracked=TRACKED_ROOT)()["reviewed_head"] == "a" * 40


def test_verify_refuses_a_stale_installed_verifier(tmp_path, monkeypatch):
    run = _fake_verifier(tmp_path, monkeypatch, tracked=TRACKED_ROOT,
                         installed_override={"completion_minor.py": b"# older install\n"})
    with pytest.raises(budget.Refused, match="install Nexus-Hub from revision a{40} first"):
        run()


def test_verify_names_the_install_order_when_the_verifier_is_too_old(tmp_path, monkeypatch):
    with pytest.raises(budget.Refused, match="merge the reviewed change, reinstall"):
        _fake_verifier(tmp_path, monkeypatch, tracked=TRACKED_ROOT, old_verifier=True)()


def test_verify_refuses_an_untracked_importable_package_at_the_root(tmp_path, monkeypatch):
    with pytest.raises(budget.Refused, match="Untracked importable module at the repository root: scripts"):
        _fake_verifier(tmp_path, monkeypatch, tracked=["tests", "catalog"])()


def test_verify_refuses_a_set_pythonpath(tmp_path, monkeypatch):
    run = _fake_verifier(tmp_path, monkeypatch, tracked=TRACKED_ROOT)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    with pytest.raises(budget.Refused, match="PYTHONPATH must be unset"):
        run()


@pytest.mark.parametrize("suffix", [".pyc", ".pyw"])
def test_verify_refuses_a_stray_compiled_or_windowed_module_at_the_root(tmp_path, monkeypatch, suffix):
    stray = live.ROOT / ("zz_t027_probe" + suffix)
    stray.write_bytes(b"")
    try:
        with pytest.raises(budget.Refused, match="zz_t027_probe"):
            _fake_verifier(tmp_path, monkeypatch, tracked=TRACKED_ROOT)()
    finally:
        stray.unlink()


def test_a_count_above_the_standard_price_size_is_refused_before_reserving(tmp_path, monkeypatch):
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    receipt = "f" * 64
    commitment = budget.enroll_ledger()
    db = budget.experiment_ledger(receipt, commitment)
    monkeypatch.setattr(live, "verify", lambda *_: {"ledger_commitment": commitment})
    monkeypatch.setenv(live.PILOT_KEY, "fixture-only")
    monkeypatch.setattr(provider.AnthropicSender, "_post", staticmethod(lambda *_a: {"input_tokens": 200_001}))
    with pytest.raises(budget.Refused, match="standard-price"):
        messages.dispatch(db, "A", body(), provider.AnthropicSender(tmp_path, receipt))
    with budget.transaction(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM calls").fetchone() == (0,)
