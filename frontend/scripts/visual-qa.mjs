#!/usr/bin/env node
/**
 * PokeBio visual QA regression loop (RSI Lane 2).
 *
 * Headless-renders the interactive 3D viewer for the benchmark five
 * (idle + walk) plus a rotating slice of audit-uncertain species
 * (idle), captures canvas screenshots, and runs geometric pixel
 * checks + golden-frame diffing. Failures become governed candidate
 * work items in the Lane 1 candidate format (evidence-accumulating,
 * never auto-applied; promotion is Stephen's approval).
 *
 * Screenshots/goldens/reports are QA artefacts kept OUTSIDE the repo
 * (default ~/workspace/pokebio-visual-qa) — model assets stay
 * URL-only and nothing rendered is bundled or redistributed.
 *
 * Browser: puppeteer-core + chrome-headless-shell installed in
 * ~/workspace/tools/visual-qa (override with VISUAL_QA_HOME, or set
 * CHROME_PATH to any Chromium binary). No repo dependency added.
 *
 * Usage:
 *   node scripts/visual-qa.mjs [--base URL] [--species a,b,c]
 *     [--uncertain N] [--rotate-seed S] [--update-golden]
 *     [--out DIR] [--settle-ms MS]
 *
 * Exit code 0 = no hard failures (golden diffs are flags, not
 * failures: idle sway/breathing makes exact frames non-deterministic).
 */
