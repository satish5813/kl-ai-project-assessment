'use strict'
// KL Project Portal for VS Code: keeps a project folder in step with the team's workspace on the portal, reports
// each compile and run to the portal, and shows the portal's live review beside the code.

const vscode = require('vscode')
const fs = require('fs')
const os = require('os')
const path = require('path')
const core = require('./src/core')

const TOKEN_KEY = 'kl.token'
const ROOT_KEY = 'kl.root'
const BASE_KEY = 'kl.base'

let context
let status
let pollTimer
let panel
let limits = { file_kb: 2048, dataset_mb: 200 }
let lastReview = null
const busy = new Set() // files being written by us, so their save events are not sent back
const runs = new Map() // terminal executions in progress: output so far and start time

function settings () {
  const c = vscode.workspace.getConfiguration('klPortal')
  return {
    url: c.get('url') || 'http://localhost:8000',
    pullSeconds: Math.max(20, c.get('pullSeconds') || 60),
    reportRuns: c.get('reportRuns') !== false,
    uploadEnvFiles: !!c.get('uploadEnvFiles')
  }
}

async function portal () {
  const token = await context.secrets.get(TOKEN_KEY)
  if (!token) throw new core.PortalError(401, 'Not connected. Run "KL: Connect to the portal" first.')
  return new core.Portal(settings().url, token)
}

function root () {
  return context.workspaceState.get(ROOT_KEY) || null
}

function base () {
  return new Map(Object.entries(context.workspaceState.get(BASE_KEY) || {}))
}

async function saveBase (map) {
  await context.workspaceState.update(BASE_KEY, Object.fromEntries(map))
}

async function setBase (rel, hash) {
  const map = base()
  if (hash === null) map.delete(rel)
  else map.set(rel, hash)
  await saveBase(map)
}

function relOf (uri) {
  const top = root()
  if (!top || uri.scheme !== 'file') return null
  const rel = core.toRel(top, uri.fsPath)
  if (!rel || rel.startsWith('..') || path.isAbsolute(rel)) return null
  return core.isIgnored(rel, settings()) ? null : rel
}

function show (text, tooltip) {
  status.text = text
  status.tooltip = tooltip || 'KL Project Portal: click for the live review'
  status.show()
}

function showReviewSummary () {
  if (!root()) return show('$(plug) KL: not linked', 'Run "KL: Link this folder to my team workspace"')
  if (!lastReview || !lastReview.checks || !lastReview.checks.counts) return show('$(check) KL: synced')
  const c = lastReview.checks.counts
  const q = lastReview.checks.quality ? ` · quality ${lastReview.checks.quality.met_pct}%` : ''
  show(`$(check) KL: ${c.high} high · ${c.medium} medium${q}`)
}

function fail (error, where) {
  const message = error && error.message ? error.message : String(error)
  if (error && error.status === 401) show('$(error) KL: sign in again', message)
  else show('$(warning) KL: not synced', `${where}: ${message}`)
  return message
}

// ------------------------------------------------------------------ connecting and linking

async function connect () {
  const url = await vscode.window.showInputBox({
    title: 'KL Project Portal (1 of 2)',
    prompt: 'The portal address',
    value: settings().url,
    ignoreFocusOut: true
  })
  if (!url) return
  const token = await vscode.window.showInputBox({
    title: 'KL Project Portal (2 of 2)',
    prompt: 'Your VS Code key. In the portal: Project workspace → Connect VS Code → Make a key.',
    password: true,
    ignoreFocusOut: true,
    validateInput: (v) => (v.trim().startsWith('klx_') ? null : 'A VS Code key starts with klx_')
  })
  if (!token) return
  const trial = new core.Portal(url.trim(), token.trim())
  try {
    const me = await trial.me()
    if (!me.team) throw new core.PortalError(403, 'You are not in a team yet. Ask your admin to add you.')
    await vscode.workspace.getConfiguration('klPortal').update('url', url.trim(), vscode.ConfigurationTarget.Global)
    await context.secrets.store(TOKEN_KEY, token.trim())
    vscode.window.showInformationMessage(`Connected as ${me.name} (${me.team}).`)
    if (!root()) await link()
    else start()
  } catch (error) {
    vscode.window.showErrorMessage(`Could not connect: ${error.message}`)
  }
}

