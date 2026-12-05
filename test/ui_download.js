// v4.2.0 Download and play: the sound starts from the one download (no second stream), the status line shows how far
// the download has got, the video waits for the sound and then comes on by itself, and a page left open from an
// older version reloads itself. Usage: node test/ui_download.js OUT BASE user pass   (after v27_player.py)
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
  if (!lib) { console.log('UI DOWNLOAD PROBLEMS\nno library song to stand in for the mix'); await b.close(); return; }
  const MIX = 'https://www.youtube.com/watch?v=dddddddddd1';

  // the site and the server's download, stood in for
  let streams = [], gets = [], looks = 0, videos = [];
  await p.route('**/api/mixstream**', r => { streams.push(r.request().url()); r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
  // (4.6.0) an iPhone asks for the mix as HLS (/api/mixhls, same dl=1); here it's answered with the file, as the server does
  // when there's no playlist to make
  await p.route('**/api/mixhls**', r => { streams.push(r.request().url()); r.fulfill({status: 302, headers: {Location: `/api/ndstream/${lib.id}?can=mp3`}}); });
  await p.route('**/api/mixfeed/get', r => { gets.push(r.request().postDataJSON()); r.fulfill({json: {show: 's1', request: 'r1', subscribed: false}}); });
  await p.route('**/api/mixget**', r => { looks++;
    const s = looks < 3 ? {active: true, progress: looks * 30, done: false, have: looks, total: 10, video_ready: false, video_progress: 0}
            : looks < 6 ? {active: true, progress: 100, done: true, have: 10, total: 10, video_ready: false, video_progress: 40}
                        : {active: true, progress: 100, done: true, have: 10, total: 10, video_ready: true, video_progress: 100};
    r.fulfill({json: s}); });
  p.on('request', r => { if (r.url().includes('/api/mixvideo')) videos.push(r.url()); });

  // 1. Download and play, video "on" from before: the sound first, the video only once the sound is here
  await p.evaluate(mix => { store.set('umc_video', true); videoOn = true;
    MIXES['yt:d1'] = {id: 'yt:d1', url: mix, title: 'Test Live at Spring Fiesta', channel: 'Test Sounds', duration: 3668, thumb: '', source: 'YouTube'};
    mixGet('yt:d1', document.body); }, MIX);
  await p.waitForFunction(() => $('#player').readyState >= 2, null, {timeout: 15000}).catch(() => probs.push('the sound did not start'));
  await p.evaluate(() => { $('#player').loop = true; });           // the stand-in is a 6 s song: keep it going like a mix
  if (!streams.length || !/[?&]dl=1/.test(streams[0])) probs.push('the first request for the sound does not start the download (dl=1): ' + streams[0]);
  if (gets.length !== 1) probs.push(`asked to keep the mix ${gets.length} times`);
  await p.waitForFunction(() => /Downloading \d+% · playing as it comes in/.test(($('#np-src') || {}).textContent || ''), null, {timeout: 8000})
    .catch(async () => probs.push('no download progress in the player: ' + await p.evaluate(() => ($('#np-src') || {}).textContent)));
  const early = await p.evaluate(() => ({showing: vidShowing(pq[pi]), text: document.body.innerText.includes('The video comes once the sound is here')}));
  if (early.showing || videos.length) probs.push('the video started before the sound was here: ' + JSON.stringify([early, videos]));
  if (!early.text) probs.push('no word that the video comes once the sound is here');
  // 4.4.0: the video is downloaded after the sound, its progress filling the button
  await p.waitForFunction(() => /Getting the video… 40%/.test(($('#vid-wait') || {}).textContent || ''), null, {timeout: 15000})
    .catch(async () => probs.push('the video button does not show the video downloading: ' + await p.evaluate(() => ($('#vid-wait') || {}).textContent)));
  const fill = await p.evaluate(() => ($('#vid-wait') || {style: {}}).style.getPropertyValue('--p'));
  if (fill.trim() !== '40%') probs.push('the video button does not fill up with the progress: --p=' + fill);
  if (videos.length) probs.push('the video was asked for before it had downloaded');
  await shot('download-video-filling');
  await shot('download-sound-first');
  await p.waitForFunction(() => vidShowing(pq[pi]), null, {timeout: 20000}).catch(() => probs.push('the video did not come on by itself once ready'));
  await p.waitForTimeout(800);
  if (!videos.length) probs.push('the video was never asked for');
  const after = await p.evaluate(() => ({line: ($('#np-src') || {}).textContent, on: videoOn, saved: store.get('umc_video', false)}));
  if (!/Downloaded · playing your copy/.test(after.line || '')) probs.push('the status line does not say it is downloaded: ' + after.line);
  if (!after.on || !after.saved) probs.push('the video setting is not on after it came on: ' + JSON.stringify(after));
  await shot('download-video-on');
  const snd = await p.evaluate(() => ({paused: $('#player').paused, ended: $('#player').ended, t: $('#player').currentTime, d: $('#player').duration}));
  if (snd.paused) probs.push('the sound stopped when the video came on: ' + JSON.stringify(snd));
  await p.evaluate(() => { $('#player').loop = false; });

  // 2. already streaming it, then Download: the sound carries on with no reload (no silence), the video waits
  looks = 0; streams = []; videos = [];
  await p.evaluate(mix => { MIXES['yt:d2'] = {id: 'yt:d2', url: mix + '2', title: 'Second mix', channel: 'Test Sounds', duration: 3600, thumb: '', source: 'YouTube'};
    playList([mixItem(MIXES['yt:d2'])], 0); $('#player').loop = true; }, MIX);
  await p.waitForFunction(() => $('#player').readyState >= 2, null, {timeout: 15000});
  await p.evaluate(() => { const a = $('#player'); a.currentTime = Math.min(2, a.duration - 1); });
  await p.waitForTimeout(500);
  const t1 = await p.evaluate(() => $('#player').currentTime), src1 = await p.evaluate(() => $('#player').src), n1 = streams.length;
  await p.evaluate(() => mixGet('yt:d2', document.body));
  await p.waitForTimeout(1500);
  const st2 = await p.evaluate(() => ({dl: pq[pi]._dl, src: $('#player').src, t: $('#player').currentTime, paused: $('#player').paused, showing: vidShowing(pq[pi]), vsrc: vidEl.getAttribute('src')}));
  if (!st2.dl) probs.push('already playing, then Download: the player does not know it is downloading');
  if (st2.src !== src1 || streams.length > n1) probs.push('already playing, then Download: the sound was reloaded (a gap of silence): ' + streams.join(' '));
  if (st2.paused || st2.t < t1) probs.push(`already playing, then Download: the sound stopped or jumped (${t1.toFixed(1)} -> ${st2.t.toFixed(1)})`);
  if (st2.showing || st2.vsrc) probs.push('already playing, then Download: the video kept streaming alongside the download');
  await p.evaluate(() => { $('#player').loop = false; });

  // 2b. (4.4.1) YouTube is busy: the button says it's trying again, then offers "Try again", which brings the video
  await p.unroute('**/api/mixget**');
  let phase = 'wait', retried = 0;
  await p.route('**/api/mixget**', r => { const base = {active: true, progress: 100, done: true, have: 10, total: 10, video_progress: 0};
    r.fulfill({json: phase === 'wait' ? {...base, video_ready: false, video_wait: 'YouTube is busy: trying again in 30 s'}
      : phase === 'gave up' ? {...base, video_ready: false, video_error: 'No video right now: YouTube is busy'}
      : {...base, video_ready: true, video_progress: 100}}); });
  await p.route('**/api/mixget/video', r => { retried++; phase = 'ready'; r.fulfill({json: {active: true, done: true, video_ready: false, video_progress: 0}}); });
  await p.evaluate(mix => { MIXES['yt:d3'] = {id: 'yt:d3', url: mix + '3', title: 'Busy mix', channel: 'Test Sounds', duration: 3600, thumb: '', source: 'YouTube'};
    videoOn = false; mixGet('yt:d3', document.body); $('#player').loop = true; }, MIX);
  await p.waitForFunction(() => /YouTube is busy: trying again/.test(($('#vid-wait') || {}).textContent || ''), null, {timeout: 12000})
    .catch(async () => probs.push('busy: no "trying again" on the video button: ' + await p.evaluate(() => ($('#vid-wait') || {}).textContent)));
  await shot('download-video-busy');
  phase = 'gave up';
  await p.waitForSelector('#vid-wait button:has-text("Try again")', {timeout: 12000}).catch(() => probs.push('gave up: no "Try again" button (the video row vanished)'));
  await shot('download-video-try-again');
  if (await p.$('#vid-wait button:has-text("Try again")')) await p.click('#vid-wait button:has-text("Try again")');
  await p.waitForFunction(() => vidShowing(pq[pi]), null, {timeout: 15000}).catch(() => probs.push('"Try again" did not bring the video'));
  if (retried !== 1) probs.push(`"Try again" asked the server ${retried} times`);
  await p.evaluate(() => { $('#player').loop = false; });
  await p.unroute('**/api/mixget/video');

  // 2c. (4.5.4) the internet dropped as the video started: the button says so and offers "Try again" (it vanished), and
  // a video saved with the mix a few minutes later comes on by itself
  await p.unroute('**/api/mixget**');
  let net = 'down';
  await p.route('**/api/mixget**', r => { const base = {active: true, progress: 100, done: true, have: 10, total: 10, video_progress: 0};
    r.fulfill({json: net === 'down' ? {...base, video_ready: false, video_error: 'No video right now: no internet connection'}
      : {...base, video_ready: true, video_progress: 100}}); });
  await p.evaluate(mix => { MIXES['yt:d4'] = {id: 'yt:d4', url: mix + '4', title: 'Offline mix', channel: 'Test Sounds', duration: 3600, thumb: '', source: 'YouTube'};
    videoOn = false; mixGet('yt:d4', document.body); $('#player').loop = true; }, MIX);
  await p.waitForSelector('#vid-wait button:has-text("Try again")', {timeout: 12000})
    .catch(async () => probs.push('no internet: the video row vanished or has no "Try again": ' + await p.evaluate(() => ($('#vid-wait') || {}).textContent)));
  if (!/no internet connection/.test(await p.evaluate(() => ($('#vid-wait') || {}).textContent || ''))) probs.push('no internet: the button does not say why');
  if (await p.$('#vid-wait button:has-text("Sign in to YouTube")')) probs.push('no internet: offers a YouTube sign-in, which would not help');
  await shot('download-video-no-internet');
  await p.waitForTimeout(4000);
  if (!await p.$('#vid-wait')) probs.push('no internet: the video row disappeared after a while');
  net = 'saved';                                        // the song finder saved the video meanwhile
  await p.waitForFunction(() => vidShowing(pq[pi]), null, {timeout: 25000}).catch(() => probs.push('a video saved later did not come on by itself'));
  await p.evaluate(() => { $('#player').loop = false; });

  // 3. Umculo was updated while the page stayed open: it loads the new version once nothing is playing
  await p.route('**/api/me', async r => { const res = await r.fetch(); const j = await res.json(); r.fulfill({json: {...j, version: '9.9.9'}}); });
  const toastSeen = p.waitForFunction(() => /is ready: it loads the next time you pause/.test($('#toast').textContent), null, {timeout: 8000}).then(() => true).catch(() => false);
  await p.evaluate(() => { $('#player').play().catch(() => {}); updateCheck(); });
  if (!(await toastSeen)) probs.push('playing during an update: no word that it loads at the next pause');
  const nav = p.waitForEvent('framenavigated', {timeout: 10000}).then(() => true).catch(() => false);
  await p.evaluate(() => $('#player').pause());
  if (!(await nav)) probs.push('paused after an update: the page did not load the new version');

  console.log(probs.length ? 'UI DOWNLOAD PROBLEMS\n' + probs.join('\n') : 'UI DOWNLOAD OK');
  await b.close();
})();
