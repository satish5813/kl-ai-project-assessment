# Prompt for Claude Code: KL AI Project Assessment

Paste everything below the line into Claude Code, opened in the cloned project folder.

---

You are continuing work on **KL AI Project Assessment**, a web portal that assesses university students' team
projects at KL University (India). It must serve 5,000+ students (about 1,250 teams of up to 4) at the same time.
The code is in this folder (GitHub: `satish5813/kl-ai-project-assessment`, private). Read `CLAUDE.md` (rules) and
`README.md` (install and run) first, then this brief. Everything listed as built is in the code and has tests.

## 1. What the portal does

1. The admin opens an assessment window (opening and closing time).
2. A student signs in (roll number and password). The team's project comes from GitHub (connect GitHub, lock one
   repository and branch; one lock per team, by the team leader) **or** from the portal's own **project workspace**.
3. The full review runs in stages, each with proof: snapshot, code-quality tools (Ruff, Bandit, Radon, Semgrep,
   optional SonarQube), the team's own tests in a Docker sandbox, starting the app and taking screenshots in a
   headless browser, copy checking (JPlag plus our own comparison across all teams), an AI-content estimate, and
   Gemini review agents. The result: a suggested score out of 100, a grade A–D, a copying % and an AI-content %.
4. Interviews: each student answers 10 multiple-choice and 5 written questions made from their own team's code,
   on a timer, scored out of 100 with an ownership verdict.
5. The admin checks, changes marks with a reason, and approves. Only then do students see results.

## 2. Stack and layout

- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.0. SQLite at `backend/data/app.db` (PostgreSQL through
  `DATABASE_URL`). New tables are made by `create_all` at start.
- **Web app:** React 19 + Vite in `frontend/`, built into `backend/app/static`.
- **AI:** Gemini 3.5 Flash-Lite through `backend/app/ai/gateway.py`: `Gateway(names).ask(task, material, schema,
  max_output_tokens)`. It hides students' names, counts tokens and limits parallel calls. Prices are kept in Settings
  (`ai_prices`: 0.30 / 2.50 USD per million tokens in/out, 90 INR per USD).
- **Sandboxes:** Docker images built from `backend/tools/sandbox/`: `pa-sandbox-python:1`, `pa-sandbox-node:2`,
  `pa-sandbox-java:1`, `pa-sandbox-gradle:1`, `pa-sandbox-php:1`, `pa-sandbox-dotnet:1`, `pa-sandbox-browser:1`, `pa-sandbox-proxy:5`. Packages
  are installed through a registry-only proxy, then the container is cut off from every network before student
  code runs. Limits: Run file 1 GB, 2 CPUs, 30 s; Start app: app 3 GB + browser 2 GB + database 1.5 GB.
- Key files:
  - `backend/app/routers/`: `auth`, `student`, `admin`, `workspace`, `runworker` (sandbox servers)
  - `backend/app/pipeline/`: review stages (`snapshot`, `code_review`, `sandbox`, `apprun`, `database`, `jplag`,
    `plagiarism`, `agents`, `quality`, `structure`, `runner`)
  - `backend/app/workspace.py`: workspaces (a git repo per team at `data/workspaces/team-<id>`)
  - `backend/app/workspace_run.py`: Run file, Run tests, Start app, and "where it runs"
  - `backend/app/runqueue.py`: the shared job queue
  - `backend/app/run_worker.py`: the program for extra sandbox servers
  - `backend/app/live_review.py`: the live review
  - `backend/app/drive.py`: Google Drive import
  - `backend/app/security.py`: sessions, settings, VS Code keys
  - `frontend/src/`: `Workspace.jsx`, `LiveReview.jsx`, `Admin.jsx`, `Report.jsx`, `ui.jsx`, `api.js`
  - `vscode-extension/`: the KL Portal VS Code extension

## 3. Built so far (in order)

1. **The assessment portal:** the windows, GitHub locking, the staged review with proof, plagiarism, the AI agents,
   interviews, approval, and the admin dashboards. Also the "Checking tools" page showing what is really installed.
2. **Docker sandboxes, the app runner with screenshots, and the code-quality checklist.**
3. **Project workspace** (portal editor):
   - **Versions:** every save is a version by the student who made it. A quick follow-up save by the same student is
     folded into the same version. If that save undoes the previous one, the version is removed.
   - **Conflicts:** a save based on an old version is refused (409), so a teammate's work is never overwritten.
   - **Files:** rename, delete, upload, download as zip.
   - **Run** (file, with typed input), **Run tests**, and **Start app with screenshots**, all in the sandbox.
   - **Teacher activity:** who typed and saved what, runs, uploads and imports.
   - **Locking:** the team can lock the workspace as its project for review.
