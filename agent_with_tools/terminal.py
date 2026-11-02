"""Small presentation layer; conversation state and diagnostics stay in the CLI."""

import os
import sys
from contextlib import nullcontext

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style
from rich.console import Console
from rich.text import Text

COMMANDS = ("/help", "/clear", "/reset", "/exit", "/quit")
HELP = (
    "Enter sends · Esc+Enter adds a line · Up/Down recalls input · Tab completes commands\n"
    "/clear clears the screen · /reset clears model memory · /exit quits · Ctrl+C exits"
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
        self.output.print(Text(f"Article researcher · {model}", style="bold"))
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

    def busy(self, message):
        if not self.output.is_terminal:
            return nullcontext()
        return self.output.status(message)

    def clear(self):
        if self.output.is_terminal:
            self.output.clear()
        else:
            self.output.print(
                "Screen clearing is available in a terminal; memory is unchanged."
            )
