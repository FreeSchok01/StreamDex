const API = (window.CORSAIRDEX && window.CORSAIRDEX.API_BASE) || '';
let token = localStorage.getItem('cd_token') || '', user = null, ws = null;
function toast(msg, type = '') {
  const el = document.createElement('div'); el.className = 'toast ' + type; el.textContent = msg;
  document.getElementById('toasts')?.appendChild(el); setTimeout(() => el.remove(), 3500);
}
async function api(path, opts = {}) {
  const res = await fetch(API + path, { headers: { 'Content-Type': 'application/json' }, ...opts });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : res.statusText);
  return data;
}


function showTwitchErrorFromUrl() {
  const params = new URLSearchParams(location.search);
  if (!params.get('error')) return false;
  history.replaceState({}, '', location.pathname);
  toast('Twitch: ' + (params.get('error_description') || params.get('error')), 'fail');
  return true;
}
async function handleTwitchReturn() {
  const params = new URLSearchParams(location.hash.slice(1));
  const tt = params.get('twitch_token');
  if (!tt) return false;
  localStorage.setItem('cd_token', tt);
  token = tt;
  history.replaceState({}, '', location.pathname);
  try {
    user = await api('/api/me?token=' + encodeURIComponent(token));
    if (typeof showApp === 'function') showApp();
    if (typeof renderAll === 'function') renderAll();
    return true;
  } catch (e) {
    localStorage.removeItem('cd_token'); token = '';
    return false;
  }
}
async function restoreSession() {
  if (!token) return false;
  try {
    user = await api('/api/me?token=' + encodeURIComponent(token));
    if (typeof showApp === 'function') showApp();
    if (typeof renderAll === 'function') renderAll();
    return true;
  } catch (e) {
    localStorage.removeItem('cd_token'); token = '';
    return false;
  }
}
async function loginWithTwitch() {
  try {
    const cfg = await api('/api/auth/config');
    if (!cfg.twitch_enabled) {
      toast('Twitch nicht konfiguriert (CLIENT_ID/SECRET).', 'fail');
      return;
    }
  } catch (e) {}
  window.location.href = '/auth/twitch';
}

function logout() {
  token = ''; user = null;
  localStorage.removeItem('cd_token');
  if (ws) ws.close();
  document.getElementById('app').classList.add('hidden');
  document.getElementById('login-screen').classList.remove('hidden');
  /* no auto oauth */
}

function showApp() {
  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('app').classList.remove('hidden');
  document.getElementById('user-label').textContent = user.display_name;
  renderAll(); connectWs(); loadBoss(); loadWorld(); createEmpireIfNeeded();
}

function renderAll() {
  loadCodes();
  if (!user) return;
  document.getElementById('resources').innerHTML = `
    <div class="res-chip">🪙 <strong>${user.dublonen}</strong></div>
    <div class="res-chip">🍾 <strong>${user.rum}</strong></div>
    <div class="res-chip">🪵 <strong>${user.holz}</strong></div>
    <div class="res-chip">💣 <strong>${user.kanonen}</strong></div>`;
  document.getElementById('ship-level').textContent = user.ship_level;
  document.getElementById('zone-label').textContent = user.zone === 'sturmsee' ? 'Sturmsee' : 'Goldküste';
  const pill = document.getElementById('live-pill');
  if (user.is_live) { pill.textContent = '🔴 LIVE'; pill.className = 'status-pill live'; }
  else { pill.textContent = 'OFFLINE'; pill.className = 'status-pill offline'; }
  document.getElementById('btn-prot').textContent = user.raid_protection ? '🛡 Raid-Schutz AN' : '🛡 Raid-Schutz AUS';
}

