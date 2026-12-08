"""Per-run limits shared by the chat turn and background jobs."""

from agents import RunHooks

MIN_OUTPUT_TOKENS = 3000  # Qwen reasons at length; small budgets return nothing
# Job synthesis on Qwen failed at 3000 and finished at 8000 (POC live runs).
JOB_MIN_OUTPUT_TOKENS = 8000


class ToolCallLimit(RunHooks):
    """Stop an agent run at MAX_TOOL_CALLS_PER_TURN tool calls."""

    def __init__(self, max_tool_calls):
        self.tool_calls = 0
        self.max_tool_calls = max_tool_calls

    async def on_tool_start(self, context, agent, tool):
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise RuntimeError(
                f"Per-turn limit of {self.max_tool_calls} tool calls reached "
                f"(MAX_TOOL_CALLS_PER_TURN={self.max_tool_calls})"
            )
