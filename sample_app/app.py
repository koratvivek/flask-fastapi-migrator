"""Small Flask notes API used as the migration source."""

from __future__ import annotations

import os

from flask import Flask, abort, jsonify, request, send_file, session

from export import write_note_export
from store import store

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret")


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/notes", methods=["GET"])
def list_notes():
    q = request.args.get("q", default="", type=str)
    limit = request.args.get("limit", default=20, type=int)
    notes = store.list(q=q, limit=limit)
    return jsonify({"notes": notes, "count": len(notes)})


@app.route("/notes", methods=["POST"])
def create_note():
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()
    body = payload.get("body") or ""
    if not title:
        return jsonify({"error": "title is required"}), 400
    note = store.create(title=title, body=body)
    return jsonify(note), 201


@app.route("/notes/<int:note_id>", methods=["GET"])
def get_note(note_id: int):
    note = store.get(note_id)
    if note is None:
        abort(404)
    return jsonify(note)


@app.route("/notes/<int:note_id>/export", methods=["GET"])
def export_note(note_id: int):
    note = store.get(note_id)
    if note is None:
        abort(404)
    path = write_note_export(note)
    return send_file(
        path,
        as_attachment=True,
        download_name=f"note-{note_id}.txt",
        mimetype="text/plain",
    )


@app.route("/login", methods=["POST"])
def login():
    payload = request.get_json(silent=True) or {}
    user = (payload.get("user") or "").strip()
    if not user:
        return jsonify({"error": "user is required"}), 400
    session["user"] = user
    return jsonify({"user": user})


@app.route("/logout", methods=["POST"])
def logout():
    session.pop("user", None)
    return jsonify({"ok": True})


@app.route("/me", methods=["GET"])
def me():
    user = session.get("user")
    if not user:
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"user": user})


@app.errorhandler(404)
def not_found(_error):
    return jsonify({"error": "not found"}), 404


if __name__ == "__main__":
    app.run(debug=True)
