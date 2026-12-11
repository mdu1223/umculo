// v4.6.2: findings from the iPhone test (simulator, iOS 16.2 Safari): tabs and buttons can't be text-selected (a tap on
// "For You" selected its label and didn't open the page), the mix of the day's "why" line and the "Your listening" card
// are readable, and a Home tile whose first album has no picture shows the mix's next one.
// Usage: node test/ui_iphone.js OUT BASE user pass   (after v27_player.py)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch(); const probs = [];
  const ctx = await b.newContext({ ...devices['iPhone 13'], colorScheme: 'light', serviceWorkers: 'block' }); const p = await ctx.newPage();   // (no service worker: its covers come from the routes below)
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }

  // 1. tabs, chips and buttons: no text selection, no long-press callout
  const sel = await p.evaluate(() => ['#tab-foryou', '#tab-mixes', 'button'].map(q => { const e = document.querySelector(q); if (!e) return q + ': missing';
    const c = getComputedStyle(e); return (c.webkitUserSelect || c.userSelect) + '/' + (c.webkitTouchCallout || 'none'); }));
  if (sel.some(x => !/^none\//.test(x))) probs.push('tabs or buttons can still be text-selected: ' + sel.join(', '));
  const inp = await p.evaluate(() => { const c = getComputedStyle(document.querySelector('#q')); return c.webkitUserSelect || c.userSelect; });
  if (inp === 'none') probs.push('the search box must stay selectable');

  // 2. the "why" line on the mix of the day: white on a dark pill, not orange on the picture
  const why = await p.evaluate(() => { const d = document.createElement('div'); d.className = 'mx-hero'; d.innerHTML = '<div class="mx-hero-in"><div class="mx-hero-why">From Mix - a long reason for this mix that goes on and on and on</div></div>';
    document.body.appendChild(d); const c = getComputedStyle(d.querySelector('.mx-hero-why')); const r = {color: c.color, bg: c.backgroundColor, ws: c.whiteSpace}; d.remove(); return r; });
  if (why.color !== 'rgb(255, 255, 255)' || !/rgba\(0, 0, 0, 0\.[4-9]/.test(why.bg) || why.ws !== 'nowrap') probs.push('the hero why line is not white on a dark pill, one line: ' + JSON.stringify(why));

  // 3. "Your listening": both lines white on the purple card
  const wrap = await p.evaluate(() => { const d = document.createElement('button'); d.className = 'wrap-card';
    d.innerHTML = '<div class="meta"><div class="t">Your listening</div><div class="s">Your top songs</div></div>'; document.body.appendChild(d);
    const r = [getComputedStyle(d.querySelector('.t')).color, getComputedStyle(d.querySelector('.s')).color]; d.remove(); return r; });
  if (wrap.some(c => c !== 'rgb(255, 255, 255)')) probs.push('the Your listening card has text that is not white: ' + wrap.join(', '));

  // 4. a Home tile whose first cover has no picture tries the mix's next cover
  await p.route('**/api/ndcover/nopic**', r => r.fulfill({status: 404, body: ''}));
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=', 'base64');
  await p.route('**/api/ndcover/haspic**', r => r.fulfill({status: 200, contentType: 'image/png', body: png}));
  const tile = await p.evaluate(async () => {
    const h = quickPicks([{id: 'fresh', name: 'Fresh in', cover: 'nopic1', covers: ['nopic1', 'nopic2', 'haspic3', 'haspic4']},
      {id: 'liked', name: 'Liked songs', cover: 'haspic5', covers: ['haspic5']}, {id: 'repeat', name: 'On repeat', cover: 'haspic6', covers: []}],
      [{id: 'a1', name: 'Album', cover: 'haspic7', artist: 'X'}]);
    const box = document.createElement('div'); box.innerHTML = h; document.body.prepend(box);
    await new Promise(r => setTimeout(r, 2500));
    const img = box.querySelector('.qk .qk-art img'); const r = img ? {src: img.getAttribute('src'), ok: img.complete && img.naturalWidth > 0} : null; box.remove(); return r; });
  if (!tile || !/haspic3/.test(tile.src) || !tile.ok) probs.push('a tile whose first covers have no picture did not show the next one: ' + JSON.stringify(tile));

  // 5. the player in Safari's visible height (390 x 664 with its bars): the controls are on screen, a long title is two lines
  await p.setViewportSize({width: 390, height: 664});
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  if (!lib) probs.push('no library song for the player check');
  else {
    await p.evaluate(s => playList([{nd_id: s.id, title: 'A Very Long Mix Title That Goes On For Four Lines On A Phone Live From Somewhere Far Away', artist: 'Test', duration: 200}], 0), lib);
    await p.waitForTimeout(1500); await p.evaluate(() => openPlayer()); await p.waitForTimeout(1500);
    const pos = await p.evaluate(() => { const b = [...document.querySelectorAll('button')].find(x => /^(Pause|Play)$/.test(x.getAttribute('aria-label') || '') && x.offsetParent && x.closest('.np'));
      const t = document.querySelector('.np-meta .t'); return b ? {bottom: Math.round(b.getBoundingClientRect().bottom), h: innerHeight, lines: Math.round(t.getBoundingClientRect().height / parseFloat(getComputedStyle(t).lineHeight))} : null; });
    if (!pos) probs.push('no play/pause button in the player');
    else {
      if (pos.bottom > pos.h) probs.push(`the player's play/pause is below the visible screen (${pos.bottom} > ${pos.h})`);
      if (pos.lines > 2) probs.push(`a long title takes ${pos.lines} lines in the player (2 at most)`);
    }
  }
  // 6. search: your song with every word typed beats the catalogue's first hit ("Aquatone Truth" found "Fractured Truth")
  const top = await p.evaluate(() => { const keep = [sQ, sLib, sCat];
    sQ = 'Aquatone Truth'; sLib = {songs: [{id: 'x1', title: 'Aquatone Deep House / Afro House DJ Set live from Truth Johannesburg', artist: 'Stay True Sounds'}], artists: [], albums: []};
    sCat = {catalog: [{title: 'Fractured Truth', artist: 'dariusofwest'}]};
    const a = topResult(); sQ = 'Truth'; const b = topResult(); [sQ, sLib, sCat] = keep; return [a, b]; });
  if (!(top[0] && top[0].lib && top[0].kind === 'song')) probs.push('search: your mix with both words typed is not the top result: ' + JSON.stringify(top[0]));
  if (!(top[1] && !top[1].lib)) probs.push('search: one word that only the catalogue song starts with should still be the catalogue: ' + JSON.stringify(top[1]));
  // 7. an album's long song title keeps to two lines; an address wraps after a dot or slash, not mid-word
  const misc = await p.evaluate(() => { const d = document.createElement('div'); d.style.width = '390px';
    d.innerHTML = `<div class="trk rowline"><span class="tno">1</span><div class="meta"><b>Aquatone Deep House / Afro House DJ Set live from Truth Johannesburg South Africa</b><div class="muted">55:15</div></div><span class="q low">M4A 128</span></div>
      <div class="set-row"><span>Server, anywhere</span><b class="sel">${urlBreaks('https://music.sun-solutions.org')}</b></div>`;
    document.body.appendChild(d); const b = d.querySelector('.meta>b'); const lines = Math.round(b.getBoundingClientRect().height / parseFloat(getComputedStyle(b).lineHeight));
    const sel = d.querySelector('.sel'); const r = {lines, wbr: sel.querySelectorAll('wbr').length}; d.remove(); return r; });
  if (misc.lines > 2) probs.push(`an album song title takes ${misc.lines} lines (2 at most)`);
  if (misc.wbr < 3) probs.push('the server address has no break points after its dots and slashes');
  // 8. (4.6.3) Safari can mark a song ended without an "ended" event (it replayed its last moment for ever): the player
  // moves on by itself. Held back here (Chromium does send it). And an iPhone keeps one player: no swap to the spare.
  if (lib) {
    await p.evaluate(() => { window.__noEnd = e => e.stopPropagation(); window.addEventListener('ended', __noEnd, true); });
    await p.evaluate(s => playList([{nd_id: s.id, title: 'First', artist: 'A', duration: 200}, {nd_id: s.id, title: 'Second', artist: 'B', duration: 200}], 0), lib);
    await p.waitForFunction(() => $('#player').readyState >= 1 && $('#player').duration > 3, null, {timeout: 15000}).catch(() => {});
    await p.evaluate(() => { const a = $('#player'); a.play(); a.currentTime = a.duration - 1; });
    const moved = await p.waitForFunction(() => pq[pi] && pq[pi].title === 'Second', null, {timeout: 9000}).then(() => true, () => false);
    if (!moved) probs.push('a song that ended without an "ended" event did not move on to the next: ' + await p.evaluate(() => pq[pi].title + ' at ' + $('#player').currentTime));
    else if (!(await p.evaluate(() => PLOG_RECENT.some(x => / no end event .*"First"/.test(x))))) probs.push('the missing end event is not noted for a report');
    const spare = await p.evaluate(() => [isIOS, $('#player2').getAttribute('src') || '']);
    if (spare[0] && spare[1]) probs.push('an iPhone preloaded the next song in a second player (iOS won\'t let that one play): ' + spare[1]);
    await p.evaluate(() => { window.removeEventListener('ended', __noEnd, true); $('#player').pause(); });
  }
  // 9. (4.7.3) the bottom bar's heart for a liked song: an orange heart, not an orange disc that hides it
  const heart = await p.evaluate(() => { const b = $('#mini-like'); b.hidden = false; b.classList.add('on'); b.innerHTML = HEART(true);
    const c = getComputedStyle(b); const r = {bg: c.backgroundColor, color: c.color}; b.classList.remove('on'); return r; });
  if (!/rgba\(0, 0, 0, 0\)|transparent/.test(heart.bg) || heart.bg === heart.color) probs.push('a liked song\'s heart in the bottom bar sits on an orange disc: ' + JSON.stringify(heart));
  // 10. (4.7.4) the lock screen's song is checked on every tick: an earlier song's name left there (the app showed Lil Wayne
  // over a mix, 11 Dec) is put right, not kept until the mix's next song
  const lockS = await p.evaluate(() => { const it = {nd_id: 'locktest', title: 'A Mix', artist: 'A DJ', duration: 3600};
    chapCache.locktest = {tracks: [{t: 0, title: 'Song One', artist: 'Singer'}, {t: 99999, title: 'Song Two', artist: 'Other'}]};
    lockTick(it); const first = navigator.mediaSession.metadata?.title;
    navigator.mediaSession.metadata = new MediaMetadata({title: 'Nightmares Of The Bottom', artist: 'Lil Wayne'});
    lockTick(it); const r = [first, navigator.mediaSession.metadata?.title, navigator.mediaSession.metadata?.album]; delete chapCache.locktest; return r; });
  if (lockS[0] !== 'Song One' || lockS[1] !== 'Song One' || lockS[2] !== 'A Mix') probs.push('the lock screen keeps an earlier song\'s name over the mix: ' + JSON.stringify(lockS));
  // 10b. (4.7.4) a mix picked up where it was (the app reopened) loads its songs for the lock screen without the player open
  const lockL = await p.evaluate(() => { const it = {nd_id: 'locktest2', title: 'A Mix', artist: 'A DJ', duration: 3600}; delete chapCache.locktest2;
    lockTick(it); const r = !!chapCache.locktest2; delete chapCache.locktest2; return r; });
  if (!lockL) probs.push('a mix picked up where it was never loads its songs for the lock screen (only the mix\'s name shows)');
  // 11. (4.7.4) a menu over the page: the page behind doesn't scroll, the menu keeps its swipes
  const scr = await p.evaluate(async () => { openSheet('<div style="height:3000px">long menu</div>'); await new Promise(r => setTimeout(r, 300));
    const open = [getComputedStyle(document.documentElement).overflowY, getComputedStyle($('#panel')).overscrollBehaviorY];
    closeSheet(); await new Promise(r => setTimeout(r, 300)); return [...open, getComputedStyle(document.documentElement).overflowY]; });
  if (scr[0] !== 'hidden' || scr[1] !== 'contain' || scr[2] === 'hidden') probs.push('with a menu open the page behind can still scroll (or stays locked after): ' + JSON.stringify(scr));
  // 12. (4.7.6) "keep cooking" doesn't ask after a library mix (no style: refused at every tick, 187 times in a few minutes),
  // and a song that gave nothing isn't asked again at once
  const cook = await p.evaluate(async () => { const keep = [pq, pi, keepCook]; let asks = 0; const of = window.fetch;
    window.fetch = (u, ...a) => { if (String(u).includes('/api/cook/')) asks++; return of(u, ...a); };
    try {
      keepCook = 'local'; pq = [{nd_id: 'mixlong1', title: 'A Mix', artist: 'DJ', duration: 3600}]; pi = 0;
      await cookMore(); await cookMore(); const afterMix = asks;
      pq = [{nd_id: 'nosuchsong1', title: 'A Song', artist: 'X', duration: 200}]; pi = 0;
      await cookMore(); const first = asks - afterMix; await cookMore(); const second = asks - afterMix - first;
      return {afterMix, first, second};
    } finally { window.fetch = of; [pq, pi, keepCook] = keep; } });
  if (cook.afterMix !== 0) probs.push('keep cooking asks the server after a library mix: ' + JSON.stringify(cook));
  if (!(cook.first > 0 && cook.second === 0)) probs.push('a song that gave nothing to cook is asked again at once: ' + JSON.stringify(cook));
  await p.screenshot({path: `${out}/iphone-fixes.png`});
  console.log(probs.length ? 'UI IPHONE PROBLEMS\n' + probs.join('\n') : 'UI IPHONE OK');
  await b.close();
})();
