# jsonify becomes a returned dict

## Success responses

Flask views often `return jsonify({...})` or `return jsonify(note), 201`. FastAPI serializes a returned dict or Pydantic model as JSON:

```python
@app.get("/health")
def health():
    return {"status": "ok"}
```

For a non-default status, return `JSONResponse`:

```python
from fastapi.responses import JSONResponse

return JSONResponse({"error": "title is required"}, status_code=400)
return JSONResponse(note, status_code=201)
```

Do not import or call `jsonify` in the migrated file.

## Request JSON bodies

`payload = request.get_json(silent=True) or {}` becomes either a Pydantic body model or:

```python
@app.post("/notes")
async def create_note(request: Request):
    payload = await request.json()
```

If the original used `silent=True`, catch JSON decode errors and treat a missing body as `{}` when the Flask tests expect that.

## Tuples

Flask's `(response, status)` tuple is not a FastAPI response. Convert every `return jsonify(...), 4xx` to `JSONResponse`.
