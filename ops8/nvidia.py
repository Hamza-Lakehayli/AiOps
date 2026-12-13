"""Optional NVIDIA NIM readiness check and bounded chat transport."""

import argparse
import json
import os

import httpx

URL = "https://integrate.api.nvidia.com/v1/chat/completions"
MODEL = "nvidia/nemotron-3-ultra-550b-a55b"


def chat(messages, timeout=20):
    token = os.environ.get("NVIDIA_API_KEY", "").strip()
    if not token:
        return "missing_key", None
    if not token.isascii() or not token.isprintable() or " " in token:
        return "invalid_key_format", None
    if messages is None:
        return "configured", None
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
    messages = [dict(role="user", content="Reply only with OK.")] if probe else None
    return chat(messages)[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "probe"])
    result = status(parser.parse_args().command == "probe")
    print(json.dumps(dict(model=MODEL, status=result)))
    raise SystemExit(0 if result in ("configured", "connected") else 1)