async function link () {
  const folders = vscode.workspace.workspaceFolders || []
  let folder = folders[0]
  if (folders.length > 1) {
    const pick = await vscode.window.showQuickPick(folders.map((f) => ({ label: f.name, description: f.uri.fsPath, f })),
      { title: 'Which folder holds your team project?' })
    if (!pick) return
    folder = pick.f
  }
  if (!folder) {
    vscode.window.showWarningMessage('Open your project folder in VS Code first (File → Open Folder).')
    return
  }
  try {
    const p = await portal()
    const manifest = await p.manifest()
    limits = manifest.limits || limits
    const top = folder.uri.fsPath
    const local = core.localHashes(top, settings(), limits)
    const remote = core.remoteHashes(manifest)
    let choice = 'merge'
    if (local.size && remote.size) {
      const answer = await vscode.window.showWarningMessage(
        `This folder has ${local.size} files and the team workspace has ${remote.size}. How should they be joined?`,
        { modal: true },
        'Join both (ask about files that differ)', 'Use the portal files here', 'Send this folder to the portal')
      if (!answer) return
      choice = answer.startsWith('Join') ? 'merge' : answer.startsWith('Use') ? 'portal' : 'mine'
    }
    await context.workspaceState.update(ROOT_KEY, top)
    await saveBase(new Map())
    await syncAll(choice)
    start()
  } catch (error) {
    vscode.window.showErrorMessage(fail(error, 'Link'))
  }
}

async function unlink () {
  await context.workspaceState.update(ROOT_KEY, undefined)
  await saveBase(new Map())
  stop()
  showReviewSummary()
  vscode.window.showInformationMessage('This folder is no longer linked. Nothing was deleted on either side.')
}

async function disconnect () {
  await context.secrets.delete(TOKEN_KEY)
  stop()
  show('$(plug) KL: not connected', 'Run "KL: Connect to the portal"')
  vscode.window.showInformationMessage('Signed out of the portal on this computer. Remove the key in the portal too if you no longer need it.')
}

// One click in the portal: vscode://kl-university.kl-portal/open?portal=<address>&key=<klx_ key>. Signs in, puts the
// team's code in a folder of its own and opens it there; every save then goes back to the portal.
const PENDING_KEY = 'kl.pending'

async function openFromPortal (uri) {
  const query = new URLSearchParams(uri.query)
  const url = (query.get('portal') || '').trim()
  const token = (query.get('key') || '').trim()
  if (!/^https?:\/\//.test(url) || !token.startsWith('klx_')) {
    vscode.window.showErrorMessage('This link is not a KL portal link. Use "Open in VS Code" in the portal workspace.')
    return
  }
  try {
    const me = await new core.Portal(url, token).me()
    if (!me.team) throw new core.PortalError(403, 'You are not in a team yet. Ask your admin to add you.')
    await vscode.workspace.getConfiguration('klPortal').update('url', url, vscode.ConfigurationTarget.Global)
    await context.secrets.store(TOKEN_KEY, token)
    const folder = path.join(os.homedir(), 'KL Projects', me.team.replace(/[^\w .-]+/g, '_'))
    fs.mkdirSync(folder, { recursive: true })
    const open = (vscode.workspace.workspaceFolders || [])[0]
    if (open && path.resolve(open.uri.fsPath) === path.resolve(folder)) return finishOpen(folder)
    await context.globalState.update(PENDING_KEY, folder)
    await vscode.commands.executeCommand('vscode.openFolder', vscode.Uri.file(folder),
      { forceNewWindow: !!(vscode.workspace.workspaceFolders || []).length })
  } catch (error) {
    vscode.window.showErrorMessage(`Could not open your team's code: ${error.message}`)
  }
}

// After the folder opened (VS Code starts again in it): link it and fetch the team's files.
async function finishOpen (folder) {
  await context.globalState.update(PENDING_KEY, undefined)
  if (root() !== folder) {
    await context.workspaceState.update(ROOT_KEY, folder)
    await saveBase(new Map())
  }
  await syncAll('merge')
  start()
  vscode.window.showInformationMessage(
    'Your team\'s code is open. Just edit and save: each save goes to the portal as a new version under your name. ' +
    'No commit or push is needed. Teammates\' changes come in every minute.')
}

