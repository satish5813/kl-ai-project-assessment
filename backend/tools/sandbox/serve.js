// Serves a built or plain website from the current folder on port 8080, for the screenshot step.
const http = require('http'), fs = require('fs'), path = require('path')
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css',
  '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.gif': 'image/gif', '.webp': 'image/webp', '.ico': 'image/x-icon', '.woff': 'font/woff', '.woff2': 'font/woff2',
  '.ttf': 'font/ttf', '.map': 'application/json', '.txt': 'text/plain', '.wasm': 'application/wasm' }
const has = (dir) => fs.existsSync(path.join(dir, 'index.html'))
const inside = (dir) => { try { return fs.readdirSync(dir).map((n) => path.join(dir, n)).filter((p) => fs.statSync(p).isDirectory()) } catch { return [] } }
const candidates = ['dist', 'build', 'out', '.output/public', 'public', 'www', 'docs', '.']
let root = candidates.find(has)
if (!root) root = inside('dist').flatMap((d) => [path.join(d, 'browser'), d]).find(has)
if (!root) root = inside('.').filter((d) => !d.includes('node_modules')).find(has)
if (!root) { console.error('No index.html found to serve'); process.exit(2) }
root = path.resolve(root)
console.log('serving', root)
http.createServer((req, res) => {
  let rel = decodeURIComponent((req.url || '/').split('?')[0])
  let file = path.join(root, path.normalize(rel))
  if (!file.startsWith(root)) file = root
  try { if (fs.statSync(file).isDirectory()) file = path.join(file, 'index.html') } catch { /* handled below */ }
  if (!fs.existsSync(file)) {
    if (path.extname(rel)) { res.writeHead(404); return res.end('Not found') }
    file = path.join(root, 'index.html') // single-page apps handle their own routes
  }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream' })
  fs.createReadStream(file).pipe(res)
}).listen(8080, '0.0.0.0')
