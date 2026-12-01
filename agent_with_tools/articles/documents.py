"""Stable document IDs and atomic index metadata."""

import hashlib
import json
import os
import uuid
from pathlib import Path


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(canonical(value))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    if os.name == "nt":
        return  # Windows cannot open a directory to fsync it; the replace is the commit.
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def workspace_id(state):
    path = state / "workspace.json"
    if not path.exists():
        atomic_json(path, {"id": str(uuid.uuid4()), "state_root": str(state.resolve())})
    record = json.loads(path.read_text())
    uuid.UUID(record["id"])
    if record["state_root"] != str(state.resolve()):
        raise ValueError(
            "Index state belongs to a different directory. Configure a fresh RAG_STATE_DIR to rebuild."
        )
    return record["id"]
