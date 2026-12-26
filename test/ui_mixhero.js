// The big mix at the top of Mixes on phones: all of it shows, also when its buttons need two lines (26 Dec: the "From …"
// label was cut off at iPhone width). And a message over the player doesn't swallow taps on the button under it.
// Usage: node test/ui_mixhero.js <screenshots-dir> <base-url> <user> <password>   (no setup)
const { chromium } = require('playwright');
const [OUT, BASE, USER, PASS] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch(); let bad = 0;
  const ok = (c, m) => { console.log((c ? 'ok   ' : 'FAIL ') + m); if (!c) bad++; };
  for (const width of [320, 390, 430, 820, 1440]) {
    const ctx = await b.newContext({ viewport: { width, height: 844 } });
    const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
    await p.goto(BASE + '/');
    await p.evaluate(async ([u, w]) => { await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: w }) }); }, [USER, PASS]);
    await p.goto(BASE + '/'); await p.waitForFunction(() => me && me.user && me.user.id, null, { timeout: 15000 });
    const r = await p.evaluate(() => {
      const v = document.querySelector('#view-mixes'); show('mixes');
      v.insertAdjacentHTML('afterbegin', '<div id="hero-test">' + heroHTML({ id: 'x:1', title: 'Deep & Soul Grooves 155 Mixed By Somebody | South Africa | Deep House Mix 2026', channel: 'A channel with a rather long name', duration: 3959, views: 139300, why: 'From a show you follow', thumb: '/icon.svg' }) + '</div>');
      const h = document.querySelector('#hero-test .mx-hero').getBoundingClientRect(), parts = {};
      for (const s of ['why', 't', 's', 'acts']) { const x = document.querySelector('#hero-test .mx-hero-' + s).getBoundingClientRect(); parts[s] = x.top >= h.top - 0.5 && x.bottom <= h.bottom + 0.5; }
      return { w: Math.round(h.width), h: Math.round(h.height), parts };
    });
    ok(Object.values(r.parts).every(Boolean), `${width} px: the whole top mix shows ${JSON.stringify(r)}`);
    if (width < 900) ok(r.h >= Math.min(r.w * 9 / 16, 420) - 1, `${width} px: at least as tall as its picture`);
    await p.screenshot({ path: `${OUT}/mixhero-${width}.png` });
    const hit = await p.evaluate(() => { toast('The video is ready'); const t = document.querySelector('#toast').getBoundingClientRect(); return document.elementFromPoint(t.left + t.width / 2, t.top + t.height / 2).id; });
    ok(hit !== 'toast', `${width} px: a tap on the message reaches what is under it`);
    ok(!errs.length, `${width} px: no page errors ${errs.join(' | ')}`);
    await ctx.close();
  }
  await b.close(); console.log(bad ? 'FAIL' : 'ALL OK'); process.exit(bad ? 1 : 0);
})();
