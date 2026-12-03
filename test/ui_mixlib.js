// v4.1.5-4.4.0: a mix that doesn't start says so (instead of "a few seconds" for ever), and a mix that finishes downloading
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

  // 2. (4.4.0) finished downloading while it streams: it says so and carries on, with no reloading (that was 5 s of
  //    silence on a phone): the download is the same file, so whatever the player asks for next comes from it
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  if (!lib) probs.push('no library song to stand in for the downloaded mix');
  else {
    let srcs = [], looks = 0;
    await p.route('**/api/mixstream**', r => { srcs.push(r.request().url()); r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
    await p.route('**/api/mixget**', r => r.fulfill({json: {active: false}}));
    await p.route('**/api/mixlib**', r => { looks++; r.fulfill({json: looks >= 2 ? {nd_id: lib.id, file: true, find: null, ready: true} : {nd_id: '', file: false, find: null}}); });
    await p.evaluate(mix => { mixWaitMs = 40000; playList([{mix_url: mix, title: 'Downloading mix', artist: 'DJ Test', duration: 3600, _find: 'f00000000000'}], 0); $('#player').loop = true; }, MIX);
    await p.waitForFunction(() => $('#player').readyState >= 2 && isFinite($('#player').duration), null, {timeout: 15000});
    await p.evaluate(() => { const a = $('#player'); a.currentTime = Math.min(3, a.duration - 1); openPlayer(); });
    await p.waitForTimeout(400);
    const before = await p.evaluate(() => ({t: $('#player').currentTime, src: $('#player').src, n: 0}));
    const n0 = srcs.length;
    await p.evaluate(() => watchLibCopy(pq[pi], {url: pq[pi].mix_url, title: pq[pi].title}));
    await p.waitForFunction(() => pq[pi]._inLib, null, {timeout: 20000}).catch(() => probs.push('the player did not notice the mix is in your library now'));
    await p.waitForTimeout(800);
    const after = await p.evaluate(() => ({t: $('#player').currentTime, src: $('#player').src, playing: !$('#player').paused,
      line: ($('#np-src') || {}).textContent, btn: document.body.innerText.includes('In library')}));
    if (after.src !== before.src || srcs.length !== n0) probs.push('the sound was reloaded to move to your copy (a gap of silence on a phone)');
    if (!after.playing) probs.push('stopped when the download finished');
    if (!/From your library/.test(after.line || '') || !after.btn) probs.push('does not say it is in your library now: ' + JSON.stringify(after));
    if (!srcs.every(u => /[?&]can=/.test(u))) probs.push('the mix stream does not say what this browser plays: ' + srcs.join(' '));
    await shot('mixlib-copy');
    await p.evaluate(() => { $('#player').loop = false; });
    await p.unroute('**/api/mixstream**'); await p.unroute('**/api/mixlib**');

    // 3. (4.4.0) a mix already in your library, started from anywhere ("Pick up where you left off", a DJ's page):
    //    it says "From your library" and "In library" (the We House case: it said "Getting it from the internet")
    let streams = [];
    await p.route('**/api/mixstream**', r => { streams.push(r.request().url()); r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
    await p.route('**/api/mixlib**', r => r.fulfill({json: {nd_id: lib.id, file: true, find: null, ready: true}}));
    await p.evaluate(mix => { playList([{mix_url: mix + 'b', title: 'We House Test', artist: 'DJ Test', duration: 3600}], 0); openPlayer(); }, MIX);
    await p.waitForFunction(() => pq[pi]._inLib, null, {timeout: 10000}).catch(() => probs.push('a mix already in your library is not known to be yours'));
    await p.waitForTimeout(600);
    const st = await p.evaluate(() => ({line: ($('#np-src') || {}).textContent, btn: document.body.innerText.includes('In library'),
      dl: document.body.innerText.includes('Download\n')}));
    if (!/From your library/.test(st.line || '')) probs.push('a mix in your library still says it comes from the internet: ' + st.line);
    if (!st.btn) probs.push('a mix in your library offers Download instead of "In library"');
    if (!streams.every(u => /[?&]t=We%20House%20Test/.test(u))) probs.push("the mix stream doesn't send the mix's title: " + streams[0]);
    await p.unroute('**/api/mixlib**'); await p.unroute('**/api/mixstream**'); await p.unroute('**/api/mixget**');
  }

  // 5. (4.4.0) a sound-only site's mix (Hearthis): no video offered (its "video" was the mp3 again: black)
  await p.route('**/api/mixstream**', r => r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib ? lib.id : 'x'}?can=mp3`}}));
  await p.evaluate(() => { videoOn = true; playList([{mix_url: 'https://hearthis.at/someone/a-mix/', title: 'Hearthis mix', artist: 'DJ', duration: 3600}], 0); openPlayer(); });
  await p.waitForTimeout(1500);
  const ht = await p.evaluate(() => ({row: !!document.querySelector('.vid-tg'), showing: vidShowing(pq[pi]), vsrc: vidEl.getAttribute('src') || ''}));
  if (ht.row || ht.showing || /mixvideo/.test(ht.vsrc)) probs.push('a Hearthis mix offers a video: ' + JSON.stringify(ht));
  await p.evaluate(() => { videoOn = false; }); await p.unroute('**/api/mixstream**');
  // 6. (4.4.0) a mix whose song finder run was deleted: the player stops asking about it (it kept getting "not found")
  let asks = 0;
  await p.route('**/api/chapters/find/**', r => { asks++; r.fulfill({status: 404, json: {error: 'unknown mix'}}); });
  await p.evaluate(s => { playList([{nd_id: s ? s.id : 'x', title: 'Deleted run', artist: 'DJ', duration: 3600, _find: 'deadbeef0000'}], 0); }, lib);
  await p.waitForTimeout(1500);
  await p.evaluate(() => { const c = chapCache[chapKey(pq[pi])]; if (c) c._at = Date.now() - 60000; for (let i = 0; i < 3; i++) chapFor(pq[pi]); });
  await p.waitForTimeout(1500);
  if (asks > 1) probs.push(`kept asking about a deleted song finder run (${asks} times)`);
  await p.unroute('**/api/chapters/find/**');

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
