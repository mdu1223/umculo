// v4.7.5: the iPhone app's lock-screen bridge. The app plays through its own player and gets the page's lock-screen details
// (navigator.mediaSession) through webkit.messageHandlers.player. Its hook sat on the MediaSession object, which WebKit
// swaps for a fresh one when it tidies memory: the lock screen then kept its first song however the mix moved (11 Dec).
// The page hooks MediaSession's prototype itself. Checked with a pretend app bridge, with and without the app's script.
// Usage: node test/ui_appbridge.js OUT BASE user pass
const { chromium, devices } = require('playwright');
const path = require('path');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch(); const probs = [];
  for (const withShim of [false, true]) {
    const ctx = await b.newContext({...devices['iPhone 13'], serviceWorkers: 'block'});
    await ctx.addInitScript(`window.__posts = []; window.webkit = {messageHandlers: {player: {postMessage: m => window.__posts.push(JSON.parse(JSON.stringify(m)))}}};` +
      (withShim ? '' : 'window.__umcNative = true;'));
    if (withShim) await ctx.addInitScript({path: path.join(__dirname, '..', 'ios', 'Umculo', 'native-player.js')});
    const p = await ctx.newPage(); p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
    await p.goto(base + '/'); await p.waitForTimeout(1200);
    if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
    const r = await p.evaluate(() => {
      // what WebKit's swap leaves: a MediaSession with nothing of its own on it
      for (const k of ['metadata', 'setActionHandler', 'setPositionState']) try { delete navigator.mediaSession[k]; } catch (e) {}
      const it = {nd_id: 'bridge1', title: 'A Mix', artist: 'A DJ', duration: 3600};
      chapCache.bridge1 = {tracks: [{t: 0, title: 'Song One', artist: 'Singer'}, {t: 600, title: 'Song Two', artist: 'Other'}]};
      __posts.length = 0; lockTick(it);
      const pl = $('#player');
      Object.defineProperty(pl, 'currentTime', {configurable: true, get: () => 700});     // moved on to the mix's second song
      lockTick(it); delete pl.currentTime;
      let jumped = 0; navigator.mediaSession.setActionHandler('nexttrack', () => { jumped++; });
      if (window.__umcAction) __umcAction('nexttrack');
      delete chapCache.bridge1;
      return {metas: __posts.filter(m => m.cmd === 'meta').map(m => m.title), actions: __posts.filter(m => m.cmd === 'actions').length, jumped};
    });
    const tag = withShim ? "with the app's script" : 'page only';
    if (r.metas.join('|') !== 'Song One|Song Two') probs.push(`${tag}: the app's lock screen didn't get the mix's songs as it moved: ${JSON.stringify(r.metas)}`);
    if (!r.actions || r.jumped !== 1) probs.push(`${tag}: the lock screen's next button doesn't reach the page: ${JSON.stringify(r)}`);
    await ctx.close();
  }
  // (4.8.0) app 0.3 keeps saved songs itself: "Save to phone" hands each file to the app (no download into the browser's
  // cache, which an app's web view can't play from), removing drops them, and the page is handed over for offline starts
  {
    const ctx = await b.newContext({...devices['iPhone 13'], serviceWorkers: 'block'});
    await ctx.addInitScript(`window.__posts = []; window.__off = []; window.webkit = {messageHandlers: {
      player: {postMessage: m => window.__posts.push(JSON.parse(JSON.stringify(m)))},
      offline: {postMessage: m => { window.__off.push(JSON.parse(JSON.stringify(m))); setTimeout(() => window.__umcOffReply && __umcOffReply(m.id, true, 1000), 10); }}}};`);
    await ctx.addInitScript({path: path.join(__dirname, '..', 'ios', 'Umculo', 'native-player.js')});
    const p = await ctx.newPage(); p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
    await p.goto(base + '/'); await p.waitForTimeout(1200);
    if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2500); }
    const r = await p.evaluate(async () => {
      const shell = (window.__off || []).filter(m => m.cmd === 'shell').map(m => m.version);
      let audio = 0; const of = window.fetch; window.fetch = (u, ...a) => { if (/\/api\/(nd)?stream\//.test(String(u))) audio++; return of(u, ...a); };
      try {
        const it = {nd_id: 'offsong1', title: 'Saved Song', artist: 'Singer', duration: 200, cover: '/api/ndcover/offalb1?s=300'};
        window.__off.length = 0; await offSave('offtest', 'Offline test', [it]);
        const saved = __off.filter(m => m.cmd === 'save').map(m => m.path), listed = !!offStore().lists.offtest;
        __off.length = 0; await offDrop('offtest');
        const dropped = __off.filter(m => m.cmd === 'drop').map(m => m.path);
        return {shell, audio, saved, listed, dropped};
      } finally { window.fetch = of; }
    });
    if (!r.shell.length || !r.shell[0]) probs.push('app 0.3: the page isn\'t handed to the app for starting offline: ' + JSON.stringify(r));
    if (r.audio) probs.push('app 0.3: "Save to phone" downloaded the song into the browser\'s cache instead of the app: ' + JSON.stringify(r));
    if (!(r.saved.includes('/api/ndstream/offsong1') && r.saved.includes('/api/ndcover/offalb1') && r.listed)) probs.push('app 0.3: the song and its cover weren\'t handed to the app: ' + JSON.stringify(r));
    if (!(r.dropped.includes('/api/ndstream/offsong1') && r.dropped.includes('/api/ndcover/offalb1'))) probs.push('app 0.3: removing from the phone didn\'t delete the app\'s files: ' + JSON.stringify(r));
    // (nightly 12-12) the app's copy of the page, opened with no connection and nothing saved on the phone, still goes
    // back to the server once it answers (it stayed on "nothing saved" until the app was closed)
    const back = await p.evaluate(() => {
      window.__umcShell = true; const was = localStorage.getItem('umc_off');
      store.set('umc_off', {songs: {}, lists: {}}); clearTimeout(offBackCheck.t); offBackCheck.t = 0;
      offlineStart(); const t = !!offBackCheck.t; clearTimeout(offBackCheck.t); delete window.__umcShell;
      if (was) localStorage.setItem('umc_off', was); return t;
    });
    if (!back) probs.push("app 0.3: the offline page with nothing saved never goes back to the server");
    await ctx.close();
  }
  console.log(probs.length ? 'UI APPBRIDGE PROBLEMS\n' + probs.join('\n') : 'UI APPBRIDGE OK');
  await b.close();
})();
