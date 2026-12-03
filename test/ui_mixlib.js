// v4.1.5-4.1.7: a mix that doesn't start says so (instead of "a few seconds" for ever), and a mix that finishes downloading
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
  // 3. (4.1.6) downloaded without the song finder: the player looks for your copy itself and moves to it
  if (lib) {
    let looks = 0, streams = [];
    await p.route('**/api/mixlib**', r => { looks++; r.fulfill({json: {nd_id: lib.id, file: true, find: null, ready: looks >= 3}}); });   // in the library, ready on the 3rd look
    await p.route('**/api/mixstream**', r => { streams.push(r.request().url()); r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
    await p.evaluate(mix => { playList([{mix_url: mix, title: 'No finder mix', artist: 'DJ Test', duration: 3600}], 0); watchLibCopy(pq[pi], {url: mix, title: 'No finder mix'}); }, MIX);
    await p.waitForTimeout(6500);                     // first look after 5 s: in the library, not ready yet
    if (await p.evaluate(() => pq[pi]._inLib)) probs.push('moved to your copy before it was ready to start at once');
    await p.waitForFunction(() => pq[pi]._inLib, null, {timeout: 30000}).catch(() => probs.push(`didn't move to your copy once it was ready (asked ${looks} times)`));
    if (looks < 3) probs.push(`moved before the copy was ready (asked ${looks} times)`);
    await p.waitForTimeout(800);
    if (streams.length < 2) probs.push('the player did not ask for the mix again once your copy was there');
    if (!streams.every(u => /[?&]t=No%20finder%20mix/.test(u))) probs.push("the mix stream doesn't send the mix's title: " + streams[0]);
    await p.unroute('**/api/mixlib**'); await p.unroute('**/api/mixstream**');
  }

  // 5. a mix card of a mix in your library that this browser can't play as it is (an iPhone and an Opus mix): the
  //    converting takes minutes, so it starts from the site at once and moves to your copy once that's ready
  if (lib) {
    let looks = 0, streams = [], nd = [];
    await p.route('**/api/mixlib**', r => { looks++; r.fulfill({json: {nd_id: lib.id, file: true, find: null, ready: /[?&]can=/.test(r.request().url()) && looks >= 3}}); });
    await p.route('**/api/mixstream**', r => { streams.push(r.request().url()); r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
    p.on('request', r => { if (r.url().includes('/api/ndstream/')) nd.push(r.url()); });
    await p.evaluate(mix => { MIXES['t:opus'] = {id: 't:opus', url: mix, title: 'Opus mix', channel: 'DJ Test', duration: 3600, have: true}; mixOpen('t:opus'); }, MIX);
    await p.waitForTimeout(1500);
    const first = await p.evaluate(() => ({mix: pq[pi].mix_url || '', nd: pq[pi].nd_id || ''}));
    if (!first.mix || first.nd) probs.push("a library mix that isn't ready for this browser waits for the converting instead of starting from the site: " + JSON.stringify(first));
    if (!streams.length) probs.push('it did not start from the site');
    await p.waitForFunction(() => pq[pi]._inLib, null, {timeout: 30000}).catch(() => probs.push(`didn't move to your copy once it was ready (asked ${looks} times)`));
    await p.unroute('**/api/mixlib**'); await p.unroute('**/api/mixstream**');
    // ready at once (a browser that plays it as it is): straight from your library, as before
    await p.route('**/api/mixlib**', r => r.fulfill({json: {nd_id: lib.id, file: true, find: null, ready: true}}));
    await p.evaluate(() => { delete MIXES['t:opus']._nd; mixOpen('t:opus'); });
    await p.waitForTimeout(1000);
    if (await p.evaluate(id => pq[pi].nd_id !== id || !!pq[pi].mix_url, lib.id)) probs.push('a library mix that is ready did not play your copy straight away');
    await p.unroute('**/api/mixlib**');
    await p.evaluate(() => $('#player').pause());
  }

  // 4. (4.1.6) a mix next in the queue isn't "warmed" like a song (it asked for /api/warm/d/undefined)
  const warms = [];
  p.on('request', r => { if (r.url().includes('/api/warm/')) warms.push(r.url()); });
  await p.evaluate(([mix, id]) => { pq = [{nd_id: id, title: 'a song'}, {mix_url: mix, title: 'a mix', duration: 3600}]; pi = 0; warmNext(); }, [MIX, lib ? lib.id : 'x']);
  await p.waitForTimeout(800);
  if (warms.some(u => /undefined/.test(u))) probs.push('a mix was warmed as a song: ' + warms.join(' '));

  await p.evaluate(() => { const a = $('#player'); a.pause(); });
  console.log(probs.length ? 'UI MIXLIB PROBLEMS\n' + probs.join('\n') : 'UI MIXLIB OK');
  await b.close();
})();
