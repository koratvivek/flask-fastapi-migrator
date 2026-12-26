# Flask routes to FastAPI paths

## app.route decorator

Flask registers a view with `@app.route("/notes", methods=["GET"])`. FastAPI uses method-specific decorators on a `FastAPI()` instance:

```python
from fastapi import FastAPI

app = FastAPI()

@app.get("/notes")
def list_notes():
    ...

@app.post("/notes")
def create_note():
    ...
```

Map methods as `@app.get`, `@app.post`, `@app.put`, `@app.patch`, `@app.delete`. Drop `methods=` from the decorator. Keep the path string, including path params.

## Path converters

Flask path converters become typed path parameters:

- `/notes/<int:note_id>` → `/notes/{note_id}` with `note_id: int`
- `/files/<path:name>` → `/files/{name:path}`
- `/users/<uuid:user_id>` → `/users/{user_id}` with a UUID type

The function argument name must match the path parameter.

## Multiple methods on one Flask route

If a Flask view lists several methods, split it into one FastAPI function per method, or use `@app.api_route(..., methods=["GET", "POST"])` only when the bodies truly share logic.

## App object

Replace `app = Flask(__name__)` with `app = FastAPI()`. Do not keep a Flask import in the migrated module. Uvicorn loads `app:app` the same way many Flask apps load `app`.
