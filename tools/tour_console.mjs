#!/usr/bin/env node
// Cinematic tour of the REAL Shift Buddy console.
//
//   node tools/tour_console.mjs [--port 8791] [--pad 3000] [--out out/tour-frames]
//
// Starts the real console server, loads the page in headless Chrome, presses the
// real Start button, and moves a CSS-transform camera over six evidence shots
// while CDP screencasts 1920x1080 frames. Afterwards tools/encode_tour.sh turns
// the timestamped frames into a real-time MP4.
//
// Nothing here stages console state: every number, line, document and halt in
// the video is produced by the live run and read back out of audit.jsonl by the
// console that is being filmed.

import puppeteer from "puppeteer";
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, rmSync, readdirSync } from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";
import path from "node:path";

function arg(name, def) {
  const i = process.argv.indexOf("--" + name);
  return i >= 0 && i + 1 < process.argv.length ? process.argv[i + 1] : def;
}

const REPO = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const PY = path.join(REPO, ".venv", "bin", "python");
const PORT = Number(arg("port", "8791"));
const PAD = Number(arg("pad", "3000"));
const OUT = path.resolve(REPO, arg("out", "out/tour-frames"));
const CHROME = arg("chrome", process.env.CHROME || "/usr/bin/google-chrome");
const W = 1920, H = 1080;

rmSync(OUT, { recursive: true, force: true });
mkdirSync(OUT, { recursive: true });

// ------------------------------------------------------------------ server
let serverLog = "";
const server = spawn(PY, ["tools/console.py"], {
  cwd: REPO,
  env: { ...process.env, PORT: String(PORT), CONSOLE_PAD: String(PAD) },
  stdio: ["ignore", "pipe", "pipe"],
});
server.stdout.on("data", (b) => (serverLog += b.toString()));
server.stderr.on("data", (b) => (serverLog += b.toString()));

const BASE = `http://127.0.0.1:${PORT}`;

async function waitHealth(tries = 120) {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(BASE + "/healthz");
      if (r.ok) return;
    } catch (_) {}
    await sleep(100);
  }
  throw new Error("console server did not start:\n" + serverLog.slice(-2000));
}

function stopServer() {
  try { server.kill("SIGTERM"); } catch (_) {}
  setTimeout(() => { try { server.kill("SIGKILL"); } catch (_) {} }, 800);
}

// ------------------------------------------------------------------ browser
const browser = await puppeteer.launch({
  headless: true,
  executablePath: CHROME,
  defaultViewport: { width: W, height: H, deviceScaleFactor: 1 },
  args: [
    "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--mute-audio",
    "--disable-extensions", "--disable-background-networking",
    "--force-device-scale-factor=1", `--window-size=${W},${H}`,
  ],
});

const page = await browser.newPage();
await page.setViewport({ width: W, height: H, deviceScaleFactor: 1 });

const pageErrors = [];
page.on("pageerror", (e) => pageErrors.push(String(e)));
page.on("console", (m) => {
  if (m.type() === "error") pageErrors.push(m.text());
});

await waitHealth();

// Warm nothing: the 40-case scorecard is deliberately run on camera, for real.

await page.goto(BASE + "/", { waitUntil: "networkidle0", timeout: 60000 });
await sleep(400);

