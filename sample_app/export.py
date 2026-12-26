"""Write a note to a temp file so the route can send_file it."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any


def write_note_export(note: dict[str, Any]) -> str:
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".txt",
        prefix=f"note-{note['id']}-",
        delete=False,
        encoding="utf-8",
    )
    with handle:
        handle.write(f"{note['title']}\n\n{note['body']}\n")
    return str(Path(handle.name))
