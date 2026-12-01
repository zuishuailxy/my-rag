"""Langfuse 工具埋点回归测试。

核心机制：工具事件（on_tool_start）由 agent 执行层触发，挂在 LLM 构造器上的
callback 捕获不到；必须把 handler 放进 agent.astream 的 config.callbacks。

这里用「假 handler + 最小 agent + 假模型」验证这个机制本身，不连外部服务：
- 场景 A：handler 只放 LLM 构造器 → 收不到 on_tool_start（复现 bug）
- 场景 B：handler 放进 astream config → 收到 on_tool_start（修复后）
- 场景 C：同一 handler 实例两处都放 → 每种事件只触发一次（实例去重）
"""
from typing import Any, Optional, Sequence

from langchain.agents import create_agent
from langchain_core.callbacks import BaseCallbackHandler, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool

from app.services.llm_budget import _langfuse_handler


class _Spy(BaseCallbackHandler):
    def __init__(self) -> None:
        self.tool_starts = 0
        self.llm_starts = 0

    def on_tool_start(
        self, serialized: dict[str, Any] | None, input_str: str, **kwargs: Any
    ) -> None:
        self.tool_starts += 1

    def on_llm_start(
        self, serialized: dict[str, Any] | None, prompts: list[str], **kwargs: Any
    ) -> None:
        self.llm_starts += 1


class _ToolCallingFakeModel(BaseChatModel):
    """最小假模型：第 1 次吐 tool_call、第 2 次吐正文；bind_tools 返回自身。"""

    _idx: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-tool-calling"

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> Any:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self._idx == 0:
            msg = AIMessage(
                content="",
                tool_calls=[{"name": "fake_lookup", "args": {"query": "x"}, "id": "c1"}],
            )
        else:
            msg = AIMessage(content="done")
        self._idx += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


@tool
def fake_lookup(query: str) -> str:
    """假检索工具，供埋点测试用。"""
    return f"result:{query}"


def _agent(model: Any) -> Any:
    return create_agent(model=model, tools=[fake_lookup], system_prompt="test")


async def test_config_callback_captures_tool_event() -> None:
    """修复后的关键断言：handler 放进 astream config 才能收到 on_tool_start。"""
    spy = _Spy()
    agent = _agent(_ToolCallingFakeModel())

    await agent.ainvoke(
        {"messages": [{"role": "user", "content": "hi"}]},
        config={"callbacks": [spy]},
    )

    assert spy.tool_starts == 1, f"config handler 应捕获到 1 次工具调用，实际 {spy.tool_starts}"


async def test_llm_constructor_callback_does_not_capture_tool_event() -> None:
    """复现 bug：只挂在 LLM 构造器上的 handler 收不到 on_tool_start。"""
    spy = _Spy()
    model = _ToolCallingFakeModel()
    object.__setattr__(model, "callbacks", [spy])
    agent = _agent(model)

    await agent.ainvoke({"messages": [{"role": "user", "content": "hi"}]})

    assert spy.llm_starts >= 1, "LLM 构造器的 handler 应能捕获 LLM 事件"
    assert spy.tool_starts == 0, f"LLM 构造器 handler 不该捕获工具事件，实际 {spy.tool_starts}"


async def test_same_handler_two_places_no_duplicate() -> None:
    """两处挂同一实例：add_handler 按实例去重，LLM/工具事件各只触发一次。"""
    spy = _Spy()
    model = _ToolCallingFakeModel()
    object.__setattr__(model, "callbacks", [spy])
    agent = _agent(model)

    await agent.ainvoke(
        {"messages": [{"role": "user", "content": "hi"}]},
        config={"callbacks": [spy]},
    )

    assert spy.tool_starts == 1, f"工具事件不该重复，实际 {spy.tool_starts}"


def test_langfuse_handler_is_singleton() -> None:
    """Langfuse handler 是全局单例——这是「两处挂同一实例」去重的前提。"""
    assert _langfuse_handler() is _langfuse_handler(), "handler 必须是同一实例"