// ------------------------------------------------------------------ syncing

// Bring both sides together. mode: merge (ask about files changed on both), portal (portal wins), mine (local wins),
// pull (only take changes from the portal; local changes are sent when saved).
async function syncAll (mode = 'merge') {
  const top = root()
  if (!top) return
  const p = await portal()
  show('$(sync~spin) KL: syncing')
  const manifest = await p.manifest()
  limits = manifest.limits || limits
  const local = core.localHashes(top, settings(), limits)
  const remote = core.remoteHashes(manifest)
  const known = base()
  const todo = core.plan(local, remote, known)
  for (const rel of todo.same) known.set(rel, local.get(rel))
  let conflicts = todo.conflicts
  let sent = 0
  let got = 0
  const problems = []
  if (mode === 'portal') { todo.download.push(...conflicts, ...todo.upload); todo.upload = []; conflicts = [] }
  if (mode === 'mine') { todo.upload.push(...conflicts); conflicts = [] }
  if (mode === 'merge' && conflicts.length) {
    const answer = await vscode.window.showWarningMessage(
      `${conflicts.length} file${conflicts.length === 1 ? ' was' : 's were'} changed both here and on the portal: ` +
      `${conflicts.slice(0, 4).join(', ')}${conflicts.length > 4 ? '…' : ''}.`,
      { modal: true }, 'Keep the portal versions', 'Keep my versions', 'Keep both (save theirs beside mine)')
    if (answer === 'Keep the portal versions') todo.download.push(...conflicts)
    else if (answer === 'Keep my versions') todo.upload.push(...conflicts)
    else if (answer && answer.startsWith('Keep both')) {
      for (const rel of conflicts) {
        try {
          const buffer = await p.readRaw(rel)
          const copy = rel.replace(/(\.[^./]+)?$/, '.portal$1')
          fs.writeFileSync(path.join(top, ...copy.split('/')), buffer)
          todo.upload.push(rel)
        } catch (error) { problems.push(`${rel}: ${error.message}`) }
      }
    }
    conflicts = []
  }
  if (mode === 'pull') todo.upload = []
  for (const rel of todo.download) {
    try {
      busy.add(rel)
      known.set(rel, remote.get(rel).startsWith('size:') ? (await core.pullFile(p, top, rel), remote.get(rel)) : await core.pullFile(p, top, rel))
      got++
    } catch (error) { problems.push(`${rel}: ${error.message}`) } finally { busy.delete(rel) }
  }
  for (const rel of todo.upload) {
    try {
      const remoteHash = remote.get(rel)
      const sentFile = await core.pushFile(p, top, rel, remoteHash && !remoteHash.startsWith('size:') ? remoteHash : null, limits)
      known.set(rel, sentFile.kind === 'data' ? sentFile.hash : local.get(rel))
      sent++
    } catch (error) { problems.push(`${rel}: ${error.message}`) }
  }
  for (const rel of todo.deleteLocal) { // a teammate deleted it, and it was not changed here
    try {
      busy.add(rel)
      await vscode.workspace.fs.delete(vscode.Uri.file(path.join(top, ...rel.split('/'))), { useTrash: true })
      known.delete(rel)
      got++
    } catch (error) { problems.push(`${rel}: ${error.message}`) } finally { busy.delete(rel) }
  }
  // Files deleted here while VS Code was closed are left on the portal: delete them in the explorer to remove them.
  for (const rel of todo.deleteRemote) known.delete(rel)
  await saveBase(known)
  if (mode !== 'pull' || got || problems.length) {
    const text = `KL sync: ${sent} sent, ${got} received${problems.length ? `, ${problems.length} problem${problems.length === 1 ? '' : 's'}` : ''}.`
    if (problems.length) vscode.window.showWarningMessage(`${text} ${problems.slice(0, 3).join(' · ')}`)
    else if (mode !== 'pull' || got) vscode.window.setStatusBarMessage(text, 6000)
  }
  await refreshReview()
}

