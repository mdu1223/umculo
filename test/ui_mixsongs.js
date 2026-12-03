// v4.3.0: in a mix, the lock screen shows the song playing in it, next / previous jump between its songs, the sleep
// timer can stop at the end of the song in the mix, and a mix's card shows its download as it goes, then "Yours".
// Usage: node test/ui_mixsongs.js OUT BASE user pass   (after v27_player.py)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']}); const probs = [];
  const ctx = await b.newContext({ ...devices['iPhone 13'], colorScheme: 'dark' }); const p = await ctx.newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  const shot = async name => { await p.waitForTimeout(400); await p.screenshot({ path: `${out}/${name}.png` }); };
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  if (!lib) { console.log('UI MIXSONGS PROBLEMS\nno library song'); await b.close(); return; }

  // a "mix" (a library song, said to be an hour long) whose songs were found at 0, 2 and 4 s
  await p.route('**/api/chapters/**', r => r.fulfill({json: {state: 'done', progress: 100, message: '', find: 'f0000000000a', file: true, get: true, getting: 0,
    tracks: [{t: 0, artist: 'Artist A', title: 'First Song', owned: ''}, {t: 2, artist: 'Artist B', title: 'Second Song', owned: ''},
             {t: 4, artist: 'Artist C', title: 'Third Song', owned: ''}]}}));
  await p.evaluate(s => { playList([{nd_id: s.id, title: 'Test Mix 055', artist: 'Test Sounds', duration: 3600}], 0); $('#player').loop = true; }, lib);
  await p.waitForFunction(() => $('#player').readyState >= 2, null, {timeout: 15000});
  await p.waitForFunction(() => { const c = chapCache[chapKey(pq[pi])]; return c && c.tracks && c.tracks.length === 3; }, null, {timeout: 8000})
    .catch(() => probs.push("the mix's songs were not loaded while the player was closed (the lock screen needs them)"));
  const meta = () => p.evaluate(() => { const m = navigator.mediaSession.metadata; return m ? {title: m.title, artist: m.artist, album: m.album} : null; });

  // 1. the lock screen: the song playing in the mix, the mix as the album (paused, so the clock stays where it's put)
  await p.evaluate(() => { const a = $('#player'); a.loop = false; a.pause(); a.currentTime = 2.2; });
  await p.waitForTimeout(900);
  let m = await meta();
  if (!m || m.title !== 'Second Song' || m.artist !== 'Artist B' || m.album !== 'Test Mix 055') probs.push('lock screen not the song in the mix: ' + JSON.stringify(m));
  // 2. next / previous: songs in the mix
  await p.evaluate(() => mixJump(1)); await p.evaluate(() => $('#player').pause()); await p.waitForTimeout(400);
  let t = await p.evaluate(() => $('#player').currentTime);
  if (t < 3.9 || t > 5) probs.push(`next on the lock screen didn't jump to the next song in the mix (at ${t.toFixed(2)} s, want 4)`);
  m = await meta(); if (!m || m.title !== 'Third Song') probs.push('lock screen did not follow to the next song: ' + JSON.stringify(m));
  await p.evaluate(() => { $('#player').currentTime = 4.3; mixJump(-1); $('#player').pause(); }); await p.waitForTimeout(400);
  t = await p.evaluate(() => $('#player').currentTime);
  if (t < 1.9 || t > 3.2) probs.push(`previous at the start of a song didn't go to the previous song (at ${t.toFixed(2)} s, want 2)`);
  const n0 = await p.evaluate(() => pi);
  await p.evaluate(() => { $('#player').currentTime = 4.5; mixJump(1); }); await p.waitForTimeout(500);
  if (await p.evaluate(n0 => pi !== n0 && pq.length > 1, n0)) {} // past the last song: the next item (if any) — not checked here
  // a song that isn't a mix: next / previous as before (the queue)
  const two = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.filter(x => x.lib).slice(0, 2).map(x => ({...x, nd_id: x.id})));
  await p.evaluate(list => { $('#player').loop = false; playList(list, 0); }, two);
  await p.waitForTimeout(800);
  await p.evaluate(() => mixJump(1)); await p.waitForTimeout(800);
  if (await p.evaluate(() => pi) !== 1) probs.push('next on an ordinary song no longer goes to the next song in the queue');

  // 2b. (4.5.1) like the song playing in the mix, from the mini player and the "now in this mix" line
  const asked = [], likes = [];
  await p.route('**/api/liked?**', r => { const q = new URL(r.request().url()).searchParams; asked.push(q.get('t'));
    r.fulfill({json: q.get('t') === 'Third Song' ? {id: 'kthird00000', liked: true} : {id: '', liked: false}}); });
  await p.route('**/api/like', r => { const b = r.request().postDataJSON(); likes.push(b);
    r.fulfill({json: {ok: true, id: 'ksecond0000', value: b.value, getting: true}}); });
  await p.evaluate(s => { playList([{nd_id: s.id, title: 'Test Mix 055', artist: 'Test Sounds', duration: 3600}], 0); const a = $('#player'); a.loop = false; }, lib);
  await p.waitForFunction(() => $('#player').readyState >= 2 && chapCache[chapKey(pq[pi])]?.tracks?.length === 3, null, {timeout: 15000});
  await p.evaluate(() => { const a = $('#player'); a.pause(); a.currentTime = 2.2; });
  await p.waitForTimeout(900);
  const heart = () => p.evaluate(() => { const b = $('#mini-like'); return b ? {hidden: b.hidden, on: b.classList.contains('on'), title: b.title} : null; });
  let h = await heart();
  if (!h || h.hidden || !/Second Song/.test(h.title) || h.on) probs.push('the mini player has no heart for the song playing in the mix: ' + JSON.stringify(h));
  await p.click('#mini-like'); await p.waitForTimeout(500);
  h = await heart();
  if (!likes.length || likes[0].title !== 'Second Song' || likes[0].artist !== 'Artist B' || likes[0].value !== 1) probs.push('the heart did not like the song in the mix: ' + JSON.stringify(likes));
  if (!h.on) probs.push('the heart did not fill after liking');
  await p.evaluate(() => { $('#player').currentTime = 4.2; }); await p.waitForTimeout(900);
  h = await heart();
  if (!/Third Song/.test(h.title) || !h.on || !asked.includes('Third Song')) probs.push('the heart does not follow to the next song (already liked there): ' + JSON.stringify([h, asked]));
  await p.evaluate(() => openPlayer()); await p.waitForTimeout(800);
  const rowHeart = await p.evaluate(() => { const b = document.querySelector('.np-chap-row .mix-like'); return b ? {on: b.classList.contains('on'), drawn: b.innerHTML.length > 0} : null; });
  if (!rowHeart || !rowHeart.drawn || !rowHeart.on) probs.push('no (filled) heart on the player\'s "now in this mix" line: ' + JSON.stringify(rowHeart));
  await shot('mix-like');
  await p.evaluate(() => closeSheet());

  // 2c. (4.5.2) a mix started from its card (streamed, not "Download and play"): it has no song finder id of its own,
  // so the page asks which run it is; then it has its songs, and the heart, like any other mix
  const can = await p.evaluate(() => CAN);
  await p.route('**/api/mixget?**', r => r.fulfill({json: {active: false}}));
  await p.route('**/api/mixlib?**', r => r.fulfill({json: {nd_id: lib.id, file: true, can_delete: false,
    find: {id: 'f0000000000b', state: 'done', file: true, count: 3, page: 'https://www.youtube.com/watch?v=sssssssssss'}}}));
  await p.route('**/api/mixstream?**', r => r.continue({url: new URL(`/api/ndstream/${lib.id}?can=${can}`, base).href}));
  await p.evaluate(() => { playList([{mix_url: 'https://www.youtube.com/watch?v=sssssssssss', title: 'Stream Mix 066', artist: 'Test Sounds', duration: 3600, _find: '', _mix: 'yt:s1'}], 0);
    $('#player').loop = true; });
  await p.waitForFunction(() => $('#player').readyState >= 2, null, {timeout: 15000}).catch(() => probs.push('the streamed mix did not play'));
  await p.waitForFunction(() => pq[pi]._find === 'f0000000000b' && chapCache['ff0000000000b']?.tracks?.length === 3, null, {timeout: 8000})
    .catch(async () => probs.push('a mix started from its card never found its songs: ' + JSON.stringify(await p.evaluate(() => ({find: pq[pi]._find, keys: Object.keys(chapCache)})))));
  await p.evaluate(() => { const a = $('#player'); a.loop = false; a.pause(); a.currentTime = 2.2; });
  await p.waitForTimeout(900);
  h = await heart();
  if (!h || h.hidden || !/Second Song/.test(h.title)) probs.push('a mix started from its card has no heart on the mini player: ' + JSON.stringify(h));
  m = await meta(); if (!m || m.title !== 'Second Song') probs.push('a mix started from its card: the lock screen does not show the song in the mix: ' + JSON.stringify(m));
  await p.unroute('**/api/mixget?**'); await p.unroute('**/api/mixlib?**'); await p.unroute('**/api/mixstream?**');
  await p.unroute('**/api/liked?**'); await p.unroute('**/api/like');

  // 3. the sleep timer: at the end of the song playing in the mix
  await p.evaluate(s => { playList([{nd_id: s.id, title: 'Test Mix 055', artist: 'Test Sounds', duration: 3600}], 0); $('#player').loop = true; openPlayer(); }, lib);
  await p.waitForFunction(() => $('#player').readyState >= 2 && chapCache[chapKey(pq[pi])]?.tracks?.length === 3, null, {timeout: 15000});
  await p.evaluate(() => { const a = $('#player'); a.loop = false; a.pause(); a.currentTime = 2.3; sleepSheet(); }); await p.waitForTimeout(600);
  const opts = await p.evaluate(() => [...document.querySelectorAll('.menu button')].map(x => x.textContent));
  if (!opts.includes('End of this song in the mix') || !opts.includes('End of the mix')) probs.push('sleep timer has no "end of this song in the mix": ' + opts.join(', '));
  await shot('sleep-in-mix');
  // set (paused) at 2.3 s, in the second song (2-4 s): it stops as the third song starts at 4 s, fading over what's left
  await p.evaluate(() => setSleep('song'));
  const setTo = await p.evaluate(() => ({until: sleepSong && sleepSong.until, left: sleepLeft()}));
  if (setTo.until !== 4) probs.push('the sleep timer did not pick the end of the song playing in the mix: ' + JSON.stringify(setTo));
  if (!/after this song in the mix/.test(setTo.left || '')) probs.push('the sleep button does not say it stops after this song in the mix: ' + setTo.left);
  await p.evaluate(() => $('#player').play()); await p.waitForTimeout(300);
  if (await p.evaluate(() => $('#player').paused)) probs.push('the sleep timer stopped at once');
  await p.waitForFunction(() => $('#player').paused, null, {timeout: 9000}).catch(() => probs.push('did not stop when the song in the mix ended'));
  const tt = await p.evaluate(() => $('#player').currentTime);
  if (tt < 3.5 || tt > 4.6) probs.push(`stopped at ${tt.toFixed(2)} s, not as the next song in the mix starts (4 s)`);

  // 4. a mix's card: its download as it goes, then "Yours"
  let looks = 0;
  await p.route('**/api/mixget**', r => { looks++; r.fulfill({json: looks < 2 ? {active: true, progress: 60, done: false} : {active: true, progress: 100, done: true}}); });
  await p.evaluate(() => { closeSheet(); const d = document.createElement('div'); d.id = 'cardtest'; document.body.prepend(d);
    d.innerHTML = mixCard({id: 'yt:c1', url: 'https://www.youtube.com/watch?v=ccccccccccc', title: 'Card Mix', channel: 'Test', duration: 3600, thumb: '', source: 'YouTube', dl: {progress: 10, done: false}}); });
  const txt = () => p.evaluate(() => ($('#cardtest .mxc-src') || {}).textContent || '');
  if (!/10%/.test(await txt())) probs.push('a downloading mix card does not show its progress: ' + await txt());
  await p.waitForFunction(() => /60%/.test(($('#cardtest .mxc-src') || {}).textContent || ''), null, {timeout: 8000}).catch(async () => probs.push('the card\'s progress did not move: ' + await txt()));
  await shot('card-downloading');
  await p.waitForFunction(() => /Yours/.test(($('#cardtest .mxc-src') || {}).textContent || ''), null, {timeout: 8000}).catch(async () => probs.push('the card did not turn into "Yours" when done: ' + await txt()));
  if (!(await p.evaluate(() => MIXES['yt:c1'].have))) probs.push('the mix is not marked yours after its download');

  console.log(probs.length ? 'UI MIXSONGS PROBLEMS\n' + probs.join('\n') : 'UI MIXSONGS OK');
  await b.close();
})();
