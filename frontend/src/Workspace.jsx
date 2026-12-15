import { useEffect, useMemo, useRef, useState } from 'react'
import { api, fmtDate } from './api.js'
import { ErrorNote } from './ui.jsx'
import LiveReview, { ConnectVsCode } from './LiveReview.jsx'
import NextSteps from './NextSteps.jsx'

// Folders made by tools rather than written by students; left out of uploads.
const GENERATED = new Set(['.git', 'node_modules', '__pycache__', '.venv', 'venv', 'env', '.idea', '.vscode', 'target', 'build', 'dist', '.gradle', '.next', 'vendor', '.mypy_cache', '.pytest_cache', '.DS_Store'])
const RUNNABLE = /\.(py|js|mjs|cjs|java|php)$/i
const NO_STATS = { typed: 0, pasted: 0, largest: 0 }

// ------------------------------------------------------------------ syntax colouring

const KEYWORDS = {
  py: 'and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield self',
  js: 'async await break case catch class const continue debugger default delete do else export extends false finally for from function if import in instanceof let new null of return super switch this throw true try typeof undefined var void while yield',
  java: 'abstract boolean break byte case catch char class continue default do double else enum extends false final finally float for if implements import instanceof int interface long new null package private protected public return short static super switch synchronized this throw throws true try void volatile while var record fun val when object override',
  php: 'abstract and array as break case catch class clone const continue declare default do echo else elseif empty extends false final finally fn for foreach function global if implements include include_once instanceof interface isset list match namespace new null or print private protected public readonly require require_once return static switch throw trait true try unset use var while',
  c: 'auto break case char const continue default do double else enum extern float for goto if int long return short signed sizeof static struct switch typedef union unsigned void volatile while bool true false class public private protected new delete namespace using include define package func import type var',
  sql: 'select from where insert into values update set delete create table primary key foreign references not null and or join left right inner outer on group by order having limit as distinct int integer varchar text date datetime default auto_increment unique index drop alter add',
}
const LANG_OF = { py: 'py', js: 'js', jsx: 'js', mjs: 'js', cjs: 'js', ts: 'js', tsx: 'js', json: 'js', java: 'java', kt: 'java', php: 'php', c: 'c', h: 'c', cpp: 'c', cs: 'c', go: 'c', sql: 'sql', html: 'html', htm: 'html', xml: 'html', vue: 'html', svg: 'html', css: 'css', scss: 'css' }
const INDENT = { py: '    ', java: '    ', php: '    ', c: '    ', sql: '  ' }

const langOf = (path) => LANG_OF[(path.split('.').pop() || '').toLowerCase()] || 'text'

function rulesFor(lang) {
  if (lang === 'html') return [['c', '<!--[\\s\\S]*?(?:-->|$)'], ['t', '</?[A-Za-z][\\w:-]*'], ['s', '"[^"\\n]*"|\'[^\'\\n]*\'']]
  const rules = []
  if (!['py', 'sql'].includes(lang)) rules.push(['c', '/\\*[\\s\\S]*?(?:\\*/|$)'])
  if (lang === 'py' || lang === 'php') rules.push(['c', '#[^\\n]*'])
  if (lang === 'sql') rules.push(['c', '--[^\\n]*'])
  if (!['py', 'sql', 'css'].includes(lang)) rules.push(['c', '//[^\\n]*'])
  if (lang === 'py') rules.push(['s', '"""[\\s\\S]*?(?:"""|$)|\'\'\'[\\s\\S]*?(?:\'\'\'|$)'])
  if (lang === 'js') rules.push(['s', '`(?:\\\\[\\s\\S]|[^`\\\\])*(?:`|$)'])
  rules.push(['s', '"(?:\\\\.|[^"\\\\\\n])*"?|\'(?:\\\\.|[^\'\\\\\\n])*\'?'])
  rules.push(['n', '\\b\\d[\\d_]*(?:\\.\\d+)?\\b'])
  rules.push(['w', '[A-Za-z_$@][\\w$]*'])
  return rules
}

const escape = (text) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

function highlight(text, lang) {
  if (lang === 'text' || text.length > 300000) return escape(text)
  const rules = rulesFor(lang)
  const words = new Set((KEYWORDS[lang] || '').split(' '))
  const pattern = new RegExp(rules.map(([, p]) => `(${p})`).join('|'), 'g')
  let out = ''
  let last = 0
  let match
  while ((match = pattern.exec(text))) {
    if (!match[0]) { pattern.lastIndex += 1; continue }
    const kind = rules[match.slice(1).findIndex((group) => group !== undefined)][0]
    const body = escape(match[0])
    out += escape(text.slice(last, match.index))
    if (kind === 'w') out += words.has(lang === 'sql' ? match[0].toLowerCase() : match[0]) ? `<span class="k">${body}</span>` : body
    else out += `<span class="${kind}">${body}</span>`
    last = match.index + match[0].length
  }
  return out + escape(text.slice(last))
}

// ------------------------------------------------------------------ the editor

