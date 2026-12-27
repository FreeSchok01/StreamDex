/* CorsairDex Juice: lebendige See, 5 Häfen, Sounds, Effekte */
(() => {
const $ = s => document.querySelector(s);
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

/* Sound */
let ac, muted = false;
try { muted = localStorage.getItem('cd_mute') === '1'; } catch {}
function tone(freq, dur = .12, type = 'triangle', delay = 0, end = freq) {
  if (muted) return;
  try {
    ac = ac || new AudioContext(); ac.resume();
    const t = ac.currentTime + delay, o = ac.createOscillator(), g = ac.createGain();
    o.type = type; o.frequency.setValueAtTime(freq, t);
    o.frequency.exponentialRampToValueAtTime(end, t + dur);
    g.gain.setValueAtTime(.09, t); g.gain.exponentialRampToValueAtTime(.001, t + dur);
    o.connect(g).connect(ac.destination); o.start(t); o.stop(t + dur);
  } catch {}
}
const mute = document.createElement('button');
mute.className = 'juice-mute';
const label = () => { mute.textContent = muted ? '🔇' : '🔊'; mute.setAttribute('aria-label', muted ? 'Ton einschalten' : 'Ton ausschalten'); };
mute.onclick = () => { muted = !muted; try { localStorage.setItem('cd_mute', muted ? '1' : '0'); } catch {} label(); tone(660); };
label(); document.body.append(mute);

/* Lebendige See mit Tag/Nacht und Sturm */
const cv = document.createElement('canvas'); cv.id = 'sea'; document.body.prepend(cv);
const x = cv.getContext('2d'); let W, H;
const size = () => { W = cv.width = innerWidth; H = cv.height = innerHeight; };
addEventListener('resize', () => { size(); if (calm) draw(0); }); size();
function draw(ms) {
  const t = ms / 1000, h = new Date().getHours(), night = h < 7 || h >= 19;
  const storm = /sturm|gewitter|regen/i.test($('#weather-badge')?.textContent || '');
  const sky = x.createLinearGradient(0, 0, 0, H);
  const c = storm ? ['#0a0f16', '#26323f'] : night ? ['#060b1c', '#1b2d52'] : ['#123a63', '#c9774a'];
  sky.addColorStop(0, c[0]); sky.addColorStop(.75, c[1]); x.fillStyle = sky; x.fillRect(0, 0, W, H);
  if (night && !storm) for (let i = 0; i < 70; i++) {
    x.fillStyle = `rgba(255,255,255,${.3 + .3 * Math.sin(t + i)})`;
    x.fillRect((i * 197) % W, (i * 89) % (H * .55), 2, 2);
  }
  x.fillStyle = night ? '#f3edd2' : '#ffd27a'; x.globalAlpha = storm ? .15 : .9;
  x.beginPath(); x.arc(W * .84, H * .18, 34, 0, 7); x.fill(); x.globalAlpha = 1;
  const wave = (y, amp, speed, color) => {
    x.fillStyle = color; x.beginPath(); x.moveTo(0, H);
    for (let i = 0; i <= W + 20; i += 20) x.lineTo(i, y + Math.sin(i / 130 + t * speed) * amp * (storm ? 2.4 : 1));
    x.lineTo(W, H); x.fill();
  };
  wave(H * .76, 8, .7, '#123c52');
  // Schiff
  x.save(); x.translate((t * 14 + W * .15) % (W + 160) - 80, H * .76 + Math.sin(t * 1.4) * 5);
  x.rotate(Math.sin(t) * (storm ? .14 : .05)); x.fillStyle = '#05090d';
  x.beginPath(); x.moveTo(-45, -12); x.lineTo(48, -12); x.lineTo(30, 10); x.lineTo(-30, 10); x.fill();
  x.fillRect(-2, -78, 4, 68);
  x.beginPath(); x.moveTo(4, -70); x.quadraticCurveTo(42, -46, 4, -20); x.moveTo(-4, -62); x.quadraticCurveTo(-34, -42, -4, -22); x.fill();
  x.restore();
  wave(H * .82, 12, 1.1, '#0d2c3f'); wave(H * .9, 14, 1.6, '#081c2a');
  if (storm) { x.strokeStyle = 'rgba(180,200,230,.35)'; x.beginPath();
    for (let i = 0; i < 120; i++) { const rx = (i * 131 + t * 300) % W, ry = (i * 71 + t * 900) % H; x.moveTo(rx, ry); x.lineTo(rx - 4, ry + 14); }
    x.stroke(); }
}
let last = 0;
const loop = ms => { if (ms - last > 33) { draw(ms); last = ms; } requestAnimationFrame(loop); };
calm ? draw(0) : requestAnimationFrame(loop);

/* 21 Tabs in 5 Häfen */
const groups = {
  '🧭 Auf See': ['voyage', 'expedition', 'fish', 'naval', 'raid', 'boss'],
  '🏝️ Heimat': ['island', 'ships', 'craft', 'research'],
  '🏴 Bande': ['empire', 'crew', 'faction', 'ranks'],
  '💰 Beute': ['inventory', 'shop', 'market', 'collection'],
  '👤 Logbuch': ['quests', 'profile', 'achievements', 'activity'],
};
const tabs = [...document.querySelectorAll('.tab[data-tab]')];
if (tabs.length) {
  const bar = document.createElement('nav'); bar.className = 'harbors';
  const show = name => {
    [...bar.children].forEach(b => b.classList.toggle('active', b.textContent === name));
    tabs.forEach(t => t.hidden = !groups[name].includes(t.dataset.tab));
  };
  Object.entries(groups).forEach(([name, ids]) => {
    const b = document.createElement('button'); b.textContent = name;
    b.onclick = () => { show(name); tone(440); tabs.find(t => t.dataset.tab === ids[0])?.click(); };
    bar.append(b);
  });
  tabs[0].parentElement.before(bar); show('🧭 Auf See');
}

/* Effekte */
function burst(px, py, color, n = 60) {
  if (calm) return;
  for (let i = 0; i < n; i++) {
    const p = document.createElement('i'); p.className = 'spark';
    p.style.cssText = `left:${px}px;top:${py}px;background:${color}`;
    document.body.append(p);
    const a = Math.random() * 6.28, d = 60 + Math.random() * 220;
    p.animate([{ transform: 'none', opacity: 1 }, { transform: `translate(${Math.cos(a) * d}px,${Math.sin(a) * d + 90}px) rotate(400deg)`, opacity: 0 }],
      { duration: 700 + Math.random() * 700, easing: 'cubic-bezier(.15,.7,.4,1)' }).onfinish = () => p.remove();
  }
}
const hook = (name, fn) => { const old = window[name]; if (old) window[name] = function (...a) { return fn(old.bind(this), ...a); }; };

let prev = null, owner = null;
hook('renderResources', old => {
  old(); if (!user) return;
  const keys = ['dublonen', 'rum', 'holz', 'kanonen'], chips = document.querySelectorAll('.res-chip');
  const who = user.username || user.id;
  if (prev && owner === who) keys.forEach((k, i) => {
    const d = user[k] - prev[k]; if (!d || !chips[i]) return;
    const f = document.createElement('b'); f.className = 'gain' + (d < 0 ? ' loss' : '');
    f.textContent = (d > 0 ? '+' : '') + d; chips[i].append(f);
    if (d > 0) { tone(988, .07, 'square', i * .09); tone(1319, .14, 'square', i * .09 + .07); }
  });
  owner = who; prev = Object.fromEntries(keys.map(k => [k, user[k]]));
});

hook('showChestModal', (old, name, rarity, bonus) => {
  old(name, rarity, bonus);
  const icon = $('#chest-icon'); icon.classList.add('shaking');
  [0, .25, .5].forEach(d => tone(110, .1, 'square', d));
  setTimeout(() => {
    icon.classList.remove('shaking');
    const r = icon.getBoundingClientRect(), color = getRarityColor(rarity);
    burst(r.left + r.width / 2, r.top + r.height / 2, color, /legend|verflucht/i.test(rarity) ? 140 : 60);
    [523, 659, 784, 1047].forEach((f, i) => tone(f, .25, 'triangle', i * .09));
  }, 920);
});

hook('fireBoss', old => {
  tone(160, .5, 'sawtooth', 0, 35);
  if (!calm) $('#app').animate([0, -12, 10, -6, 3, 0].map(v => ({ transform: `translateX(${v}px)` })), { duration: 380 });
  burst(innerWidth / 2, innerHeight / 2, '#ff8a2a', 40);
  return old();
});

/* Meldung, wenn die Kaperfahrt zurück ist */
document.addEventListener('click', e => {
  if (e.target.closest('#route-cards') && window.Notification?.permission === 'default') Notification.requestPermission();
});
const title = document.title; let told = false;
setInterval(() => {
  const box = $('#exp-box'), ready = !!box && !box.classList.contains('hidden') && !$('#btn-claim').disabled;
  if (ready && !told) {
    [784, 988, 1319].forEach((f, i) => tone(f, .2, 'triangle', i * .12));
    if (document.hidden && window.Notification?.permission === 'granted') new Notification('CorsairDex', { body: 'Deine Kaperfahrt ist zurück!' });
  }
  told = ready; document.title = ready ? '⚓ Beute bereit!' : title;
}, 1000);
})();