4. **Workspace, round two:**
   - **GitHub import** of whole repositories with all their folders (shallow clone; generated folders such as
     `node_modules` are skipped; clashes refused).
   - **Large datasets** (over 2 MB) are kept out of the version history through `.git/info/exclude`. Limits: 200 MB a
     file, 1 GB a team.
   - **Databases kept between runs:** MySQL, PostgreSQL and MongoDB in a Docker volume `pa-wsdb-<team>`, loaded from
     `.sql` files the first time; SQLite files are saved back. A "Start the database again" button resets it.
   - **AI help in the editor:** 40 questions a day per team.
5. **Google Drive dataset import** from "Anyone with the link" share links (files and Sheets as CSV, no sign-in).
   Only Google hosts are asked, and every redirect is checked.
6. **Spec Kit** installed (`.specify/`, `.claude/skills/speckit-*`).
7. **VS Code extension and live review:**
   - **Keys:** students make a key in the workspace (`klx_…`; only its SHA-256 is stored; valid 120 days; at most
     5). The extension uses it to sync files both ways, with conflict choices, and to report the runs students make
     on their own computers.
   - **Live review:** tool checks (Ruff, Bandit, structure and the quality checklist, without Semgrep, which is too
     slow) run about 10 s after the team goes quiet. Gemini reviews what changed every 15 minutes or on request
     (Settings `live_review`: `ai_every_minutes` 15, `ai_daily_per_team` 20). Teachers see it per team.
8. **First open of an empty workspace:** a "Start your project space" card offers the team's own GitHub project
   ("Load it here"), any GitHub link, the student's repositories, a folder upload or an empty file. The first AI
   review is told it is a first look: it says what the project is, how far it has got and the next steps. Those
   include which sandbox it runs in. The Review tab shows "Where your project runs" (sandbox per kind of run, plus
   what cannot run).
9. **Shared job queue for many servers:**
   - **One queue:** Run file, Run tests, Start app and the live checks are rows in `run_jobs`.
   - **Who takes jobs:** the portal server itself (unless `RUN_SANDBOX_HERE=0`) and any number of extra machines
     running `python -m app.run_worker --portal URL --key KEY --name NAME`. They talk over HTTPS with a worker key,
     and only the server holding a job may download its files or finish it.
   - **Order:** students' runs go before live checks. A team's runs go back to the server that ran them last for
     20 s, so its kept database is found.
   - **Lost jobs:** a server silent for 90 s loses its job to another (twice at most).
   - **Admin view:** Checking tools → "Sandbox servers" shows each server, how busy it is, the waits and the worker
     key. Students see "N runs ahead of yours".
   - **Default runs at once:** one per two CPUs.
10. **GitHub:** the project is pushed to the private repository, with a full how-to-run `README.md`. Student data,
    keys and the 79 MB JPlag jar are kept out.

## 4. Measured capacity (one machine: 8 CPUs, 16 GB)

- About 55 short runs a minute at 4–8 at once. More at once only makes each run slower; 24 at once dropped to about
  43 a minute.
- A run takes about 3 s alone and 4–9 s when busy. A live check takes about 2 s of server time and finishes about
  10 s after a save.
- Start app needs up to 6.5 GB, so only 2 at once per 16 GB server.
- Planning for 5,000 students: about 1,000 active at peak, about 400 runs a minute, so 8 sandbox servers of 8 CPU /
  16 GB (or 4 of 16 CPU / 32 GB), plus a portal server of 8 CPU / 16 GB with PostgreSQL. The final review of 1,250
  projects is estimated at about 5 hours overnight on those servers (3–5 minutes each; not yet measured).

## 5. Not done yet / next steps

1. **PostgreSQL for real use:** SQLite will not cope with 5,000 students. Test the whole app on PostgreSQL
   (`DATABASE_URL`), including the queue's claim race (`UPDATE … WHERE status='queued'`).
2. **Pilot with one or two sections** to measure the real full-review time per project and the real run rate.
3. **Unchecked on screen:** the admin's "Sandbox servers" panel, the Live review section in the teacher's view, and
   the Settings fields for the live review. All were checked by tests only.
4. **Start app on a remote sandbox server:** the screenshots travel back in the result, but this has been tested
   only with a project that has no web page.
5. **The VS Code extension inside real VS Code:** its core was tested against the live portal, not in the editor.
6. **The full review stages** still run on the review worker (`python -m app.worker`, the `WORKERS` setting), not
   through the new shared queue. Moving them in would let the same sandbox servers do the overnight batch.
7. Optional, later: Supabase or PostgreSQL storage, Google Drive folders (needs OAuth), gVisor for stronger
   sandboxing, and Kubernetes.

## 6. How to work here

- Follow `CLAUDE.md`: privacy, no secrets in chat or Git, no paid AI reviews started by you, student code only in
  the sandbox.
- Before changing something, read the module and its tests (`backend/tests/test_workspace.py` covers the workspace,
  runs, queue and live review; `test_flow.py` the review and interview; `test_sandbox.py` and `test_apprun.py` the
  sandboxes).
- After a change, run the lint and the tests. Rebuild the web app if `frontend/` changed, restart the server, and
  check the screen in the browser when the change can be seen.
- Report plainly what was checked and what was not.
