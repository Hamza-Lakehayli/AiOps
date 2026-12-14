"""Optional NVIDIA NIM readiness check and bounded chat transport."""

import argparse
import json
import os
from pathlib import Path

import httpx

URL = "https://integrate.api.nvidia.com/v1/chat/completions"
MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def _api_key():
    """Read only the NVIDIA key, without exporting project secrets to child processes."""
    token = os.environ.get("NVIDIA_API_KEY", "").strip()
    if token:
        return token
    try:
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return ""
    for line in lines:
        name, sep, value = line.partition("=")
        if sep and name.strip() == "NVIDIA_API_KEY":
            value = value.strip()
            if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
                return value[1:-1]
            return value
    return ""


def _key_status(token):
    if not token:
        return "missing_key"
    if not token.isascii() or not token.isprintable() or " " in token:
        return "invalid_key_format"
    return "configured"


def chat(messages, timeout=20):
    token = _api_key()
    readiness = _key_status(token)
    if readiness != "configured" or messages is None:
        return readiness, None
    body = dict(model=MODEL, messages=messages, stream=False, max_tokens=128,
                chat_template_kwargs=dict(enable_thinking=False))
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            response = client.post(URL, headers={"Authorization":"Bearer "+token}, json=body)
        if response.status_code != 200:
            return {202:"pending", 401:"unauthorized", 403:"forbidden", 404:"model_not_found",
                    429:"rate_limited"}.get(response.status_code, "unavailable"), None
        content = response.json()["choices"][0]["message"]["content"]
        return ("connected", content) if isinstance(content, str) and content.strip() else ("invalid_response", None)
    except httpx.TimeoutException:
        return "timeout", None
    except httpx.HTTPError:
        return "unavailable", None
    except (KeyError, IndexError, TypeError, ValueError):
        return "invalid_response", None


def status(probe=False):
    if not probe:
        return _key_status(_api_key())
    return chat([dict(role="user", content="Reply only with OK.")])[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "probe"])
    result = status(parser.parse_args().command == "probe")
    print(json.dumps(dict(model=MODEL, status=result)))
    raise SystemExit(0 if result in ("configured", "connected") else 1)
