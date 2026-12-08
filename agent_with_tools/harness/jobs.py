"""Background jobs: plan up to three subtasks, research them with read-only
sub-agents in parallel, and combine the findings. One job runs at a time, as an
asyncio task beside the chat; results stay out of the conversation session."""

import asyncio
import contextvars
from dataclasses import dataclass, field

from agents import ModelSettings, function_tool
from agents.tool_context import ToolContext
from pydantic import BaseModel

from ..prompts import (
    JOB_PLANNER_INSTRUCTIONS,
    JOB_SYNTHESIS_INSTRUCTIONS,
    JOB_WORKER_INSTRUCTIONS,
    START_BACKGROUND_JOB_DESCRIPTION,
)
from .limits import JOB_MIN_OUTPUT_TOKENS, ToolCallLimit

JOB_TIMEOUT = 600  # seconds; a placeholder from the POC spec
RESULT_PREVIEW_CHARS = 300


class JobHooks(ToolCallLimit):
    def __init__(self, max_tool_calls, logger, job_id):
        super().__init__(max_tool_calls)
        self.logger, self.job_id = logger, job_id

    async def on_tool_start(self, context, agent, tool):
        await super().on_tool_start(context, agent, tool)
        arguments = getattr(context, "tool_arguments", None)
        self.logger.info(
            f"[job {self.job_id} · {agent.name}] {tool.name}({arguments})",
            extra={
                "event": "job_tool_call",
                "data": {"job_id": self.job_id, "agent": agent.name, "name": tool.name},
                "console": True,
            },
        )

    async def on_tool_end(self, context, agent, tool, result):
        self.logger.info(
            f"[job {self.job_id} · {tool.name} returned] {str(result)[:RESULT_PREVIEW_CHARS]}",
            extra={
                "event": "job_tool_result",
                "data": {"job_id": self.job_id, "name": tool.name},
                "console": True,
            },
        )


class Plan(BaseModel):
    subtasks: list[str]


@dataclass
class Job:
    id: str
    goal: str
    state: str = "running"
    result: str = ""
    task: asyncio.Task | None = field(default=None, repr=False)


class Jobs:
    def __init__(
        self, tools, *, run, session_key, notify, logger, max_turns, max_tool_calls
    ):
        self.tools = tools  # read-only: a job has nobody to approve a write
        self.run, self.session_key, self.notify = run, session_key, notify
        self.logger, self.max_turns = logger, max_turns
        self.max_tool_calls = max_tool_calls
        self.jobs: dict[str, Job] = {}
        self.tool = function_tool(
            self.start_background_job,
            description_override=START_BACKGROUND_JOB_DESCRIPTION,
        )

    async def start_background_job(self, ctx: ToolContext, goal: str) -> str:
        """
        Args:
            goal: The whole request, with every part the user asked for.
        """
        for job in self.jobs.values():
            if job.state == "running":
                return f"busy: job {job.id} running"
        job = Job(str(len(self.jobs) + 1), goal)
        self.jobs[job.id] = job
        # A fresh context keeps the job out of the turn's trace; it outlives the turn.
        job.task = asyncio.create_task(
            self._run(job, ctx), context=contextvars.Context()
        )
        return f"started job {job.id}; the user reads the result with /job {job.id}"

    async def _run(self, job, ctx):
        main = ctx.agent
        settings = main.model_settings.resolve(
            ModelSettings(
                max_tokens=max(
                    main.model_settings.max_tokens or 0, JOB_MIN_OUTPUT_TOKENS
                )
            )
        )
        # Same model object as the chat, so the API fallback is not probed again.
        worker = main.clone(
            name="job worker",
            instructions=f"{main.instructions}{JOB_WORKER_INSTRUCTIONS}",
            model_settings=settings,
            tools=self.tools,
            mcp_servers=[],
        )
        planner = worker.clone(
            name="job planner",
            instructions=JOB_PLANNER_INSTRUCTIONS,
            tools=[],
            output_type=Plan,
        )
        synthesis = worker.clone(
            name="job synthesis", instructions=JOB_SYNTHESIS_INSTRUCTIONS, tools=[]
        )

        def ask(agent, text):
            return self.run(
                agent,
                text,
                context=ctx.context,
                max_turns=self.max_turns,
                # A fresh limit per run, without the chat's console activity.
                hooks=JobHooks(self.max_tool_calls, self.logger, job.id),
                session_id=self.session_key(),
            )

        # The goal is conversation text, so the JSONL log keeps only the id.
        self.logger.info(
            f"Job {job.id} started.",
            extra={"event": "job_start", "data": {"job_id": job.id}},
        )
        try:
            async with asyncio.timeout(JOB_TIMEOUT):
                plan = (await ask(planner, job.goal)).final_output
                subtasks = plan.subtasks[:3] or [job.goal]
                results = await asyncio.gather(
                    *(ask(worker, subtask) for subtask in subtasks),
                    return_exceptions=True,
                )
                findings = "\n\n".join(
                    f"Subtask: {subtask}\nFindings: "
                    + (
                        f"failed ({type(result).__name__}: {result})"
                        if isinstance(result, BaseException)
                        else str(result.final_output)
                    )
                    for subtask, result in zip(subtasks, results, strict=True)
                )
                combined = await ask(synthesis, f"Goal: {job.goal}\n\n{findings}")
            job.result, job.state = str(combined.final_output), "done"
            self.logger.info(
                f"Job {job.id} done.",
                extra={
                    "event": "job_done",
                    "data": {"job_id": job.id, "subtasks": len(subtasks)},
                },
            )
        except Exception as error:  # a job failure must not end the chat
            job.result, job.state = f"{type(error).__name__}: {error}", "failed"
            # Info level keeps the traceback in the log file, off the user's prompt.
            self.logger.info(
                f"Job {job.id} failed.",
                exc_info=True,
                extra={
                    "event": "job_failed",
                    "data": {"job_id": job.id},  # exc_info adds error_type
                },
            )
        self.notify(f"{'✓' if job.state == 'done' else '✗'} job {job.id} {job.state}")

    def command(self, line):
        """`/jobs` lists jobs; `/job <id>` shows a result or the job's state."""
        if line == "/jobs":
            return (
                "\n".join(
                    f"job {job.id} {job.state}: {job.goal}"
                    for job in self.jobs.values()
                )
                or "No jobs yet."
            )
        job = self.jobs.get(line.removeprefix("/job").strip())
        if job is None:
            return "Unknown job. Use /jobs to list jobs."
        if job.state == "done":
            return job.result
        return f"job {job.id} {job.state} {job.result}".strip()

    async def close(self):
        """Stop a running job before the plugins and model client it uses close."""
        tasks = [job.task for job in self.jobs.values() if job.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