async function sendSaved (document) {
  const rel = relOf(document.uri)
  if (!rel || busy.has(rel)) return
  const top = root()
  try {
    show('$(sync~spin) KL: saving')
    const p = await portal()
    const known = base()
    const sent = await core.pushFile(p, top, rel, known.get(rel) && !known.get(rel).startsWith('size:') ? known.get(rel) : null, limits)
    await setBase(rel, sent.kind === 'text' ? sent.hash : sent.kind === 'data' ? sent.hash : core.sha1(fs.readFileSync(document.uri.fsPath)))
    showReviewSummary()
    scheduleReviewRefresh()
  } catch (error) {
    if (error.status === 409) return conflict(rel)
    fail(error, rel)
  }
}

async function conflict (rel) {
  show('$(warning) KL: conflict', `${rel} was changed on the portal by a teammate`)
  const answer = await vscode.window.showWarningMessage(
    `${rel} was changed on the portal by a teammate since you last synced it.`,
    'Compare', 'Keep mine', 'Take theirs')
  const top = root()
  const p = await portal()
  try {
    if (answer === 'Compare') {
      const buffer = await p.readRaw(rel)
      const temp = path.join(os.tmpdir(), `kl-portal-${Date.now()}-${path.basename(rel)}`)
      fs.writeFileSync(temp, buffer)
      await vscode.commands.executeCommand('vscode.diff', vscode.Uri.file(temp),
        vscode.Uri.file(path.join(top, ...rel.split('/'))), `${rel}: portal ↔ yours`)
      vscode.window.showInformationMessage(`Change your copy of ${rel} as you need, then save it and choose "Keep mine".`, 'Keep mine')
        .then((again) => again && keepMine(rel))
    } else if (answer === 'Keep mine') {
      await keepMine(rel)
    } else if (answer === 'Take theirs') {
      busy.add(rel)
      const hash = await core.pullFile(p, top, rel)
      busy.delete(rel)
      await setBase(rel, hash)
      showReviewSummary()
    }
  } catch (error) {
    busy.delete(rel)
    fail(error, rel)
  }
}

async function keepMine (rel) {
  const p = await portal()
  const current = await p.manifest()
  const theirs = current.files.find((f) => f.path === rel)
  const sent = await core.pushFile(p, root(), rel, theirs ? theirs.hash : null, limits)
  await setBase(rel, sent.hash)
  showReviewSummary()
  vscode.window.setStatusBarMessage(`KL: your version of ${rel} was saved to the portal.`, 5000)
}

async function onCreated (event) {
  for (const uri of event.files) {
    const rel = relOf(uri)
    if (!rel) continue
    try {
      if (fs.statSync(uri.fsPath).isFile()) {
        const p = await portal()
        const sent = await core.pushFile(p, root(), rel, null, limits)
        await setBase(rel, sent.hash)
      }
    } catch (error) {
      if (error.status !== 409) fail(error, rel) // already on the portal: the next sync sorts it out
    }
  }
}

async function onDeleted (event) {
  for (const uri of event.files) {
    const rel = relOf(uri)
    if (!rel || busy.has(rel)) continue
    try {
      const p = await portal()
      await p.remove(rel)
      const known = base()
      for (const key of [...known.keys()]) if (key === rel || key.startsWith(rel + '/')) known.delete(key)
      await saveBase(known)
    } catch (error) {
      if (error.status !== 404) fail(error, rel)
    }
  }
  scheduleReviewRefresh()
}

async function onRenamed (event) {
  for (const { oldUri, newUri } of event.files) {
    const from = relOf(oldUri)
    const to = relOf(newUri)
    if (!from || !to) continue
    try {
      const p = await portal()
      await p.rename(from, to)
      const known = base()
      for (const key of [...known.keys()]) {
        if (key === from || key.startsWith(from + '/')) {
          known.set(to + key.slice(from.length), known.get(key))
          known.delete(key)
        }
      }
      await saveBase(known)
    } catch (error) {
      if (error.status !== 404) fail(error, `${from} → ${to}`)
    }
  }
}

// ------------------------------------------------------------------ compile and run reports

function insideRoot (fsPath) {
  const top = root()
  if (!top) return false
  if (!fsPath) return (vscode.workspace.workspaceFolders || []).length === 1
  const rel = path.relative(top, fsPath)
  return !rel.startsWith('..') && !path.isAbsolute(rel)
}

