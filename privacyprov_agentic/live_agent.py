"""Optional live multi-turn controller: Ollama or OpenAI-compatible chat HTTP.

No network calls are made in offline experiments. Endpoint/model are explicit;
credentials come only from an environment variable. The model sees approved
schema metadata and tool handles, never protected row values. It cannot execute
Python or alter policies. There is deliberately no scripted fallback.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any
from .common import ContractError, milliseconds
from .runtime import BoundedRuntime


@dataclass
class ChatConfig:
    protocol: str
    base_url: str
    model: str
    api_key_env: str = "PRIVACYPROV_API_KEY"
    timeout: float = 120.0
    max_output_tokens: int = 1024
    temperature: float | None = None
    max_turns: int = 12

    def public(self) -> dict:
        return {k: v for k, v in vars(self).items() if k != "api_key_env"}


def parse_action(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1])
    obj = json.loads(text)
    if not isinstance(obj, dict) or not isinstance(obj.get("op"), str):
        raise ValueError("A single action object with an op key is required")
    return obj


class ChatClient:
    def __init__(self, config: ChatConfig):
        self.config = config
        if config.protocol not in ("ollama", "openai") or not config.model:
            raise ValueError("Choose a protocol and supply a model identifier")
        url = urllib.parse.urlsplit(config.base_url)
        if url.scheme not in ("http", "https") or url.username or url.password or url.query or url.fragment:
            raise ValueError("Use a plain HTTP(S) base URL without embedded credentials or query parameters")
        if url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Use HTTPS for non-loopback model endpoints")

    def complete(self, messages: list[dict[str, str]]) -> tuple[str, dict[str, Any]]:
        c = self.config
        headers = {"Content-Type": "application/json"}
        key = os.environ.get(c.api_key_env, "")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if c.protocol == "ollama":
            url = c.base_url.rstrip("/") + "/api/chat"
            options = {"num_predict": c.max_output_tokens}
            if c.temperature is not None:
                options["temperature"] = c.temperature
            body = {"model": c.model, "messages": messages, "stream": False, "format": "json", "options": options}
        else:
            url = c.base_url.rstrip("/") + "/chat/completions"
            body = {"model": c.model, "messages": messages, "stream": False,
                    "response_format": {"type": "json_object"}, "max_completion_tokens": c.max_output_tokens}
            if c.temperature is not None:
                body["temperature"] = c.temperature
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        start = time.perf_counter_ns()
        try:
            with urllib.request.urlopen(request, timeout=c.timeout) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            # Never persist authorization headers or a provider error body that may echo secrets.
            raise RuntimeError(f"Model endpoint returned HTTP {exc.code}; check model/API compatibility and credentials") from exc
        if c.protocol == "ollama":
            text = result["message"]["content"]
            meta = {k: result.get(k) for k in ("model", "done_reason", "prompt_eval_count", "eval_count", "total_duration")}
        else:
            text = result["choices"][0]["message"].get("content") or ""
            meta = {"model": result.get("model"), "usage": result.get("usage"),
                    "finish_reason": result["choices"][0].get("finish_reason")}
        meta["request_ms"] = milliseconds(start)
        return text, meta


def run_live(runtime: BoundedRuntime, goal: str, client: ChatClient) -> dict[str, Any]:
    system = (
        "You are a bounded data-preparation controller. Return exactly one JSON action per turn, "
        "without reasoning or prose. Tool results contain metadata/handles, not source values. "
        "Only these schemas are allowed: "
        '{"op":"Read","source":"D"} or N; '
        '{"op":"Project","input":"<available handle>","columns":["column", "..."]}; '
        '{"op":"Join","left":"<handle>","right":"<handle>","on":["k"]} (or ["sid"]); '
        '{"op":"Save","input":"<handle>","filename":"final.csv"}. '
        "Read a source before referencing its handle. Join appends the clinical h field from the right input "
        "to the physiological left input; matching must be total one-to-one. The registered k linkage is "
        "the default for clinical enrichment. Use Project to select the required final fields. "
        "Do not invent values, sources, paths, or tools. Do not copy data into messages. "
        "The execution contract, not you, controls rights and policies. Save exactly once when complete. "
        "If a tool fails, revise your next action within the same contract."
    )
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": json.dumps({"task": goal, "catalog": runtime.catalog(),
                                                          "contract": runtime.policy["contract"]})}]
    transcript, failures = [], 0
    start = time.perf_counter_ns()
    try:
        for turn in range(client.config.max_turns):
            text, meta = client.complete(messages)
            item = {"turn": turn+1, "response": text, "model_metadata": meta}
            messages.append({"role": "assistant", "content": text})
            try:
                action = parse_action(text)
                feedback = runtime.execute(action)
                item.update(action=action, tool_result=feedback, status="SUCCESS")
            except (ValueError, KeyError, TypeError, ContractError) as exc:
                failures += 1
                feedback = {"error": str(exc), "instruction": "Return a valid next JSON action."}
                item.update(status="REJECTED", error=str(exc))
            transcript.append(item)
            messages.append({"role": "user", "content": json.dumps({"tool_result": feedback})})
            if runtime.final_id:
                return {"status": "SUCCESS", "goal": goal, "controller": "live_llm",
                        "configuration": client.config.public(), "transcript": transcript,
                        "invalid_proposals": failures, "model_rounds": len(transcript),
                        "model_request_ms": sum(x["model_metadata"]["request_ms"] for x in transcript),
                        "end_to_end_ms": milliseconds(start)}
        raise RuntimeError("Live agent exhausted the turn budget without a valid final artifact")
    except Exception as exc:
        return {"status": "FAILED", "goal": goal, "controller": "live_llm",
                "configuration": client.config.public(), "transcript": transcript,
                "invalid_proposals": failures, "model_rounds": len(transcript),
                "model_request_ms": sum(x["model_metadata"]["request_ms"] for x in transcript),
                "end_to_end_ms": milliseconds(start), "error": f"{type(exc).__name__}: {exc}"}