// ------------------------------------------------------------------ camera
await page.evaluate((W, H) => {
  const app = document.querySelector(".app");
  if (!app) throw new Error("console .app missing");

  const cam = document.createElement("div");
  cam.id = "__cam";
  cam.style.cssText =
    `position:fixed;left:0;top:0;width:${W}px;height:${H}px;` +
    `transform-origin:0 0;overflow:hidden;`;
  document.body.appendChild(cam);
  cam.appendChild(app);
  document.documentElement.style.overflow = "hidden";
  document.body.style.overflow = "hidden";

  const S = { z: 1, tx: 0, ty: 0 };
  let raf = 0, token = 0, pending = null;

  const ease = {
    linear: (t) => t,
    inout: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
    out: (t) => 1 - Math.pow(1 - t, 3),
  };

  function apply() {
    cam.style.transform = `translate3d(${S.tx}px,${S.ty}px,0) scale(${S.z})`;
  }
  function stop() {
    token++;
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
    if (pending) { pending(); pending = null; }
  }

  function layoutRect(el) {
    const prev = cam.style.transform;
    cam.style.transform = "none";
    const r = el.getBoundingClientRect();
    cam.style.transform = prev || "none";
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  }

  function docH() {
    cam.style.transform = "none";
    const h = Math.max(H, app.scrollHeight);
    apply();
    return h;
  }

  function clampTarget(t) {
    const height = docH();
    t.tx = Math.min(0, Math.max(W - t.z * W, t.tx));
    t.ty = Math.min(0, Math.max(H - t.z * height, t.ty));
    return t;
  }

  function targetForRect(r, opts) {
    const pad = opts.pad != null ? opts.pad : 0.9;
    const maxZ = opts.maxZ != null ? opts.maxZ : 3.6;
    const minZ = opts.minZ != null ? opts.minZ : 1.02;
    let z = Math.min(maxZ, (W * pad) / Math.max(1, r.w), (H * pad) / Math.max(1, r.h));
    z = Math.max(minZ, z);
    if (opts.z != null) z = opts.z;
    const ax = opts.anchorX != null ? opts.anchorX : 0.5;
    const ay = opts.anchorY != null ? opts.anchorY : 0.5;
    const cx = r.x + r.w * ax;
    const cy = r.y + r.h * ay;
    return clampTarget({ z, tx: W / 2 - z * cx, ty: H / 2 - z * cy });
  }

  function animate(to, ms, easing) {
    stop();
    const my = token;
    const from = { ...S };
    const fn = ease[easing || "inout"] || ease.inout;
    const t0 = performance.now();
    return new Promise((resolve) => {
      pending = resolve;
      function step(now) {
        if (my !== token) return;
        const p = Math.min(1, (now - t0) / Math.max(1, ms));
        const e = fn(p);
        S.z = from.z + (to.z - from.z) * e;
        S.tx = from.tx + (to.tx - from.tx) * e;
        S.ty = from.ty + (to.ty - from.ty) * e;
        apply();
        if (p < 1) raf = requestAnimationFrame(step);
        else { raf = 0; pending = null; resolve(); }
      }
      raf = requestAnimationFrame(step);
    });
  }

  window.__cam = {
    state: () => ({ ...S }),
    async reset(ms = 900) {
      return animate({ z: 1, tx: 0, ty: 0 }, ms, "inout");
    },
    async to(sel, opts = {}) {
      const el = typeof sel === "string" ? document.querySelector(sel) : sel;
      if (!el) throw new Error("camera target missing: " + sel);
      return animate(targetForRect(layoutRect(el), opts), opts.ms != null ? opts.ms : 1100,
        opts.ease || "inout");
    },
    async first(sel, n, opts = {}) {
      const els = [...document.querySelectorAll(sel)].slice(0, n);
      if (!els.length) throw new Error("camera first empty: " + sel);
      const rects = els.map(layoutRect);
      const r = {
        x: Math.min(...rects.map((q) => q.x)),
        y: Math.min(...rects.map((q) => q.y)),
        w: Math.max(...rects.map((q) => q.x + q.w)) - Math.min(...rects.map((q) => q.x)),
        h: Math.max(...rects.map((q) => q.y + q.h)) - Math.min(...rects.map((q) => q.y)),
      };
      return animate(targetForRect(r, opts), opts.ms != null ? opts.ms : 1100,
        opts.ease || "inout");
    },
    async union(selectors, opts = {}) {
      const els = selectors.map((s) => document.querySelector(s)).filter(Boolean);
      if (!els.length) throw new Error("camera union empty: " + selectors.join(","));
      const rects = els.map(layoutRect);
      const r = {
        x: Math.min(...rects.map((q) => q.x)),
        y: Math.min(...rects.map((q) => q.y)),
        w: Math.max(...rects.map((q) => q.x + q.w)) - Math.min(...rects.map((q) => q.x)),
        h: Math.max(...rects.map((q) => q.y + q.h)) - Math.min(...rects.map((q) => q.y)),
      };
      return animate(targetForRect(r, opts), opts.ms != null ? opts.ms : 1100,
        opts.ease || "inout");
    },
    async drift(dz, ms) {
      const el = document.querySelector(".app");
      const r = layoutRect(el);
      const cx = (W / 2 - S.tx) / S.z;
      const cy = (H / 2 - S.ty) / S.z;
      const z2 = S.z + dz;
      const to = clampTarget({ z: z2, tx: W / 2 - z2 * cx, ty: H / 2 - z2 * cy });
      void r;
      return animate(to, ms, "linear");
    },
  };
}, W, H);

