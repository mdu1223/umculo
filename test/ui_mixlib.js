// v4.1.5: a mix that doesn't start says so (instead of "a few seconds" for ever), and a mix that finishes downloading
// while it streams carries on from your copy at the same second. Usage: node test/ui_mixlib.js OUT BASE user pass
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']}); const probs = [];
  const ctx = await b.newContext({ ...devices['Pixel 7'], colorScheme: 'dark' }); const p = await ctx.newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  const shot = async name => { await p.waitForTimeout(500); await p.screenshot({ path: `${out}/${name}.png` }); };
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  const MIX = 'https://www.youtube.com/watch?v=aaaaaaaaaaa';

  // 1. the site never sends the mix: one more try, then it stops and says so
  let asked = 0;
  await p.route('**/api/mixstream**', () => { asked++; });          // never answered
  await p.evaluate(mix => { mixWaitMs = 1500; playList([{mix_url: mix, title: 'Slow mix', artist: 'DJ Test', duration: 3600}], 0); }, MIX);
  await p.waitForFunction(() => /Didn't start/.test($('#mini-s').textContent), null, {timeout: 12000})
    .catch(() => probs.push('a mix that never starts still says it is loading: ' + JSON.stringify([asked])));
  const st = await p.evaluate(() => ({paused: $('#player').paused, src: $('#player').getAttribute('src')}));
  if (asked < 2) probs.push(`asked the server ${asked} time(s), expected a second try`);
  if (!st.paused || st.src) probs.push('the stuck mix is still trying: ' + JSON.stringify(st));
  await shot('mixlib-stuck');
  await p.unroute('**/api/mixstream**');

  // 2. finished downloading while it streams: the same second, from your copy
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  if (!lib) probs.push('no library song to stand in for the downloaded mix');
  else {
    let srcs = [];
    await p.route('**/api/mixstream**', r => { srcs.push(r.request().url()); r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
    await p.evaluate(mix => { mixWaitMs = 40000; playList([{mix_url: mix, title: 'Downloading mix', artist: 'DJ Test', duration: 3600, _find: 'f00000000000'}], 0); }, MIX);
    await p.waitForFunction(() => $('#player').readyState >= 2 && isFinite($('#player').duration), null, {timeout: 15000});
    await p.evaluate(() => { const a = $('#player'); a.currentTime = Math.min(3, a.duration - 1); });
    await p.waitForTimeout(400);
    const before = await p.evaluate(() => $('#player').currentTime);
    await p.evaluate(() => toLibCopy(pq[pi]));
    await p.waitForFunction(() => $('#player').readyState >= 2, null, {timeout: 15000});
    await p.waitForTimeout(600);
    const after = await p.evaluate(() => ({t: $('#player').currentTime, playing: !$('#player').paused}));
    if (srcs.length < 2) probs.push('the player did not ask for the mix again after it was downloaded');
    if (!srcs.every(u => /[?&]can=/.test(u))) probs.push('the mix stream does not say what this browser plays: ' + srcs.join(' '));
    if (Math.abs(after.t - before) > 1.5) probs.push(`not at the same second: ${before.toFixed(1)} -> ${after.t.toFixed(1)}`);
    if (!after.playing) probs.push('stopped after moving to your copy');
    await shot('mixlib-copy');
    await p.unroute('**/api/mixstream**');
  }
  console.log(probs.length ? 'UI MIXLIB PROBLEMS\n' + probs.join('\n') : 'UI MIXLIB OK');
  await b.close();
})();
