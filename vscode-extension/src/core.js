'use strict'
// The parts of the extension that do not need VS Code: talking to the portal, hashing files and working out
// what to upload or download. Kept apart so they can be tested with plain Node.

const crypto = require('crypto')
const fs = require('fs')
const path = require('path')

// Folders that are made by tools, not written by the team. Never synced.
const IGNORED_DIRS = new Set(['.git', 'node_modules', '__pycache__', 'venv', '.venv', 'env', 'dist', 'build', 'target',
  '.gradle', '.idea', '.vscode', 'out', '.next', '.nuxt', 'vendor', '.mypy_cache', '.pytest_cache', '.ruff_cache',
  'coverage', 'bin', 'obj'])
const IGNORED_FILES = /(\.(pyc|pyo|class|o|obj|exe|dll|so|dylib|log|tmp|swp)$)|(^\.DS_Store$)|(^Thumbs\.db$)/i
const ENV_FILE = /^\.env(\..+)?$/i
const PART = /^[A-Za-z0-9_.][A-Za-z0-9._@+ ()-]{0,99}$/

function isIgnored (rel, options = {}) {
  const parts = rel.split('/')
  if (parts.some((p) => IGNORED_DIRS.has(p))) return true
  if (parts.some((p) => !PART.test(p))) return true // the portal would refuse the name
  const name = parts[parts.length - 1]
  if (ENV_FILE.test(name) && !options.uploadEnvFiles) return true // passwords and keys stay on the computer
  return IGNORED_FILES.test(name)
}

function sha1 (buffer) {
  return crypto.createHash('sha1').update(buffer).digest('hex')
}

function isText (buffer) {
  if (buffer.includes(0)) return false
  try {
    new TextDecoder('utf-8', { fatal: true }).decode(buffer)
    return true
  } catch {
    return false
  }
}

function toRel (root, file) {
  return path.relative(root, file).split(path.sep).join('/')
}

// Every file under root that would be synced, with its size.
function walk (root, options = {}) {
  const out = []
  const visit = (dir) => {
    let entries
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true })
    } catch {
      return
    }
    for (const entry of entries) {
      const full = path.join(dir, entry.name)
      const rel = toRel(root, full)
      if (entry.isSymbolicLink()) continue
      if (entry.isDirectory()) {
        if (!IGNORED_DIRS.has(entry.name)) visit(full)
      } else if (entry.isFile() && !isIgnored(rel, options)) {
        out.push({ path: rel, size: fs.statSync(full).size })
      }
    }
  }
  visit(root)
  return out
}

// What to do with each file, given the local hashes, the portal's hashes and the hashes both sides had at the
// last sync (base). A file changed on one side only goes to the other side; changed on both is a conflict.
function plan (local, remote, base) {
  const result = { upload: [], download: [], conflicts: [], deleteLocal: [], deleteRemote: [], same: [] }
  const all = new Set([...local.keys(), ...remote.keys()])
  for (const p of [...all].sort()) {
    const l = local.get(p)
    const r = remote.get(p)
    const b = base.get(p)
    if (l !== undefined && l === r) result.same.push(p)
    else if (l !== undefined && r === undefined) (b !== undefined && l === b ? result.deleteLocal : result.upload).push(p)
    else if (l === undefined && r !== undefined) (b !== undefined && r === b ? result.deleteRemote : result.download).push(p)
    else if (l === b) result.download.push(p)
    else if (r === b) result.upload.push(p)
    else result.conflicts.push(p)
  }
  return result
}

class PortalError extends Error {
  constructor (status, message) {
    super(message)
    this.status = status
  }
}

class Portal {
  constructor (baseUrl, token, fetchImpl) {
    this.base = String(baseUrl || '').replace(/\/+$/, '')
    this.token = token
    this.fetch = fetchImpl || globalThis.fetch
  }

  async request (method, route, { json, body, query, raw } = {}) {
    const url = new URL(this.base + '/api' + route)
    for (const [key, value] of Object.entries(query || {})) url.searchParams.set(key, value)
    const headers = { Authorization: `Bearer ${this.token}` }
    if (json !== undefined) headers['Content-Type'] = 'application/json'
    let response
    try {
      response = await this.fetch(url, { method, headers, body: json !== undefined ? JSON.stringify(json) : body })
    } catch (error) {
      throw new PortalError(0, `The portal could not be reached at ${this.base}. Check the address and your connection.`)
    }
    if (!response.ok) {
      let detail = `The portal answered ${response.status}.`
      try {
        const data = await response.json()
        if (typeof data.detail === 'string') detail = data.detail
        else if (Array.isArray(data.detail)) detail = data.detail.map((d) => d.msg).join('; ')
      } catch {}
      throw new PortalError(response.status, detail)
    }
    if (raw) return Buffer.from(await response.arrayBuffer())
    return response.json()
  }