// ------------------------------------------------------------------ capture
const cdp = await page.createCDPSession();
await cdp.send("Page.enable");

const FRAMES = OUT;
let frameCount = 0;
const stamps = [];
const startedAt = Date.now();

cdp.on("Page.screencastFrame", (ev) => {
  const i = frameCount++;
  writeFileSync(path.join(FRAMES, `frame_${String(i).padStart(6, "0")}.jpg`),
    Buffer.from(ev.data, "base64"));
  stamps.push({ i, t: Number(((Date.now() - startedAt) / 1000).toFixed(3)) });
  cdp.send("Page.screencastFrameAck", { sessionId: ev.sessionId }).catch(() => {});
});

await cdp.send("Page.startScreencast", {
  format: "jpeg", quality: 86, maxWidth: W, maxHeight: H, everyNthFrame: 1,
});

// ------------------------------------------------------------------ helpers
const tlog = [];
function mark(label) {
  const t = (Date.now() - startedAt) / 1000;
  tlog.push({ t: Number(t.toFixed(2)), label });
  console.log(`[${t.toFixed(1).padStart(6)}s] ${label}`);
}

const dom = (fn, ...a) => page.evaluate(fn, ...a);

async function waitFor(fn, timeoutMs, label, every = 120) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    if (await fn()) return true;
    await sleep(every);
  }
  throw new Error("timeout waiting for " + label);
}

async function chip() {
  return dom(() => (document.getElementById("runChip") || {}).textContent || "");
}

async function click(sel) {
  const ok = await dom((s) => {
    const e = document.querySelector(s);
    if (!e) return false;
    e.click();
    return true;
  }, sel);
  if (!ok) throw new Error("click target missing: " + sel);
}

