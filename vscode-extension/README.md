# KL Project Portal for VS Code

Work on your team project in VS Code on your own computer. The extension keeps your project folder in step with
your team's workspace on the portal, reports each compile and run, and shows the portal's live review beside
your code.

## Set up

1. **Once:** in the portal, open **Project workspace → Connect VS Code** and download the extension. In VS Code open
   Extensions, click **…**, choose **Install from VSIX…** and pick `kl-portal.vsix`.
2. In the portal click **Open in VS Code**. Allow the browser and VS Code to open the link. Your team's code is
   downloaded into `KL Projects/<your team>` in your home folder and opens in VS Code.
3. Fix the code and **save**. Each save goes to the portal as a new version under your name: there is no separate
   commit or push.

On another computer, or to use a folder of your own: make a key under **Use a key instead**, open the folder and run
**KL: Connect to the portal** from the Command Palette (Ctrl+Shift+P).

## What it does

- **Every save** goes to the portal as a new version under your name. If a teammate changed the same file on the
  portal, you are asked whether to compare, keep yours or take theirs.
- **Teammates' changes** are fetched every minute (setting `klPortal.pullSeconds`).
- **New, deleted and renamed files** in the VS Code explorer are synced too. **KL: Sync now** catches anything
  changed outside VS Code.
- **Compiles and runs** in the terminal are reported with their exit code and output (needs VS Code's shell
  integration, which is on by default). Tasks and Run and Debug sessions are reported too. Turn this off with
  `klPortal.reportRuns`.
- **The live review** (status bar, or **KL: Show the live review**) shows the tool findings, the quality checklist and
  the AI review, which the portal updates while you work.

Not synced: build and library folders (`node_modules`, `venv`, `target`, `build`, `dist`, …), compiled files, and
`.env` files, which often hold passwords (setting `klPortal.uploadEnvFiles`). Files over the portal's size limit
(2 MB) are sent as data files, kept outside the version history.

Runs on your own computer are shown as feedback. Marks come from the portal running your locked project in its own
sandbox.
