# demo-app

Small FastAPI service used as the "victim" for incident triage.

| Endpoint          | Behaviour                                           |
|-------------------|-----------------------------------------------------|
| `GET /health`     | `200 {"status": "ok"}`                              |
| `GET /work`       | `200` after 50–300 ms of simulated work             |
| `GET /simulate-error` | `500` + structured JSON error log               |

Run locally from the repo root:

```bash
uv sync --extra demo-app
cd demo-app && uv run uvicorn app.main:app --port 8000
```
