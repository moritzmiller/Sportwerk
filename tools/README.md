# Internal tools

These scripts are standalone or operator-run utilities, not deployed web apps:

- `google/`: Calendar, Meet, and Gmail helpers
- `analytics/`: data-analysis scripts
- `pdf_excel/`: spreadsheet-to-PDF generator and local templates/data
- `sw_agent/`: interactive internal assistant using selected tools
- `transkript/`: meeting transcription and protocol generation
- `protokoll/`: small protocol/web-extension experiment

Install optional dependencies with `python -m pip install -r tools/requirements.txt`.
Run scripts from the repository root unless their own help says otherwise.
Some tools require user data, Google OAuth files, or API keys; no credentials are
included in this repository.
