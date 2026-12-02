"""Model-agnostic AI provider layer.

* ``none`` (default): no model is called. Agents run their deterministic tools only, and the UI says so.
* ``anthropic``: calls the Anthropic Messages API over HTTPS with ANTHROPIC_API_KEY.
  Status: interface implemented; NOT exercised in this build environment (no key configured).

Data protection rules applied before anything leaves the server:
* Only context the calling user is already allowed to see is included (tools run with the user's scope).
* Student/guardian/employee names and emails are redacted to placeholders.
* Safeguarding, medical, payroll and contract data are never sent.
"""
import json
import re
import urllib.request

from ..config import config

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def provider_status():
    if config.ai_provider == "anthropic":
        if config.anthropic_api_key:
            return {"status": "configured", "detail": "Anthropic (%s) configured — connection not verified until first call" % config.ai_model}
        return {"status": "misconfigured", "detail": "SOS_AI_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set"}
    return {"status": "not configured", "detail": "No AI provider configured (SOS_AI_PROVIDER=none). Agents use rule-based tools only."}


def redact(text, names=()):
    text = EMAIL.sub("[email]", text or "")
    for i, n in enumerate(sorted({n for n in names if n and len(n) > 2}, key=len, reverse=True)):
        text = re.sub(re.escape(n), "[person-%d]" % (i + 1), text, flags=re.I)
    return text


class ProviderError(Exception):
    pass


def complete(system, user_message, max_tokens=800):
    st = provider_status()
    if st["status"] != "configured":
        raise ProviderError(st["detail"])
    body = json.dumps({"model": config.ai_model, "max_tokens": max_tokens, "system": system,
                       "messages": [{"role": "user", "content": user_message}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, method="POST", headers={
        "content-type": "application/json", "x-api-key": config.anthropic_api_key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode())
    except Exception as e:  # network/auth errors are reported, never faked
        raise ProviderError("AI provider call failed: %s" % e)
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
