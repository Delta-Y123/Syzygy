"""Private, bounded snapshots of text actually returned by each model call."""
from copy import deepcopy
from threading import Lock
from time import monotonic

MAX_CAPTURE_CHARS = 1_000_000


class CallCapture:
    def __init__(self, path, writer, model, role=None):
        self.path, self.writer = path, writer
        self.lock = Lock()
        self.frozen = False
        self.last_saved = 0
        self.data = {"model": model, "response_id": None, "reasoning_text": "", "output_text": "",
                     "events_received": 0, "text_truncated": False, "terminal_status": None}
        if role:
            self.data["role"] = role

    def _append(self, field, text):
        if not isinstance(text, str) or not text:
            return
        total = len(self.data["reasoning_text"]) + len(self.data["output_text"])
        if total + len(text) > MAX_CAPTURE_CHARS:
            self.data["text_truncated"] = True
            # Keep the latest visible reasoning but prioritize actual output.
            reserve = min(len(text), MAX_CAPTURE_CHARS // 2)
            trim = total + reserve - MAX_CAPTURE_CHARS
            if trim > 0:
                self.data["reasoning_text"] = self.data["reasoning_text"][trim:]
            total = len(self.data["reasoning_text"]) + len(self.data["output_text"])
            text = text[-max(0, MAX_CAPTURE_CHARS - total):] if total < MAX_CAPTURE_CHARS else ""
        self.data[field] += text

    def event(self, event):
        with self.lock:
            if self.frozen:
                return
            self.data["events_received"] += 1
            kind = event.get("type", "")
            response = event.get("response")
            if isinstance(response, dict):
                self.data["response_id"] = response.get("id", self.data["response_id"])
                if kind in ("response.completed", "response.incomplete", "response.failed"):
                    self.data["terminal_status"] = response.get("status")
                    self.data["usage"] = response.get("usage")
                    self.data["incomplete_details"] = response.get("incomplete_details")
                    # Some gateways buffer the entire final message instead of
                    # emitting deltas. Preserve that message too.
                    if not self.data["output_text"]:
                        for item in response.get("output", []):
                            if item.get("type") == "message":
                                for part in item.get("content", []):
                                    if part.get("type") == "output_text":
                                        self._append("output_text", part.get("text"))
            if kind == "response.output_text.delta":
                self._append("output_text", event.get("delta"))
            elif kind.startswith("response.reasoning") and kind.endswith(".delta"):
                self._append("reasoning_text", event.get("delta"))
            if monotonic() - self.last_saved >= 5 or self.data["terminal_status"]:
                self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.writer(self.path, self.data)
        self.last_saved = monotonic()

    def request_usage(self, attempt):
        with self.lock:
            if not self.frozen:
                self.data.setdefault("requests", []).append(attempt)
                self._save()

    def freeze(self):
        with self.lock:
            self.frozen = True
            self._save()
            return deepcopy(self.data)


SUMMARY_INSTRUCTIONS = """
本次研究被用户暂停。请立即停止扩展推导，仅根据提供的本角色可见输出节选，
整理一份不超过 400 字的续接笔记。不要猜测未返回的推理，不要补做证明或给出核验通过判定。
保留正在检查的公式、已尝试的步骤、尚未确认的缺口和下一步入口。
所有内容仍未核验，不能作为事实。输出 JSON：summary（字符串）。
"""


def summary_payload(role, payload, captured):
    import json
    context = json.dumps(payload, ensure_ascii=False)
    reasoning, output = captured["reasoning_text"], captured["output_text"]
    return {
        "role": role, "context_excerpt": context[:18000], "context_truncated": len(context) > 18000,
        "visible_reasoning_excerpt": reasoning[:4000] + ("\n[中间节选省略]\n" if len(reasoning) > 18000 else "") + reasoning[-14000:]
            if len(reasoning) > 18000 else reasoning,
        "visible_output_excerpt": output[-14000:], "output_truncated": len(output) > 14000,
        "capture_truncated": captured["text_truncated"], "verified": False,
    }