async function toggleLive() {
  try {
    const data = await api('/api/streamer/live', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderAll();
    toast(user.is_live ? 'LIVE aktiv (+25% Beute)' : 'LIVE aus', 'success');
  } catch (e) { toast(e.message, 'fail'); }
}

async function toggleZone() {
  try {
    const data = await api('/api/streamer/zone', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderAll();
    toast('Zone: ' + (user.zone === 'sturmsee' ? 'Sturmsee' : 'Goldküste'));
  } catch (e) { toast(e.message, 'fail'); }
}

async function toggleProt() {
  try {
    const data = await api('/api/streamer/protection', { method: 'POST', body: JSON.stringify({ token }) });
    user.raid_protection = data.raid_protection; renderAll();
    toast(data.raid_protection ? 'Raid-Schutz an' : 'Raid-Schutz aus');
  } catch (e) { toast(e.message, 'fail'); }
}

async function startBoss(type) {
  try {
    const data = await api('/api/streamer/boss', { method: 'POST', body: JSON.stringify({ token, boss_type: type }) });
    toast(type + ' gerufen!', 'success');
    updateBossUI(data.boss);
  } catch (e) { toast(e.message, 'fail'); }
}

async function dropChest(rarity) {
  try {
    const data = await api('/api/streamer/drop', { method: 'POST', body: JSON.stringify({ token, rarity }) });
    toast(`${data.dropped} Kisten (${rarity}) verteilt!`, 'success');
  } catch (e) { toast(e.message, 'fail'); }
}

async function setWeather(w) {
  try {
    await api('/api/streamer/weather', { method: 'POST', body: JSON.stringify({ token, weather: w }) });
    toast('Wetter: ' + w, 'success');
    loadWorld();
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadBoss() {
  try { updateBossUI(await api('/api/boss')); } catch (e) {}
}

function updateBossUI(boss) {
  const wrap = document.getElementById('boss-bar-wrap');
  if (boss && boss.active) {
    wrap.classList.add('active');
    const names = { kraken: '🦑 Kraken', geisterschiff: '👻 Geisterschiff', leviathan: '🐋 Leviathan' };
    document.getElementById('boss-name').textContent = names[boss.boss_type] || names[boss.type] || 'Boss';
    const hp = boss.hp, max = boss.max_hp;
    document.getElementById('boss-hp-text').textContent = `${hp} / ${max}`;
    document.getElementById('boss-fill').style.width = (100 * hp / Math.max(1, max)) + '%';
  } else wrap.classList.remove('active');
}

async function loadWorld() {
  try {
    const w = await api('/api/world');
    document.getElementById('weather-badge').textContent = w.weather_label || w.weather;
    const gs = document.getElementById('goal-status');
    if (gs) gs.textContent = (w.goal_label || 'Ziel') + ': ' + (w.goal_progress||0) + ' / ' + (w.goal||0);
  } catch (e) {}
}




async function setGoal(n) {
  try {
    const data = await api('/api/streamer/goal', { method: 'POST', body: JSON.stringify({ token, goal: n, label: 'Crew-Beute diese Woche' }) });
    toast('Wochenziel gesetzt: ' + n, 'success');
    loadWorld();
  } catch (e) { toast(e.message, 'fail'); }
}


async function createEmpireIfNeeded() {
  try {
    let data = await api('/api/empire?token=' + token);
    if (!data.empire) {
      const name = prompt('Name deiner Flotte:', 'Flotte ' + (user.display_name||''));
      if (!name) return;
      data = await api('/api/empire/create', { method: 'POST', body: JSON.stringify({ token, name }) });
      data = { empire: data.empire, is_owner: true };
    }
    const emp = data.empire;
    document.getElementById('empire-streamer-box').innerHTML =
      `<strong>${emp.name}</strong> · Lvl ${emp.level} · ${emp.member_count} Mitglieder<br>
       Code: <code style="color:var(--gold)">${emp.invite_code}</code><br>
       Link: <code style="color:var(--gold)">${location.origin}${emp.invite_url}</code><br>
       Schatzkammer: ${emp.treasury}🪙`;
  } catch (e) { toast(e.message, 'fail'); }
}
function connectWs() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'boss_start' || msg.type === 'boss_damage' || msg.type === 'boss_dead') loadBoss();
      if (msg.type === 'weather') document.getElementById('weather-badge').textContent = msg.label || msg.weather;
    } catch (e) {}
  };
  ws.onclose = () => setTimeout(connectWs, 3000);
}

(async function init() {
  if (showTwitchErrorFromUrl()) return;
  if (await handleTwitchReturn()) return;
  if (await restoreSession()) return;

  if (token) {
    try { user = await api('/api/me?token=' + token); showApp(); return; }
    catch (e) { localStorage.removeItem('cd_token'); token = ''; }
  }
  /* no auto oauth */
})();


async function createCode(effect) {
  try {
    const d = await api('/api/streamer/codes', { method: 'POST', body: JSON.stringify({ token, effect }) });
    toast(d.msg || ('Code: ' + d.code), 'success');
    // copy-friendly
    if (d.code && navigator.clipboard) {
      try { await navigator.clipboard.writeText(d.code); toast('Code kopiert: ' + d.code); } catch(e) {}
    }
    loadCodes();
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadCodes() {
  try {
    const d = await api('/api/streamer/codes?token=' + token);
    const q = document.getElementById('code-quota');
    if (q) q.innerHTML = `<div class="res-chip">Woche <strong>${d.week_key}</strong></div>
      <div class="res-chip">Codes <strong>${d.used_quota}/${d.max_quota}</strong></div>
      <div class="res-chip">Frei <strong>${d.remaining}</strong></div>
      <div class="res-chip">Eingelöst <strong>${d.redeemed_count}</strong></div>`;
    const box = document.getElementById('codes-list');
    if (!box) return;
    box.innerHTML = '';
    (d.codes || []).forEach(c => {
      const row = document.createElement('div');
      row.className = 'target-row';
      row.innerHTML = `<div class="info"><strong style="letter-spacing:1px">${c.code}</strong>
        <div class="text-dim">${c.effect}${c.redeemed ? ' · ✓ ' + (c.redeemer||'') : ' · offen'}</div></div>
        ${c.redeemed ? '<span class="text-dim">eingelöst</span>' : '<button class="btn btn-ghost btn-sm" onclick="navigator.clipboard.writeText(\''+c.code+'\')">Kopieren</button>'}`;
      box.appendChild(row);
    });
    if (!(d.codes||[]).length) box.innerHTML = '<p class="text-dim">Noch keine Codes diese Woche.</p>';
  } catch (e) { console.warn(e); }
}

async function empireGift(amount) {
  try {
    const d = await api('/api/empire/gift', { method: 'POST', body: JSON.stringify({ token, amount }) });
    toast(d.msg, 'success');
    if (d.user) { user = d.user; renderAll(); }
  } catch (e) { toast(e.message, 'fail'); }
}
