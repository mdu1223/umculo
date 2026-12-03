// v4.5.0: signing in to YouTube: the window (steps, upload, status), from Settings → Connectors → YouTube and from the
// video's "YouTube is busy". Usage: node test/ui_ytsignin.js OUT BASE user pass
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch(); const probs = [];
  const ctx = await b.newContext({ ...devices['iPhone 13'], colorScheme: 'dark' }); const p = await ctx.newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  const shot = async name => { await p.waitForTimeout(400); await p.screenshot({ path: `${out}/${name}.png` }); };
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  let signedIn = false, posted = '';
  await p.route('**/api/youtube/signin', r => {
    if (r.request().method() === 'POST') { posted = r.request().postDataJSON().cookies; signedIn = true; }
    r.fulfill({json: signedIn ? {have: true, ok: true, account: 'Umculo Music', handle: '@umculomusic', checked: Date.now() / 1000, days_left: 300, message: 'Signed in as Umculo Music'}
                              : {have: false, ok: false, account: '', checked: 0, days_left: null, message: 'Not signed in to YouTube'}}); });

  // 1. from Settings → Connectors → YouTube
  await p.evaluate(() => openConnectors()); await p.waitForTimeout(1500);
  if (!await p.$('#cr-youtube')) probs.push('no YouTube in Connectors');
  else { await p.evaluate(() => connExpand('youtube')); await p.waitForTimeout(600); }
  const has = await p.evaluate(() => !![...document.querySelectorAll('#cb-youtube button')].find(x => /Sign in to YouTube/.test(x.textContent)));
  if (!has) probs.push('no "Sign in to YouTube…" button on the YouTube connector');
  else await p.evaluate(() => [...document.querySelectorAll('#cb-youtube button')].find(x => /Sign in to YouTube/.test(x.textContent)).click());
  await p.waitForSelector('text=How to sign in', {timeout: 8000}).catch(() => probs.push('the sign-in window did not open'));
  const txt = await p.evaluate(() => document.body.innerText);
  for (const want of ['Not signed in', 'private window', 'Get cookies.txt LOCALLY', 'close the private window without signing out', 'never shown or sent back'])
    if (!txt.includes(want)) probs.push(`the sign-in window doesn't say "${want}"`);
  await shot('ytsignin-steps');

  // 2. upload the file it saved: signed in, as which account
  const COOKIES = '# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2000000000\tLOGIN_INFO\tabc\n';
  const input = await p.$('input[type=file][accept*=".txt"]');
  if (!input) probs.push('no file upload in the sign-in window');
  else await input.setInputFiles({name: 'youtube.com_cookies.txt', mimeType: 'text/plain', buffer: Buffer.from(COOKIES)});
  await p.waitForSelector('text=Signed in as Umculo Music', {timeout: 8000}).catch(() => probs.push('after the upload it does not say who it is signed in as'));
  if (posted !== COOKIES) probs.push('the file was not sent as it is');
  const t2 = await p.evaluate(() => document.body.innerText);
  if (!/expires in 300 days/.test(t2)) probs.push('no expiry shown');
  if (!t2.includes('Check it now') || !t2.includes('Remove the sign-in')) probs.push('no "Check it now" / "Remove the sign-in"');
  if (!(await p.evaluate(() => [...document.querySelectorAll('.steps')].every(x => x.closest('details') && !x.closest('details').open))))
    probs.push('signed in: the steps should be folded away under "Sign in again…"');
  await shot('ytsignin-signed-in');

  // 3. from the video's "YouTube is busy"
  await p.evaluate(() => { closeSheet(); DLS['https://www.youtube.com/watch?v=bbbbbbbbbbb'] = {active: true, done: true, video_error: 'No video right now: YouTube is busy'};
    const d = document.createElement('div'); d.id = 'busytest'; document.body.prepend(d);
    d.innerHTML = vidWait({mix_url: 'https://www.youtube.com/watch?v=bbbbbbbbbbb'}); });
  if (!await p.$('#busytest button:has-text("Sign in to YouTube")')) probs.push('no "Sign in to YouTube" on the video\'s "YouTube is busy"');
  if (!await p.$('#busytest button:has-text("Try again")')) probs.push('"Try again" missing next to it');

  console.log(probs.length ? 'UI YTSIGNIN PROBLEMS\n' + probs.join('\n') : 'UI YTSIGNIN OK');
  await b.close();
})();