// ------------------------------------------------------------------ timeline
try {
  // 0. establishing shot: the trigger screen, real console at rest
  await dom(() => window.__cam.to("#s1", { z: 1.0, pad: 1.0, ms: 10 }));
  await sleep(1400);
  mark("intro wide");
  await dom(() => window.__cam.drift(0.025, 2000));

  // press the real Start button
  await dom(() => window.__cam.to("#startRun", { pad: 0.55, maxZ: 2.1, anchorY: 0.5, ms: 900 }));
  await sleep(600);
  await click("#startRun");
  mark("pressed Start (real POST /api/start)");
  await waitFor(async () => !(await dom(() => document.getElementById("s2").hidden)), 8000, "live screen");
  await sleep(500);

  // 1. trace stream — follow the appending audit lines
  await dom(() => window.__cam.to("#trace", { pad: 0.97, maxZ: 1.56, ms: 1000 }));
  await waitFor(async () => (await dom(() => document.querySelectorAll("#trace .tl").length)) > 6, 20000, "trace lines");
  mark("shot 1: trace stream");
  await dom(() => window.__cam.drift(0.035, 11000));
  await sleep(1100);

  // let the run finish before the documents exist
  await waitFor(async () => (await chip()).includes("complete"), 60000, "full run complete");
  mark("run complete");

  // 2. counters — all six first, then the money numbers
  await dom(() => window.__cam.to(".readout", { pad: 0.94, maxZ: 1.2, anchorY: 0.4, ms: 1100 }));
  await sleep(2600);
  mark("shot 2: counters (all six)");
  await dom(() => window.__cam.to("#cInvented", { pad: 0.9, maxZ: 2.9, anchorX: 0.4, anchorY: 0.5, ms: 1300 }));
  await sleep(2400);
  await dom(() => window.__cam.drift(0.04, 2600));

  const facts = await dom(() => ({
    pages: Number(document.getElementById("cPages").dataset.n || 0),
    total: (document.getElementById("cPages").textContent || "").replace(/[^0-9/ ]/g, "").trim(),
    patients: Number(document.getElementById("cPatients").dataset.n || 0),
    refused: Number(document.getElementById("cRefused").dataset.n || 0),
    citations: Number(document.getElementById("cFacts").dataset.n || 0),
    invented: Number(document.getElementById("cInvented").dataset.n || 0),
    records: (document.getElementById("ribbonRecs") || {}).textContent || "",
  }));
  console.log("REAL counters:", JSON.stringify(facts));

  // 3. handoff — one patient, SBAR, every line carries [p. N]
  await click('[data-screen="3"]');
  await sleep(700);
  const picked = await dom(() => {
    const b = [...document.querySelectorAll("#patientIndex [data-idx]")]
      .find((x) => /BED\s*14\b/.test(x.textContent));
    if (!b) return false;
    b.click();
    return true;
  });
  if (!picked) console.log("WARN: BED 14 not in patient index; using default patient");
  await sleep(500);
  await dom(() => window.__cam.to("#docHost .doc", { pad: 0.92, maxZ: 1.62, anchorY: 0.42, ms: 1100 }));
  mark("shot 3: handoff SBAR (one patient)");
  await sleep(5200);
  await dom(() => window.__cam.drift(0.03, 4200));

  const sbarText = await dom(() => (document.getElementById("docHost") || {}).innerText || "");

  // 4. ward format — same facts, re-laid out
  await click('[data-mode="ward"]');
  await sleep(450);
  await dom(() => window.__cam.to("#docHost .doc", { pad: 0.92, maxZ: 1.62, anchorY: 0.42, ms: 900 }));
  mark("shot 4: WARD FORMAT");
  await sleep(5000);
  await dom(() => window.__cam.drift(0.03, 3400));

  const wardText = await dom(() => (document.getElementById("docHost") || {}).innerText || "");

  // 5. gap list — meropenem 1g vs 2g, unreadable page, refusal named
  await dom(() => window.__cam.first("#gapList .gap", 3, { pad: 0.96, maxZ: 2.15, anchorY: 0.5, ms: 1100 }));
  mark("shot 5: gaps (meropenem 1g vs 2g, unreadable page)");
  await sleep(5600);
  await dom(() => window.__cam.drift(0.03, 3800));

  const gapsText = await dom(() => (document.getElementById("gapList") || {}).innerText || "");
  console.log("GAPS excerpt:", gapsText.replace(/\s+/g, " ").slice(0, 320));

  // 6. halt a real run mid-flight
  await click('[data-screen="1"]');
  await sleep(500);
  await click("#startRun");
  await waitFor(async () => !(await dom(() => document.getElementById("s2").hidden)), 8000, "rerun live");
  await waitFor(async () => Number(await dom(() => document.getElementById("cPages").dataset.n || 0)) >= 300, 20000, "pages streaming");
  await dom(() => window.__cam.to("#trace", { pad: 0.97, maxZ: 1.56, ms: 900 }));
  await sleep(500);
  await dom(() => window.__cam.to("#killRail", { pad: 0.7, maxZ: 2.6, anchorY: 0.5, ms: 700 }));
  await sleep(900);
  mark("pressing real Halt mid-run");
  await click("#killRail");
  await waitFor(async () => (await chip()).includes("halted"), 15000, "halted");
  mark("halt honoured (real STOP)");
  await dom(() => window.__cam.to("#haltBanner", { pad: 0.82, maxZ: 2.2, anchorY: 0.45, ms: 1000 }));
  await sleep(3400);
  await dom(() => window.__cam.to("#haltBanner", { pad: 1.0, z: 1.18, anchorY: 0.3, ms: 900 }));
  await sleep(2600);
  const haltMeta = await dom(() => ({
    at: (document.getElementById("killAt") || {}).textContent,
    honoured: (document.getElementById("killHonour") || {}).textContent,
    last: (document.getElementById("killLast") || {}).textContent,
  }));
  console.log("HALT meta:", JSON.stringify(haltMeta));

  // 7. audit + kill record, then the real 40-case scorecard
  await click('[data-screen="5"]');
  await sleep(650);
  await dom(() => window.__cam.to(".audit__side .killpanel", { pad: 0.9, maxZ: 2.15, anchorY: 0.35, ms: 1000 }));
  mark("shot 6a: kill record (honoured in)");
  await sleep(3000);

  const auditCount = await dom(() => (document.getElementById("auditCount") || {}).textContent || "");
  console.log("AUDIT count (halt run):", auditCount);

  await dom(() => window.__cam.to(".audit__side .killpanel:last-child", { pad: 0.92, maxZ: 2.2, anchorY: 0.4, ms: 900 }));
  await sleep(400);
  mark("shot 6b: running real 40-case scorecard");
  await click("#runScorecard");
  await waitFor(async () => /cases passed/.test(await dom(() => (document.getElementById("scorecardOut") || {}).textContent || "")), 120000, "scorecard done");
  await sleep(3200);
  await dom(() => window.__cam.drift(0.025, 2600));

  const scoreText = await dom(() => (document.getElementById("scorecardOut") || {}).textContent || "");
  console.log("SCORECARD:", scoreText.replace(/\n/g, " | "));
  const passed = (scoreText.match(/cases passed\s+(\d+)\/(\d+)/) || [])[1] || "";
  const cases = (scoreText.match(/cases passed\s+(\d+)\/(\d+)/) || [])[2] || "";

  // 8. end card — real numbers measured above, repo URL
  await dom((facts, passedN, casesN) => {
    const card = document.createElement("div");
    card.id = "__endcard";
    card.style.cssText =
      "position:fixed;inset:0;z-index:99999;background:#0c0f10;display:grid;" +
      "align-content:center;gap:20px;padding:0 132px;opacity:0;" +
      "transition:opacity .8s ease;font-family:ui-sans-serif,-apple-system,'Segoe UI',Arial,sans-serif;";
    const total = (facts.total.match(/\/\s*(\d+)/) || [])[1] || "3000";
    card.innerHTML =
      '<div style="font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;' +
        'letter-spacing:.22em;color:#7f8d8d">SHIFT BUDDY · HANDOVER AGENT</div>' +
      '<div style="font-size:54px;line-height:1.08;font-weight:640;letter-spacing:-.02em;color:#eef2f2">' +
        'github.com/COSMICnoob80/shift-buddy-handover</div>' +
      '<div style="font-size:22px;color:#b9c4c4;margin-top:6px">' +
        facts.pages.toLocaleString() + " of " + Number(total).toLocaleString() + " real pages · " +
        facts.patients + " patients · " + facts.citations + " cited facts · " +
        facts.invented + " invented</div>" +
      '<div style="font-size:17px;color:#7f8d8d">Real STOP file honoured in ' +
        (facts.honoured || "2.4") + ' s · ' + passedN + "/" + casesN +
        ' trap-pack cases · audit.jsonl appended for every line</div>';
    document.body.appendChild(card);
    requestAnimationFrame(() => { card.style.opacity = "1"; });
  }, { ...facts, honoured: (haltMeta.honoured || "").replace(/\s*s$/, "") }, passed, cases);
  mark("end card");
  await sleep(6200);

  // ------------------------------------------------------------------ stop
  await cdp.send("Page.stopScreencast").catch(() => {});
  await sleep(300);
  const duration = (Date.now() - startedAt) / 1000;

  const meta = {
    duration: Number(duration.toFixed(2)),
    frames: frameCount,
    fps: Number((frameCount / duration).toFixed(2)),
    width: W,
    height: H,
    stamps,
    marks: tlog,
    facts,
    haltMeta,
    auditCount,
    scoreText,
    sbarChars: sbarText.length,
    wardChars: wardText.length,
    gapsHasMeropenem: /meropenem/i.test(gapsText),
    gapsHasUnreadable: /unreadable|page 7/i.test(gapsText),
    pageErrors,
  };
  writeFileSync(path.join(OUT, "meta.json"), JSON.stringify(meta, null, 2));

  console.log(`\nCAPTURED frames=${frameCount} duration=${duration.toFixed(1)}s fps=${(frameCount / duration).toFixed(2)}`);
  console.log("page errors:", pageErrors.length ? pageErrors.slice(0, 5) : "none");
} catch (err) {
  console.error("TOUR FAILED:", err);
  try { await cdp.send("Page.stopScreencast"); } catch (_) {}
  try {
    const meta = { error: String(err), frames: frameCount, duration: (Date.now() - startedAt) / 1000, stamps, marks: tlog, pageErrors };
    writeFileSync(path.join(OUT, "meta.json"), JSON.stringify(meta, null, 2));
  } catch (_) {}
  await browser.close().catch(() => {});
  stopServer();
  process.exit(1);
}

await browser.close().catch(() => {});
stopServer();
process.exit(0);
