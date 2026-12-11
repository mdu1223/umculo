// v4.7.0: data saver, share a moment (and the link that plays it), car mode, mixes kept on this phone by themselves.
// Usage: node test/ui_features.js OUT BASE user pass   (after v27_player.py)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']}); const probs = [];
  const ctx = await b.newContext({ ...devices['iPhone 13'], serviceWorkers: 'allow' }); const p = await ctx.newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  if (!lib) { console.log('UI FEATURES PROBLEMS\nno library song'); await b.close(); return; }

  // 1. data saver: songs capped at 160 kbps, videos off, nothing loaded ahead; the stream answers with the cap
  await p.evaluate(() => { videoOn = true; store.set('umc_video', true); setSaver(true); });
  const sv = await p.evaluate(s => ({src: fileSrc({nd_id: s.id, title: 'x'}), video: videoOn, songVid: songVid()}), lib);
  if (!/[?&]max=160\b/.test(sv.src)) probs.push('data saver: the song address has no 160 kbps cap: ' + sv.src);
  if (sv.video || sv.songVid) probs.push('data saver: videos are still on ' + JSON.stringify(sv));
  const st = await p.evaluate(async s => { const r = await fetch(fileSrc({nd_id: s.id}), {headers: {Range: 'bytes=0-1'}}); return r.status; }, lib);
  if (![200, 206].includes(st)) probs.push('data saver: the capped stream did not answer ' + st);
  await p.evaluate(() => setSaver(false));
  const off = await p.evaluate(s => fileSrc({nd_id: s.id}), lib);
  if (/max=/.test(off)) probs.push('data saver off: the address still has a cap');

  // 2. share a moment: the text has the song playing in the mix, the time, and a link that plays it there
  await p.evaluate(s => { window.__shared = null; navigator.share = d => { window.__shared = d; return Promise.resolve(); };
    playList([{nd_id: s.id, title: 'Sunday Session 12', artist: 'DJ Test', duration: 3600}], 0); }, lib);
  await p.waitForTimeout(1500);
  await p.evaluate(() => { window.__loadChap = loadChap; loadChap = () => {};   // (the real list from the server would replace the sample)
    Object.defineProperty($('#player'), 'currentTime', {configurable: true, get: () => 125, set: () => {}});
    const it = pq[pi]; chapCache[chapKey(it)] = {state: 'done', tracks: [{t: 0, artist: 'Heard Artist', title: 'Heard Song'}], _at: Date.now()};
    shareMoment(); });                                   // in the same step: nothing can replace the sample in between
  await p.waitForTimeout(300);
  const sh = await p.evaluate(() => { delete $('#player').currentTime; loadChap = window.__loadChap; return window.__shared; });
  if (!sh) probs.push('share: nothing was shared');
  else {
    if (!/Heard Artist – Heard Song, in Sunday Session 12 at 2:05/.test(sh.text)) probs.push('share: the text lacks the song in the mix and the time: ' + sh.text);
    const m = sh.text.match(/On Umculo: (\S+)/); const link = m && new URL(m[1]);
    if (!link || link.searchParams.get('play') !== 'nd:' + lib.id || link.searchParams.get('t') !== '125') probs.push('share: the link does not play this mix at 2:05: ' + (m && m[1]));
    // the link plays it, from there
    else {
      const p2 = await ctx.newPage(); p2.on('pageerror', e => probs.push('PAGE ERROR (link) ' + e.message));
      await p2.goto(base + '/' + link.search); await p2.waitForTimeout(3500);
      const r = await p2.evaluate(() => ({it: pq[pi] && {nd: pq[pi].nd_id, title: pq[pi].title}, url: location.search, seek: $('#player')._seekTo ?? $('#player').currentTime}));
      if (!r.it || r.it.nd !== lib.id || r.it.title !== 'Sunday Session 12') probs.push('the shared link did not play the mix: ' + JSON.stringify(r));
      const dur = await p2.evaluate(() => $('#player').duration || 0);           // (the test's song is a few seconds long)
      if (!(r.seek >= Math.min(124, dur - 0.5))) probs.push('the shared link did not start at 2:05: ' + JSON.stringify(r));
      if (r.url) probs.push('the link stays in the address bar after playing: ' + r.url);
      await p2.close();
    }
  }

  // 3. car mode: big buttons, the screen kept awake, next moves on, close
  await p.evaluate(s => { window.__wake = 0; Object.defineProperty(navigator, 'wakeLock', {configurable: true, value: {request: () => { window.__wake++; return Promise.resolve({release() {}}); }}});
    playList([{nd_id: s.id, title: 'First', artist: 'A', duration: 200}, {nd_id: s.id, title: 'Second', artist: 'B', duration: 200}], 0); }, lib);
  await p.waitForTimeout(1200);
  await p.evaluate(() => carMode()); await p.waitForTimeout(600);
  const car = await p.evaluate(() => { const c = $('#car'); const r = c && c.getBoundingClientRect(); const pp = c && c.querySelector('.car-pp').getBoundingClientRect();
    return c && {shown: !c.hidden, full: r.width >= innerWidth - 1 && r.height >= innerHeight - 1, title: c.querySelector('.car-t').innerText, pp: Math.round(pp.width), wake: window.__wake}; });
  await p.screenshot({path: `${out}/car-mode.png`});
  if (!car || !car.shown || !car.full) probs.push('car mode: not a full-screen view ' + JSON.stringify(car));
  else {
    if (car.title !== 'First') probs.push('car mode: the title is not the song playing: ' + car.title);
    if (car.pp < 120) probs.push(`car mode: the play button is small (${car.pp} px)`);
    if (!car.wake) probs.push('car mode: the screen is not kept awake');
    const before = await p.evaluate(() => pi);
    await p.click('#car button[aria-label="Next"]'); await p.waitForTimeout(800);
    const after = await p.evaluate(() => ({pi, titles: pq.map(x => x.title), shown: $('#car .car-t').innerText}));
    if (!(after.pi === before + 1 && after.shown === after.titles[after.pi])) probs.push('car mode: Next did not move on ' + JSON.stringify({before, ...after}));
    await p.click('#car .car-x'); await p.waitForTimeout(300);
    if (!(await p.evaluate(() => $('#car').hidden))) probs.push('car mode: it does not close');
  }
  await p.evaluate(() => $('#player').pause());

  // 4. the newest mixes kept on this phone, by themselves; an older auto-kept one makes way; not on data saver
  let newest = [{nd_id: lib.id, title: 'Newest Mix', artist: 'DJ Test', duration: 3600, cover: ''}];
  await p.route('**/api/mixlib/newest**', r => r.fulfill({json: {mixes: newest}}));
  await p.evaluate(() => store.set('umc_off', {songs: {}, lists: {}}));
  await p.evaluate(() => setKeepMixes(1));
  await p.waitForFunction(() => !offBusy && offStore().lists['mix-' + (window.__lib || '')] !== undefined || Object.keys(offStore().lists).length > 0, null, {timeout: 20000}).catch(() => {});
  let kept = await p.evaluate(() => Object.entries(offStore().lists).map(([k, l]) => [k, !!l.auto]));
  if (!(kept.length === 1 && kept[0][0] === 'mix-' + lib.id && kept[0][1])) probs.push('keep newest: the newest mix is not kept on the phone: ' + JSON.stringify(kept));
  newest = [{nd_id: 'gone0000', title: 'Other', artist: 'X', duration: 3600, cover: ''}];
  await p.evaluate(() => keepNewest()); await p.waitForTimeout(3000);
  kept = await p.evaluate(() => Object.keys(offStore().lists));
  if (kept.includes('mix-' + lib.id)) probs.push('keep newest: an older auto-kept mix did not make way: ' + JSON.stringify(kept));
  // a save that failed (no connection) isn't shown as kept, and the next round saves it
  await p.evaluate(() => store.set('umc_off', {songs: {}, lists: {}}));
  newest = [{nd_id: lib.id, title: 'Newest Mix', artist: 'DJ Test', duration: 3600, cover: ''}];
  await ctx.route('**/api/ndstream/**', r => r.abort());
  await p.evaluate(() => keepNewest()); await p.waitForFunction(() => !offBusy, null, {timeout: 20000}).catch(() => {}); await p.waitForTimeout(500);
  kept = await p.evaluate(() => Object.keys(offStore().lists));
  if (kept.length) probs.push('keep newest: a failed save is shown as kept on the phone: ' + JSON.stringify(kept));
  await ctx.unroute('**/api/ndstream/**');
  await p.evaluate(() => keepNewest()); await p.waitForFunction(() => !offBusy && Object.keys(offStore().lists).length > 0, null, {timeout: 20000}).catch(() => {});
  kept = await p.evaluate(() => Object.values(offStore().lists).map(l => l.ids.length));
  if (!(kept.length === 1 && kept[0] === 1)) probs.push('keep newest: a failed save was not tried again: ' + JSON.stringify(kept));
  await p.evaluate(() => { store.set('umc_off', {songs: {}, lists: {}}); setSaver(true); });
  newest = [{nd_id: lib.id, title: 'Newest Mix', artist: 'DJ Test', duration: 3600, cover: ''}];
  await p.evaluate(() => keepNewest()); await p.waitForTimeout(2000);
  if (Object.keys(await p.evaluate(() => offStore().lists)).length) probs.push('keep newest: it saved mixes on data saver');
  await p.evaluate(() => { setSaver(false); setKeepMixes(0); });

  // 5. the account page has "This phone"; the player's More has the new entries
  await p.evaluate(() => openAccount()); await p.waitForTimeout(1500);
  const acct = await p.evaluate(() => $('#panel').innerText);
  if (/No sign-in yet/.test(acct)) { /* a test server without accounts: the account page asks for one first */ }
  else if (!/Data saver/.test(acct) || !/Keep my newest mixes on this phone/.test(acct)) probs.push('the account page lacks This phone (data saver, newest mixes)');
  await p.evaluate(() => closeSheet());
  await p.evaluate(s => playList([{nd_id: s.id, title: 'Long Mix', artist: 'DJ', duration: 3600}], 0), lib); await p.waitForTimeout(800);
  await p.evaluate(() => { openPlayer(); moreSheet(); }); await p.waitForTimeout(800);
  const more = await p.evaluate(() => $('#panel').innerText);
  for (const w of ['Share this moment in the mix', 'Car mode', 'Save this mix to this phone', 'Data saver'])
    if (!more.includes(w)) probs.push(`the player's More lacks "${w}"`);
  await p.evaluate(() => $('#player').pause());
  // 6. (4.7.1) a mix streamed from the site, downloaded later some other way (its window, another phone), or a queue restored:
  // the player asks again and stops saying "Streaming from the internet" / offering Download
  let state = 'stream';
  await p.route('**/api/mixget?**', r => r.fulfill({json: state === 'stream' ? {active: false} : {active: true, done: true, have: 9, total: 9, error: '', video_ready: true, progress: 100}}));
  await p.route('**/api/mixlib?**', r => r.fulfill({json: state === 'stream' ? {nd_id: '', file: false, find: null}
    : {nd_id: lib.id, file: true, find: {id: 'f0000001', state: 'listening', file: true, title: 'Streamed Mix'}}}));
  await p.route('**/api/chapters/find/f0000001**', r => r.fulfill({json: {state: 'listening', message: 'Listening', progress: 40, file: true,
    tracks: [{t: 0, artist: 'Heard Artist', title: 'Heard Song'}, {t: 1800, artist: 'Later Artist', title: 'Later Song'}]}}));
  await p.route(/\/api\/mix(stream|hls)\?/, r => r.fulfill({status: 302, headers: {Location: '/api/ndstream/' + lib.id + '?can=mp3'}}));
  await p.evaluate(() => playList([{mix_url: 'https://www.youtube.com/watch?v=abcdefghijk', title: 'Streamed Mix', artist: 'DJ', duration: 3600}], 0));
  await p.waitForTimeout(2500);
  await p.evaluate(() => { openPlayer(); $('#player').play(); }); await p.waitForTimeout(1500);
  const before = await p.evaluate(() => $('#np') ? $('#np').innerText : '');
  if (!/Streaming from the internet|Getting it from the internet/.test(before)) probs.push('a streamed mix should say so first: ' + before.slice(0, 200));
  state = 'downloaded';
  await p.evaluate(() => { pq[pi]._known = 0; });         // as if 30 s had passed
  const after = await p.waitForFunction(() => { const t = $('#np') ? $('#np').innerText : ''; return /Downloaded|From your library|In library/.test(t) && !/Streaming from the internet/.test(t); }, null, {timeout: 8000}).then(() => true, () => false);
  if (!after) probs.push('a streamed mix downloaded later still says "Streaming from the internet": ' + (await p.evaluate(() => $('#np') ? $('#np').innerText : '')).slice(0, 300).replace(/\n/g, ' | '));
  const songs = await p.waitForFunction(() => /Heard Song/.test($('#np') ? $('#np').innerText : ''), null, {timeout: 8000}).then(() => true, () => false);
  if (!songs) probs.push("the song finder's songs don't show for a mix that was streamed first (the finder started later) "
    + JSON.stringify(await p.evaluate(() => ({find: pq[pi]._find, dl: pq[pi]._dl, inLib: pq[pi]._inLib, cache: Object.keys(chapCache), c: chapCache['f' + pq[pi]._find], view: npView}))));
  await p.evaluate(() => $('#player').pause());
  // 7. (4.7.2) after a call the iPhone app calls umcResume(): a pause the browser made resumes, one you made doesn't
  await p.evaluate(s => playList([{nd_id: s.id, title: 'Call Test', artist: 'A', duration: 200}], 0), lib);
  await p.waitForFunction(() => !$('#player').paused && $('#player').currentTime > 0.2, null, {timeout: 10000}).catch(() => {});
  const call = await p.evaluate(async () => { const a = $('#player'); a.pause();                 // as iOS pauses it for a call
    await new Promise(r => setTimeout(r, 300)); const r1 = umcResume('test'); await new Promise(r => setTimeout(r, 800));
    const playing1 = !a.paused;
    togglePlayHere(); await new Promise(r => setTimeout(r, 300));                                // you pause it
    const r2 = umcResume('test'); await new Promise(r => setTimeout(r, 500));
    return {r1, playing1, r2, playing2: !a.paused}; });
  if (!call.r1 || !call.playing1) probs.push('after a call the app could not resume a pause the browser made ' + JSON.stringify(call));
  if (call.r2 || call.playing2) probs.push('the app resumed a pause you made ' + JSON.stringify(call));
  await p.evaluate(() => $('#player').pause());
  console.log(probs.length ? 'UI FEATURES PROBLEMS\n' + probs.join('\n') : 'UI FEATURES OK');
  await b.close();
})();
