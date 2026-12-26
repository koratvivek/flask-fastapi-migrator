"""First-pass failure used in the README: login without SessionMiddleware."""

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse

from export import write_note_export
from store import store

app = FastAPI()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/notes")
def list_notes(q: str = "", limit: int = Query(20)):
    notes = store.list(q=q, limit=limit)
    return {"notes": notes, "count": len(notes)}


@app.post("/notes")
async def create_note(request: Request):
    payload = await request.json()
    title = (payload.get("title") or "").strip()
    body = payload.get("body") or ""
    if not title:
        return JSONResponse({"error": "title is required"}, status_code=400)
    note = store.create(title=title, body=body)
    return JSONResponse(note, status_code=201)


@app.get("/notes/{note_id}")
def get_note(note_id: int):
    note = store.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="not found")
    return note


@app.get("/notes/{note_id}/export")
def export_note(note_id: int):
    note = store.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="not found")
    path = write_note_export(note)
    return FileResponse(path, filename=f"note-{note_id}.txt", media_type="text/plain")


@app.post("/login")
async def login(request: Request):
    payload = await request.json()
    user = (payload.get("user") or "").strip()
    if not user:
        return JSONResponse({"error": "user is required"}, status_code=400)
    request.session["user"] = user
    return {"user": user}


@app.post("/logout")
def logout(request: Request):
    request.session.pop("user", None)
    return {"ok": True}


@app.get("/me")
def me(request: Request):
    user = request.session.get("user")
    if not user:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"user": user}
