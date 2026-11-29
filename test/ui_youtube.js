// v4.0 YouTube's layout: the top bar (menu, logo, search, your buttons), the menu (full or slim), chips, the watch page;
// on a phone: a search button, the tabs at the bottom, the watch page full screen.
// Usage: node test/ui_youtube.js OUT BASE MIX_ID user pass   (TEST_SHAZAM=1 TEST_MIXES=…, after v27_player.py)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, mid, user, pass] = process.argv.slice(2);
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']}); const probs = [];
  for (const [kind, opts] of [['desk', {viewport: {width: 1440, height: 900}}], ['phone', devices['Pixel 7']]]) {
    const ctx = await b.newContext({ ...opts, colorScheme: process.env.LIGHT ? 'light' : 'dark' }); const p = await ctx.newPage();
    p.on('pageerror', e => probs.push(`${kind} PAGE ERROR ${e.message}`));
    p.on('response', r => r.url().includes('/api/') && r.status() >= 500 && probs.push(`${kind} HTTP ${r.status()} ${r.url()}`));
    let n = 0; const shot = async name => { await p.waitForTimeout(700); await p.screenshot({ path: `${out}/${kind}-${String(++n).padStart(2, '0')}-${name}.png` }); };
    const ev = (f, a) => p.evaluate(f, a);
    await p.goto(base + '/'); await p.waitForTimeout(1200);
    if (await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2500); }
    await ev(() => goHome()); await p.waitForTimeout(2500); await shot('home');
    const L = await ev(() => ({tab: $('#tab-search').innerText.trim(), brand: !!$('header .brand'), title: getComputedStyle($('#view-title')).display,
      form: getComputedStyle($('#search-form')).display, srch: getComputedStyle($('.srch-btn')).display, burger: getComputedStyle($('.burger')).display}));
    if (L.tab !== 'Home') probs.push(`${kind}: the first tab should be Home ${L.tab}`);
    if (kind === 'desk' && (L.form === 'none' || L.burger === 'none' || L.srch !== 'none')) probs.push(`desk top bar: search box and menu button, no search button ${JSON.stringify(L)}`);
    if (kind === 'phone' && (L.form !== 'none' || L.srch === 'none' || L.burger !== 'none')) probs.push(`phone top bar: a search button, the box hidden ${JSON.stringify(L)}`);

    // the search box is in the top bar on every page; typing from another page goes to the results
    await ev(() => show('library')); await p.waitForTimeout(800);
    if (!await ev(() => !$('#page-h').hidden && $('#page-h').textContent === 'Library')) probs.push(`${kind}: no page heading on Library`);
    if (kind === 'desk') {
      if (await ev(() => getComputedStyle($('#search-form')).display) === 'none') probs.push('desk: the search box went away on Library');
      await p.fill('#q', 'Kwesta'); await p.waitForTimeout(1500);
      if (await ev(() => $('#view-search').hidden)) probs.push('desk: typing in the top bar on Library did not show the results');
      await shot('search-from-library');
      if (!await ev(() => $('#chipbar').hidden)) probs.push('desk: chips over search results');
    } else {
      await ev(() => openSearchBar()); await p.waitForTimeout(500);
      const sb = await ev(() => ({form: getComputedStyle($('#search-form')).display, focus: document.activeElement === $('#q'), view: !$('#view-search').hidden}));
      if (sb.form === 'none' || !sb.focus || !sb.view) probs.push('phone: the search button did not open the search box ' + JSON.stringify(sb));
      await p.fill('#q', 'Kwesta'); await p.waitForTimeout(1500); await shot('search');
      await ev(() => closeSearchBar()); await p.waitForTimeout(400);
      if (await ev(() => getComputedStyle($('#search-form')).display) !== 'none' || await ev(() => $('#q').value)) probs.push('phone: back did not close the search box');
    }
    await ev(() => goHome()); await p.waitForTimeout(800);
    if (await ev(() => $('#q').value || $('#view-search').hidden)) probs.push(`${kind}: Home did not go back to the start`);

    // chips on Mixes: All, then one row
    await ev(() => show('mixes')); await p.waitForSelector('#mx-feed .mxc:not(.sk)', {timeout: 20000}).catch(() => probs.push(`${kind}: no mixes`));
    await p.waitForTimeout(800); await shot('mixes');
    const chips = await ev(() => [...document.querySelectorAll('#chipbar .ytchip')].map(c => c.textContent));
    if (chips.length < 3 || chips[0] !== 'All') probs.push(`${kind}: chips on Mixes ${JSON.stringify(chips)}`);
    else {
      await p.click('#chipbar .ytchip:nth-child(3)'); await p.waitForTimeout(600); await shot('mixes-chip');
      const vis = await ev(() => [...$('#mx-feed').children].filter(e => getComputedStyle(e).display !== 'none').length);
      const all = await ev(() => $('#mx-feed').children.length);
      if (!(vis >= 1 && vis < all)) probs.push(`${kind}: a chip did not filter the page (${vis} of ${all} shown)`);
      await p.click('#chipbar .ytchip:first-child'); await p.waitForTimeout(400);
      if (await ev(() => document.querySelectorAll('.chip-off').length)) probs.push(`${kind}: All did not show everything again`);
    }

    // the watch page: a mix with its songs
    await ev(mid => playList([{nd_id: mid, title: 'Deep Session 02', artist: 'DJ Test', duration: 3600}], 0, {id: 'm', name: 'DJ Test'}), mid);
    await p.waitForTimeout(1200); await ev(() => openPlayer());
    if (process.env.DBG) console.log(kind, await ev(() => ({pq: pq.length, dock: !$('#dock').hidden, cls: document.body.className})));
    await p.waitForSelector('.chap', {timeout: 15000}).catch(() => probs.push(`${kind}: no songs of the mix on the watch page`));
    await shot('watch');
    if (kind === 'desk') {
      const W = await ev(() => { const r = e => e ? e.getBoundingClientRect() : null, a = r($('#np .np-art')), s = r($('#np .np-side'));
        return {watch: document.body.classList.contains('watch'), main: getComputedStyle($('main')).display, art: a && [Math.round(a.left), Math.round(a.width), Math.round(a.height)],
          side: s && [Math.round(s.left), Math.round(s.width)], nav: getComputedStyle($('nav.tabs')).transform, mix: !!$('#np .np-side .np-mix .chap')}; });
      if (!W.watch || W.main !== 'none' || !W.art || !W.side || W.side[0] < W.art[0] + W.art[1] || Math.abs(W.art[1] * 9 / 16 - W.art[2]) > 3 || !W.mix || W.nav === 'none')
        probs.push('desk watch page: the art 16:9 on the left, the mix and up next on the right, the menu out of the way ' + JSON.stringify(W));
      await p.click('.burger'); await p.waitForTimeout(400); await shot('watch-menu');
      if (await ev(() => !document.body.classList.contains('guide-over'))) probs.push('desk: the menu button did not open the menu over the watch page');
      await p.click('#np .np-meta .t'); await p.waitForTimeout(300);
      if (await ev(() => document.body.classList.contains('guide-over'))) probs.push('desk: clicking past the menu did not close it');
      await ev(() => show('foryou')); await p.waitForTimeout(1500); await shot('left-watch');
      const A = await ev(() => ({watch: document.body.classList.contains('watch'), dock: !$('#dock').hidden, playing: !!pq[pi], bar: getComputedStyle($('#mini')).display}));
      if (A.watch || A.dock || !A.playing || A.bar !== 'grid') probs.push('desk: another page should leave the watch page, playing on in the bar ' + JSON.stringify(A));
      await p.click('.burger'); await p.waitForTimeout(400); await shot('menu-slim');
      const S = await ev(() => ({mini: document.body.classList.contains('guide-mini'), w: Math.round($('nav.tabs').getBoundingClientRect().width), ml: getComputedStyle($('main')).marginLeft}));
      if (!S.mini || S.w > 80 || S.ml !== '72px') probs.push('desk: the menu button did not make the menu slim ' + JSON.stringify(S));
      await p.click('.burger'); await p.waitForTimeout(300);
      if (await ev(() => document.body.classList.contains('guide-mini'))) probs.push('desk: the menu button did not open the menu again');
      await p.setViewportSize({width: 1100, height: 800}); await p.waitForTimeout(400);
      await ev(() => localStorage.removeItem('umc_guide')); await ev(() => setGuide()); await shot('narrow');
      if (!await ev(() => document.body.classList.contains('guide-mini'))) probs.push('desk: a narrower window should have the slim menu');
    } else {
      const P = await ev(() => { const a = $('#np .np-art').getBoundingClientRect(); return {sheet: $('#sheet').classList.contains('open'), top: Math.round($('#panel').getBoundingClientRect().top), w: Math.round(a.width), vw: innerWidth}; });
      if (!P.sheet || P.top > 2) probs.push('phone: the watch page should be full screen ' + JSON.stringify(P));
      await ev(() => { pq[pi].mix_url = 'https://example.invalid/mix'; renderPlayer(); }); await p.waitForTimeout(600); await shot('watch-mix');
      const M = await ev(() => { const a = $('#np .np-art').getBoundingClientRect(); return {w: Math.round(a.width), h: Math.round(a.height), vw: innerWidth}; });
      if (Math.abs(M.w - M.vw) > 2 || Math.abs(M.w * 9 / 16 - M.h) > 3) probs.push('phone: a mix fills the width, 16:9, like a video ' + JSON.stringify(M));
      await p.evaluate(() => $('#panel').scrollTo(0, 600)); await p.waitForTimeout(400); await shot('watch-scrolled');
      const st = await ev(() => Math.round($('#np .np-art').getBoundingClientRect().top));
      if (st < 0 || st > 120) probs.push('phone: the video should stay at the top while the list scrolls ' + st);
      await ev(() => { delete pq[pi].mix_url; closeSheet(); });
    }
    await ctx.close();
  }
  await b.close();
  console.log(probs.length ? 'PROBLEMS:\n' + probs.join('\n') : 'UI YOUTUBE OK');
})();
