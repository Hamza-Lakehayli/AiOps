"""Local chat transport for the live console; the frozen V8 time budget is separate."""

import httpx

MODEL = "qwen3.5:4b"


def local(messages):
    body = dict(model=MODEL,stream=False,think=False,format="json",messages=messages,
                options=dict(temperature=0,num_predict=128))
    with httpx.Client(trust_env=False,timeout=75) as client:
        response = client.post("http://127.0.0.1:11434/api/chat",json=body)
        response.raise_for_status()
        return response.json()["message"]["content"]
