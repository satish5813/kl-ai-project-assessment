# KL Project Portal for VS Code

Work on your team project in VS Code on your own computer. The extension keeps your project folder in step with
your team's workspace on the portal, reports each compile and run, and shows the portal's live review beside
your code.

## Set up (once)

1. In the portal, open **Project workspace → Connect VS Code** and choose **Make a key**. Copy the key: it is shown
   only once.
2. In VS Code, install this extension (Extensions view → `…` → **Install from VSIX…**, pick `kl-portal.vsix`).
3. Open your project folder (**File → Open Folder**).
4. Run **KL: Connect to the portal** from the Command Palette (Ctrl+Shift+P). Enter the portal address and paste the
   key. Then choose how to join this folder with your team's workspace.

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
