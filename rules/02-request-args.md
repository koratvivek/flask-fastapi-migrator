# request.args to Query parameters

## Typed query strings

Flask reads query strings from the request proxy:

```python
q = request.args.get("q", default="", type=str)
limit = request.args.get("limit", default=20, type=int)
```

In FastAPI, declare them as function arguments. FastAPI parses and validates them:

```python
from fastapi import Query

@app.get("/notes")
def list_notes(q: str = "", limit: int = Query(20)):
    ...
```

A missing `limit` keeps the default. A non-integer `limit` becomes a 422 from FastAPI rather than Flask's silent fallback, unless you add a custom handler. Prefer the typed default.

## Optional filters

`request.args.get("q")` with no default is `q: str | None = None`. Use `Query(None)` when you need an alias or description.

## Do not keep request.args

After migration, remove `from flask import request` if query params were the only use. Mixing Flask's `request` proxy into a FastAPI view will fail at import or at request time.