function CodeEditor({ path, value, onChange, onSave, onStats, onSelect }) {
  const area = useRef(null)
  const layer = useRef(null)
  const gutter = useRef(null)
  const lang = langOf(path)
  const indent = INDENT[lang] || '  '
  const html = useMemo(() => `${highlight(value, lang)}\n`, [value, lang])
  const lines = useMemo(() => value.split('\n').length, [value])
  const numbers = useMemo(() => Array.from({ length: lines }, (_, i) => i + 1).join('\n'), [lines])

  const sync = () => {
    layer.current.scrollTop = area.current.scrollTop
    layer.current.scrollLeft = area.current.scrollLeft
    gutter.current.scrollTop = area.current.scrollTop
  }
  const insert = (text) => {
    // insertText keeps the browser's undo history; setRangeText is the fallback
    if (!document.execCommand('insertText', false, text)) {
      const el = area.current
      el.setRangeText(text, el.selectionStart, el.selectionEnd, 'end')
      onChange(el.value)
    }
  }
  const onKeyDown = (e) => {
    const el = e.currentTarget
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault()
      onSave()
      return
    }
    if (e.key === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault()
      const start = el.value.lastIndexOf('\n', el.selectionStart - 1) + 1
      if (e.shiftKey) {
        const lead = el.value.slice(start).match(/^ */)[0].length
        const cut = Math.min(lead, indent.length)
        if (cut) {
          const caret = el.selectionStart
          el.setSelectionRange(start, start + cut)
          document.execCommand('delete')
          el.setSelectionRange(Math.max(start, caret - cut), Math.max(start, caret - cut))
        }
      } else insert(indent)
      return
    }
    if (e.key === 'Enter' && !e.ctrlKey && !e.altKey && !e.metaKey && !e.shiftKey) {
      e.preventDefault()
      const start = el.value.lastIndexOf('\n', el.selectionStart - 1) + 1
      const line = el.value.slice(start, el.selectionStart)
      const lead = line.match(/^[ \t]*/)[0]
      insert(`\n${lead}${/[:{[(]\s*$/.test(line) ? indent : ''}`)
    }
  }
  const onInput = (e) => {
    const kind = e.nativeEvent.inputType || ''
    if (kind.startsWith('insertText') || kind === 'insertLineBreak') onStats('typed', (e.nativeEvent.data || ' ').length)
  }

  useEffect(() => { if (area.current) { area.current.scrollTop = 0; sync() } }, [path])

  return (
    <div className="code">
      <pre className="code-gutter" ref={gutter} aria-hidden="true">{numbers}</pre>
      <div className="code-body">
        <pre className="code-layer" ref={layer} aria-hidden="true" dangerouslySetInnerHTML={{ __html: html }} />
        <textarea ref={area} className="code-input" value={value} spellCheck={false} autoCapitalize="off" autoComplete="off"
          aria-label={`Editing ${path}`} wrap="off"
          onChange={(e) => onChange(e.target.value)} onScroll={sync} onKeyDown={onKeyDown} onInput={onInput}
          onSelect={(e) => onSelect && onSelect(e.currentTarget.value.slice(e.currentTarget.selectionStart, e.currentTarget.selectionEnd))}
          onPaste={(e) => onStats('pasted', e.clipboardData.getData('text').length)}
          onDrop={(e) => onStats('pasted', (e.dataTransfer.getData('text') || '').length)} />
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ file tree

function buildTree(files) {
  const root = { name: '', path: '', folders: {}, files: [] }
  for (const f of files) {
    const parts = f.path.split('/')
    let node = root
    parts.slice(0, -1).forEach((part, i) => {
      const path = parts.slice(0, i + 1).join('/')
      node.folders[part] = node.folders[part] || { name: part, path, folders: {}, files: [] }
      node = node.folders[part]
    })
    node.files.push({ ...f, name: parts[parts.length - 1] })
  }
  return root
}

function Tree({ node, depth, open, toggle, selected, onSelect, dirty }) {
  const folders = Object.values(node.folders).sort((a, b) => a.name.localeCompare(b.name))
  return (
    <>
      {folders.map((f) => (
        <div key={f.path}>
          <button type="button" className={`tnode folder ${selected === f.path ? 'on' : ''}`} style={{ paddingLeft: 10 + depth * 14 }}
            onClick={() => { toggle(f.path); onSelect(f.path, true) }} aria-expanded={open.has(f.path)}>
            <span className="caret">{open.has(f.path) ? '▾' : '▸'}</span>{f.name}
          </button>
          {open.has(f.path) && <Tree node={f} depth={depth + 1} open={open} toggle={toggle} selected={selected} onSelect={onSelect} dirty={dirty} />}
        </div>
      ))}
      {node.files.map((f) => (
        <button type="button" key={f.path} className={`tnode ${selected === f.path ? 'on' : ''}`} style={{ paddingLeft: 24 + depth * 14 }}
          onClick={() => onSelect(f.path, false)} title={f.path}>
          {f.name}{f.dataset && <span className="tdata" title="Data file, kept outside the versions">data</span>}{dirty.has(f.path) && <span className="dirty" aria-label="unsaved changes"> ●</span>}
        </button>
      ))}
    </>
  )
}

// ------------------------------------------------------------------ helpers

async function toBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer())
  let text = ''
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return btoa(text)
}

const clock = (iso) => (iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '')

