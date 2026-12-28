# Spieltage

The Spieltage feature is an independent frontend and API workspace:

- `frontend/`: Vite + React UI (development port 5173)
- `backend/`: Express read-only API over the local SQLite database (port 3001)

From the repository root:

```bash
npm ci
npm run dev:spieltage
npm run build:spieltage
npm run start:spieltage-api
```

The API opens `backend/niners.db` relative to its source directory. Provide the
database there when deploying/running the service; it is runtime data and is
ignored by Git. The Vite frontend defaults to port 5173 and proxies `/api` to
the local API on port 3001. In production, serve the frontend and route `/api`
to the API on the same origin, or set `VITE_API_BASE_URL` at frontend build
time. The API binds to `127.0.0.1` by default; set `HOST` and `PORT` explicitly
for the chosen runtime.
