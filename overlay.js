/* CorsairDex – OBS Overlay */
const ticker = document.getElementById('ticker');
const bossOverlay = document.getElementById('boss-overlay');
const bossTitle = document.getElementById('boss-title');
const bossHpText = document.getElementById('boss-hp-text');
const bossFill = document.getElementById('boss-fill');

function addTicker(text, severity = '') {
  const el = document.createElement('div');
  el.className = 'ticker-item ' + severity;
  el.textContent = text;
  ticker.appendChild(el);
  setTimeout(() => el.remove(), 6000);
}

const shooters = {};
const board = document.createElement('div');
board.style.cssText = 'margin-top:10px;font:600 15px Montserrat,sans-serif;color:#e8eef4;white-space:pre-line';
bossOverlay.appendChild(board);
function ranking() {
  return Object.entries(shooters).sort((a, b) => b[1] - a[1]).slice(0, 5)
    .map(([n, d], i) => `${['🥇','🥈','🥉','4.','5.'][i]} ${n}: ${d}`).join('\n');
}
function showBoss(type, hp, maxHp) {
  bossOverlay.classList.add('active');
  bossTitle.textContent = type === 'kraken' ? '🦑 KRAKEN' : '👻 GEISTERSCHIFF';
  bossHpText.textContent = `${hp} / ${maxHp}`;
  bossFill.style.width = (100 * hp / Math.max(1, maxHp)) + '%';
}

function hideBoss() {
  bossOverlay.classList.remove('active');
}

function updateBossHp(hp, maxHp, damage, by) {
  bossHpText.textContent = `${hp} / ${maxHp}`;
  bossFill.style.width = (100 * hp / Math.max(1, maxHp)) + '%';
  if (damage) {
    const float = document.createElement('div');
    float.className = 'dmg-float';
    float.textContent = `-${damage}`;
    float.style.left = (40 + Math.random() * 40) + '%';
    float.style.top = '40%';
    bossOverlay.style.position = 'fixed';
    bossOverlay.appendChild(float);
    setTimeout(() => float.remove(), 1200);
  }
}

function connect() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws/overlay`);

  ws.onopen = () => console.log('[Overlay] connected');

  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      switch (msg.type) {
        case 'alert':
          addTicker(msg.text, msg.severity || '');
          break;
        case 'boss_start':
          Object.keys(shooters).forEach(k => delete shooters[k]); board.textContent = '';
          showBoss(msg.boss_type, msg.hp, msg.max_hp);
          addTicker(msg.name + ' ist erschienen! Feuert!', 'boss');
          break;
        case 'boss_damage':
          shooters[msg.by] = (shooters[msg.by] || 0) + msg.damage; board.textContent = ranking();
          updateBossHp(msg.hp, msg.max_hp, msg.damage, msg.by);
          break;
        case 'boss_dead':
          setTimeout(hideBoss, 12000);
          bossTitle.textContent = '🏆 BESIEGT';
          bossFill.style.width = '0%';
          addTicker(`🏆 Boss besiegt von ${msg.killer}!`, 'boss_kill');
          break;
      }
    } catch (e) {
      console.error(e);
    }
  };

  ws.onclose = () => {
    console.log('[Overlay] disconnected, retry…');
    setTimeout(connect, 2500);
  };

  // Keepalive
  setInterval(() => {
    if (ws.readyState === 1) ws.send('ping');
  }, 25000);
}

// Initial boss state
fetch('/api/boss')
  .then(r => r.json())
  .then(boss => {
    if (boss.active) showBoss(boss.boss_type, boss.hp, boss.max_hp);
  })
  .catch(() => {});

connect();
