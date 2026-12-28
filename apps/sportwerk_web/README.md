# Sportwerk Web

The Flask application serves the Sportwerk dashboard plus the Pressespiegel,
Trello, participation-terms, and task-management tools. GateKeeper is a separate
Next.js workspace and proxies selected routes to this service.

## Local setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
cp .env.example .env.local
python app.py
```

The development server listens on `127.0.0.1:5000`. Set `HOST=0.0.0.0` only if
LAN access is intentional. In production, run `Pressespiegel.web_app:app` under
Gunicorn/Waitress rather than Flask's built-in server. Browser sessions and jobs
are process-local, so use one Gunicorn worker with threads. Persist and back up
`Pressespiegel/instance/`; it stores login profiles and generated work.

When GateKeeper is running locally, its default proxy target is
`http://127.0.0.1:5000`. See [`Pressespiegel/README.md`](Pressespiegel/README.md)
for publisher-login and PDF workflow details.

## Google authentication in local tests

To bypass Google OAuth only in direct loopback tests, set both
`SPORTWERK_ENV=test` and `SPORTWERK_LOCAL_AUTH=1`:

```bash
SPORTWERK_ENV=test SPORTWERK_LOCAL_AUTH=1 \
  python -m unittest discover -s tests -p 'test_*.py'
```

The bypass is opt-in, rejects forwarded requests, and is disabled in production.
No Google credentials or network access are needed for the regression suite.

## Automatische Trello-Board-Spiegelung

Die Multi-Board-Spiegelung kann im Trello-Tool unter **Automatisierung** mit
Wochentag und Berliner Uhrzeit konfiguriert und über den Schalter aktiviert
oder deaktiviert werden. Der Standard ist Montag um 08:00 Uhr; die Automatik
ist zunächst ausgeschaltet. Ein Lauf archiviert die bestehenden Ziellisten und
baut das Zielboard aus den Quellboards neu auf. Vorher werden alle Quellboards
lesend geprüft und eingelesen.

Der Zeitplan wird in `Pressespiegel/instance/trello-mirror-schedule.json`
persistent gespeichert. Der Flask-Prozess muss zum Ausführungszeitpunkt laufen;
bei Neustart wird der Zeitplan wieder aufgenommen. Es wird kein Host-Cronjob
angelegt. Den manuellen Start gibt es weiterhin im Trello-Tool.

Trello-Zugangsdaten müssen im Service-Environment oder in `Sportwerk/.env.local`
als `TRELLO_API_KEY` und `TRELLO_TOKEN` verfügbar sein. Für den Flask/Gunicorn-
Betrieb weiterhin einen einzelnen Worker verwenden, wie im Abschnitt zum
Serverbetrieb beschrieben.

## Checks

```bash
python scripts/check-sportwerk.py
python -m unittest discover -s tests -p 'test_*.py'
node scripts/build-jsx.js
```
