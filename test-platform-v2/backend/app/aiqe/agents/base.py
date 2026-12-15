"""M3 / TA-019：Agent 基类（schema 严格校验 + Key 缺失 fail-closed）。"""
from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from typing import Any

from app.services.knowledge.sanitize import sanitize


class AgentUnavailable(RuntimeError):
    """模型 Key/客户端不可用；必须 fail-closed，禁止静默降级。"""


class AgentSchemaError(ValueError):
    """模型输出不符合约定 schema。"""

    code = "SCHEMA_INVALID"


class AgentEvidenceError(AgentSchemaError):
    """V16-012：证据 resolver 缺失/无效/跨项目 → 输出不可采信。"""

    code = "INVALID_EVIDENCE"

    def __init__(self, message: str, *, reason: str = "INVALID_EVIDENCE") -> None:
        super().__init__(message)
        self.reason = reason


class BaseAgent:
    key = "base"
    model = "deepseek-chat"
    system_prompt = ""
    #: 工具证据注入提示词的上限，避免超长上下文与 Secret 泄漏。
    tool_evidence_limit = 4000

    def __init__(
        self,
        llm: Callable[[str, str], str] | None,
        *,
        model: str | None = None,
    ) -> None:
        self._llm = llm
        if model:
            self.model = model

    def _call(self, input_text: str) -> str:
        if self._llm is None:
            raise AgentUnavailable("LLM 客户端不可用（Key 缺失或未注入）")
        return self._llm(self.system_prompt, input_text)

    def gather_tool_evidence(self, executor: Any, *, query: str = "") -> dict[str, Any]:
        """V16-019：Agent 通过 ToolExecutor 取证。

        默认不调用任何工具；子类声明自己需要的只读工具。工具失败不抛出，
        以 ``{"ok": false, "error": ...}`` 进入提示词，避免 Agent 在缺证据时
        假装有结论。
        """
        return {}

    @staticmethod
    def parse_json(raw: str) -> dict:
        if not isinstance(raw, str) or not raw.strip():
            raise AgentSchemaError("模型返回为空")
        text = raw.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AgentSchemaError(f"模型输出不是合法 JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise AgentSchemaError("模型输出必须是 JSON 对象")
        return data

    def validate(self, data: dict) -> dict:
        raise NotImplementedError

    def run(self, input_text: str, *, context: Any = None) -> dict:
        """V16-012/019：透传 evidence_resolver 与工具执行器。

        - ``context.tool_executor`` 存在时，先按 Agent 声明的只读工具取证，
          把证据注入提示词（LLM 看到的是真实 DB/仓库事实）；
        - ``context.evidence_resolver`` 仅在 validate 显式声明时传入。
        """
        executor = getattr(context, "tool_executor", None) if context is not None else None
        tool_evidence: dict[str, Any] = {}
        if executor is not None:
            tool_evidence = self.gather_tool_evidence(executor, query=sanitize(input_text)[:600])
        prompt = input_text
        if tool_evidence:
            serialized = _bounded_evidence(tool_evidence, self.tool_evidence_limit)
            prompt = (
                f"{input_text}\n\n[TOOL_EVIDENCE]\n{serialized}"
            )
        data = self.parse_json(self._call(prompt))
        resolver = getattr(context, "evidence_resolver", None) if context is not None else None
        params = inspect.signature(self.validate).parameters
        if "evidence_resolver" in params:
            return self.validate(data, evidence_resolver=resolver)  # type: ignore[call-arg]
        return self.validate(data)


def _bounded_evidence(evidence: dict[str, Any], limit: int) -> str:
    """Fit whole project, contract and API records instead of cutting mid-JSON."""
    def serialize(item: Any) -> str:
        return json.dumps(item, ensure_ascii=False, default=str, separators=(",", ":"))

    original = serialize(evidence)
    if len(original) <= limit:
        return original
    data = json.loads(original)
    # Project metadata comes first. Round-robin records so one long list cannot
    # evict another tool's evidence or make an incomplete response look complete.
    pending = []
    for result in data.values():
        body = result.get("data") if isinstance(result, dict) else None
        if isinstance(body, dict) and isinstance(body.get("items"), list):
            pending.append((body, body["items"]))
            body["items"] = []
            body["truncated"] = True
    if not pending or len(serialize(data)) > limit:
        # Non-list tools use a labeled excerpt, keeping the enclosing JSON valid.
        text = original[:max(0, limit - 50)]
        while text and len(serialize({"truncated": True, "excerpt": text})) > limit:
            text = text[:len(text) * 9 // 10]
        return serialize({"truncated": True, "excerpt": text})
    for index in range(max(len(items) for _, items in pending)):
        for body, items in pending:
            if index < len(items):
                body["items"].append(items[index])
                if len(serialize(data)) > limit:
                    body["items"].pop()
    for body, items in pending:
        if len(body["items"]) == len(items):
            del body["truncated"]
    return serialize(data)


__all__ = [
    "AgentEvidenceError",
    "AgentSchemaError",
    "AgentUnavailable",
    "BaseAgent",
]