function RunResult({ run }) {
  if (!run) return <p className="hint">Run a file, the tests, or start the whole app. It runs in a locked sandbox on the server, with no internet.</p>
  const busy = run.status !== 'done'
  const pages = run.result?.pages || []
  return (
    <div className="grid" style={{ gap: 10 }}>
      <div className="row between">
        <b>{run.label}{run.path ? `: ${run.path}` : ''}</b>
        {busy ? <span className="pill">{run.status === 'waiting' ? 'Waiting' : 'Running'}</span>
          : <span className={`pill ${run.ok ? 'good' : 'bad'}`}>{run.ok ? 'Done' : 'Problem'}{run.seconds ? ` · ${run.seconds} s` : ''}</span>}
      </div>
      <p className="hint">{run.note}{busy ? '' : ` Started by ${run.by}${run.server ? `, ran on ${run.server}` : ''}.`}</p>
      {(run.log || []).map((line) => <p key={line} className="hint">{line}</p>)}
      {run.result && run.mode === 'tests' && run.result.passed !== undefined && (
        <p><b>{run.result.passed}</b> passed, <b>{run.result.failed}</b> failed{run.result.skipped ? `, ${run.result.skipped} skipped` : ''}</p>
      )}
      {run.output && <pre className="ws-out">{run.output}{run.cut ? '\n… output cut off' : ''}</pre>}
      {pages.filter((p) => p.file).length > 0 && (
        <div className="ws-shots">
          {pages.filter((p) => p.file).map((p) => (
            <a key={p.file} href={`/api/student/workspace/shots/${p.file}?t=${run.result.stamp}`} target="_blank" rel="noreferrer">
              <img src={`/api/student/workspace/shots/${p.file}?t=${run.result.stamp}`} alt={`Screenshot of ${p.url || 'a page'}`} loading="lazy" />
              <span className="hint">{p.view || ''} {p.url || ''} {p.status ? `· HTTP ${p.status}` : ''}</span>
            </a>
          ))}
        </div>
      )}
    </div>
  )
}

