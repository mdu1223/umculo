// Nightly review 4 Dec: the site refused a mix's stream once (a 500, now a 503 "try again"), and the player skipped to
// the next mix in the list, one the listener hadn't picked. Now it tries the same mix again first.
// Nightly 10 Dec: YouTube refused the same mix twice over ~13 s and the player still moved on; now up to three more tries.
// Usage: node test/ui_mixretry.js OUT BASE user pass   (after v27_player.py)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']}); const probs = [];
  const ctx = await b.newContext({ ...devices['Pixel 7'], colorScheme: 'dark' }); const p = await ctx.newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  if (!lib) { console.log('UI MIXRETRY PROBLEMS\nno library song to stand in for the mix'); await b.close(); return; }
  const A = 'https://www.youtube.com/watch?v=aaaaaaaaaa1', B = 'https://www.youtube.com/watch?v=bbbbbbbbbb2';
  const asked = [];
  await p.route('**/api/mixstream**', r => { const u = new URL(r.request().url()).searchParams.get('u'); asked.push(u);
    if (u === A && asked.filter(x => x === A).length <= 2)           // the first two tries at A: the site refused the link
      return r.fulfill({status: 503, contentType: 'application/json', body: JSON.stringify({error: 'The site refused to send it just now.', busy: true})});
    r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
  await p.evaluate(([a, b]) => playList([{mix_url: a, title: 'Mix A', artist: 'DJ A', duration: 3600, _mix: 'yt:a'},
                                          {mix_url: b, title: 'Mix B', artist: 'DJ B', duration: 3600, _mix: 'yt:b'}], 0, {id: 'mix:t', name: 'Mixes'}), [A, B]);
  await p.waitForFunction(() => !$('#player').paused && $('#player').currentTime > 0.2, null, {timeout: 30000}).catch(() => probs.push('nothing played'));
  const st = await p.evaluate(() => { $('#player').loop = true; return {title: pq[pi] && pq[pi].title, pi}; });   // the stand-in is 6 s
  const then = [...asked];
  if (st.title !== 'Mix A') probs.push(`after two refusals it moved on to "${st.title}" instead of trying Mix A again`);
  if (then.filter(x => x === A).length < 3) probs.push('Mix A was not asked for a third time: ' + JSON.stringify(then));
  await p.screenshot({ path: `${out}/mixretry.png` });
  await p.evaluate(() => $('#player').pause());
  console.log(probs.length ? 'UI MIXRETRY PROBLEMS\n' + probs.join('\n') : 'UI MIXRETRY OK');
  await b.close();
})();
