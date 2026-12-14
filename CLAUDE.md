# CLAUDE.md: rules for Claude Code in this project

KL AI Project Assessment: a FastAPI + React portal that assesses university student team projects (5,000+
students, about 1,250 teams). Full background, what is built and what is left: `docs/PROMPT_FOR_CLAUDE_CODE.md`.
How to install and run: `README.md`.

## Commands

- Backend tests (about 6 minutes; Docker tests skip when images are missing):
  `cd backend; .\.venv\Scripts\python -m pytest tests -q`
- Lint: `cd backend; .\.venv\Scripts\python -m ruff check app tests --select F,B,E9 --ignore B008`
- Web app build (writes `backend/app/static`): `cd frontend; npm run build`
- VS Code extension: `cd vscode-extension; npm test` and `npm run package`
- Run: `cd backend; .\.venv\Scripts\python -m uvicorn app.main:app --port 8000`
- After a backend change, restart the server: a running one keeps the old code.
- Never run two copies of the test suite at once: they share one test data folder and fail each other.

## Rules

- **Privacy:** never send student data, names, emails, the roster or the owner's details to outside services.
  Never commit `backend/data/` or `.env` (passwords, keys, the database, team workspaces). `.gitignore` covers them.
- **Credentials:** never print passwords or keys in chat. Test logins are in `backend/seed/roster.example.csv`; the
  admin password is in `backend/data/initial_admin.txt`. The Gemini key is typed by the owner in Settings, never by you.
- **Money:** an AI review uses the owner's paid Gemini key. Do not start full or live AI reviews yourself. When testing
  saves, pause automatic AI reviews first by adding a `settings` row `live_review` =
  `{"v": {"ai_every_minutes": 0, "ai_daily_per_team": 20}}`, and delete it afterwards.
- **Sandbox:** student code runs only inside the Docker sandboxes (no network, limits), never on the host.
- **Real data:** if you change a seed team's workspace while testing, put it back the way it was.
- **Style:** plain, short sentences in everything students and teachers read (screens, messages, docs).
  Messages tell the user what happened and what to do.
- **The owner** writes in Telugu mixed with English, often typed quickly; answer in plain English. The owner tends
  to add requirements instead of answering questions: act on sensible defaults and say what you chose.
- Do not commit or push unless asked. Commit messages end with the Co-Authored-By line the session gives.
