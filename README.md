# KL AI Project Assessment

A web portal that assesses university students' team projects. Students bring their code (from GitHub or by working in
the portal's own editor), and the portal checks it with code-quality tools, runs it in locked sandboxes, compares it
for copying, asks Gemini for a review, and interviews each student about their own team's code. Teachers see every
step and approve the marks.

- **Backend:** Python 3.12+ with FastAPI (`backend/`)
- **Web app:** React with Vite (`frontend/`), built into `backend/app/static`
- **Sandboxes:** Docker containers with no internet (`backend/tools/sandbox/`)
- **VS Code extension:** students work in VS Code and the portal follows along (`vscode-extension/`)
- **AI:** Gemini 3.5 Flash-Lite (optional: without a key the tool checks still work)

---

## 1. What you need

| Software | Version | Needed for |
|---|---|---|
| Python | 3.12 or newer | the server |
| Node.js | 20 or newer | building the web app |
| Git | any recent | workspaces and GitHub import |
| Docker Desktop (or Docker Engine) | any recent | Run, Run tests, Start app, sandboxes |
| Java | 17 or newer | JPlag copy checking |

A computer with 8 CPUs and 16 GB of memory runs everything for a trial (about 10 projects at once).

## 2. First run on your own computer (Windows)

Open PowerShell in the project folder.

**Set up the server**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

Open `backend\.env` and fill in what you have. Everything is optional for a trial (see section 5).

**Build the web app**

```powershell
cd ..\frontend
npm install
npm run build
```

This writes the web app into `backend\app\static`, which the server serves.

**Start**

```powershell
cd ..\backend
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000.

- **Admin password:** made on the first start and written to `backend\data\initial_admin.txt`
  (or set `ADMIN_PASSWORD` in `.env` before the first start).
- **Trial students:** sign in with the roll numbers and passwords in `backend\seed\roster.example.csv`.
- **Start again from empty:** stop the server and delete `backend\data\`.

On Linux or macOS use `source .venv/bin/activate` and `python` in place of `.\.venv\Scripts\python`.

## 3. Build the sandboxes (once per machine)

Docker must be running. From `backend\tools\sandbox`:

```powershell
cd backend\tools\sandbox
docker build -t pa-sandbox-python:1  -f Dockerfile .
docker build -t pa-sandbox-node:2    -f node.Dockerfile .
docker build -t pa-sandbox-java:1    -f java.Dockerfile .
docker build -t pa-sandbox-gradle:1  -f gradle.Dockerfile .
docker build -t pa-sandbox-php:1     -f php.Dockerfile .
docker build -t pa-sandbox-dotnet:1  -f dotnet.Dockerfile .
docker build -t pa-sandbox-browser:1 -f browser.Dockerfile .
docker build -t pa-sandbox-proxy:5   -f proxy.Dockerfile .
```

Build only the languages you need; the portal tells students which ones it can run. MySQL, PostgreSQL and MongoDB
images are downloaded by Docker the first time a project needs one.

**Check:** in the portal, the admin's **Checking tools** page shows each tool and whether it is really installed.

## 4. Checking tools

| Tool | How to get it |
|---|---|
| Ruff, Bandit, Radon, Semgrep | installed by `pip install -r requirements.txt` |
| JPlag 6.2.0 (copy checking) | download `jplag-6.2.0-jar-with-dependencies.jar` from https://github.com/jplag/JPlag/releases and save it as `backend\tools\jplag\jplag.jar` (it is too big for GitHub) |
| SonarQube (optional) | run a SonarQube server and put its address and token in `backend\data\sonarqube.json` |

## 5. Settings (`backend\.env`)

| Setting | What it does |
|---|---|
| `GEMINI_API_KEY` | switches on the AI review agents, AI help and AI interview questions. Can also be pasted in the admin's Settings page |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | "Sign in with GitHub" for students (a GitHub OAuth App) |
| `PUBLIC_URL` | the address students open, for example `https://assess.example.edu` |
| `DATABASE_URL` | PostgreSQL for real use: `postgresql://USER:PASSWORD@HOST:5432/assessment` |
| `WORKSPACE_PARALLEL_RUNS` | sandbox runs at once on this server (default: one per two CPUs) |
| `RUN_SANDBOX_HERE` | `0` = this server only queues runs; other sandbox servers do them |
| `WORKER_NAME` | this machine's name in the admin's list of sandbox servers |

