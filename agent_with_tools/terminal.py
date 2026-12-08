"""Small presentation layer; conversation state and diagnostics stay in the CLI."""

import asyncio
import os
import sys
from contextlib import ExitStack, contextmanager, nullcontext

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import Style
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

COMMANDS = (
    "/help",
    "/clear",
    "/reset",
    "/activity",
    "/jobs",
    "/job",
    "/exit",
    "/quit",
)
HELP = (
    "Enter sends · Esc+Enter adds a line · Up/Down recalls input · Tab completes commands\n"
    "/clear clears the screen · /reset clears model memory · /exit quits · Ctrl+C exits"
    "\n/activity toggles progress · /activity last replays it · Ctrl+T toggles during a turn"
    "\n/jobs lists background jobs · /job <id> shows a job's result"
)


def console(*, stderr=False):
    stream = sys.stderr if stderr else sys.stdout
    # Explicitly suppress ANSI on redirected streams, even with FORCE_COLOR set.
    return Console(
        file=stream,
        force_terminal=stream.isatty(),
        color_system=None
        if "NO_COLOR" in os.environ or not stream.isatty()
        else "auto",
        markup=False,
        highlight=False,
    )


class Terminal:
    def __init__(self, history_path):
        self.output = console()
        self.interactive = sys.stdin.isatty() and sys.stdout.isatty()
        self.session = None
        self.activity_visible = True
        self.last_activity = []
        self._activity_live = None
        if self.interactive:
            bindings = KeyBindings()

            @bindings.add("escape", "enter")
            def newline(event):
                event.current_buffer.insert_text("\n")

            self.session = PromptSession(
                history=FileHistory(str(history_path)),
                erase_when_done=True,
                completer=WordCompleter(COMMANDS, sentence=True),
                complete_while_typing=False,
                key_bindings=bindings,
                style=Style.from_dict({"prompt": "bold ansicyan"})
                if "NO_COLOR" not in os.environ
                else Style.from_dict({}),
            )

    def welcome(self, model, log_path):
        self.output.print(Text(f"local assistant · {model}", style="bold"))
        self.output.print(Text(HELP, style="dim"))
        self.output.print(
            Text(
                f"Developer log: {log_path} (use --verbose for live diagnostics)",
                style="dim",
            )
        )

    async def ask(self, fallback):
        if self.session is None:
            return await fallback()
        try:
            # Render the completed question once, through the same redacted output
            # path as answers, rather than retaining the editable prompt.
            return await self.session.prompt_async([("class:prompt", "[You]> ")])
        except EOFError:
            return ""

    def notify(self, message):
        """Print above an open prompt without breaking the line being typed."""
        if self.session is None:
            # patch_stdout needs a real console on Windows; pipes need no care.
            self.output.print(message)
            return
        with patch_stdout(raw=True):
            print(message, flush=True)

    def busy(self, message):
        if not self.output.is_terminal:
            return nullcontext()
        return self.output.status(message)

    def _activity_panel(self):
        if not self.activity_visible:
            return Text("")
        return Panel(
            Text("\n".join(self.last_activity[-6:]), style="dim cyan"),
            title="Activity · Ctrl+T hide/show",
            border_style="dim cyan",
        )

    def activity(self, message):
        """Display public execution events, never model reasoning or tool payloads."""
        self.last_activity.append(message)
        if self._activity_live is not None:
            self._activity_live.update(self._activity_panel(), refresh=True)
        elif self.activity_visible:
            self.output.print(Text(f"[Activity] {message}", style="dim cyan"))

    @contextmanager
    def turn_activity(self):
        self.last_activity = []
        with ExitStack() as stack:
            if self.interactive:
                live = stack.enter_context(
                    Live(
                        Text(""),
                        console=self.output,
                        transient=True,
                        auto_refresh=False,
                        redirect_stdout=False,
                        redirect_stderr=False,
                    )
                )
                self._activity_live = live
                if self.session is not None:
                    task = asyncio.current_task()
                    source = self.session.app.input

                    def read_keys():
                        for key in source.read_keys():
                            if key.key == Keys.ControlT:
                                self.activity_visible = not self.activity_visible
                                live.update(self._activity_panel(), refresh=True)
                            elif key.key == Keys.ControlC and task is not None:
                                task.cancel()

                    stack.enter_context(source.raw_mode())
                    stack.enter_context(source.attach(read_keys))
            try:
                self.activity("Preparing the conversation and model request…")
                yield
            finally:
                self._activity_live = None

    def activity_command(self, question):
        if question == "/activity last":
            self.output.print(
                Panel(
                    Text(
                        "\n".join(self.last_activity) or "No turn activity yet.",
                        style="dim cyan",
                    ),
                    title="Last turn activity",
                    border_style="dim cyan",
                )
            )
        elif question in {"/activity", "/activity show", "/activity hide"}:
            self.activity_visible = (
                not self.activity_visible
                if question == "/activity"
                else question.endswith("show")
            )
            self.output.print(
                f"Activity {'shown' if self.activity_visible else 'hidden'} for subsequent turns."
            )
        else:
            self.output.print(
                "Use /activity, /activity show, /activity hide, or /activity last."
            )

    def clear(self):
        if self.output.is_terminal:
            self.output.clear()
        else:
            self.output.print(
                "Screen clearing is available in a terminal; memory is unchanged."
            )
