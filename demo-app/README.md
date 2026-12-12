# demo-app

Small FastAPI service used as the "victim" for incident triage.

| Endpoint          | Behaviour                                           |
|-------------------|-----------------------------------------------------|
| `GET /health`     | `200 {"status": "ok"}`                              |
| `GET /work`       | `200` after 50–300 ms of simulated work; `500` during an error spike |
| `GET /simulate-error` | `500` + structured JSON error log               |
| `GET /error-spike?duration_seconds=N` | Fault injection: `/work` returns 500 for N seconds (1–300, default 60) |
| `GET /oom`        | Fault injection: leaks memory until the container is OOMKilled (`OOM_CAP_MB` safety cap, default 4096) |

Run `/oom` only inside the cluster (256Mi limit) or with a small `OOM_CAP_MB` locally.

Run locally from the repo root:

```bash
uv sync --extra demo-app
cd demo-app && uv run uvicorn app.main:app --port 8000
```