  me () { return this.request('GET', '/ext/me') }
  manifest () { return this.request('GET', '/student/workspace/manifest') }
  readFile (p) { return this.request('GET', '/student/workspace/file', { query: { path: p } }) }
  readRaw (p) { return this.request('GET', '/student/workspace/raw', { query: { path: p }, raw: true }) }
  saveText (p, content, baseHash) {
    return this.request('PUT', '/student/workspace/file', { json: { path: p, content, base_hash: baseHash ?? null, source: 'vscode' } })
  }
  saveBinary (p, buffer) {
    return this.request('POST', '/student/workspace/upload', { json: { files: [{ path: p, data: buffer.toString('base64') }] } })
  }
  saveDataset (p, buffer) {
    return this.request('PUT', '/student/workspace/dataset', { query: { path: p }, body: buffer })
  }
  remove (p) { return this.request('POST', '/student/workspace/delete', { json: { path: p } }) }
  rename (from, to) { return this.request('POST', '/student/workspace/rename', { json: { path: from, to } }) }
  localRun (report) { return this.request('POST', '/student/workspace/local-run', { json: report }) }
  liveReview () { return this.request('GET', '/student/workspace/live-review') }
  askAi () { return this.request('POST', '/student/workspace/live-review/ai') }
  checkNow () { return this.request('POST', '/student/workspace/live-review/check') }
}

// Send one file. Text goes through the versioned save (refused when a teammate saved a newer version), other
// files as uploads, and files over the size limit as data files. Returns the hash both sides now have.
async function pushFile (portal, root, rel, baseHash, limits) {
  const buffer = fs.readFileSync(path.join(root, ...rel.split('/')))
  const hash = sha1(buffer)
  if (buffer.length > (limits.file_kb || 2048) * 1024) {
    if (buffer.length > (limits.dataset_mb || 200) * 1024 * 1024) {
      throw new PortalError(413, `${rel} is larger than the portal's ${limits.dataset_mb || 200} MB limit, so it was not sent.`)
    }
    await portal.saveDataset(rel, buffer)
    return { hash: `size:${buffer.length}`, kind: 'data' }
  }
  if (isText(buffer)) {
    const saved = await portal.saveText(rel, buffer.toString('utf-8'), baseHash)
    return { hash: saved.hash || hash, kind: 'text' }
  }
  await portal.saveBinary(rel, buffer)
  return { hash, kind: 'binary' }
}

// Fetch one file from the portal and write it under root. Returns its hash.
async function pullFile (portal, root, rel) {
  const buffer = await portal.readRaw(rel)
  const target = path.join(root, ...rel.split('/'))
  fs.mkdirSync(path.dirname(target), { recursive: true })
  fs.writeFileSync(target, buffer)
  return sha1(buffer)
}

// The hash of each local file as the portal would see it. Data files (over the size limit) are compared by size.
function localHashes (root, options, limits) {
  const map = new Map()
  for (const file of walk(root, options)) {
    if (file.size > (limits.file_kb || 2048) * 1024) map.set(file.path, `size:${file.size}`)
    else map.set(file.path, sha1(fs.readFileSync(path.join(root, ...file.path.split('/')))))
  }
  return map
}

function remoteHashes (manifest) {
  const map = new Map()
  for (const file of manifest.files) map.set(file.path, file.dataset ? `size:${file.size}` : file.hash)
  return map
}

const ANSI = /\u001b\[[0-9;?]*[ -/]*[@-~]|\u001b\][^\u0007\u001b]*(\u0007|\u001b\\)/g
function cleanOutput (text, limit = 20000) {
  const clean = String(text || '').replace(ANSI, '').replace(/\r(?!\n)/g, '\n')
  return clean.length > limit ? clean.slice(-limit) : clean
}

module.exports = {
  IGNORED_DIRS, isIgnored, sha1, isText, walk, plan, Portal, PortalError, pushFile, pullFile, localHashes,
  remoteHashes, cleanOutput, toRel
}
