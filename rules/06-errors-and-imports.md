# Errors, abort, and leftover Flask imports

## abort and error handlers

`abort(404)` becomes `raise HTTPException(status_code=404, detail="not found")`.

A Flask handler:

```python
@app.errorhandler(404)
def not_found(_error):
    return jsonify({"error": "not found"}), 404
```

maps to:

```python
from fastapi import Request
from fastapi.responses import JSONResponse

@app.exception_handler(404)
async def not_found(_request: Request, _exc):
    return JSONResponse({"error": "not found"}, status_code=404)
```

Starlette may still route `HTTPException` through its own handler. Tests that only assert status 404 still pass. If a test asserts the JSON body, match the original `{"error": "not found"}` shape.

## Shared modules first

Migrate modules with no Flask imports first (`store.py`, `export.py`). Route modules import those names; moving shared files first keeps later imports valid.

## Strip Flask imports

The migrated file must not import `flask`, `jsonify`, `send_file`, or Flask's `request`/`session`. Leftover imports fail `import app` even when the route bodies look right.

## Return the whole file

When rewriting, emit the complete module. Partial patches leave mixed Flask/FastAPI files that compile in isolation and fail the original pytest suite.
