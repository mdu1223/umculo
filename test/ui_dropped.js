// Nightly review 29 Dec: the connection dropped in the middle of a mix from the library (twice on 28 Dec, on a computer),
// and the player said "Couldn't play" and went to the next one. A paused one that lost its connection (a laptop going to
// sleep) started the next one by itself. Now the same one carries on where it was, and a paused one stays paused.
// A proxy here sends a long sound, cuts it off partway and refuses it for a few seconds.
// Usage: node test/ui_dropped.js OUT BASE user pass   (after v27_player.py)
const { chromium } = require('playwright'), http = require('http');
const SECS = 120, RATE = 48000, wav = Buffer.alloc(44 + SECS * RATE * 2);
wav.write('RIFF', 0); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVEfmt ', 8); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20);
wav.writeUInt16LE(1, 22); wav.writeUInt32LE(RATE, 24); wav.writeUInt32LE(RATE * 2, 28); wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34);
wav.write('data', 36); wav.writeUInt32LE(wav.length - 44, 40);
for (let i = 0; i < SECS * RATE; i++) wav.writeInt16LE(Math.round(3000 * Math.sin(i / 20)), 44 + i * 2);
(async () => {
  const [out, base, user, pass] = process.argv.slice(2), up = new URL(base), probs = [];
  let cutAt = 0, away = false;                 // cutAt: the sound breaks off at this byte; away: the server doesn't answer for it
  const srv = http.createServer((q, r) => {
    if (/^\/api\/(ndstream\/|mixstream)/.test(q.url)) {
      if (away) return q.socket.destroy();
      const m = /bytes=(\d+)-(\d*)/.exec(q.headers.range || ''), a = m ? +m[1] : 0, z = m && m[2] ? +m[2] : wav.length - 1;
      r.writeHead(m ? 206 : 200, {'Content-Type': 'audio/wav', 'Accept-Ranges': 'bytes', 'Content-Length': z - a + 1,
        ...(m ? {'Content-Range': `bytes ${a}-${z}/${wav.length}`} : {})});
      if (cutAt && z >= cutAt) { away = true; r.write(wav.subarray(a, Math.max(a, cutAt))); return setTimeout(() => q.socket.destroy(), 300); }
      return r.end(wav.subarray(a, z + 1));
    }
    const f = http.request({host: up.hostname, port: up.port, path: q.url, method: q.method, headers: q.headers}, x => { r.writeHead(x.statusCode, x.headers); x.pipe(r); });
    f.on('error', () => r.destroy()); q.pipe(f);
  });
  await new Promise(ok => srv.listen(0, '127.0.0.1', ok));
  const at = `http://127.0.0.1:${srv.address().port}`;
  const b = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']});
  const p = await (await b.newContext({serviceWorkers: 'block'})).newPage();
  p.on('pageerror', e => probs.push('PAGE ERROR ' + e.message));
  await p.goto(at + '/'); await p.waitForTimeout(1200);
  if (user && await p.$('#login:not([hidden])')) { await p.fill('#lg-user', user); await p.fill('#lg-pass', pass); await p.click('#login .btn'); await p.waitForTimeout(2000); }
  await p.evaluate(() => { window._errs = 0; for (const s of ['#player', '#player2']) $(s).addEventListener('error', () => { if ($('#player').getAttribute('src')) window._errs++; }); });
  const state = () => p.evaluate(() => ({title: pq[pi] && pq[pi].title, t: +$('#player').currentTime.toFixed(1), paused: $('#player').paused, err: $('#player').error?.code || 0, errs: window._errs, mini: $('#mini-s').textContent}));
  const start = async (mix = {}) => { away = false; cutAt = 44 + 5 * RATE * 2;
    await p.evaluate(mix => { window._errs = 0; playList([{nd_id: 'one', title: 'One', artist: 'A', duration: 120, ...mix}, {nd_id: 'two', title: 'Two', artist: 'B', duration: 120}], 0, {id: 't', name: 'T'}); }, mix); };
  const dropped = () => p.waitForFunction(() => window._errs > 0, null, {timeout: 40000}).catch(() => probs.push('the sound never broke off: the test is not testing'));

  await start(); await dropped();
  const d = await state(); console.log('dropped while playing', JSON.stringify(d));
  await p.waitForTimeout(2500); cutAt = 0; away = false;             // away a little longer, through a first try
  await p.waitForFunction(() => !$('#player').paused && $('#player').currentTime > 7, null, {timeout: 25000}).catch(() => {});
  const e = await state(); console.log('then', JSON.stringify(e));
  if (e.title !== 'One') probs.push(`the connection dropped and it went on to "${e.title}"`);
  if (e.paused || e.t < 7) probs.push('it did not carry on where it was: ' + JSON.stringify(e));
  if (e.t > 30) probs.push('it skipped ahead: ' + JSON.stringify(e));

  for (const [what, mix] of [['library', {}], ['web mix', {nd_id: undefined, mix_url: 'https://www.youtube.com/watch?v=aaaaaaaaaa1', _mix: 'yt:a'}]]) {
  await start(mix); await p.waitForFunction(() => $('#player').currentTime > 1, null, {timeout: 15000}).catch(() => {});
  await p.evaluate(() => togglePlayHere());                           // paused by the listener, then the connection goes
  if (!(await state()).errs) await p.evaluate(() => { $('#player').currentTime = 60; });
  await dropped(); await p.waitForTimeout(1500); cutAt = 0; away = false; await p.waitForTimeout(4000);
  const f = await state(); console.log(what, 'dropped while paused', JSON.stringify(f));
  if (f.title !== 'One' || !f.paused) probs.push('paused, and it started playing by itself: ' + JSON.stringify(f));
  await p.evaluate(() => togglePlayHere()); const t0 = f.t;
  await p.waitForFunction(t => !$('#player').paused && $('#player').currentTime > t + 1, t0, {timeout: 15000}).catch(() => probs.push('play did not carry it on after the drop'));
  const g = await state(); console.log('play pressed', JSON.stringify(g)); if (g.title !== 'One') probs.push('play went to another song');
  }
  await p.screenshot({ path: `${out}/dropped.png` });
  await p.evaluate(() => $('#player').pause());
  console.log(probs.length ? 'UI DROPPED PROBLEMS\n' + probs.join('\n') : 'UI DROPPED OK');
  await b.close(); srv.close(); process.exit(0);
})();
