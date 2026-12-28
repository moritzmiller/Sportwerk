# Spieltage frontend

Vite + React client. Start from the repository root with `npm run dev:spieltage`;
Vite serves the UI at `http://localhost:5173` and forwards `/api/*` to the
development API at `http://127.0.0.1:3001`.

`VITE_API_BASE_URL` can provide an API base URL at build time when the frontend
and API are not exposed on one origin. See the [workspace overview](../README.md)
for the frontend/API setup and runtime data location.
