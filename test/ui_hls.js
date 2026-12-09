// v4.6.0: Safari and iPhones get long mixes as HLS (/api/mixhls); everything else as before. Chromium stands in for an iPhone
// here (its user agent, and "HLS: maybe"); the real Safari test is on the test Mac (safari-test/umculo_e2e.py).
// Usage: node test/ui_hls.js OUT BASE user pass   (after v27_player.py)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']}); const probs = [];
  const login = async p => {
    await p.goto(base + '/'); await p.waitForTimeout(1200);
    if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  };
  // 1. an "iPhone": HLS for long mixes and long library songs; not for songs, nor for a mix saved offline
  const ctx = await b.newContext({ ...devices['iPhone 13'] });
  await ctx.addInitScript(() => { const orig = HTMLMediaElement.prototype.canPlayType;
    HTMLMediaElement.prototype.canPlayType = function (t) { return /mpegurl/i.test(t) ? 'maybe' : orig.call(this, t); }; });
  const p = await ctx.newPage(); p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await login(p);
  if (!(await p.evaluate(() => HLS))) probs.push('an iPhone is not recognised as an HLS browser');
  const src = await p.evaluate(() => ({
    libLong: srcFor({nd_id: 'abc', title: 'A Mix', duration: 3600}),
    libShort: srcFor({nd_id: 'abc', title: 'A Song', duration: 200}),
    mix: srcFor({mix_url: 'https://www.youtube.com/watch?v=zzzzzzzzzzz', title: 'Web Mix', duration: 3600, _dl: true}),
    song: srcFor({deezer_id: '123', title: 'Internet Song', duration: 3600}),
    file: fileSrc({nd_id: 'abc', title: 'A Mix', duration: 3600}),
  }));
  if (!src.libLong.startsWith('/api/mixhls?nd=abc&can=')) probs.push('a long library mix is not played as HLS: ' + src.libLong);
  if (!src.libShort.startsWith('/api/ndstream/abc')) probs.push('a short song should stay a file: ' + src.libShort);
  if (!/^\/api\/mixhls\?u=https%3A%2F%2Fwww\.youtube\.com.*&dl=1/.test(src.mix)) probs.push('a mix from the site (downloading) is not asked as HLS with dl=1: ' + src.mix);
  if (!src.song.startsWith('/api/stream/123')) probs.push('an internet song should stay a file: ' + src.song);
  if (!src.file.startsWith('/api/ndstream/abc')) probs.push('fileSrc (offline saving) must be the file itself: ' + src.file);
  // (4.6.2, nightly #10) only the item's own length counts: #player may still hold the long mix before it
  const prev = await p.evaluate(() => { const pl = $('#player'); Object.defineProperty(pl, 'duration', {configurable: true, get: () => 3600});
    const r = {noLen: srcFor({nd_id: 'abc', title: 'No length'}), webNoLen: srcFor({mix_url: 'https://hearthis.at/dj/set/', title: 'Set'})};
    delete pl.duration; return r; });
  if (!prev.noLen.startsWith('/api/ndstream/abc')) probs.push('a song with no length of its own got HLS from the long mix before it: ' + prev.noLen);
  if (!prev.webNoLen.startsWith('/api/mixhls?u=')) probs.push('a mix from the internet with no length should still ask for HLS: ' + prev.webNoLen);
  await p.evaluate(() => { const st = offStore(); st.songs[qid({nd_id: 'abc'})] = {nd_id: 'abc', path: '/api/ndstream/abc'}; store.set('umc_off', st); });
  const saved = await p.evaluate(() => srcFor({nd_id: 'abc', title: 'A Mix', duration: 3600}));
  if (!saved.startsWith('/api/ndstream/abc')) probs.push('a mix saved for offline must play from the saved file: ' + saved);
  await p.evaluate(() => { store.set('umc_off', {songs: {}, lists: {}}); });
  // playing a long library song really asks for the playlist (Chromium can't play HLS: answered with the file)
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  const asked = [];
  await p.route('**/api/mixhls**', r => { asked.push(r.request().url()); r.fulfill({status: 302, headers: {Location: '/api/ndstream/' + lib.id + '?can=' + 'mp3'}}); });
  await p.evaluate(s => { playList([{nd_id: s.id, title: 'Long One', artist: 'T', duration: 3600}], 0); }, lib);
  await p.waitForTimeout(2500);
  if (!asked.length || !asked[0].includes('nd=' + lib.id)) probs.push('playing a long library song did not ask for /api/mixhls: ' + JSON.stringify(asked));
  await p.evaluate(() => $('#player').pause());
  await ctx.close();
  // 2. desktop Chrome: no HLS, files as before
  const c2 = await b.newContext(); const p2 = await c2.newPage(); p2.on('pageerror', e => probs.push('PAGE ERROR (desktop) ' + e.message));
  await login(p2);
  const d = await p2.evaluate(() => ({hls: HLS, src: srcFor({nd_id: 'abc', title: 'A Mix', duration: 3600})}));
  if (d.hls || !d.src.startsWith('/api/ndstream/abc')) probs.push('desktop Chrome must keep the file: ' + JSON.stringify(d));
  console.log(probs.length ? 'UI HLS PROBLEMS\n' + probs.join('\n') : 'UI HLS OK');
  await b.close();
})();