function onRunStart (event) {
  if (!settings().reportRuns || !root()) return
  const execution = event.execution
  const entry = { started: Date.now(), output: '' }
  runs.set(execution, entry)
  ;(async () => {
    try {
      for await (const data of execution.read()) {
        entry.output += data
        if (entry.output.length > 60000) entry.output = entry.output.slice(-40000)
      }
    } catch {}
  })()
}

async function onRunEnd (event) {
  const execution = event.execution
  const entry = runs.get(execution)
  runs.delete(execution)
  if (!entry || !settings().reportRuns) return
  const cwd = execution.cwd && execution.cwd.fsPath
  if (!insideRoot(cwd)) return
  const command = (execution.commandLine && execution.commandLine.value || '').trim()
  if (!command) return
  await report({
    command,
    exit_code: typeof event.exitCode === 'number' ? event.exitCode : null,
    seconds: Math.round((Date.now() - entry.started) / 100) / 10,
    output: core.cleanOutput(entry.output),
    source: 'terminal'
  })
}

async function onTaskEnd (event) {
  if (!settings().reportRuns || !root()) return
  const task = event.execution.task
  await report({ command: `Task: ${task.name}`, exit_code: typeof event.exitCode === 'number' ? event.exitCode : null, output: '', source: 'task' })
}

async function onDebugEnd (session) {
  if (!settings().reportRuns || !root()) return
  const folder = session.workspaceFolder && session.workspaceFolder.uri.fsPath
  if (folder && !insideRoot(folder)) return
  await report({ command: `Run and debug: ${session.name} (${session.type})`, exit_code: null, output: '', source: 'debug' })
}

async function report (body) {
  try {
    const p = await portal()
    const done = await p.localRun(body)
    if (done.recorded) {
      vscode.window.setStatusBarMessage(`KL: run reported${body.exit_code === 0 ? ' (passed)' : body.exit_code ? ` (exit ${body.exit_code})` : ''}`, 4000)
      scheduleReviewRefresh()
    }
  } catch (error) {
    fail(error, 'Run report')
  }
}

// ------------------------------------------------------------------ the live review

let refreshTimer
function scheduleReviewRefresh () {
  clearTimeout(refreshTimer)
  refreshTimer = setTimeout(refreshReview, 20000) // the portal checks about 10 seconds after the last change
}

async function refreshReview () {
  if (!root()) return showReviewSummary()
  try {
    lastReview = await (await portal()).liveReview()
    showReviewSummary()
    if (panel) panel.webview.html = render(lastReview, panel.webview)
    if (lastReview.status !== 'idle') scheduleReviewRefresh()
  } catch (error) {
    fail(error, 'Live review')
  }
}

function openReview () {
  if (panel) {
    panel.reveal(vscode.ViewColumn.Beside)
  } else {
    panel = vscode.window.createWebviewPanel('klReview', 'KL live review', vscode.ViewColumn.Beside, { enableScripts: true })
    panel.onDidDispose(() => { panel = null })
    panel.webview.onDidReceiveMessage(async (message) => {
      if (message.type === 'refresh') return refreshReview()
      if (message.type === 'open' && message.file && root()) {
        const uri = vscode.Uri.file(path.join(root(), ...String(message.file).split('/')))
        const line = Math.max(0, (Number(message.line) || 1) - 1)
        const doc = await vscode.workspace.openTextDocument(uri)
        await vscode.window.showTextDocument(doc, { viewColumn: vscode.ViewColumn.One, selection: new vscode.Range(line, 0, line, 0) })
      }
      if (message.type === 'ai') {
        try {
          lastReview = await (await portal()).askAi()
          panel && (panel.webview.html = render(lastReview, panel.webview))
          scheduleReviewRefresh()
        } catch (error) {
          vscode.window.showWarningMessage(error.message)
        }
      }
    })
  }
  panel.webview.html = render(lastReview, panel.webview)
  refreshReview()
}

const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
const when = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '')

