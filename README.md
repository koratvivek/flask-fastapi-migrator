# Flask → FastAPI migrator

A LangGraph agent that migrates a Flask app to FastAPI one file at a time. Retrieval pulls mapping rules from a markdown corpus. Validation is deterministic: `py_compile`, import the migrated app, then rerun the **original** pytest suite through FastAPI's `TestClient`. On failure the graph repairs from the traceback, capped at 3 attempts. Nothing is written to the output directory until a person approves the diff.

## Layout

```
migrator/graph.py       LangGraph wiring
migrator/nodes.py       one function per node
migrator/rag.py         ingest markdown rules, retrieve top-5 chunks
migrator/validator.py   py_compile, import, original pytest suite
migrator/cli.py         ingest / migrate / verify
rules/                  Flask → FastAPI mapping notes
sample_app/             Flask notes API + original pytest suite
migrated/               committed FastAPI tree used by `make verify`
```

State is a typed dict with `filepath`, `source`, `constructs`, `retrievedrules`, `target`, `attempt`, `errors`, `status`, `started_at`, and `report`.

## Graph

```
plan → load_file → analyze → retrieve → translate → validate
                                              │
                                    fail and attempt < 3
                                              ▼
                                            repair ──► validate
                                              │
                                    pass, or attempt cap
                                              ▼
                                           approve  (interrupt)
                                              │
                                    edit ──► validate
                                    approve/reject ──► next file
                                              │
                                            report
```

- **plan** scans the repo and orders files by import dependency so `store.py` and `export.py` move before `app.py`.
- **analyze** calls the model with a Pydantic schema and records constructs such as `@app.route`, `request.args`, `jsonify`, `send_file`, and `session`.
- **retrieve** embeds those constructs and pulls the top 5 Chroma chunks, keeping similarity scores. Embeddings are local hashing vectors stored in Chroma so ingest works without a second API key.
- **translate** returns the whole migrated file, not a patch.
- **validate** never asks a model whether the code looks right.
- **repair** feeds the traceback and the same retrieved rules back in. `attempt += 1`, cap 3, then the file is marked failed and the loop continues.
- **approve** uses LangGraph `interrupt()`. The CLI shows the diff and accepts approve, edit, or reject. An edit resumes at **validate**.
- **report** writes JSON and prints files migrated, attempts per file, first-pass validator rate versus final rate, rules retrieved per file, and wall clock.

Attempts are appended to `.migrator/runs/attempts.jsonl`.

## Setup

```bash
cd ~/Desktop/flask-fastapi-migrator
make install
cp .env.example .env   # add OPENAI_API_KEY for migrate
```

`make verify` does not need an API key.

## Verify

```bash
make verify
```

That command:

1. Runs the original pytest suite against the Flask sample.
2. Runs `tests/test_migrated_suite.py`, which imports the committed FastAPI app and reruns the original suite through a Flask-compatible `TestClient` adapter (`get_json`, `data`, `query_string`).
3. Runs `python -m migrator.cli verify --app migrated --tests sample_app/tests`.

The validator is the only judge. `migrator/validator.py` does not import the model client.

## Migrate

```bash
make ingest
python -m migrator.cli migrate sample_app --out out
```

`--yes` auto-approves files that pass validation and auto-rejects files that still fail after 3 attempts. Use it for unattended runs. Interactive mode is the default: the graph interrupts before any approved file is written to `--out`. Staging happens in `.migrator/staging` so validation can import the tree without treating that as the final write.

## Failures that showed up on the sample app

The first validate of a FastAPI rewrite of `sample_app/app.py` fails in a specific, repeatable way when the login routes are translated but Flask's `session` proxy is dropped without Starlette's `SessionMiddleware`.

A reconstructed first pass lives in `examples/broken_session_app.py`. It maps routes, query args, `jsonify`, and `send_file`, then does this:

```python
@app.post("/login")
async def login(request: Request):
    request.session["user"] = user
```

without:

```python
app.add_middleware(SessionMiddleware, secret_key=...)
```

`py_compile` and `import app` both succeed. The original suite does not. Running the validator against `examples/broken_session_app.py` produces:

```
FAILED tests/test_notes.py::test_login_session_round_trip
app.py:69: in me
    user = request.session.get("user")
starlette/requests.py:172: in session
    assert "session" in self.scope, "SessionMiddleware must be installed to access request.session"
E   AssertionError: SessionMiddleware must be installed to access request.session
1 failed, 8 passed
```

The rule that fixes it is `rules/04-sessions.md`: Flask sessions are signed cookies; FastAPI needs `SessionMiddleware` and `request.session`. `Depends()` is for injecting collaborators, not a drop-in for `session`. The committed `migrated/app.py` adds that middleware, and `make verify` reruns the same suite green.

A second first-pass miss is leaving `return jsonify(note), 201`. FastAPI does not treat that tuple as a response. The original suite then fails `test_create_and_get_note` on status or body. `rules/03-jsonify.md` maps that tuple to `JSONResponse(note, status_code=201)`.

## Sample app constructs

The Flask app in `sample_app/` is small on purpose and still hits the constructs the rules cover:

| Construct | Where |
| --- | --- |
| `@app.route` | every view in `app.py` |
| `request.args` | `GET /notes?q=&limit=` |
| `jsonify` | JSON responses |
| `send_file` | `GET /notes/<id>/export` |
| `session` | `/login`, `/logout`, `/me` |
| shared modules | `store.py`, `export.py` |

## Report

After a migrate run, `out/migration_report.json` contains:

- files migrated
- attempts per file
- first-pass validator rate versus final rate
- rules retrieved per file, with scores
- total wall clock