Never commit `.env` or anything in `backend\data\`: they hold passwords, keys and student data. The `.gitignore`
already keeps them out.

## 6. How a project goes through the portal

1. The admin opens an assessment window (opening and closing time).
2. Students sign in. They either connect GitHub and lock one repository and branch, or build the project in the
   portal's **project workspace**, alone or from VS Code.
3. In the workspace, every save is a version. The **live review** checks the code about 10 seconds after a change,
   and Gemini reviews what changed every 15 minutes or when asked. **Run**, **Run tests** and **Start app** run the
   code in a sandbox with no internet.
4. The admin starts the full review. Each step shows its proof. The project gets a suggested score out of 100, a
   grade, a copying percentage and an AI-content estimate.
5. Interviews: each student answers questions made from their own team's code, on a timer.
6. The admin checks and changes marks if needed (with a reason) and approves. Only then do students see results.

## 7. Running for many students (up to 5,000)

All runs and live checks wait in **one shared queue**. Any number of sandbox servers take jobs from it.

**The portal server** (website and database):

```powershell
$env:RUN_SANDBOX_HERE = "0"
$env:DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/assessment"
.\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

**Each extra sandbox server** (needs Docker, the sandbox images from section 3 and a copy of `backend/`, but no
database):

```powershell
.\.venv\Scripts\python -m app.run_worker --portal https://assess.example.edu --key <worker key> --name lab-server-2
```

The worker key is on the admin's **Checking tools** page, under **Sandbox servers**. That panel also shows each server,
how busy it is and how long students wait.

**Measured on one server with 8 CPUs and 16 GB:** about 55 short program runs a minute. A run takes about 3 seconds
alone and 4 to 9 seconds when busy. A live check finishes about 10 seconds after a save.

| | 10 projects | 100 projects | 5,000 students (about 1,250 projects) |
|---|---|---|---|
| Sandbox servers (8 CPU, 16 GB) | 1, shared with the portal | 2 | 8 (or 4 with 16 CPUs) |
| Portal server | the same machine | 4 CPU, 8 GB | 8 CPU, 16 GB and PostgreSQL |
| Final review of all projects (estimated) | about 20 minutes | about 1.5 to 2 hours | about 5 hours, overnight |

Students who run their code on their own laptops through the VS Code extension cut the server load further.

## 8. VS Code extension

The packaged extension is `vscode-extension/kl-portal.vsix`; the portal also serves it to students. In VS Code:
**Extensions → ... → Install from VSIX**. Students make a key in the workspace (**Connect VS Code**) and paste it
into the command **KL Portal: Connect**. See `vscode-extension/README.md`.

## 9. Changing the code

```powershell
cd backend
.\.venv\Scripts\python -m pytest tests -q
.\.venv\Scripts\python -m ruff check app --select F,B,E9 --ignore B008
```

The tests take about 6 minutes; the sandbox tests are skipped when Docker or an image is missing.

```powershell
cd frontend
npm run build
```

```powershell
cd vscode-extension
npm test
npm run package
```

**Where things are:**

- `backend/app/routers/`: the web API (students, admin, workspace, sandbox servers)
- `backend/app/pipeline/`: the review steps (snapshot, code review, tests, app run, copying, AI)
- `backend/app/workspace.py`, `workspace_run.py`, `runqueue.py`, `live_review.py`: the project workspace, its runs,
  the shared queue and the live review
- `frontend/src/`: the web app screens