import { createRequire } from 'node:module'
import { existsSync, mkdirSync, readFileSync, readdirSync,
  writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { inflateSync } from 'node:zlib'

const HERE = dirname(fileURLToPath(import.meta.url))
const BENCHMARK_FIVE = ['pikachu', 'bulbasaur', 'pidgeotto',
  'squirtle', 'gyarados']
const DEFAULT_BASE =
  'https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run'

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`)
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : fallback
}
const BASE = arg('base', DEFAULT_BASE).replace(/\/$/, '')
const OUT = resolve(arg('out',
  join(homedir(), 'workspace', 'pokebio-visual-qa')))
const SETTLE_MS = Number(arg('settle-ms', '4500'))
const UNCERTAIN_N = Number(arg('uncertain', '5'))
const UPDATE_GOLDEN = process.argv.includes('--update-golden')
const ROTATE_SEED = arg('rotate-seed',
  (() => { const d = new Date()
    return `${d.getUTCFullYear()}-W${Math.ceil(
      ((d - Date.UTC(d.getUTCFullYear(), 0, 1)) / 864e5 + 1) / 7)}` })())

// --- browser resolution -------------------------------------------------
function loadPuppeteer() {
  const home = process.env.VISUAL_QA_HOME
    ?? join(homedir(), 'workspace', 'tools', 'visual-qa')
  const req = createRequire(join(home, 'package.json'))
  return { puppeteer: req('puppeteer-core'), home }
}
function findChrome(home) {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH
  const root = join(home, 'browsers', 'chrome-headless-shell')
  if (existsSync(root)) {
    for (const ver of readdirSync(root)) {
      const bin = join(root, ver, 'chrome-headless-shell-linux64',
        'chrome-headless-shell')
      if (existsSync(bin)) return bin
    }
  }
  throw new Error('chrome-headless-shell not found; run: cd '
    + '~/workspace/tools/visual-qa && npx @puppeteer/browsers '
    + 'install chrome-headless-shell@stable --path ./browsers')
}

// --- minimal PNG decoder (8-bit RGB/RGBA, no interlace) -----------------
function decodePng(buf) {
  if (buf.readUInt32BE(0) !== 0x89504e47) throw new Error('not PNG')
  let off = 8, width = 0, height = 0, bitDepth = 0, colorType = 0
  const idat = []
  while (off < buf.length) {
    const len = buf.readUInt32BE(off)
    const type = buf.toString('ascii', off + 4, off + 8)
    const data = buf.subarray(off + 8, off + 8 + len)
    if (type === 'IHDR') {
      width = data.readUInt32BE(0); height = data.readUInt32BE(4)
      bitDepth = data[8]; colorType = data[9]
      if (bitDepth !== 8 || ![2, 6].includes(colorType) || data[12])
        throw new Error(`unsupported PNG depth=${bitDepth} `
          + `type=${colorType} interlace=${data[12]}`)
    } else if (type === 'IDAT') idat.push(data)
    else if (type === 'IEND') break
    off += 12 + len
  }
  const ch = colorType === 6 ? 4 : 3
  const raw = inflateSync(Buffer.concat(idat))
  const stride = width * ch
  const px = Buffer.alloc(height * stride)
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)]
    const row = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1))
    const prev = y ? px.subarray((y - 1) * stride, y * stride) : null
    const out = px.subarray(y * stride, (y + 1) * stride)
    for (let x = 0; x < stride; x++) {
      const a = x >= ch ? out[x - ch] : 0
      const b = prev ? prev[x] : 0
      const c = prev && x >= ch ? prev[x - ch] : 0
      let v = row[x]
      if (filter === 1) v += a
      else if (filter === 2) v += b
      else if (filter === 3) v += (a + b) >> 1
      else if (filter === 4) {
        const p = a + b - c
        const pa = Math.abs(p - a), pb = Math.abs(p - b)
        const pc = Math.abs(p - c)
        v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c
      }
      out[x] = v & 0xff
    }
  }
  return { width, height, ch, px }
}

// --- pixel checks ---------------------------------------------------------
function analyse(img) {
  const { width: w, height: h, ch, px } = img
  const at = (x, y) => { const i = (y * w + x) * ch
    return [px[i], px[i + 1], px[i + 2]] }
  // Background reference per row: median of that row's edge pixels.
  // The meshed ground fills the lower frame and the backdrop the
  // upper; a single global background makes the ground itself
  // "foreground" (first-run false positives). Foreground = mean
  // per-channel deviation > 42 from the row background (heuristic).
  const rowBg = []
  for (let y = 0; y < h; y++) {
    const edge = []
    for (let x = 0; x < 24; x += 4) {
      edge.push(at(x, y)); edge.push(at(w - 1 - x, y))
    }
    rowBg.push([0, 1, 2].map((c) => {
      const s = edge.map((p) => p[c]).sort((a, b) => a - b)
      return s[s.length >> 1]
    }))
  }
  const colours = new Set()
  let sum = 0, sumSq = 0, n = 0, darkUpper = 0
  const gw = Math.ceil(w / 2), gh = Math.ceil(h / 2)
  const mask = new Uint8Array(gw * gh)
  for (let y = 0; y < h; y += 2) {
    for (let x = 0; x < w; x += 2) {
      const [r, g, b] = at(x, y)
      colours.add((r >> 4) << 8 | (g >> 4) << 4 | (b >> 4))
      const lum = 0.299 * r + 0.587 * g + 0.114 * b
      sum += lum; sumSq += lum * lum; n++
      const bg = rowBg[y]
      const dev = Math.abs(r - bg[0]) + Math.abs(g - bg[1])
        + Math.abs(b - bg[2])
      if (dev > 90) {  // mean per-channel deviation > 26
        mask[(y >> 1) * gw + (x >> 1)] = 1
        if (lum < 45 && y < h * 0.55) darkUpper++
      }
    }
  }
  // Silhouette = largest connected foreground component whose
  // centroid is in the central frame (excludes ground ring/texture
  // components spanning the edges).
  const seen = new Uint8Array(gw * gh)
  let best = null, largestEdge = null
  for (let i = 0; i < mask.length; i++) {
    if (!mask[i] || seen[i]) continue
    const stack = [i]; seen[i] = 1
    let area = 0, minX = gw, maxX = -1, minY = gh, maxY = -1, cx = 0
    while (stack.length) {
      const j = stack.pop()
      const gx = j % gw, gy = (j / gw) | 0
      area++; cx += gx
      if (gx < minX) minX = gx; if (gx > maxX) maxX = gx
      if (gy < minY) minY = gy; if (gy > maxY) maxY = gy
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const nx = gx + dx, ny = gy + dy
        if (nx < 0 || ny < 0 || nx >= gw || ny >= gh) continue
        const k = ny * gw + nx
        if (mask[k] && !seen[k]) { seen[k] = 1; stack.push(k) }
      }
    }
    const centreX = (cx / area) / gw
    if (centreX <= 0.15 || centreX >= 0.85) continue
    const comp = { area, minX: minX * 2, maxX: maxX * 2,
      minY: minY * 2, maxY: maxY * 2 }
    // Horizon band / ground ring components touch a side edge;
    // prefer the largest component that does not. Edge-touching
    // fallback keeps genuinely clipped models (Gyarados) failing
    // silhouette_bounds honestly instead of vanishing.
    const touchesEdge = minX <= gw * 0.02 || maxX >= gw * 0.98
    if (!touchesEdge && (!best || best.touchesEdge
      || area > best.area))
      best = { ...comp, touchesEdge }
    else if (touchesEdge && (!best
      || (best.touchesEdge && area > best.area)))
      best = { ...comp, touchesEdge }
    if (touchesEdge && (!largestEdge || area > largestEdge.area))
      largestEdge = { ...comp, touchesEdge }
  }
  // A clipped model touching the frame edge dwarfs any interior
  // fragment; the horizon band does not dwarf the model. Ratio
  // rule keeps clipped models failing honestly.
  if (largestEdge && best && !best.touchesEdge
    && largestEdge.area > best.area * 8)
    best = largestEdge
  const fg = best ? best.area : 0
  const { minX = w, maxX = -1, minY = h, maxY = -1 } = best ?? {}
  const mean = sum / n
  const std = Math.sqrt(Math.max(0, sumSq / n - mean * mean))
  const sampled = Math.ceil(w / 2) * Math.ceil(h / 2)
  return {
    width: w, height: h, uniqueColours: colours.size,
    luminanceStd: +std.toFixed(1),
    foregroundFraction: +(fg / sampled).toFixed(4),
    bbox: maxX < 0 ? null : {
      x0: +(minX / w).toFixed(3), x1: +(maxX / w).toFixed(3),
      y0: +(minY / h).toFixed(3), y1: +(maxY / h).toFixed(3),
      centreX: +(((minX + maxX) / 2) / w).toFixed(3),
    },
    darkUpperPixels: darkUpper,
  }
}

function checksFor(stats, dom, consoleErrors, state = 'idle') {
  const checks = []
  const add = (name, pass, detail, hard = true) =>
    checks.push({ name, pass, hard, detail })
  add('canvas_present', dom.canvas.w > 200 && dom.canvas.h > 150,
    `${dom.canvas.w}x${dom.canvas.h}`)
  add('title_species', dom.titleOk, dom.title)
  add('non_blank', stats.uniqueColours > 60 && stats.luminanceStd > 12,
    `colours=${stats.uniqueColours} std=${stats.luminanceStd}`)
  add('foreground_fraction',
    stats.foregroundFraction > 0.005 && stats.foregroundFraction < 0.9,
    `fg=${stats.foregroundFraction}`)
  const bb = stats.bbox
  add('silhouette_bounds', !!bb && bb.x0 > 0.01 && bb.x1 < 0.99
    && bb.y0 > 0.01,
    bb ? `x ${bb.x0}-${bb.x1} y ${bb.y0}-${bb.y1}` : 'no foreground')
  // Feet/ground proxy: foreground should reach the lower frame
  // (grounded/perched) without being clipped by the bottom edge.
  // Hard at idle (perched/grounded expected); warning in walk,
  // where hop/flight phases are legitimately airborne.
  add('ground_contact_proxy', !!bb && bb.y1 > 0.45 && bb.y1 < 0.995,
    bb ? `bbox bottom=${bb.y1}` : 'no foreground', state === 'idle')
  add('centred', !!bb && bb.centreX > 0.2 && bb.centreX < 0.8,
    bb ? `centreX=${bb.centreX}` : 'no foreground')
  // Weak heuristic only: dark pixels in upper frame (eyes/markings).
  add('dark_markings_upper', stats.darkUpperPixels > 0,
    `darkUpper=${stats.darkUpperPixels}`, false)
  add('no_console_errors', consoleErrors.length === 0,
    consoleErrors.slice(0, 3).join(' | ') || 'clean')
  return checks
}

function goldenDiff(img, goldenBuf) {
  const g = decodePng(goldenBuf)
  if (g.width !== img.width || g.height !== img.height)
    return { comparable: false, reason: 'size changed' }
  let diff = 0, n = 0
  for (let y = 0; y < img.height; y += 2)
    for (let x = 0; x < img.width; x += 2) {
      const i = (y * img.width + x) * img.ch
      const j = (y * g.width + x) * g.ch
      const d = Math.abs(img.px[i] - g.px[j])
        + Math.abs(img.px[i + 1] - g.px[j + 1])
        + Math.abs(img.px[i + 2] - g.px[j + 2])
      if (d > 90) diff++
      n++
    }
  return { comparable: true, diffFraction: +(diff / n).toFixed(4) }
}

// --- species selection ----------------------------------------------------
function rotatingUncertain(n, seed) {
  const audit = JSON.parse(readFileSync(join(HERE, '..', 'src',
    'organism3d', 'assets', 'model-audit.json'), 'utf8'))
  const uncertain = Object.entries(audit.species)
    .filter(([, v]) => v.uncertain?.length || v.uncertainties?.length)
    .map(([k]) => k).sort()
  let hash = 0
  for (const c of seed) hash = (hash * 31 + c.charCodeAt(0)) >>> 0
  const start = uncertain.length ? hash % uncertain.length : 0
  return Array.from({ length: Math.min(n, uncertain.length) },
    (_, i) => uncertain[(start + i) % uncertain.length])
}

// --- main -----------------------------------------------------------------
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
async function clickButton(page, text, exact = true) {
  const ok = await page.evaluate((t, ex) => {
    const btns = [...document.querySelectorAll('button')]
    const b = btns.find((el) => ex
      ? el.textContent.trim().toLowerCase() === t
      : el.textContent.trim().toLowerCase().includes(t))
    if (!b) return false
    b.scrollIntoView({ block: 'center' }); b.click(); return true
  }, text, exact)
  if (!ok) throw new Error(`button not found: ${text}`)
}
async function pickSpecies(page, species) {
  if (BENCHMARK_FIVE.includes(species)) {
    await clickButton(page, species)
    return
  }
  await page.evaluate(() => {
    const input = document.querySelector(
      'input[aria-label="Select Pokémon for 3D viewer"]')
    if (input) { input.focus(); input.select() }
  })
  await page.keyboard.type(species, { delay: 20 })
  await sleep(600)
  await clickButton(page, species, false)
}

async function main() {
  const { puppeteer, home } = loadPuppeteer()
  const executablePath = findChrome(home)
  const speciesArg = arg('species', '')
  const benchmark = speciesArg
    ? speciesArg.split(',').map((s) => s.trim()).filter(Boolean)
    : BENCHMARK_FIVE
  const uncertain = speciesArg ? [] : rotatingUncertain(UNCERTAIN_N,
    ROTATE_SEED)
  const plan = [
    ...benchmark.flatMap((s) => [
      { species: s, state: 'idle', golden: true },
      { species: s, state: 'walk', golden: false }]),
    ...uncertain.map((s) => ({ species: s, state: 'idle',
      golden: true, rotating: true })),
  ]
  mkdirSync(join(OUT, 'goldens'), { recursive: true })
  mkdirSync(join(OUT, 'runs'), { recursive: true })

  // Egress proxy from env when present (VM sandbox); credentials are
  // passed to the browser only, never logged or written to reports.
  const proxyUrl = process.env.https_proxy ?? process.env.HTTPS_PROXY
  const proxy = proxyUrl ? new URL(proxyUrl) : null
  const browser = await puppeteer.launch({
    executablePath, headless: true,
    args: ['--no-sandbox', '--use-gl=swiftshader',
      '--enable-unsafe-swiftshader', '--disable-dev-shm-usage',
      '--window-size=1000,1200',
      ...(proxy ? [`--proxy-server=${proxy.protocol}//${proxy.host}`]
        : [])],
  })
  const page = await browser.newPage()
  if (proxy?.username)
    await page.authenticate({
      username: decodeURIComponent(proxy.username),
      password: decodeURIComponent(proxy.password) })
  if (proxy) {
    // Chrome cannot authenticate to this VM's egress proxy
    // (ERR_TUNNEL_CONNECTION_FAILED), while Node fetch can via
    // NODE_USE_ENV_PROXY. Relay every request through Node.
    await page.setRequestInterception(true)
    page.on('request', async (req) => {
      try {
        const headers = { ...req.headers() }
        delete headers['accept-encoding']
        delete headers.host
        const res = await fetch(req.url(), {
          method: req.method(), headers,
          body: ['GET', 'HEAD'].includes(req.method())
            ? undefined : req.postData(),
          redirect: 'manual',
        })
        const body = Buffer.from(await res.arrayBuffer())
        const out = {}
        res.headers.forEach((v, k) => {
          if (!['content-encoding', 'content-length',
            'transfer-encoding', 'connection'].includes(k))
            out[k] = v
        })
        await req.respond({ status: res.status, headers: out, body })
      } catch {
        await req.abort('failed').catch(() => {})
      }
    })
  }
  await page.setViewport({ width: 1000, height: 1200 })
  const consoleErrors = []
  page.on('console', (m) => {
    if (m.type() === 'error') consoleErrors.push(m.text())
  })
  page.on('pageerror', (e) => consoleErrors.push(String(e)))

  const results = []
  try {
    // domcontentloaded, not networkidle: the app polls telemetry/
    // social endpoints, so the network never goes idle.
    await page.goto(`${BASE}/pokemon`,
      { waitUntil: 'domcontentloaded', timeout: 90000 })
    await page.waitForSelector('canvas', { timeout: 60000 })
    await sleep(3000)
    // Studio backdrop: stable background for pixel checks/goldens.
    await clickButton(page, 'panorama').catch(() => {})
    await sleep(800)

    let currentSpecies = null
    for (const item of plan) {
      const t0 = Date.now()
      const errorsBefore = consoleErrors.length
      try {
        if (item.species !== currentSpecies) {
          await pickSpecies(page, item.species)
          currentSpecies = item.species
          await sleep(SETTLE_MS)  // GLB load + HD texture swap-in
        }
        await clickButton(page,
          item.state === 'idle' ? 'idle' : 'walk')
        await sleep(item.state === 'walk' ? 2200 : 1200)
        const dom = await page.evaluate((species) => {
          const canvas = document.querySelector('canvas')
          const section = canvas?.closest('section')
          const title = section?.querySelector('h3')?.textContent ?? ''
          const r = canvas?.getBoundingClientRect()
          return {
            title,
            titleOk: title.toLowerCase().includes(species),
            canvas: { w: Math.round(r?.width ?? 0),
              h: Math.round(r?.height ?? 0) },
            sectionText: (section?.textContent ?? '').slice(0, 400),
          }
        }, item.species)
        const canvasEl = await page.$('canvas')
        const shot = Buffer.from(await canvasEl.screenshot())
        const key = `${item.species}-${item.state}`
        const runFile = join(OUT, 'runs', `${key}.png`)
        writeFileSync(runFile, shot)
        const img = decodePng(shot)
        const stats = analyse(img)
        const errors = consoleErrors.slice(errorsBefore)
        const checks = checksFor(stats, dom, errors, item.state)
        let golden = null
        if (item.golden) {
          const goldenFile = join(OUT, 'goldens', `${key}.png`)
          if (UPDATE_GOLDEN || !existsSync(goldenFile)) {
            writeFileSync(goldenFile, shot)
            golden = { established: true }
          } else {
            golden = goldenDiff(img, readFileSync(goldenFile))
            golden.regressionFlag = golden.comparable
              && golden.diffFraction > 0.18
          }
        }
        const hardFailures = checks.filter((c) => c.hard && !c.pass)
        results.push({ ...item, ok: hardFailures.length === 0,
          checks, stats, golden, screenshot: runFile,
          consoleErrors: errors, ms: Date.now() - t0 })
        console.log(`${hardFailures.length ? 'FAIL' : 'PASS'} ${key}`
          + ` fg=${stats.foregroundFraction}`
          + (golden?.diffFraction !== undefined
            ? ` goldenDiff=${golden.diffFraction}` : '')
          + (hardFailures.length
            ? ` [${hardFailures.map((c) => c.name).join(',')}]` : ''))
      } catch (err) {
        results.push({ ...item, ok: false,
          error: String(err?.message ?? err), ms: Date.now() - t0 })
        console.log(`ERROR ${item.species}-${item.state}: ${err.message}`)
        currentSpecies = null
      }
    }
  } finally {
    await browser.close()
  }

  // Candidate work items, Lane 1 format, evidence-accumulating.
  const candFile = join(OUT, 'candidates.json')
  const candidates = existsSync(candFile)
    ? JSON.parse(readFileSync(candFile, 'utf8')) : {}
  const now = Date.now() / 1000
  for (const r of results) {
    const failures = r.error
      ? [{ name: 'harness_error', detail: r.error }]
      : (r.checks ?? []).filter((c) => c.hard && !c.pass)
    if (r.golden?.regressionFlag)
      failures.push({ name: 'golden_regression',
        detail: `diff=${r.golden.diffFraction}` })
    for (const f of failures) {
      const kind = `visual_qa_${f.name}`
      const key = `${r.species}:${r.state}:${kind}`
      const cand = candidates[key] ??= {
        species: r.species, state: r.state, kind,
        metric: f.name, threshold: null, breach_batches: 0,
        breach_samples: 0, first_seen: now, last_seen: null,
        approved: false, applied: false, source: 'visual_qa',
      }
      cand.breach_batches += 1
      cand.breach_samples += 1
      cand.last_seen = now
      cand.evidence = f.detail
      cand.screenshot = r.screenshot ?? null
      cand.status = cand.breach_batches >= 3
        ? 'ready_for_approval' : 'collecting_evidence'
    }
  }
  writeFileSync(candFile, JSON.stringify(candidates, null, 2))

  const report = {
    schema: 'pokebio.visual_qa/v1',
    generated: new Date().toISOString(), base: BASE,
    rotateSeed: ROTATE_SEED, benchmark, uncertain,
    summary: {
      captures: results.length,
      passed: results.filter((r) => r.ok).length,
      failed: results.filter((r) => !r.ok).length,
      goldenFlags: results.filter(
        (r) => r.golden?.regressionFlag).length,
      candidates: Object.keys(candidates).length,
    },
    results,
    limits: [
      'Headless SwiftShader render, not Stephen phone GPU/browser.',
      'Foreground/ground/eye checks are pixel heuristics vs studio '
        + 'backdrop, not rendered-truth geometry.',
      'Golden diff is a regression flag; idle sway/breathing and HD '
        + 'texture swap-in make exact frames non-deterministic.',
      'Candidates never auto-apply; promotion is Stephen approval.',
    ],
  }
  const stamp = report.generated.replace(/[:.]/g, '-')
  writeFileSync(join(OUT, `report-${stamp}.json`),
    JSON.stringify(report, null, 2))
  writeFileSync(join(OUT, 'latest.json'),
    JSON.stringify(report, null, 2))
  console.log(JSON.stringify(report.summary))
  process.exit(report.summary.failed ? 1 : 0)
}

if (process.argv.includes('--analyse-only')) {
  // Offline calibration against existing runs/*.png, no browser.
  for (const f of readdirSync(join(OUT, 'runs')).sort()) {
    const img = decodePng(readFileSync(join(OUT, 'runs', f)))
    const stats = analyse(img)
    const checks = checksFor(stats,
      { canvas: { w: img.width, h: img.height }, titleOk: true,
        title: f }, [], f.includes('-walk') ? 'walk' : 'idle')
    const fails = checks.filter((c) => c.hard && !c.pass)
      .map((c) => c.name)
    console.log(`${fails.length ? 'FAIL' : 'PASS'} ${f}`
      + ` fg=${stats.foregroundFraction}`
      + ` bbox=${JSON.stringify(stats.bbox)}`
      + (fails.length ? ` [${fails.join(',')}]` : ''))
  }
} else {
  main().catch((err) => { console.error(err); process.exit(2) })
}
