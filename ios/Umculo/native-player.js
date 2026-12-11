// Umculo for iPhone 0.2: the page's <audio id="player"> plays in the app's native player (NativePlayer.swift).
// Injected at document start. The page keeps all its logic (queue, mixes, song finder, the lock screen's song): its
// player element just hands play/pause/seek/load to the app, and the app sends back the time, length and media events.
// navigator.mediaSession (the lock screen) goes to the app too. Video elements and other audio stay as they are.
(() => {
  if (window.__umcNative) return;
  window.__umcNative = true;
  const post = m => { try { webkit.messageHandlers.player.postMessage(m); } catch (e) {} };
  const media = Object.getOwnPropertyDescriptors(HTMLMediaElement.prototype);
  const real = (name, el, v) => v === undefined ? media[name].get.call(el) : (media[name].set ? media[name].set.call(el, v) : undefined);
  const S = new WeakMap();
  const mine = el => el instanceof HTMLAudioElement && el.id === 'player';            // the one that plays (iPhones keep one)
  const st = el => { let s = S.get(el); if (!s) S.set(el, s = {src: '', t: 0, d: NaN, paused: true, ended: false, ready: 0, rate: 1, vol: 1, err: null}); return s; };
  let current = null;                                                                  // the element the app is playing for
  const def = (name, get, set) => Object.defineProperty(HTMLAudioElement.prototype, name, {configurable: true,
    get() { return mine(this) ? get(st(this), this) : real(name, this); },
    set(v) { if (mine(this)) set ? set(st(this), v, this) : 0; else real(name, this, v); }});
  def('src', s => s.src, (s, v, el) => {
    const url = v ? new URL(v, location.href).href : '';
    Object.assign(s, {src: url, t: 0, d: NaN, ended: false, ready: 0, err: null}); current = el;
    if (url) post({cmd: 'load', url});
  });
  def('currentSrc', s => s.src);
  def('currentTime', s => s.t, (s, v, el) => { s.t = +v || 0; post({cmd: 'seek', t: s.t}); });
  def('duration', s => s.d);
  def('paused', s => s.paused);
  def('ended', s => s.ended);
  def('readyState', s => s.ready);
  def('networkState', s => s.ready ? 1 : 2);
  def('error', s => s.err);
  def('playbackRate', s => s.rate, (s, v) => { s.rate = +v || 1; post({cmd: 'rate', rate: s.rate}); });
  def('volume', s => s.vol, (s, v) => { s.vol = Math.max(0, Math.min(1, +v)); });   // the phone's volume buttons do this
  const orig = {play: HTMLMediaElement.prototype.play, pause: HTMLMediaElement.prototype.pause, load: HTMLMediaElement.prototype.load};
  HTMLAudioElement.prototype.play = function () {
    if (!mine(this)) return orig.play.call(this);
    const s = st(this); if (!s.src) return Promise.reject(new DOMException('Nothing to play', 'NotSupportedError'));
    current = this; if (s.ended) { s.ended = false; s.t = 0; post({cmd: 'seek', t: 0}); }
    const was = s.paused; s.paused = false; post({cmd: 'play'}); if (was) this.dispatchEvent(new Event('play'));
    return Promise.resolve();
  };
  HTMLAudioElement.prototype.pause = function () {
    if (!mine(this)) return orig.pause.call(this);
    const s = st(this); post({cmd: 'pause'});
    if (!s.paused) { s.paused = true; this.dispatchEvent(new Event('pause')); }
  };
  HTMLAudioElement.prototype.load = function () {
    if (!mine(this)) return orig.load.call(this);
    const s = st(this); if (s.src) post({cmd: 'load', url: s.src});
  };
  // the app -> the page: the player's state, then its events (in the order a real player sends them)
  window.__umcState = x => {
    const el = current || document.getElementById('player'); if (!el) return;
    const s = st(el);
    s.t = x.t; s.d = x.d === -1 ? Infinity : x.d === -2 ? NaN : x.d; s.ended = !!x.ended; s.ready = x.ready;
    if (x.error) s.err = {code: 4, message: x.error};
    for (const e of x.events) {
      if (e === 'pause') { if (s.paused) continue; s.paused = true; if (x.byBrowser) el._userPause = false; }
      if (e === 'play' || e === 'playing') { if (e === 'play' && !s.paused) continue; s.paused = false; }
      el.dispatchEvent(new Event(e));
    }
  };
  window.__umcNote = what => { try { plog && plog('app', what); } catch (e) {} };
  // the lock screen: the page's metadata and buttons go to the app
  const handlers = {};
  // on MediaSession's prototype, not the object: WebKit swaps navigator.mediaSession for a fresh copy when it tidies
  // memory, and a hook on the object itself was lost with it (the lock screen kept its first song; 11 Dec)
  if (navigator.mediaSession && window.MediaSession) {
    let meta = null;
    Object.defineProperty(MediaSession.prototype, 'metadata', {configurable: true, get() { return meta; }, set(m) {
      meta = m || null; if (!m) return;
      post({cmd: 'meta', title: m.title || '', artist: m.artist || '', album: m.album || '', art: (m.artwork && m.artwork[0] && m.artwork[0].src) || ''}); }});
    MediaSession.prototype.setActionHandler = function (a, f) { if (f) handlers[a] = f; else delete handlers[a]; post({cmd: 'actions', list: Object.keys(handlers)}); };
    MediaSession.prototype.setPositionState = function () {};
  }
  window.__umcAction = (a, detail) => { const f = handlers[a];
    try {
      if (f) return f({action: a, ...(detail || {})});
      if (a === 'nexttrack' && window.nextTrack) return nextTrack();       // no handler yet: the queue's next / previous song
      if (a === 'previoustrack' && window.prevTrack) return prevTrack();
      const p = document.getElementById('player'); if (!p) return;
      if (a === 'play') p.play(); else if (a === 'pause') { p._userPause = true; p.pause(); }
      else if (a === 'seekto' && detail) p.currentTime = detail.seekTime;
    } catch (e) {} };
})();
