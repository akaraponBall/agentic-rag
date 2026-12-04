"""Notes: one writing tool that appends to `notes.md` in the state directory."""

import json
from contextlib import asynccontextmanager

from agents import RunContextWrapper, function_tool

from ...harness.plugins import Loaded
from ...prompts import NOTES_INSTRUCTIONS, SAVE_NOTE_DESCRIPTION


@function_tool(description_override=SAVE_NOTE_DESCRIPTION)
async def save_note(ctx: RunContextWrapper, text: str) -> str:
    with ctx.context.notes.open("a", encoding="utf-8") as notes:
        notes.write(text.rstrip("\n") + "\n")
    return json.dumps({"status": "saved"})


@asynccontextmanager
async def plugin(app):
    yield Loaded(app.state_dir / "notes.md", [save_note], NOTES_INSTRUCTIONS)
