// v4.6.1: the account page (admin) shows "Sign-in activity from the internet": the server's kept log, problems marked.
// Usage: node test/ui_signins.js OUT BASE admin-user admin-pass   (a fresh test server: it makes that admin)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch(); const probs = [];
  const ctx = await b.newContext({ ...devices['iPhone 13'], colorScheme: 'dark' }); const p = await ctx.newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  // a fresh test server has no accounts: make the admin first (as v23_security does)
  await p.evaluate(async ([u, pw]) => { await fetch('/api/setup', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({username: u, password: pw, name: 'Boss'})}); }, [user, pass]);
  await p.goto(base + '/'); await p.waitForTimeout(1500);
  if (await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  // the real endpoint answers for the admin
  const real = await p.evaluate(async () => { try { const r = await api('/api/security/log?n=5'); return Array.isArray(r.events); } catch (e) { return String(e); } });
  if (real !== true) probs.push('/api/security/log did not answer the admin with events: ' + real);
  const t = Math.floor(Date.now() / 1000);
  await p.route('**/api/security/log**', r => r.fulfill({json: {events: [
    {t: t - 3600, kind: 'signed in', user: 'mdu', ip: '41.116.27.19', detail: 'iPhone Safari'},
    {t: t - 2 * 86400, kind: 'wrong password (no such name)', user: 'admin', ip: '185.220.101.5', detail: ''},
    {t: t - 2 * 86400 + 60, kind: 'paused', user: 'admin', ip: '185.220.101.5', detail: '8 wrong in 15 minutes'},
    {t: t - 20 * 86400, kind: 'wrong password', user: 'jessica', ip: '41.1.2.3', detail: ''}]}}));
  await p.evaluate(() => openAccount());
  await p.waitForSelector('#signins', {timeout: 10000}).catch(() => probs.push('no "Sign-in activity" on the account page'));
  const s = await p.evaluate(() => { const box = $('#signins'); if (!box) return null; box.open = true;
    return {summary: box.querySelector('summary').innerText, rows: box.querySelectorAll('.set-row').length, warn: box.querySelectorAll('.set-row.warn').length,
            text: box.innerText}; });
  if (s) {
    if (!/2 problems in the last 7 days/.test(s.summary)) probs.push('the summary does not count the recent problems (2): ' + s.summary);
    if (s.rows !== 4 || s.warn !== 3) probs.push(`rows ${s.rows} (want 4), marked ${s.warn} (want 3)`);
    for (const w of ['Signed in · mdu · iPhone Safari', 'from 185.220.101.5', 'Paused · admin · 8 wrong in 15 minutes'])
      if (!s.text.includes(w)) probs.push(`the list lacks "${w}"`);
  }
  await p.waitForTimeout(300); await p.screenshot({path: `${out}/signins.png`});
  console.log(probs.length ? 'UI SIGNINS PROBLEMS\n' + probs.join('\n') : 'UI SIGNINS OK');
  await b.close();
})();
