// v4.5.6: the phone tells the server when a mix's length looks wrong or it "finishes" far too soon, and the account menu's
// "Report a problem" sends a note with the player's last events.
// Usage: node test/ui_report.js OUT BASE user pass   (after v27_player.py)
const { chromium, devices } = require('playwright');
(async () => {
  const [out, base, user, pass] = process.argv.slice(2);
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']}); const probs = [];
  const ctx = await b.newContext({ ...devices['iPhone 13'], colorScheme: 'dark' }); const p = await ctx.newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await p.goto(base + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  const lib = await p.evaluate(async () => (await api('/api/radio?q=amapiano&new=0')).songs.find(x => x.lib));
  if (!lib) { console.log('UI REPORT PROBLEMS\nno library song'); await b.close(); return; }
  const sent = [];
  await p.route('**/api/clientlog', r => { try { sent.push(r.request().postDataJSON()); } catch (e) {} r.fulfill({json: {ok: true}}); });

  // a "mix" said to be an hour long whose file is a few seconds: the player's length is wrong, and it ends far too soon
  await p.evaluate(s => playList([{nd_id: s.id, title: 'Short Mix 077', artist: 'Test Sounds', duration: 3600}], 0), lib);
  await p.waitForFunction(() => $('#player').readyState >= 1, null, {timeout: 15000}).catch(() => probs.push('the mix did not load'));
  await p.waitForFunction(() => PLOG_RECENT.some(x => / length .*Short Mix 077.*the player says .*the mix is 1:00:00/.test(x)), null, {timeout: 8000})
    .catch(async () => probs.push('no length warning: ' + JSON.stringify(await p.evaluate(() => PLOG_RECENT))));
  await p.evaluate(() => { const a = $('#player'); a.loop = false; a.currentTime = Math.max(0, a.duration - 0.5); a.play(); });
  await p.waitForFunction(() => PLOG_RECENT.some(x => / ended early .*Short Mix 077.* of 1:00:00/.test(x)), null, {timeout: 10000})
    .catch(async () => probs.push('no "ended early": ' + JSON.stringify(await p.evaluate(() => PLOG_RECENT))));
  if (!(await p.evaluate(() => PLOG_RECENT.some(x => / start .*Short Mix 077/.test(x))))) probs.push('the start is not kept for a report');

  // "Report a problem": the account menu, a note, and what the player did
  p.once('dialog', d => d.accept('It stopped after a minute'));
  await p.evaluate(() => acctMenu()); await p.waitForTimeout(400);
  const btn = await p.$('#ytmenu button:has-text("Report a problem")');
  if (!btn) probs.push('no "Report a problem" in the account menu');
  else { await btn.click(); await p.waitForTimeout(1500); }
  const rep = sent.find(x => x && x.event === 'report');
  if (!rep) probs.push('no report sent: ' + JSON.stringify(sent.map(x => x && x.event)));
  else {
    if (rep.detail !== 'It stopped after a minute') probs.push('the note was not sent: ' + rep.detail);
    if (!Array.isArray(rep.lines) || !rep.lines.some(x => /ended early/.test(x)) || !rep.lines.some(x => /length/.test(x))) probs.push('the report lacks the player\'s events: ' + JSON.stringify(rep.lines));
    if (!/iPhone/.test(rep.device || '')) probs.push('the report does not say which device: ' + rep.device);
    if (!rep.state) probs.push('the report does not say what the player is doing');
  }
  if (!/Sent/.test(await p.evaluate(() => ($('#toast') || {}).textContent || ''))) probs.push('no "Sent" after the report');
  p.once('dialog', d => d.dismiss());               // cancelled: nothing sent
  const before = sent.filter(x => x && x.event === 'report').length;
  await p.evaluate(() => reportProblem()); await p.waitForTimeout(800);
  if (sent.filter(x => x && x.event === 'report').length !== before) probs.push('a cancelled report was sent anyway');

  console.log(probs.length ? 'UI REPORT PROBLEMS\n' + probs.join('\n') : 'UI REPORT OK');
  await b.close();
})();