function AiHelp({ tab, selection, ai, onUsed }) {
  const [question, setQuestion] = useState('')
  const [reply, setReply] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [withSelection, setWithSelection] = useState(true)
  const ask = async (text) => {
    const q = (text || question).trim()
    if (q.length < 3) return setError('Type your question.')
    setBusy(true)
    setError('')
    try {
      const done = await api('/student/workspace/ai', { method: 'POST', body: { question: q, path: tab && !tab.binary ? tab.path : null, selection: withSelection ? selection : '', include_run: true } })
      setReply({ ...done, question: q })
      onUsed(done.used_today)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  if (!ai.enabled) return <div className="ws-run"><p className="muted">AI help is switched off on this server. Your admin can switch it on by adding the Gemini key in Settings.</p></div>
  return (
    <div className="ws-run">
      <p className="hint">Ask about your code or an error. The AI sees the open file{selection ? ', the part you selected' : ''} and your last run. It explains and suggests the next step; it won't write the project for you. Your questions are shown to your teacher.</p>
      <div className="ws-run-buttons">
        <button disabled={busy} onClick={() => ask('Explain the error in my last run and how to fix it.')}>Explain my last error</button>
        <button disabled={busy || !tab} onClick={() => ask('Review this file. What are the most important things to improve?')}>Suggest improvements to this file</button>
      </div>
      <textarea className="ws-ask" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Why does my login page show a blank screen?"
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) ask() }} />
      {selection && <label className="row" style={{ gap: 6, fontSize: 14 }}><input type="checkbox" checked={withSelection} onChange={(e) => setWithSelection(e.target.checked)} style={{ width: 'auto' }} />Include the {selection.split('\n').length} selected lines</label>}
      <div className="row between">
        <button className="primary" disabled={busy} onClick={() => ask()}>{busy ? 'Thinking…' : 'Ask'}</button>
        <span className="hint">{ai.used_today} of {ai.daily} questions used today</span>
      </div>
      <ErrorNote error={error} />
      {reply && (
        <div className="ws-answer">
          <p className="hint">You asked: {reply.question}</p>
          <p style={{ whiteSpace: 'pre-wrap' }}>{reply.answer}</p>
          {reply.steps?.length > 0 && <ol>{reply.steps.map((step, i) => <li key={i}>{step}</li>)}</ol>}
          {(reply.snippets || []).map((snip, i) => (
            <div key={i} className="grid" style={{ gap: 4 }}>
              <div className="row between"><span className="hint">{snip.file || ''}{snip.line ? `, line ${snip.line}` : ''}</span>
                <button className="small" onClick={() => navigator.clipboard.writeText(snip.code)}>Copy</button></div>
              <pre className="ws-out">{snip.code}</pre>
              <p className="hint">{snip.why}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export function WhereItRuns({ refreshKey }) {
  const [plan, setPlan] = useState(null)
  useEffect(() => { api('/student/workspace/where-it-runs').then(setPlan).catch(() => setPlan(null)) }, [refreshKey])
  if (!plan) return null
  return (
    <div className="ws-where">
      <b>Where your project runs</b>
      {plan.rows.length > 0 && (
        <ul className="live-list">
          {plan.rows.map((r) => (
            <li key={r.what}>
              <span className={`pill ${r.ready ? 'good' : 'warn'}`}>{r.ready ? 'ready' : 'not set up'}</span> <b>{r.what}</b>: {r.where}
              <div className="hint">{r.how} · <code>{r.image}</code></div>
            </li>
          ))}
        </ul>
      )}
      {plan.notes.map((n) => <p key={n} className="hint">{n}</p>)}
    </div>
  )
}

function StartHere({ onImport, onUpload, onNew, busy }) {
  const [options, setOptions] = useState(null)
  const [link, setLink] = useState('')
  const [mine, setMine] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { api('/student/workspace/start-options').then(setOptions).catch((e) => setError(e.message)) }, [])
  const showMine = async () => {
    setError('')
    try {
      setMine(await api('/student/repos'))
    } catch (e) {
      setError(e.message)
    }
  }
  const go = (repo, branch) => onImport({ repo, branch: branch || '', into: '' }).catch((e) => setError(e.message))
  return (
    <div className="ws-start">
      <h2>Start your project space</h2>
      <p className="muted">Bring your code in once. After that, every change is saved as a version, the review updates as you work, and the AI tells you what to do next.</p>
      {options?.suggestions.map((sug) => (
        <div key={sug.repo} className="ws-start-pick">
          <div><b>{sug.repo}</b>{sug.branch ? <span className="hint"> · {sug.branch}</span> : null}<div className="hint">From GitHub: {sug.why}</div></div>
          <button className="primary" disabled={!!busy} onClick={() => go(sug.repo, sug.branch)}>Load it here</button>
        </div>
      ))}
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); go(link.trim()) }}>
        <input value={link} onChange={(e) => setLink(e.target.value)} placeholder="Or paste a GitHub link: https://github.com/your-name/your-project" />
        <button disabled={!!busy || !link.trim()}>Load from GitHub</button>
      </form>
      {options?.github_connected && !mine && <button className="linkish" onClick={showMine}>Choose from my GitHub repositories</button>}
      {mine && (
        <div className="ws-start-list">
          {mine.slice(0, 30).map((r) => (
            <button key={r.full_name} disabled={!!busy} onClick={() => go(r.full_name)}>{r.full_name}{r.private ? ' (private: can’t be loaded by link)' : ''}</button>
          ))}
        </div>
      )}
      <div className="row" style={{ gap: 8 }}>
        <button onClick={onUpload}>Upload a folder from this computer</button>
        <button onClick={onNew}>Start with an empty file</button>
      </div>
      {busy && <p className="hint">{busy}</p>}
      <ErrorNote error={error} />
    </div>
  )
}

function History({ refreshKey }) {
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api('/student/workspace/history').then(setItems).catch((e) => setError(e.message))
  }, [refreshKey])
  if (error) return <ErrorNote error={error} />
  if (!items) return <p className="hint">Loading versions…</p>
  return (
    <div className="ws-history">
      <p className="hint">Every save is kept as a version under the name of the student who made it. Quick saves of the same file are grouped.</p>
      {items.map((v) => (
        <div key={v.version} className="ver">
          <div><b>{v.message}</b></div>
          <div className="hint">{v.author} · {clock(v.saved)}{v.added || v.removed ? ` · +${v.added} −${v.removed}` : ''}</div>
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ the workspace

export default function Workspace({ team, onClose }) {
  const [files, setFiles] = useState(null)
  const [limits, setLimits] = useState(null)
  const [tabs, setTabs] = useState([]) // { path, content, saved, hash, binary, conflict }
  const [active, setActive] = useState(null)
  const [selected, setSelected] = useState(null)
  const [expanded, setExpanded] = useState(() => new Set())
  const [run, setRun] = useState(null)
  const [stdin, setStdin] = useState('')
  const [side, setSide] = useState('steps')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [naming, setNaming] = useState(null) // { mode: 'new' | 'rename', value }
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [busy, setBusy] = useState('')
  const [versionKey, setVersionKey] = useState(0)
  const [ai, setAi] = useState({ enabled: false, used_today: 0, daily: 0 })
  const [importing, setImporting] = useState(null) // { repo, branch, into }
  const [resetting, setResetting] = useState(false)
  const [fromDrive, setFromDrive] = useState(null) // { link, folder, name }
  const [connecting, setConnecting] = useState(false)
  const selection = useRef('')
  const [selected_text, setSelectedText] = useState('')
  const tabsRef = useRef(tabs)
  tabsRef.current = tabs
  const stats = useRef({})
  const saving = useRef({})
  const fileInput = useRef(null)
  const folderInput = useRef(null)

  const refresh = async () => {
    const data = await api('/student/workspace')
    setFiles(data.files)
    setLimits(data.limits)
    setAi({ ...data.ai, daily: data.limits.ai_daily })
    setRun((now) => (now && now.status !== 'done' && !data.run ? now : data.run))
    return data
  }
  useEffect(() => {
    refresh().then((data) => {
      const first = data.files.find((f) => /(^|\/)(main|app|index)\.\w+$/i.test(f.path)) || data.files[0]
      if (first) openFile(first.path)
      if (data.files.length <= 60) setExpanded(new Set(data.files.flatMap((f) => f.path.split('/').slice(0, -1).map((_, i, a) => a.slice(0, i + 1).join('/')))))
    }).catch((e) => setError(e.message))
    const id = setInterval(() => refresh().catch(() => {}), 10000)
    return () => clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Follow a run while it is going.
  const running = run && run.status !== 'done'
  useEffect(() => {
    if (!running) return undefined
    const id = setInterval(() => api('/student/workspace/run').then((r) => r && setRun(r)).catch(() => {}), 1500)
    return () => clearInterval(id)
  }, [running])

  const patch = (path, change) => setTabs((list) => list.map((t) => (t.path === path ? { ...t, ...change } : t)))
  const dirty = useMemo(() => new Set(tabs.filter((t) => !t.binary && t.content !== t.saved).map((t) => t.path)), [tabs])

  const openFile = async (path) => {
    setSelected(path)
    if (tabsRef.current.some((t) => t.path === path)) return setActive(path)
    try {
      const file = await api(`/student/workspace/file?path=${encodeURIComponent(path)}`)
      setTabs((list) => (list.some((t) => t.path === path) ? list : [...list, { path, content: file.content ?? '', saved: file.content ?? '', hash: file.hash, binary: file.binary, dataset: file.dataset, preview: file.preview, size: file.size }]))
      setActive(path)
    } catch (e) {
      setError(e.message)
    }
  }
  const closeTab = (path) => {
    const tab = tabsRef.current.find((t) => t.path === path)
    if (tab && tab.content !== tab.saved && !tab.binary) saveFile(path)
    setTabs((list) => list.filter((t) => t.path !== path))
    if (active === path) setActive(tabsRef.current.filter((t) => t.path !== path).slice(-1)[0]?.path || null)
  }

  const saveFile = async (path) => {
    const tab = tabsRef.current.find((t) => t.path === path)
    if (!tab || tab.binary || tab.conflict || tab.content === tab.saved || saving.current[path]) return
    saving.current[path] = true
    const content = tab.content
    const sent = stats.current[path] || NO_STATS
    stats.current[path] = { ...NO_STATS }
    try {
      const done = await api('/student/workspace/file', { method: 'PUT', body: { path, content, base_hash: tab.hash, typed: sent.typed, pasted: sent.pasted, largest_paste: sent.largest } })
      patch(path, { saved: content, hash: done.hash })
      setVersionKey((k) => k + 1)
    } catch (e) {
      const now = stats.current[path]
      stats.current[path] = { typed: now.typed + sent.typed, pasted: now.pasted + sent.pasted, largest: Math.max(now.largest, sent.largest) }
      if (e.status === 409) patch(path, { conflict: e.message })
      else setError(e.message)
    } finally {
      saving.current[path] = false
    }
  }
  const saveAll = async () => { for (const t of tabsRef.current) await saveFile(t.path) }

  // Save a moment after typing stops.
  useEffect(() => {
    if (!dirty.size) return undefined
    const id = setTimeout(saveAll, 1500)
    return () => clearTimeout(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tabs])
  // Closing by any route (the browser's Back button too) keeps what was typed.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => () => { saveAll() }, [])
  useEffect(() => {
    const warn = (e) => { if (dirty.size) { e.preventDefault(); e.returnValue = '' } }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const count = (path) => (kind, n) => {
    const now = stats.current[path] || { ...NO_STATS }
    stats.current[path] = kind === 'pasted'
      ? { ...now, pasted: now.pasted + n, largest: Math.max(now.largest, n) }
      : { ...now, typed: now.typed + n }
  }

  const loadTheirs = async (path) => {
    try {
      const file = await api(`/student/workspace/file?path=${encodeURIComponent(path)}`)
      patch(path, { content: file.content ?? '', saved: file.content ?? '', hash: file.hash, conflict: null })
    } catch (e) {
      setError(e.message)
    }
  }
  const keepMine = async (path) => {
    const tab = tabsRef.current.find((t) => t.path === path)
    const dot = path.lastIndexOf('.')
    const copy = dot > path.lastIndexOf('/') ? `${path.slice(0, dot)}-mine${path.slice(dot)}` : `${path}-mine`
    try {
      await api('/student/workspace/file', { method: 'PUT', body: { path: copy, content: tab.content, base_hash: null } })
      await loadTheirs(path)
      await refresh()
      openFile(copy)
      setNotice(`Your version was saved as ${copy}. Compare the two and copy across what you need.`)
    } catch (e) {
      setError(e.message)
    }
  }

  const folderOf = (path) => {
    if (!path) return ''
    const isFolder = files && !files.some((f) => f.path === path)
    return isFolder ? path : path.split('/').slice(0, -1).join('/')
  }
  const submitName = async (e) => {
    e.preventDefault()
    const value = naming.value.trim().replace(/^\/+/, '')
    if (!value) return setNaming(null)
    setError('')
    try {
      if (naming.mode === 'new') {
        await api('/student/workspace/file', { method: 'PUT', body: { path: value, content: '', base_hash: null } })
        await refresh()
        const parts = value.split('/').slice(0, -1)
        setExpanded((s) => new Set([...s, ...parts.map((_, i) => parts.slice(0, i + 1).join('/'))]))
        openFile(value)
      } else {
        await saveAll()
        const done = await api('/student/workspace/rename', { method: 'POST', body: { path: selected, to: value } })
        setTabs((list) => list.map((t) => {
          const moved = t.path === selected || t.path.startsWith(`${selected}/`)
          return moved ? { ...t, path: value + t.path.slice(selected.length) } : t
        }))
        if (active && (active === selected || active.startsWith(`${selected}/`))) setActive(value + active.slice(selected.length))
        setSelected(value)
        await refresh()
        setNotice(`Renamed. ${done.moved.length} file${done.moved.length === 1 ? '' : 's'} moved.`)
      }
      setNaming(null)
      setVersionKey((k) => k + 1)
    } catch (err) {
      setError(err.message)
    }
  }
  const remove = async () => {
    setError('')
    try {
      const done = await api('/student/workspace/delete', { method: 'POST', body: { path: selected } })
      setTabs((list) => list.filter((t) => !done.deleted.includes(t.path)))
      if (done.deleted.includes(active)) setActive(null)
      setSelected(null)
      setConfirmDelete(false)
      await refresh()
      setVersionKey((k) => k + 1)
    } catch (e) {
      setError(e.message)
    }
  }

  const upload = async (list, isFolder) => {
    setError('')
    setNotice('')
    const limit = (limits?.file_kb || 2048) * 1024
    const dataLimit = (limits?.dataset_mb || 200) * 1024 * 1024
    const skipped = []
    const big = []
    const batches = [[]]
    let size = 0
    setBusy('Reading files…')
    for (const file of list) {
      let path = file.webkitRelativePath || file.name
      if (isFolder) path = path.split('/').slice(1).join('/') // the chosen folder becomes the workspace root
      if (!path || path.split('/').some((p) => GENERATED.has(p))) continue
      if (file.size > dataLimit) { skipped.push(path); continue }
      if (file.size > limit) { big.push({ path, file }); continue }
      if (size + file.size > 6 * 1024 * 1024 && batches[batches.length - 1].length) { batches.push([]); size = 0 }
      batches[batches.length - 1].push({ path, data: await toBase64(file) })
      size += file.size
    }
    let added = 0
    try {
      for (const [i, batch] of batches.entries()) {
        if (!batch.length) continue
        setBusy(`Uploading${batches.length > 1 ? ` part ${i + 1} of ${batches.length}` : ''}…`)
        added += (await api('/student/workspace/upload', { method: 'POST', body: { files: batch } })).added.length
      }
      for (const [i, item] of big.entries()) {
        setBusy(`Uploading data file ${i + 1} of ${big.length} (${Math.round(item.file.size / 1048576)} MB)…`)
        const response = await fetch(`/api/student/workspace/dataset?path=${encodeURIComponent(item.path)}`, { method: 'PUT', body: item.file, credentials: 'same-origin' })
        if (!response.ok) {
          const detail = await response.json().catch(() => ({}))
          throw new Error(`${item.path}: ${detail.detail || `upload failed (${response.status})`}`)
        }
        added += 1
      }
      await refresh()
      setVersionKey((k) => k + 1)
      setNotice(`${added} file${added === 1 ? '' : 's'} added.${big.length ? ` ${big.length} large data file${big.length === 1 ? ' is' : 's are'} kept beside the code, outside the versions.` : ''}${skipped.length ? ` Left out because they are over ${limits?.dataset_mb || 200} MB: ${skipped.slice(0, 5).join(', ')}${skipped.length > 5 ? '…' : ''}.` : ''}`)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy('')
    }
  }

  const loadRepo = async (body) => {
    setError('')
    setNotice('')
    setBusy('Loading your project from GitHub…')
    try {
      const done = await api('/student/workspace/import', { method: 'POST', body })
      await refresh()
      setVersionKey((k) => k + 1)
      setSide('steps')
      setNotice(`${done.files} files loaded from ${body.repo}. The review checks them now${ai.enabled ? ', and the AI says what to do next' : ''}. Follow the Steps tab on the right.`)
    } finally {
      setBusy('')
    }
  }
  const importRepo = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    setBusy('Importing from GitHub…')
    try {
      const done = await api('/student/workspace/import', { method: 'POST', body: importing })
      setImporting(null)
      await refresh()
      setVersionKey((k) => k + 1)
      setSide('steps')
      setNotice(`${done.files} files imported${done.into ? ` into ${done.into}` : ''}.${done.data_files ? ` ${done.data_files} large data files are kept outside the versions.` : ''}${done.skipped.length ? ` Left out: ${done.skipped.slice(0, 5).join(', ')}.` : ''}`)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }
  const importDrive = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    setBusy('Downloading from Google Drive…')
    try {
      const done = await api('/student/workspace/drive', { method: 'POST', body: fromDrive })
      setFromDrive(null)
      await refresh()
      setVersionKey((k) => k + 1)
      setNotice(`${done.path} added (${(done.size / 1048576).toFixed(1)} MB).${done.dataset ? ' It is kept beside your code, outside the versions.' : ''}`)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }
  const resetDatabase = async () => {
    setError('')
    try {
      const done = await api('/student/workspace/reset-database', { method: 'POST' })
      setResetting(false)
      setNotice(done.removed ? 'The kept database was deleted. The next run starts again from your .sql files.' : 'There was no kept database to delete.')
    } catch (e) {
      setError(e.message)
    }
  }

  const startRun = async (mode) => {
    setError('')
    await saveAll()
    try {
      setRun(await api('/student/workspace/run', { method: 'POST', body: { mode, path: mode === 'file' ? active : null, stdin } }))
      setSide('run')
    } catch (e) {
      setError(e.message)
    }
  }

  const tab = tabs.find((t) => t.path === active)
  const tree = useMemo(() => buildTree(files || []), [files])
  const toggle = (path) => setExpanded((s) => { const n = new Set(s); if (n.has(path)) n.delete(path); else n.add(path); return n })
  const status = busy || (dirty.size ? 'Saving…' : 'All changes saved')

  return (
    <div className="ws">
      <div className="ws-bar">
        <button className="link" onClick={async () => { await saveAll(); onClose() }}>← Back to assessment</button>
        <h1>{team?.project_title || 'Project workspace'}</h1>
        <span className="hint" aria-live="polite">{status}</span>
        <span className="spacer" />
        <button onClick={() => { setFromDrive(null); setImporting(importing ? null : { repo: '', branch: '', into: files && files.length ? 'imported' : '' }) }}>GitHub import</button>
        <button onClick={() => { setImporting(null); setFromDrive(fromDrive ? null : { link: '', folder: 'data', name: '' }) }}>Google Drive data</button>
        <button onClick={() => fileInput.current.click()}>Upload files</button>
        <button onClick={() => folderInput.current.click()}>Upload a folder</button>
        <a className="btn" href="/api/student/workspace/download">Download as zip</a>
        <button onClick={() => setConnecting(!connecting)}>Connect VS Code</button>
        <input ref={fileInput} type="file" multiple hidden onChange={(e) => { upload([...e.target.files], false); e.target.value = '' }} />
        <input ref={folderInput} type="file" multiple hidden webkitdirectory="" directory="" onChange={(e) => { upload([...e.target.files], true); e.target.value = '' }} />
      </div>
      {connecting && <ConnectVsCode />}
      {importing && (
        <form className="ws-import" onSubmit={importRepo}>
          <label>GitHub repository link<input autoFocus value={importing.repo} onChange={(e) => setImporting({ ...importing, repo: e.target.value })} placeholder="https://github.com/your-name/your-project" /></label>
          <label>Branch (optional)<input value={importing.branch} onChange={(e) => setImporting({ ...importing, branch: e.target.value })} placeholder="main" /></label>
          <label>Into folder (optional)<input value={importing.into} onChange={(e) => setImporting({ ...importing, into: e.target.value })} placeholder="the top of the workspace" /></label>
          <div className="row"><button className="primary" disabled={!!busy}>Import</button><button type="button" onClick={() => setImporting(null)}>Cancel</button></div>
          <span className="hint">The repository must be public. All folders are copied, except build folders such as node_modules. It becomes one version under your name.</span>
        </form>
      )}
      {fromDrive && (
        <form className="ws-import" onSubmit={importDrive}>
          <label>Google Drive or Google Sheets link<input autoFocus value={fromDrive.link} onChange={(e) => setFromDrive({ ...fromDrive, link: e.target.value })} placeholder="https://drive.google.com/file/d/…/view" /></label>
          <label>Into folder<input value={fromDrive.folder} onChange={(e) => setFromDrive({ ...fromDrive, folder: e.target.value })} placeholder="data" /></label>
          <label>Save as (optional)<input value={fromDrive.name} onChange={(e) => setFromDrive({ ...fromDrive, name: e.target.value })} placeholder="the file's own name" /></label>
          <div className="row"><button className="primary" disabled={!!busy}>Import</button><button type="button" onClick={() => setFromDrive(null)}>Cancel</button></div>
          <span className="hint">In Drive, open Share and set General access to "Anyone with the link". Files up to {limits?.dataset_mb || 200} MB; a Google Sheet is saved as CSV. A file with the same name is replaced. For a folder, zip it in Drive first.</span>
        </form>
      )}
      {(error || notice) && (
        <div className="ws-msg">
          <ErrorNote error={error} />
          {notice && <div className="notice">{notice}</div>}
        </div>
      )}

      <aside className="ws-files" aria-label="Files">
        <div className="ws-files-head">
          <b>Files</b>
          <button className="small" onClick={() => setNaming({ mode: 'new', value: folderOf(selected) ? `${folderOf(selected)}/` : '' })}>New file</button>
        </div>
        {naming && (
          <form className="ws-name" onSubmit={submitName}>
            <input autoFocus value={naming.value} onChange={(e) => setNaming({ ...naming, value: e.target.value })}
              placeholder="src/app.py" aria-label={naming.mode === 'new' ? 'New file name, with its folder' : 'New name'}
              onKeyDown={(e) => e.key === 'Escape' && setNaming(null)} />
            <div className="row"><button className="small primary">{naming.mode === 'new' ? 'Create' : 'Rename'}</button><button type="button" className="small" onClick={() => setNaming(null)}>Cancel</button></div>
            {naming.mode === 'new' && <span className="hint">Type a folder before the name to make one, for example src/app.py.</span>}
          </form>
        )}
        <div className="ws-tree">
          {files === null ? <p className="hint">Loading…</p> : files.length === 0 ? (
            <p className="hint" style={{ padding: '6px 12px' }}>No files yet. Make a new file, or upload the project you have on your computer.</p>
          ) : (
            <Tree node={tree} depth={0} open={expanded} toggle={toggle} selected={selected} dirty={dirty}
              onSelect={(path, isFolder) => { setConfirmDelete(false); if (isFolder) setSelected(path); else openFile(path) }} />
          )}
        </div>
        {selected && !naming && (
          <div className="ws-files-foot">
            <span className="hint" title={selected}>{selected}</span>
            {confirmDelete ? (
              <div className="row"><span>Delete it?</span><button className="small danger solid" onClick={remove}>Delete</button><button className="small" onClick={() => setConfirmDelete(false)}>Keep</button></div>
            ) : (
              <div className="row">
                <button className="small" onClick={() => setNaming({ mode: 'rename', value: selected })}>Rename or move</button>
                <button className="small danger" onClick={() => setConfirmDelete(true)}>Delete</button>
              </div>
            )}
          </div>
        )}
        {limits && <p className="hint ws-limit">Up to {limits.files} files, {limits.mb} MB in all, {limits.file_kb} KB each.</p>}
      </aside>

      <section className="ws-main" aria-label="Editor">
        <div className="ws-tabs" role="tablist">
          {tabs.map((t) => (
            <div key={t.path} className={`ws-tab ${t.path === active ? 'on' : ''}`} role="tab" aria-selected={t.path === active}>
              <button className="ws-tab-name" onClick={() => { setActive(t.path); setSelected(t.path) }} title={t.path}>
                {t.path.split('/').pop()}{dirty.has(t.path) ? ' ●' : ''}
              </button>
              <button className="ws-tab-x" onClick={() => closeTab(t.path)} aria-label={`Close ${t.path}`}>×</button>
            </div>
          ))}
        </div>
        {tab && tab.conflict && (
          <div className="notice warn ws-conflict">
            <span>{tab.conflict}</span>
            <div className="row">
              <button className="small" onClick={() => loadTheirs(tab.path)}>Load their version</button>
              <button className="small" onClick={() => keepMine(tab.path)}>Keep mine as a separate file</button>
            </div>
          </div>
        )}
        {!tab && files && files.length === 0 ? (
          <StartHere busy={busy} onImport={loadRepo} onUpload={() => folderInput.current.click()} onNew={() => setNaming({ mode: 'new', value: 'main.py' })} />
        ) : !tab ? (
          <div className="ws-empty"><p>Open a file from the list, or make a new one.</p></div>
        ) : tab.dataset ? (
          <div className="ws-empty">
            <div className="grid" style={{ gap: 10, maxWidth: 720, textAlign: 'left' }}>
              <p>{tab.path} is a data file of {(tab.size / 1048576).toFixed(1)} MB. It is kept beside your code, outside the version history, and your programs can read it when you run them. It is not part of the locked project.</p>
              {tab.preview && <pre className="ws-out" style={{ textAlign: 'left' }}>{tab.preview.join('\n')}</pre>}
            </div>
          </div>
        ) : tab.binary ? (
          <div className="ws-empty">
            {/\.(png|jpe?g|gif|svg|webp)$/i.test(tab.path) ? <p>{tab.path} is a picture ({Math.round(tab.size / 1024)} KB). Pictures can be uploaded but not edited here.</p>
              : <p>{tab.path} is not a text file, so it can't be edited here.</p>}
          </div>
        ) : (
          <CodeEditor path={tab.path} value={tab.content} onChange={(content) => patch(tab.path, { content })}
            onSave={() => saveFile(tab.path)} onStats={count(tab.path)} onSelect={(text) => { selection.current = text; setSelectedText(text) }} />
        )}
      </section>

      <aside className="ws-side" aria-label="Run and history">
        <div className="tabs">
          <button className={side === 'steps' ? 'on' : ''} onClick={() => setSide('steps')}>Steps</button>
          <button className={side === 'run' ? 'on' : ''} onClick={() => setSide('run')}>Run</button>
          <button className={side === 'review' ? 'on' : ''} onClick={() => setSide('review')}>Review</button>
          <button className={side === 'ai' ? 'on' : ''} onClick={() => setSide('ai')}>AI help</button>
          <button className={side === 'history' ? 'on' : ''} onClick={() => setSide('history')}>Versions</button>
        </div>
        {side === 'steps' ? (
          <div className="ws-run">
            <NextSteps files={files ? files.length : null} refreshKey={versionKey} running={running}
              onOpen={(file) => openFile(file)} onRun={startRun} onTab={setSide} />
          </div>
        ) : side === 'review' ? <div className="ws-run"><WhereItRuns refreshKey={versionKey} /><LiveReview url="/student/workspace/live-review" canAsk onOpen={(file) => openFile(file)} /></div> : side === 'ai' ? <AiHelp tab={tab} selection={selected_text} ai={ai} onUsed={(n) => setAi((a) => ({ ...a, used_today: n }))} /> : side === 'run' ? (
          <div className="ws-run">
            <div className="ws-run-buttons">
              <button className="primary" disabled={running || !tab || !RUNNABLE.test(tab.path)} onClick={() => startRun('file')}
                title={tab && !RUNNABLE.test(tab.path) ? 'Python, JavaScript, Java and PHP files can be run on their own' : ''}>
                {tab && RUNNABLE.test(tab.path) ? `Run ${tab.path.split('/').pop()}` : 'Run this file'}
              </button>
              <button disabled={running} onClick={() => startRun('tests')}>Run tests</button>
              <button disabled={running} onClick={() => startRun('app')}>Start app and take screenshots</button>
            </div>
            <details className="ws-input">
              <summary>Input for the program{stdin ? ' (typed)' : ''}</summary>
              <textarea value={stdin} onChange={(e) => setStdin(e.target.value)} placeholder="What the program reads with input(), Scanner or readline, one line per answer." />
            </details>
            <p className="hint">Files run for up to {limits?.run_seconds || 30} seconds with no internet. Packages in requirements.txt, package.json or composer.json are installed first. A MySQL, PostgreSQL or MongoDB database the code uses is kept between runs, and so are SQLite files.</p>
            {resetting ? (
              <div className="row"><span className="hint">Delete the kept database?</span><button className="small danger solid" onClick={resetDatabase}>Delete</button><button className="small" onClick={() => setResetting(false)}>Keep</button></div>
            ) : <div><button className="small" disabled={running} onClick={() => setResetting(true)}>Start the database again from the .sql files</button></div>}
            <RunResult run={run} />
          </div>
        ) : <History refreshKey={versionKey} />}
      </aside>
    </div>
  )
}

export function LockWorkspace({ reload }) {
  const [info, setInfo] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { api('/student/workspace').then(setInfo).catch(() => {}) }, [])
  if (!info) return null
  const lock = async () => {
    setBusy(true)
    setError('')
    try {
      await api('/student/workspace/lock', { method: 'POST' })
      reload()
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }
  return (
    <div className="card grid">
      <div className="card-head"><h2>Or lock the project you wrote in the portal</h2><p>{info.files.length} files in your workspace</p></div>
      {info.files.length === 0 ? <p className="muted">Your workspace is empty. Open the workspace to write or upload your project.</p> : !confirm ? (
        <div><button className="primary" onClick={() => setConfirm(true)}>Lock the workspace</button></div>
      ) : (
        <div className="notice warn grid">
          <span>Lock the latest version of your portal workspace ({info.files.length} files, saved {fmtDate(info.server_time)}) for your whole team? That version is what gets assessed. You can keep working afterwards, but later changes are not assessed.</span>
          <div className="row">
            <button className="primary" disabled={busy} onClick={lock}>{busy ? 'Locking…' : 'Yes, lock it'}</button>
            <button onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </div>
      )}
      <ErrorNote error={error} />
    </div>
  )
}
