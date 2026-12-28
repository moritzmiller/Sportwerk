# Sportwerk Monorepo

## Workspace map

| Path | Purpose | Runtime |
| --- | --- | --- |
| `apps/gatekeeper/` | Event platform, ticketing, scanner, payments, CRM, ERICH | Next.js, Node.js, Prisma |
| `apps/sportwerk_web/` | Dashboard, Pressespiegel, Trello and participation tools | Flask, Python, Playwright |
| `apps/spieltage/` | Game-day frontend and read-only API | Vite/React, Express/SQLite |
| `tools/` | Standalone analytics, Google, transcript and PDF tools | Python |
| `docs/` | Cross-application architecture | Markdown |

The root npm package and lockfile form the workspace orchestrator. `apps/gatekeeper`
owns its Next/Prisma configuration, dependencies, package scripts, source, tests
and deploy configuration. `apps/spieltage` has independent frontend and API
packages. Root npm commands delegate to the workspaces.

The Flask app keeps templates, static assets, Pressespiegel browser/PDF logic,
Trello integrations, participation generation and Python regression tests in one
application directory. Its ignored `Pressespiegel/instance/` runtime data moved
with that service to preserve browser profiles and generated files.

## Runtime boundaries

- Next.js proxies selected Flask paths through `PRESSESPIEGEL_BASE_URL`; the
  local default remains `http://127.0.0.1:5000`.
- Flask browser sessions and jobs remain process-local. Use one Gunicorn worker
  with threads and persistent writable `Pressespiegel/instance/` storage.
- Trello’s weekly mirror remains a separate host-scheduled job. Its canonical
  implementation is in `apps/sportwerk_web/scripts/`; a root compatibility
  launcher preserves the old cron command path.
- GateKeeper’s Vercel config is in `apps/gatekeeper/vercel.json`. The hosting
  project Root Directory must be set to `apps/gatekeeper` before a future deploy;
  repository changes do not update hosting control-panel settings.
- The SQLite game database is runtime data at `apps/spieltage/backend/niners.db`
  and is intentionally ignored by Git.

## Next operational work

1. Update the hosting project Root Directory to `apps/gatekeeper` before the
   next deployment, and configure the Flask service as its own WSGI target.
2. Separate Trello job state from Flask memory if the service ever needs multiple
   workers or concurrent replicas.
3. Add CI jobs that install/test/build each application independently.
4. Configure Spieltage API CORS origins and SQLite database location per
   environment rather than relying on development defaults.

## Local Google authentication for Flask tests

The local bypass requires both `SPORTWERK_ENV=test` and
`SPORTWERK_LOCAL_AUTH=1`. It accepts only direct loopback requests, rejects
forwarded requests, and is disabled in production. Tests need neither Google
credentials nor Google API access.