function render (r, webview) {
  const nonce = Math.random().toString(36).slice(2)
  const link = (file, line, text) => file ? `<a href="#" data-file="${esc(file)}" data-line="${esc(line || 1)}">${esc(text)}</a>` : esc(text)
  let body = '<p class="muted">Loading…</p>'
  if (r) {
    const c = r.checks || {}
    const counts = c.counts || { high: 0, medium: 0, low: 0 }
    const q = c.quality
    const ai = r.ai || {}
    body = `
      <div class="row"><h2>Live review</h2><span class="muted">${r.status === 'idle' ? `checked ${esc(when(r.checked_at))}` : r.status === 'reviewing' ? 'AI review running…' : 'checking your latest change…'}</span>
        <button data-msg="refresh">Refresh</button></div>
      ${c.error ? `<p class="warn">${esc(c.error)}</p>` : ''}
      <div class="tiles">
        <div class="tile"><b class="${counts.high ? 'bad' : ''}">${counts.high}</b><span>high</span></div>
        <div class="tile"><b>${counts.medium}</b><span>medium</span></div>
        <div class="tile"><b>${counts.low}</b><span>low</span></div>
        <div class="tile"><b>${q ? q.met_pct + '%' : '–'}</b><span>quality checklist</span></div>
        <div class="tile"><b>${q && q.completeness.implemented_pct != null ? q.completeness.implemented_pct + '%' : '–'}</b><span>functions done</span></div>
      </div>
      <h3>AI review</h3>
      ${!r.ai_enabled ? '<p class="muted">AI review is switched off on this server.</p>' : ''}
      ${ai.error ? `<p class="warn">${esc(ai.error)}</p>` : ''}
      ${ai.summary ? `<p>${esc(ai.summary)}</p><p class="muted">${esc(when(r.ai_at))}${r.ai_current ? ' · up to date' : ' · your code has changed since'}</p>` : r.ai_enabled ? '<p class="muted">No AI review yet.</p>' : ''}
      ${(ai.issues || []).length ? `<ul>${ai.issues.map((i) => `<li><span class="pill ${esc(i.severity)}">${esc(i.severity)}</span> ${link(i.file, i.line, `${i.file || ''}${i.line ? ':' + i.line : ''}`)} ${esc(i.problem)}<br><span class="muted">Fix: ${esc(i.fix)}</span></li>`).join('')}</ul>` : ''}
      ${(ai.strengths || []).length ? `<p><b>Good:</b> ${ai.strengths.map(esc).join(' · ')}</p>` : ''}
      ${(ai.next_steps || []).length ? `<p><b>Next:</b></p><ol>${ai.next_steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ol>` : ''}
      ${r.ai_enabled ? `<p><button data-msg="ai" ${r.ai_current || r.status !== 'idle' ? 'disabled' : ''}>Ask for an AI review now</button>
        <span class="muted">${esc(r.ai_used_today)} of ${esc(r.ai_daily)} today for your team${r.ai_every_minutes ? ` · runs by itself every ${esc(r.ai_every_minutes)} min while you work` : ''}</span></p>` : ''}
      <h3>Tool findings</h3>
      ${(c.findings || []).length ? `<ul>${c.findings.slice(0, 30).map((f) => `<li><span class="pill ${esc(f.severity)}">${esc(f.severity)}</span> ${link(f.file, f.line, `${f.file}:${f.line}`)} ${esc(f.message)} <span class="muted">${esc(f.tool)} ${esc(f.rule)}</span></li>`).join('')}</ul>` : '<p class="muted">No findings.</p>'}
      ${q && q.items.length ? `<h3>Quality checklist: needs work</h3><ul>${q.items.map((i) => `<li><span class="pill ${i.status === 'bad' ? 'high' : 'medium'}">${esc(i.status === 'bad' ? 'missed' : 'partly')}</span> ${esc(i.name)}: ${esc(i.measured)} <span class="muted">(target ${esc(i.target)})</span></li>`).join('')}</ul>` : ''}
      <h3>Latest runs</h3>
      ${(r.runs || []).length ? `<ul>${r.runs.map((x) => `<li><span class="pill ${x.ok ? 'ok' : x.ok === false ? 'high' : 'low'}">${x.ok ? 'passed' : x.ok === false ? 'failed' : 'ran'}</span> ${esc(x.command || `${x.mode || 'run'} ${x.path || ''}`)} <span class="muted">${x.kind === 'local_run' ? 'your computer' : 'portal sandbox'} · ${esc(x.by)} · ${esc(when(x.at))}</span></li>`).join('')}</ul>` : '<p class="muted">No runs yet. Compile or run in the terminal and it shows here.</p>'}
    `
  }
  return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';">
<style>
body{font-family:var(--vscode-font-family);font-size:13px;color:var(--vscode-foreground);padding:4px 14px 24px;line-height:1.5}
h2{margin:0;font-size:16px} h3{margin:20px 0 6px;font-size:13px}
.row{display:flex;gap:10px;align-items:center;margin:10px 0} .row button{margin-left:auto}
.muted{color:var(--vscode-descriptionForeground)} .warn{color:var(--vscode-editorWarning-foreground)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:8px}
.tile{border:1px solid var(--vscode-panel-border);border-radius:6px;padding:8px} .tile b{display:block;font-size:20px} .tile span{color:var(--vscode-descriptionForeground)}
.bad{color:var(--vscode-errorForeground)} ul{padding-left:18px} li{margin:6px 0}
.pill{font-size:11px;border-radius:9px;padding:0 7px;border:1px solid var(--vscode-panel-border)}
.pill.high{color:var(--vscode-errorForeground)} .pill.medium{color:var(--vscode-editorWarning-foreground)} .pill.ok{color:var(--vscode-testing-iconPassed)}
button{background:var(--vscode-button-background);color:var(--vscode-button-foreground);border:0;padding:4px 10px;border-radius:3px;cursor:pointer}
button[disabled]{opacity:.5;cursor:default} a{color:var(--vscode-textLink-foreground)}
</style></head><body>${body}
<script nonce="${nonce}">
const vscode = acquireVsCodeApi();
document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-file]'); if (a) { e.preventDefault(); vscode.postMessage({ type: 'open', file: a.dataset.file, line: a.dataset.line }); return }
  const b = e.target.closest('[data-msg]'); if (b && !b.disabled) vscode.postMessage({ type: b.dataset.msg })
});
</script></body></html>`
}

// ------------------------------------------------------------------ start and stop

function start () {
  stop()
  if (!root()) return showReviewSummary()
  syncAll('pull').catch((error) => fail(error, 'Sync'))
  pollTimer = setInterval(() => {
    syncAll('pull').catch((error) => fail(error, 'Sync'))
  }, settings().pullSeconds * 1000)
}

function stop () {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = null
}

function activate (ctx) {
  context = ctx
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50)
  status.command = 'kl.showReview'
  ctx.subscriptions.push(status,
    vscode.commands.registerCommand('kl.connect', connect),
    vscode.commands.registerCommand('kl.link', link),
    vscode.commands.registerCommand('kl.unlink', unlink),
    vscode.commands.registerCommand('kl.disconnect', disconnect),
    vscode.commands.registerCommand('kl.sync', () => syncAll('merge').catch((e) => vscode.window.showErrorMessage(fail(e, 'Sync')))),
    vscode.commands.registerCommand('kl.showReview', openReview),
    vscode.workspace.onDidSaveTextDocument(sendSaved),
    vscode.workspace.onDidCreateFiles(onCreated),
    vscode.workspace.onDidDeleteFiles(onDeleted),
    vscode.workspace.onDidRenameFiles(onRenamed),
    vscode.tasks.onDidEndTaskProcess(onTaskEnd),
    vscode.debug.onDidTerminateDebugSession(onDebugEnd),
    { dispose: stop })
  if (vscode.window.onDidStartTerminalShellExecution) { // VS Code 1.93 and later, with shell integration on
    ctx.subscriptions.push(vscode.window.onDidStartTerminalShellExecution(onRunStart),
      vscode.window.onDidEndTerminalShellExecution(onRunEnd))
  }
  ctx.subscriptions.push(vscode.window.registerUriHandler({ handleUri: openFromPortal }))
  ctx.secrets.get(TOKEN_KEY).then((token) => {
    const pending = ctx.globalState.get(PENDING_KEY)
    const open = (vscode.workspace.workspaceFolders || [])[0]
    if (token && pending && open && path.resolve(open.uri.fsPath) === path.resolve(pending)) {
      return finishOpen(pending).catch((error) => vscode.window.showErrorMessage(fail(error, 'Open')))
    }
    if (!token) show('$(plug) KL: connect', 'In the portal workspace, click "Open in VS Code"')
    else start()
  })
}

function deactivate () {
  stop()
}

module.exports = { activate, deactivate, render }
