"""Direct Anthropic Messages transport for a reserved T027 request."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import ssl

from .t027_budget import Refused, claim_request, experiment_ledger
from .t027_messages import CONTEXT, COUNT_FIELDS, prepare, reservation

MAX_RESPONSE = 8 * 1024 * 1024
# Inputs above this size are billed at a long-context rate; the comparison never needs them.
STANDARD_CONTEXT = 200_000


class AnthropicSender:
    """One attempt per request. A transport failure stops the entire comparison."""

    def __init__(self, controller, receipt):
        self.controller = controller
        self.receipt = receipt
        self.stopped = False
        self.counted: dict[str, int] = {}

    def _authorized(self, path, request):
        from .t027_live import verify
        if self.stopped:
            raise Refused("The experiment transport has stopped")
        proof = verify(self.controller, self.receipt)
        if path != experiment_ledger(self.receipt, proof["ledger_commitment"]):
            raise Refused("Foreign experiment ledger")
        checked = prepare({k: v for k, v in request.items() if k != "inference_geo"})
        if checked != request:
            raise Refused("Request differs from qualified billing terms")
        thinking = request.get("thinking")
        budget_tokens = thinking.get("budget_tokens") if isinstance(thinking, dict) else None
        if budget_tokens is not None and (type(budget_tokens) is not int or budget_tokens >= request["max_tokens"]):
            raise Refused("Thinking budget must be an integer below the output maximum")

    @staticmethod
    def _digest(request) -> str:
        return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()

    @staticmethod
    def _key() -> str:
        key = os.environ.get("NEXUS_PILOT_ANTHROPIC_API_KEY")
        if not key:
            raise Refused("The dedicated pilot key is unavailable")
        return key

    def count_input(self, path, request) -> int:
        """Count the exact outbound request with the free counting endpoint before it is reserved."""
        self._authorized(path, request)
        body = {k: v for k, v in request.items() if k in COUNT_FIELDS}
        result = self._post("/v1/messages/count_tokens", body, self._key(), "count")
        counted = result.get("input_tokens")
        if set(result) != {"input_tokens"} or type(counted) is not int or not 0 <= counted <= CONTEXT:
            raise Refused("Invalid token count response")
        if counted > STANDARD_CONTEXT:
            raise Refused("Request exceeds the standard-price input size")
        self.counted[self._digest(request)] = counted
        return counted

    def send_reserved(self, path, arm, call, request, amount):
        # Leave the sender stopped unless every network and decoding step succeeds.
        self._authorized(path, request)
        self.stopped = True
        counted = self.counted.pop(self._digest(request), None)
        if counted is None or amount != reservation(counted, request["max_tokens"]):
            raise Refused("Reservation does not match the counted request")
        role = "parent" if request["tools"] else "reviewer"
        effort = request.get("output_config", {}).get("effort")
        if effort != ("high" if arm == "B" and role == "reviewer" else "max"):
            raise Refused("Observed request effort differs from the experiment arm")
        thinking = json.dumps(request.get("thinking"), sort_keys=True, separators=(",", ":"))
        claim_request(path, self.receipt, arm, call, amount, role, effort, thinking)
        # The sender stays stopped until dispatch has verified and settled this call.
        return self._post("/v1/messages", request, self._key(), "reserved")

    def release(self) -> None:
        """Called by dispatch only after the call's cost is settled."""
        self.stopped = False

    @staticmethod
    def _post(endpoint: str, body: dict, key: str, what: str) -> dict:
        # Avoid the default-context helper's opt-in TLS key logging. A long non-streamed answer
        # at maximum effort can exceed two minutes, so allow the SDKs' default of ten.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        connection = http.client.HTTPSConnection("api.anthropic.com", timeout=600, context=context)
        try:
            connection.request("POST", endpoint, body=json.dumps(body).encode(),
                               headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                        "Content-Type": "application/json", "Accept": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise Refused(f"Anthropic refused the {what} request (HTTP {response.status})")
            data = response.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                raise Refused("Provider response exceeds the qualified size")
            result = json.loads(data)
            if not isinstance(result, dict):
                raise Refused("Invalid provider response")
        except (OSError, ValueError, http.client.HTTPException) as exc:
            if isinstance(exc, Refused):
                raise
            raise Refused(f"The {what} request ended without a verified response") from None
        finally:
            connection.close()
        return result
