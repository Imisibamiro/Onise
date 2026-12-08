// Fetch a page through headless Chrome and write the rendered HTML to a file.
// Used by pipeline/pageup.py only as a fallback, when the AWS WAF challenges a plain HTTP client
// and will not accept a transplanted token (it binds the token to the browser's TLS session).
//
//   CHROME_BIN=/path/to/chrome node pipeline/pageup_chrome.mjs <url> <out.html>
import { spawn } from "node:child_process";
import { writeFileSync } from "node:fs";

const url = process.argv[2];
const out = process.argv[3];
const CHROME = process.env.CHROME_BIN;
const port = 9400 + Math.floor(Math.random() * 400);

if (!url || !out || !CHROME) {
  console.error("usage: CHROME_BIN=... node pageup_chrome.mjs <url> <out.html>");
  process.exit(2);
}

const chrome = spawn(CHROME, [
  "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run",
  "--disable-background-networking", "--disable-crash-reporter",
  "--disable-blink-features=AutomationControlled",
  `--remote-debugging-port=${port}`, `--user-data-dir=/tmp/pageup-profile-${port}`, "about:blank",
], { stdio: ["ignore", "ignore", "ignore"] });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function targetWs() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" });
      if (r.ok) return (await r.json()).webSocketDebuggerUrl;
    } catch {}
    await sleep(250);
  }
  throw new Error("chrome did not expose a target");
}

try {
  const ws = new WebSocket(await targetWs());
  let id = 0;
  const pending = new Map();
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg.result); pending.delete(msg.id); }
  };
  await new Promise((r) => (ws.onopen = r));
  const send = (method, params = {}) => new Promise((resolve) => {
    const n = ++id;
    pending.set(n, resolve);
    ws.send(JSON.stringify({ id: n, method, params }));
  });

  await send("Page.enable");
  await send("Network.enable");
  await send("Page.navigate", { url });

  // The challenge page reloads itself once solved; poll until real content appears.
  let html = "";
  for (let i = 0; i < 25; i++) {
    await sleep(1200);
    const r = await send("Runtime.evaluate", {
      expression: "document.documentElement.outerHTML", returnByValue: true,
    });
    html = (r?.result?.value) || "";
    if (html.includes("awsWafCookie")) continue;
    if (html.length > 5000) break;
  }
  writeFileSync(out, html);
  console.log(JSON.stringify({ ok: html.length > 5000, bytes: html.length }));
  ws.close();
} catch (err) {
  console.error(String(err));
  process.exitCode = 1;
} finally {
  chrome.kill("SIGKILL");
}
