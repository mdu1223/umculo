// v4.10.0: a show's mixes with their dates, newest first, a dot on the ones not played, and the count on the show's card.
// Needs three mixes in <state>/data/Music/meta_podcasts/Deep Show (see the commit). Also an album "Both" (one artist): a song in Umculo/Both, a mix in meta_podcasts/Both. Usage: node test/ui_mixdates.js OUT BASE user pass
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch(); const probs = [];
  const p = await (await b.newContext({ ...devices['iPhone 13'] })).newPage(); p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  await p.evaluate(() => { libTab = 'mixes'; show('library'); }); await p.waitForTimeout(2500);
  const badge = () => p.evaluate(() => { const t = [...document.querySelectorAll('#lib-pane .tile')].find(x => /Deep Show/.test(x.textContent)); return t ? (t.querySelector('.unp')?.textContent || 'none') : 'no card'; });
  if (await badge() !== '3 unplayed') probs.push('the card should say 3 unplayed: ' + await badge());
  await p.screenshot({ path: out + '/mixdates-cards.png' });
  await p.evaluate(() => [...document.querySelectorAll('#lib-pane .tile')].find(x => /Deep Show/.test(x.textContent)).click()); await p.waitForTimeout(1500);
  const rows = () => p.evaluate(() => [...document.querySelectorAll('#sheet .sw-front')].map(r => [r.querySelector('b').textContent.trim(), r.querySelector('.mixday')?.textContent || '', r.querySelector('.undot') ? 1 : 0]));
  let r = await rows();
  if (r.map(x => x[0]).join() !== 'Mix Three,Mix Two,Mix One') probs.push('not newest first: ' + JSON.stringify(r));
  if (r[0]?.[1] !== '20 Dec 2026' || r[2]?.[1] !== '11 Oct 2026') probs.push('dates wrong: ' + JSON.stringify(r));
  if (r.some(x => !x[2])) probs.push('every mix should have a dot: ' + JSON.stringify(r));
  const head = await p.evaluate(() => $('#sheet .rhead').textContent);
  if (!/3 mixes/.test(head) || !/3 not played yet/.test(head) || /20261/.test(head)) probs.push('heading: ' + head);
  const wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth); if (wide > 1) probs.push('wider than the screen by ' + wide);
  await p.screenshot({ path: out + '/mixdates-show.png' });
  await p.evaluate(async () => { const t = libAlbum.tracks[1]; store.set(posKey({nd_id: libAlbum.tracks[2].id}), 300);      // one played, one started
    await fetch(`/rest/scrobble.view?u=mdu&p=ndpass&f=json&c=t&v=1.16&submission=true&id=${t.id}`); await openLibAlbum(libAlbum.id); }); await p.waitForTimeout(1200);
  r = await rows();
  if (r[1]?.[2] || !r[0]?.[2]) probs.push('a played mix loses its dot, the others keep it: ' + JSON.stringify(r));
  if (await p.evaluate(() => document.querySelectorAll('#sheet .sw-front .undot.half').length) !== 1) probs.push('a started mix should have half a dot');
  await p.screenshot({ path: out + '/mixdates-after.png' });
  // (nightly 25 Dec) listened to from its page or its download: your copy of it loses its dot too
  await p.evaluate(async () => { playedFor = {mix_url: 'https://x.example/three', title: 'Mix Three', duration: 1300, _played: 600}; reportListen();
    await new Promise(z => setTimeout(z, 1000)); await openLibAlbum(libAlbum.id); }); await p.waitForTimeout(1200);
  r = await rows(); if (r[0]?.[0] !== 'Mix Three' || r[0][2]) probs.push('a mix played from its page is still marked as not played: ' + JSON.stringify(r));
  await p.evaluate(() => [...document.querySelectorAll('#sheet .btn')].find(x => /Mark all as played/.test(x.textContent)).click()); await p.waitForTimeout(2500);
  r = await rows(); if (r.some(x => x[2])) probs.push('dots left after Mark all as played: ' + JSON.stringify(r));
  await p.evaluate(() => closeSheet()); await p.waitForTimeout(800);
  if (await badge() !== 'none') probs.push('the card still has its count: ' + await badge());
  const song = await p.evaluate(async () => { const a = (await api('/api/lib')).newest.find(x => /DaKAR/.test(x.name)); await openLibAlbum(a.id); return document.querySelectorAll('#sheet .undot, #sheet .mixday').length + ' ' + $('#sheet .rhead').textContent; });
  if (!song.startsWith('0 ') || !/songs/.test(song)) probs.push('an ordinary album changed: ' + song);
  const both = await p.evaluate(async () => { const a = (await api('/api/lib/mixes')).mixes.find(x => x.name === 'Both'); if (!a) return 'missing'; await openLibAlbum(a.id);
    return [a.unplayed, document.querySelectorAll('#sheet .sw-front .undot').length, document.querySelectorAll('#sheet .sw-front').length, /Mark all as played/.test($('#sheet').textContent)].join(); });
  if (both !== '1,1,2,true') probs.push('an album with a song and a mix: ' + both);
  await p.screenshot({ path: out + '/mixdates-both.png' });
  console.log('UI MIXDATES ' + (probs.length ? 'PROBLEMS\n' + probs.join('\n') : 'OK')); await b.close();
})();
