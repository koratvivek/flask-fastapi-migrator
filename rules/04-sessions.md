# Flask sessions versus FastAPI request state

## Flask session is a signed cookie

Flask's `session` is a request-local proxy backed by a signed cookie. You set `app.secret_key` and then read or write `session["user"]`.

FastAPI has no built-in `session` proxy. Cookie sessions come from Starlette middleware, and the dict lives on the request:

```python
import os
from fastapi import FastAPI, Request
from starlette.middleware.sessions import SessionMiddleware

app = FastAPI()
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SESSION_SECRET_KEY", "dev-secret"),
)

@app.post("/login")
async def login(request: Request):
    request.session["user"] = "ada"
    return {"user": "ada"}
```

Install `itsdangerous`; Starlette sessions need it.

## Views that touch session need Request

Any migrated view that read or wrote Flask `session` must accept `request: Request` and use `request.session`. Forgetting the middleware is a common first-pass failure: login appears to succeed, then `/me` returns 401 because the cookie was never set.

## Dependency injection is not a session

`Depends()` injects collaborators such as a DB session or current-user loader. It does not replace Flask's cookie session by itself. Keep cookie sessions when the original tests log in over HTTP and expect later requests to stay authenticated. Use `Depends` for shared resources, not as a silent drop-in for `session`.

## Logout

`session.pop("user", None)` becomes `request.session.pop("user", None)`.
