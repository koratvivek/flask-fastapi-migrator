"""In-memory note store shared by the Flask routes."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


class NoteStore:
    def __init__(self) -> None:
        self._notes: dict[int, dict[str, Any]] = {}
        self._next_id = 1

    def reset(self) -> None:
        self._notes.clear()
        self._next_id = 1

    def list(self, q: str = "", limit: int = 20) -> list[dict[str, Any]]:
        notes = list(self._notes.values())
        if q:
            needle = q.lower()
            notes = [
                note
                for note in notes
                if needle in note["title"].lower() or needle in note["body"].lower()
            ]
        notes.sort(key=lambda note: note["id"])
        return deepcopy(notes[: max(limit, 0)])

    def create(self, title: str, body: str) -> dict[str, Any]:
        note = {"id": self._next_id, "title": title, "body": body}
        self._notes[self._next_id] = note
        self._next_id += 1
        return deepcopy(note)

    def get(self, note_id: int) -> dict[str, Any] | None:
        note = self._notes.get(note_id)
        return deepcopy(note) if note is not None else None


store = NoteStore()
