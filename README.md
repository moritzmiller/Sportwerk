# Sportwerk Monorepo

The repository is organized by deployable applications and standalone tools:

| Path | Purpose | Main runtime |
| --- | --- | --- |
| [`apps/gatekeeper`](apps/gatekeeper/README.md) | Event platform, ticketing, scanner, payments, CRM, ERICH | Next.js, Node.js, Prisma |
| [`apps/sportwerk_web`](apps/sportwerk_web/README.md) | Sportwerk dashboard, Pressespiegel, Trello and participation tools | Flask, Python, Playwright |
| [`apps/spieltage`](apps/spieltage/README.md) | Spieltage UI and game-data API | Vite/React and Express/SQLite |
| [`tools/`](tools/README.md) | Internal one-off utilities and meeting/transcript tools | Python |
| [`docs/PROJECT_ARCHITECTURE.md`](docs/PROJECT_ARCHITECTURE.md) | Structure and migration boundaries | — |

## Requirements

- Node.js 22 or newer and npm
- Python 3.12 or newer for the Flask app and Python tools
- PostgreSQL for GateKeeper runtime (credentials are not required for its unit tests)
- Playwright Chromium for Pressespiegel capture and publisher-login flows

Install all JavaScript workspace dependencies from the repository root:

```bash
npm ci
```

Create a Python environment for the Sportwerk Flask app:

```bash
python3 -m venv apps/sportwerk_web/.venv
source apps/sportwerk_web/.venv/bin/activate
python -m pip install -r apps/sportwerk_web/requirements.txt
python -m playwright install chromium
```

Optional Python utilities have a separate dependency list at `tools/requirements.txt`.

## Run applications

GateKeeper (Next.js on port 3000):

```bash
npm run dev
```

Sportwerk Flask app (port 5000):

```bash
apps/sportwerk_web/.venv/bin/python apps/sportwerk_web/app.py
```

Next.js proxies Pressespiegel and Flask tool routes to `http://127.0.0.1:5000` by default.
Run both apps to use those dashboard links. The local Flask server binds to loopback;
set `HOST=0.0.0.0` only when LAN access is intentional. Configure the Flask service in
`apps/sportwerk_web/.env.local` and GateKeeper in `apps/gatekeeper/.env.local`.

Spieltage UI and API:

```bash
npm run dev:spieltage
npm run start:spieltage-api
```

The Vite frontend defaults to port 5173; the API defaults to port 3001.

## Tests and checks

```bash
npm test
npm run test:python
npm run lint
npm run build
```

The local Google-auth bypass is opt-in, only accepts direct loopback requests, and is
disabled in production. It does not contact Google and is intended for local tests only.

## Deployment boundaries

GateKeeper's deployment root is now `apps/gatekeeper`; set the hosting project's root
directory accordingly when preparing a deployment. Its cron declarations are in
`apps/gatekeeper/vercel.json`. The Flask service is a separate long-running WSGI app;
it requires writable persistent `apps/sportwerk_web/Pressespiegel/instance/` storage
and one Gunicorn worker because browser sessions/jobs are process-local. The Trello
weekly job is separate from Flask web serving; the old root script path remains as a
compatibility launcher while its implementation lives under `apps/sportwerk_web/scripts/`.
No deployment configuration outside this repository is changed by this restructuring.
