// v4.0 YouTube's layout: the top bar (menu, logo, search, your buttons), the menu (full or slim), chips, the watch page;
// on a phone: a search button, the tabs at the bottom, the watch page full screen.
// v4.1: a card plays (⋮ for its menu), Back/Forward, the mini player, YouTube's keys, the account menu (Appearance), album menus.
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

    // 4.1: ⋮ on a mix card opens its menu; Details opens the mix's window; a click on the card plays it on the watch page
    const more = await p.$('#mx-feed .mxc:not(.sk) .mxc-more');
    if (!more) probs.push(`${kind}: no ⋮ on mix cards`);
    else {
      await more.hover().catch(() => {}); await more.click(); await p.waitForTimeout(300); await shot('card-menu');
      const items = await ev(() => [...document.querySelectorAll('#ctx button')].map(b => b.innerText.trim()));
      if (!items.includes('Details, download and songs') || !items.includes('Add to queue')) probs.push(`${kind}: the card menu ${JSON.stringify(items)}`);
      await p.click('#ctx button:has-text("Details, download and songs")'); await p.waitForTimeout(800);
      if (!await ev(() => $('#sheet').classList.contains('open') && !!$('#mxs-status'))) probs.push(`${kind}: Details did not open the mix's window`);
      await ev(() => closeSheet());
    }
    if (kind === 'desk') {
      await p.click('#mx-feed .mxc:not(.sk) .mxc-th'); await p.waitForTimeout(1500); await shot('card-plays');
      const C = await ev(() => ({mix: !!pq[pi]?.mix_url, watch: document.body.classList.contains('watch'), hash: location.hash}));
      if (!C.mix || !C.watch || C.hash !== '#watch') probs.push('desk: a click on a mix card should play it on the watch page ' + JSON.stringify(C));
      await p.goBack(); await p.waitForTimeout(800);
      const B = await ev(() => ({watch: document.body.classList.contains('watch'), view: curView, playing: !!pq[pi]}));
      if (B.watch || B.view !== 'mixes' || !B.playing) probs.push('desk: Back should leave the watch page for Mixes, playing on ' + JSON.stringify(B));
      await p.goForward(); await p.waitForTimeout(800);
      if (!await ev(() => document.body.classList.contains('watch'))) probs.push('desk: Forward should open the watch page again');
      await ev(() => closeNp()); await p.waitForTimeout(500);
      await ev(() => show('library')); await p.waitForTimeout(600); await ev(() => show('foryou')); await p.waitForTimeout(600);
      await p.goBack(); await p.waitForTimeout(600);
      if (await ev(() => curView) !== 'library') probs.push('desk: Back should go to the page before ' + await ev(() => curView));
      await ev(() => show('mixes')); await p.waitForTimeout(800);
      // an album's ⋮ menu
      await ev(() => show('library')); await p.waitForSelector('#lib .tile', {timeout: 10000}).catch(() => {});
      const tm = await p.$('#lib .tile .tile-more');
      if (!tm) probs.push('desk: no ⋮ on album tiles');
      else { await tm.hover().catch(() => {}); await tm.click(); await p.waitForTimeout(300);
        const al = await ev(() => [...document.querySelectorAll('#ctx button')].map(b => b.innerText.trim()));
        if (!['Play', 'Shuffle', 'Play next', 'Add to queue'].every(x => al.includes(x))) probs.push('desk: the album menu ' + JSON.stringify(al));
        await shot('album-menu'); await p.keyboard.press('Escape'); }
      // the account menu, Appearance inside it
      await p.click('#acct-btn'); await p.waitForTimeout(300); await shot('account-menu');
      if (!await p.$('#ytmenu button:has-text("Appearance")')) probs.push('desk: the account menu has no Appearance');
      else { await p.click('#ytmenu button:has-text("Appearance")'); await p.waitForTimeout(200); await shot('appearance');
        await p.click('#ytmenu button:has-text("Light theme")'); await p.waitForTimeout(300);
        const th = await ev(() => [document.documentElement.dataset.theme, getComputedStyle(document.body).backgroundColor]);
        if (th[0] !== 'light' || th[1] !== 'rgb(255, 255, 255)') probs.push('desk: Light theme did not apply ' + JSON.stringify(th));
        await shot('light'); await p.click('#ytmenu button:has-text("Use device theme")'); await p.waitForTimeout(200);
        if (await ev(() => document.documentElement.dataset.theme)) probs.push('desk: back to the device theme did not apply');
        await p.keyboard.press('Escape'); }
      await p.keyboard.press('Shift+?'); await p.waitForTimeout(300);
      if (!/Keyboard shortcuts/.test(await ev(() => $('#panel').innerText))) probs.push('desk: ? should show the shortcuts');
      await shot('shortcuts'); await p.keyboard.press('Escape'); await p.waitForTimeout(200);
      await ev(() => show('mixes')); await p.waitForTimeout(500);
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
      // the picture: click to pause and play; YouTube's keys
      await p.click('#np .np-art'); await p.waitForTimeout(300);
      if (!await ev(() => $('#player').paused)) probs.push('desk: a click on the picture did not pause');
      await p.keyboard.press('k'); await p.waitForTimeout(300);
      if (await ev(() => $('#player').paused)) probs.push('desk: k did not play');
      await ev(() => { $('#player').pause(); $('#player').currentTime = 0; }); await p.keyboard.press('5'); await p.waitForTimeout(200);
      const t5 = await ev(() => [$('#player').currentTime, $('#player').duration]);
      if (Math.abs(t5[0] - t5[1] / 2) > 0.6) probs.push('desk: 5 should jump to the middle ' + JSON.stringify(t5));
      // the mini player: i (or its button) puts the video in a corner; Expand brings the watch page back
      await ev(() => { videoOn = true; vidInfo[pq[pi].nd_id] = {available: true}; renderPlayer(); }); await p.waitForTimeout(300);
      await p.keyboard.press('i'); await p.waitForTimeout(600); await shot('mini-player');
      const MV = await ev(() => ({watch: document.body.classList.contains('watch'), mini: !$('#minivid').hidden, vid: vidEl.parentNode?.id, playing: !!pq[pi]}));
      if (MV.watch || !MV.mini || MV.vid !== 'mv-slot' || !MV.playing) probs.push('desk: i should make it a mini player with the video ' + JSON.stringify(MV));
      await p.hover('#minivid'); await p.click('#minivid .mv-top button[aria-label="Expand"]'); await p.waitForTimeout(600);
      const EX = await ev(() => ({watch: document.body.classList.contains('watch'), mini: !$('#minivid').hidden, vid: !!vidEl.closest('#np')}));
      if (!EX.watch || EX.mini || !EX.vid) probs.push('desk: Expand should bring back the watch page with the video ' + JSON.stringify(EX));
      await ev(() => show('foryou')); await p.waitForTimeout(800);
      if (await ev(() => $('#minivid').hidden)) probs.push('desk: another page should leave the video in the mini player');
      await p.hover('#minivid'); await p.click('#minivid .mv-top button[aria-label="Close"]'); await p.waitForTimeout(300);
      if (!await ev(() => $('#minivid').hidden && !!pq[pi])) probs.push('desk: closing the mini player should hide it and play on');
      await ev(() => { videoOn = false; delete vidInfo[pq[pi].nd_id]; openPlayer(); }); await p.waitForTimeout(600);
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
      await ev(() => { delete pq[pi].mix_url; renderPlayer(); });
      await p.click('#np .np-top .icon'); await p.waitForTimeout(900);    // the player's ⌄: closes it, one step back only
      const DC = await ev(() => ({open: $('#sheet').classList.contains('open'), view: curView, hash: location.hash}));
      if (DC.open || DC.view !== 'mixes' || DC.hash !== '#mixes') probs.push('phone: closing the player went somewhere else ' + JSON.stringify(DC));
      await ev(() => openPlayer()); await p.waitForTimeout(600);
      await p.goBack(); await p.waitForTimeout(600);       // Android's back button: closes the player, the page stays
      const PB = await ev(() => ({open: $('#sheet').classList.contains('open'), view: curView, playing: !!pq[pi]}));
      if (PB.open || PB.view !== 'mixes' || !PB.playing) probs.push('phone: Back should close the player and stay on the page ' + JSON.stringify(PB));
    }
    await ctx.close();
  }
  await b.close();
  console.log(probs.length ? 'PROBLEMS:\n' + probs.join('\n') : 'UI YOUTUBE OK');
})();
