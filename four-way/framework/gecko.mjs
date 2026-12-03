// Start Firefox on a throwaway profile and drive it over WebDriver BiDi only for setup a user would do by hand:
// installing an extension, clicking in its popup and signing in (cookies). Used by family.py.
//
//   node gecko.mjs '<json spec>'   spec: {binary, profile, headless, extensions: [dir], prefs: {}, uuids: {id: uuid}}
//
// Prints {"ready": true, ...} once extensions are installed, then reads JSON lines on stdin:
//   {"eval": "<js>", "url": "moz-extension://.../popup.html"}  runs code in that extension page (opened if needed)
//   {"cookies": [<Playwright storage-state cookie>]}           signs the browser in (WebArena-Pro)
//   {"storage": [<Playwright storage-state origin>]}           sets each origin's localStorage (sites that sign in there)
//   {"end": true}                                              ends the BiDi session, so a server may start its own
// and answers each with one JSON line. Closing stdin kills the browser.
import { spawn } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';

const spec = JSON.parse(process.argv[2]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const out = (o) => process.stdout.write(JSON.stringify(o) + '\n');

const prefs = {
  'browser.shell.checkDefaultBrowser': false, 'datareporting.policy.dataSubmissionEnabled': false,
  'browser.aboutwelcome.enabled': false, 'app.update.enabled': false, 'xpinstall.signatures.required': false,
  'extensions.webextensions.uuids': JSON.stringify(spec.uuids || {}), ...(spec.prefs || {}),
};
writeFileSync(path.join(spec.profile, 'user.js'),
  Object.entries(prefs).map(([k, v]) => `user_pref(${JSON.stringify(k)}, ${JSON.stringify(v)});`).join('\n'));
const args = ['--no-remote', '--profile', spec.profile, '--remote-debugging-port', '0', ...(spec.args || [])];
if (spec.headless) args.unshift('--headless');
const child = spawn(spec.binary, args, { stdio: 'ignore', env: { ...process.env, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS: '1' } });
const kill = () => { try { child.kill('SIGKILL'); } catch {} };
process.on('exit', kill);

let info;
for (let i = 0; i < 300 && !info; i++) {
  try { info = JSON.parse(readFileSync(path.join(spec.profile, 'WebDriverBiDiServer.json'), 'utf8')); } catch { await sleep(100); }
}
if (!info) { out({ error: 'browser did not start' }); process.exit(1); }
const ws = new WebSocket(`ws://${info.ws_host}:${info.ws_port}/session`);
await new Promise((ok, fail) => { ws.onopen = ok; ws.onerror = fail; });
let next = 1; const pending = new Map();
ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } };
const cmd = (method, params) => new Promise((ok, fail) => {
  const id = next++;
  pending.set(id, (m) => (m.type === 'error' ? fail(new Error(`${method}: ${m.error}: ${m.message}`)) : ok(m.result)));
  ws.send(JSON.stringify({ id, method, params }));
});

await cmd('session.new', { capabilities: { alwaysMatch: { unhandledPromptBehavior: 'ignore' } } });
const extensions = [];
for (const dir of spec.extensions || []) {
  extensions.push((await cmd('webExtension.install', { extensionData: { type: 'path', path: dir } })).extension);
}
out({ ready: true, extensions, bidi_port: info.ws_port });

async function pageContext(url) {
  const find = async () => (await cmd('browsingContext.getTree', {})).contexts.find((c) => c.url === url)?.context;
  let context = await find();
  if (context) return context;
  const chrome = (await cmd('browsingContext.getTree', { 'moz:scope': 'chrome' })).contexts.find((c) => c.url.includes('browser.xhtml'));
  await cmd('script.evaluate', {
    expression: `gBrowser.addTab(${JSON.stringify(url)}, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(), inBackground: true }); 1`,
    target: { context: chrome.context }, awaitPromise: false,
  });
  for (let i = 0; i < 100 && !context; i++) { await sleep(100); context = await find(); }
  await sleep(500);
  return context;
}

for await (const line of readline.createInterface({ input: process.stdin })) {
  try {
    const req = JSON.parse(line);
    if (req.end) { await cmd('session.end', {}); out({ ok: true }); continue; }
    if (req.cookies) {
      for (const c of req.cookies) {
        // Core logs in with Firefox, which records an unspecified SameSite as "None": send those as unspecified.
        const sameSite = c.sameSite && (c.sameSite !== 'None' || c.secure) ? { sameSite: c.sameSite.toLowerCase() } : {};
        await cmd('storage.setCookie', { cookie: {
          name: c.name, value: { type: 'string', value: c.value }, domain: c.domain.replace(/^\./, ''), path: c.path,
          httpOnly: !!c.httpOnly, secure: !!c.secure, ...sameSite, ...(c.expires > 0 ? { expiry: Math.floor(c.expires) } : {}),
        } });
      }
      out({ ok: true }); continue;
    }
    if (req.storage) {
      // In the first tab, not a new one: browsingContext.create times out in Playwright's headless Firefox build.
      const context = (await cmd('browsingContext.getTree', {})).contexts[0].context;
      for (const origin of req.storage) {
        await cmd('browsingContext.navigate', { context, url: origin.origin, wait: 'complete' });
        const items = JSON.stringify(origin.localStorage.map((i) => [i.name, i.value]));
        await cmd('script.evaluate', {
          expression: `for (const [k, v] of ${items}) localStorage.setItem(k, v); 1`, target: { context }, awaitPromise: false,
        });
      }
      await cmd('browsingContext.navigate', { context, url: 'about:blank', wait: 'complete' });
      out({ ok: true }); continue;
    }
    const r = await cmd('script.evaluate', {
      expression: `(async () => { ${req.eval} })()`, target: { context: await pageContext(req.url) },
      awaitPromise: true, resultOwnership: 'none',
    });
    out(r.type === 'exception' ? { error: r.exceptionDetails?.text } : { value: r.result?.value ?? null });
  } catch (e) { out({ error: String(e) }); }
}
kill();
process.exit(0);
