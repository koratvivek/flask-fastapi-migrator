# send_file to FileResponse

## Attachments

Flask:

```python
return send_file(
    path,
    as_attachment=True,
    download_name=f"note-{note_id}.txt",
    mimetype="text/plain",
)
```

FastAPI:

```python
from fastapi.responses import FileResponse

return FileResponse(
    path,
    filename=f"note-{note_id}.txt",
    media_type="text/plain",
)
```

Passing `filename=` sets `Content-Disposition: attachment`. Use `FileResponse` rather than reading the file into a JSON body.

## Missing files

If the original aborted with 404 before `send_file`, keep that check and raise `HTTPException(status_code=404)` before constructing the response.
