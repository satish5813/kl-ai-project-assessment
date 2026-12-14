'use strict'
const test = require('node:test')
const assert = require('node:assert')
const fs = require('fs')
const os = require('os')
const path = require('path')
const core = require('../src/core')

test('build folders, compiled files and .env stay on the computer', () => {
  assert.ok(core.isIgnored('node_modules/x/index.js'))
  assert.ok(core.isIgnored('src/__pycache__/a.pyc'))
  assert.ok(core.isIgnored('.env'))
  assert.ok(!core.isIgnored('.env', { uploadEnvFiles: true }))
  assert.ok(core.isIgnored('target/classes/App.class'))
  assert.ok(core.isIgnored('src/we?ird.py'))
  assert.ok(!core.isIgnored('src/main/java/App.java'))
  assert.ok(!core.isIgnored('.gitignore'))
})

test('the sync plan sends, fetches and spots conflicts', () => {
  const m = (o) => new Map(Object.entries(o))
  const result = core.plan(
    m({ same: 'a', mine: 'new', theirs: 'old', both: 'x1', onlyHere: 'h', goneThere: 'g' }),
    m({ same: 'a', mine: 'old', theirs: 'new', both: 'x2', onlyThere: 't', goneHere: 'k' }),
    m({ mine: 'old', theirs: 'old', both: 'x0', goneThere: 'g', goneHere: 'k' }))
  assert.deepStrictEqual(result.same, ['same'])
  assert.deepStrictEqual(result.upload.sort(), ['mine', 'onlyHere'])
  assert.deepStrictEqual(result.download.sort(), ['onlyThere', 'theirs'])
  assert.deepStrictEqual(result.conflicts, ['both'])
  assert.deepStrictEqual(result.deleteLocal, ['goneThere'])
  assert.deepStrictEqual(result.deleteRemote, ['goneHere'])
})

test('walking a folder skips what is not synced, and large files are compared by size', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kl-'))
  fs.mkdirSync(path.join(root, 'src'))
  fs.mkdirSync(path.join(root, 'node_modules', 'x'), { recursive: true })
  fs.writeFileSync(path.join(root, 'src', 'a.py'), 'print(1)\n')
  fs.writeFileSync(path.join(root, 'node_modules', 'x', 'i.js'), 'x')
  fs.writeFileSync(path.join(root, 'data.csv'), Buffer.alloc(3000, 65))
  const hashes = core.localHashes(root, {}, { file_kb: 2 })
  assert.deepStrictEqual([...hashes.keys()].sort(), ['data.csv', 'src/a.py'])
  assert.strictEqual(hashes.get('data.csv'), 'size:3000')
  assert.strictEqual(hashes.get('src/a.py'), core.sha1(Buffer.from('print(1)\n')))
  fs.rmSync(root, { recursive: true, force: true })
})

test('terminal colours are removed from run output', () => {
  assert.strictEqual(core.cleanOutput('\u001b[31mError\u001b[0m\r\nok'), 'Error\r\nok')
})

test('the portal client sends the key and reads errors', async () => {
  const seen = []
  const fake = async (url, init) => {
    seen.push([String(url), init])
    return { ok: false, status: 409, json: async () => ({ detail: 'A team member saved a newer version' }) }
  }
  const portal = new core.Portal('http://portal/', 'klx_abc', fake)
  await assert.rejects(portal.saveText('a.py', 'x', 'h1'), (e) => e.status === 409 && /newer version/.test(e.message))
  assert.strictEqual(seen[0][0], 'http://portal/api/student/workspace/file')
  assert.strictEqual(seen[0][1].headers.Authorization, 'Bearer klx_abc')
  assert.deepStrictEqual(JSON.parse(seen[0][1].body), { path: 'a.py', content: 'x', base_hash: 'h1', source: 'vscode' })
})
