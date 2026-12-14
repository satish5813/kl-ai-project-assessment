// Opens a running project in a headless browser, takes screenshots and notes what the page did.
// Usage: node shoot.js http://127.0.0.1:PORT   → writes /out/*.jpg and /out/result.json
const { chromium } = require('playwright')
const fs = require('fs')
const base = process.argv[2]
const MAX_HEIGHT = 2600

async function visit(context, url, file, view) {
  const page = await context.newPage()
  const info = { url: url.replace(base, '') || '/', view, file, console_errors: 0, failed_requests: 0, blocked_requests: 0, messages: [] }
  page.on('console', (m) => { if (m.type() === 'error' && !/ERR_TUNNEL_CONNECTION_FAILED|ERR_PROXY|ERR_NAME_NOT_RESOLVED/.test(m.text())) { info.console_errors++; if (info.messages.length < 3) info.messages.push(m.text().slice(0, 200)) } })
  page.on('pageerror', (e) => { info.console_errors++; if (info.messages.length < 3) info.messages.push(String(e.message).slice(0, 200)) })
  page.on('requestfailed', (r) => { if (r.url().startsWith(base)) info.failed_requests++; else info.blocked_requests++ })
  page.on('response', (r) => { if (r.status() >= 400 && r.url().startsWith(base) && r.url() !== url) info.failed_requests++ })
  page.on('dialog', (d) => d.dismiss().catch(() => {}))
  const started = Date.now()
  try {
    const response = await page.goto(url, { waitUntil: 'load', timeout: 30000 })
    info.status = response ? response.status() : null
    info.type = response ? (response.headers()['content-type'] || '').split(';')[0] : ''
    await page.waitForLoadState('networkidle', { timeout: 6000 }).catch(() => {})
    info.load_ms = Date.now() - started
    await page.waitForTimeout(700)
    const facts = await page.evaluate(() => {
      const visible = (document.body && document.body.innerText || '').trim()
      const images = [...document.images]
      const fields = [...document.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]), select, textarea')]
      const labelled = (f) => f.getAttribute('aria-label') || f.getAttribute('aria-labelledby') || f.getAttribute('placeholder') || f.closest('label') || (f.id && document.querySelector(`label[for="${CSS.escape(f.id)}"]`))
      return {
        title: document.title.slice(0, 120), text_chars: visible.length, elements: document.querySelectorAll('body *').length,
        links: [...new Set([...document.querySelectorAll('a[href]')].map((a) => a.href))].slice(0, 60),
        images: images.length, images_without_alt: images.filter((i) => !i.hasAttribute('alt')).length,
        broken_images: images.filter((i) => i.complete && i.naturalWidth === 0).length,
        form_fields: fields.length, fields_without_label: fields.filter((f) => !labelled(f)).length,
        buttons: document.querySelectorAll('button, [role=button], input[type=submit]').length,
        headings: document.querySelectorAll('h1, h2, h3').length, has_h1: !!document.querySelector('h1'),
        viewport_meta: !!document.querySelector('meta[name=viewport]'), lang: !!document.documentElement.getAttribute('lang'),
        overflows_sideways: document.documentElement.scrollWidth > window.innerWidth + 4,
        height: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0),
      }
    })
    info.links = facts.links
    delete facts.links
    Object.assign(info, facts)
    const size = page.viewportSize()
    await page.setViewportSize({ width: size.width, height: Math.max(size.height, Math.min(facts.height || size.height, MAX_HEIGHT)) })
    await page.waitForTimeout(250)
    await page.screenshot({ path: `/out/${file}`, type: 'jpeg', quality: 72 })
    info.shot = true
  } catch (error) {
    info.error = String(error.message || error).split('\n')[0].slice(0, 200)
  }
  await page.close()
  return info
}

;(async () => {
  const browser = await chromium.launch({
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
    proxy: { server: 'http://pa-sandbox-proxy:3129', bypass: '127.0.0.1,localhost' },
  })
  const pages = []
  const desktop = await browser.newContext({ viewport: { width: 1366, height: 768 } })
  const first = /^\/[\w./-]*$/.test(process.argv[3] || '') ? process.argv[3] : '/'
  const home = await visit(desktop, base + first, 'home.jpg', 'Desktop')
  pages.push(home)
  const seen = new Set(['/', '', first.replace(/\/$/, '')])
  const more = []
  for (const link of home.links || []) {
    if (!link.startsWith(base)) continue
    const rest = link.slice(base.length).split('#')[0]
    const key = rest.split('?')[0].replace(/\/$/, '')
    if (seen.has(key) || /\.(pdf|zip|png|jpe?g|svg|css|js|docx?|xlsx?)$/i.test(key) || /logout|signout|delete|remove/i.test(key)) continue
    seen.add(key)
    more.push(base + rest)
    if (more.length === 3) break
  }
  if (!more.length && home.type === 'application/json') more.push(base + '/docs')
  let n = 1
  for (const url of more) pages.push(await visit(desktop, url, `page${n++}.jpg`, 'Desktop'))
  await desktop.close()
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 })
  pages.push(await visit(phone, base + first, 'phone.jpg', 'Phone'))
  await browser.close()
  for (const page of pages) delete page.links
  fs.writeFileSync('/out/result.json', JSON.stringify({ pages }))
})().catch((error) => { fs.writeFileSync('/out/result.json', JSON.stringify({ pages: [], error: String(error.message || error).slice(0, 300) })); process.exit(1) })
