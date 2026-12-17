import json
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

TRACE_FILE = Path(__file__).parent.parent / "logs" / "trace.jsonl"
TRACE_FILE.parent.mkdir(exist_ok=True)


class JsonTraceHandler(BaseCallbackHandler):
    """一次请求=一行json"""

    def __init__(self, thread_id: str = "-"):
        self.trace_id = uuid.uuid4().hex[:8]
        self.t0 = time.time()
        self.spans, self.events = {}, []
        self.thread_id = thread_id
        self.model_calls = self.tool_calls = 0
        self.prompt_tokens = self.completion_tokens = 0

    def _start(self, run_id, kind, name, extra=None):
        self.spans[str(run_id)] = {"kind": kind, "name": name, "t0": time.time(), "data": extra or {}}

    def _end(self, run_id, extra=None):
        span = self.spans.pop(str(run_id), None)
        if not span:
            return
        span["ms"] = round((time.time() - span.pop("t0")) * 1000)
        span["data"].update(extra or {})
        self.events.append(span)

    """
    def f(**kw):
    print(kw)
f(a=1, b="x", c=[1,2])     # {'a': 1, 'b': 'x', 'c': [1, 2]}
    """

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, **kw):
        node = (metadata or {}).get("langgraph_node") or "chain"
        self._start(run_id, "node", node)

    def on_chain_end(self, outpus, *, run_id, parent_run_id=None, **kw):
        self._end(run_id)

    def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, metadata=None, **kw):
        self.model_calls += 1
        self._start(run_id, "model", "chat", {"message_in": len(messages[0] if messages else 0)})

    def on_llm_end(self, response, *, run_id, **kw):
        data = {}
        try:
            msg = response.generations[0][0].message
            meta = getattr(msg, "response_metadata", {}) or {}
            data = {
                "prompt_tokens": meta.get("prompt_eval_count") or 0,
                "completion_tokens": meta.get("eval_count") or 0,
                "tool_calls": len(getattr(msg, "tool_calls", []))
            }
            self.prompt_tokens += data["prompt_tokens"]
            self.completion_tokens += data["completion_tokens"]
        except Exception:
            pass
        self._end(run_id, data)

    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, inputs=None, **kw):
        self.tool_calls += 1
        self._start(run_id, "tool", (serialized or {}).get("name", "tool"), {"input": (input_str or "")[:200]})

    def on_tool_end(self, output, *, run_id, **kw):
        text = str(output)
        self._end(run_id, {"output_chars": len(text), "output": text[:200]})

    def flush(self):
        record = {
            "trace_id": self.trace_id,
            "thread_id": self.thread_id,
            "ts": datetime.now().isoformat(timespec="seconds"),
            "total_ms": round((time.time() - self.t0) * 1000),
            "model_calls": self.model_calls,
            "tool_calls": self.tool_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "steps": self.events,
        }
        with TRACE_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
