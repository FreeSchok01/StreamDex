const API = (window.CORSAIRDEX && window.CORSAIRDEX.API_BASE) || '';
let token = localStorage.getItem('cd_token') || '', user = null, ws = null;
let currentExp = null, timerInterval = null, invCache = [], invFilter = 'all', lbCache = {}, lbKey = 'gold';



function dauer(s) {
  return s < 90 ? s + ' s' : s < 5400 ? Math.round(s / 60) + ' Min.' : (s / 3600).toFixed(1).replace('.', ',') + ' Std.';
}
async function handleTwitchReturn() {
  /** OAuth success: ?twitch_token=...  — never starts a new login. */
  const params = new URLSearchParams(location.hash.slice(1));
  const tt = params.get('twitch_token');
  if (!tt) return false;
  localStorage.setItem('cd_token', tt);
  token = tt;
  history.replaceState({}, '', location.pathname);
  try {
    user = await api('/api/me?token=' + encodeURIComponent(token));
    showApp();
    const invite = localStorage.getItem('cd_invite');
    if (invite) {
      localStorage.removeItem('cd_invite');
      api('/api/empire/join', { method: 'POST', body: JSON.stringify({ token, code: invite }) })
        .then(() => toast('Du bist der Flotte beigetreten!', 'success')).catch(e => toast(e.message, 'fail'));
    }
    if (typeof connectWs === 'function') connectWs();
    if (typeof startTimerPoll === 'function') startTimerPoll();
    if (typeof showTip === 'function') showTip();
    return true;
  } catch (e) {
    localStorage.removeItem('cd_token');
    token = '';
    toast(e.message || 'Login fehlgeschlagen', 'fail');
    return false;
  }
}

function showTwitchErrorFromUrl() {
  /** Twitch sent us back with ?error=... — show it and DO NOT retry. */
  const params = new URLSearchParams(location.search);
  const err = params.get('error');
  if (!err) return false;
  const desc = params.get('error_description') || err;
  history.replaceState({}, '', location.pathname);
  const hint = document.getElementById('twitch-hint');
  let msg = 'Twitch-Fehler: ' + desc;
  if (err === 'redirect_mismatch') {
    msg = 'Redirect-URI stimmt nicht mit der Twitch-Console überein. '
      + 'Trage exakt die URL aus /api/auth/config (Feld redirect_uri) bei Twitch ein '
      + '(http vs 127.0.0.1, Port, kein Slash-Unterschied).';
  }
  if (hint) hint.innerHTML = msg;
  toast(msg, 'fail');
  return true;
}

async function restoreSession() {
  if (!token) return false;
  try {
    user = await api('/api/me?token=' + encodeURIComponent(token));
    showApp();
    const invite = localStorage.getItem('cd_invite');
    if (invite) {
      localStorage.removeItem('cd_invite');
      api('/api/empire/join', { method: 'POST', body: JSON.stringify({ token, code: invite }) })
        .then(() => toast('Du bist der Flotte beigetreten!', 'success')).catch(e => toast(e.message, 'fail'));
    }
    if (typeof connectWs === 'function') connectWs();
    if (typeof startTimerPoll === 'function') startTimerPoll();
    if (typeof showTip === 'function') showTip();
    return true;
  } catch (e) {
    localStorage.removeItem('cd_token');
    token = '';
    return false;
  }
}

async function loginWithTwitch() {
  /** ONLY on button click. */
  try {
    const cfg = await api('/api/auth/config');
    if (!cfg.twitch_enabled) {
      toast('Twitch ist noch nicht konfiguriert (TWITCH_CLIENT_ID / SECRET).', 'fail');
      const hint = document.getElementById('twitch-hint');
      if (hint) hint.textContent = 'Setze TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET und PUBLIC_BASE_URL.';
      return;
    }
    const hint = document.getElementById('twitch-hint');
    if (hint && cfg.redirect_uri) {
      hint.textContent = 'Redirect-URI (muss 1:1 in Twitch stehen): ' + cfg.redirect_uri;
    }
  } catch (e) {}
  // go to Twitch
  window.location.href = '/auth/twitch';
}

async function showAuthHintOnLoad() {
  try {
    const cfg = await api('/api/auth/config');
    const hint = document.getElementById('twitch-hint');
    if (!hint) return;
    if (!cfg.twitch_enabled) {
      hint.textContent = 'Twitch-Keys fehlen auf dem Server.';
    } else {
      hint.textContent = 'Klicke auf den Button. Redirect-URI: ' + (cfg.redirect_uri || '');
    }
  } catch (e) {}
}


function toast(msg, type = '') {
  const el = document.createElement('div');
  el.className = 'toast ' + type;
  el.textContent = msg;
  document.getElementById('toasts').appendChild(el);
  setTimeout(() => el.remove(), 4500);
}

function showAchievements(list) {
  if (!list || !list.length) return;
  list.forEach(a => toast(`${a.icon || '🎖'} Erfolg: ${a.name}`, 'legendary'));
}

async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : (data.detail?.[0]?.msg || res.statusText));
  return data;
}

function rarityClass(r) { return 'r-' + (r || 'gewöhnlich'); }
function getRarityColor(r) {
  return { gewöhnlich:'#9aa5b1', selten:'#3b82f6', episch:'#a855f7', legendär:'#f59e0b', verflucht:'#ef4444' }[r] || '#fff';
}

function logout() {
  token = ''; user = null;
  localStorage.removeItem('cd_token');
  if (ws) ws.close();
  document.getElementById('app').classList.add('hidden');
  document.getElementById('login-screen').classList.remove('hidden');
  /* no auto oauth */
}

async function showApp() {
  startTimerPoll();
  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('app').classList.remove('hidden');
  const title = user.title ? ` · ${user.title}` : '';
  document.getElementById('user-label').textContent = user.display_name + title;
  renderResources();
  connectWs();
  await loadRoutes();
  await refreshAll();
  loadWorld();
}

function renderResources() {
  if (!user) return;
  document.getElementById('resources').innerHTML = `
    <div class="res-chip">🪙 <strong>${user.dublonen}</strong> Dublonen</div>
    <div class="res-chip">🍾 <strong>${user.rum}</strong> Rum</div>
    <div class="res-chip">🪵 <strong>${user.holz}</strong> Holz</div>
    <div class="res-chip">💣 <strong>${user.kanonen}</strong> Kugeln</div>
    <div class="res-chip">🔥 Streak <strong>${user.login_streak || 0}</strong></div>
  `;
  document.getElementById('ship-level').textContent = user.ship_level;
  document.getElementById('ship-xp').textContent = user.xp || 0;
  const s = user.ship_stats || {};
  document.getElementById('ship-stats-label').textContent =
    `⚡${s.speed_pct || 0}% · 💥${s.firepower || 0} · 📦${s.cargo || 0}`;
  const repEl = document.getElementById('rep-label');
  if (repEl) repEl.textContent = `🏅 ${user.rep_rank || ''} (${user.reputation || 0}) · 🗺️ ${user.map_pieces || 0}/${user.map_needed || 5}`;
  const c = user.next_upgrade_cost || {};
  document.getElementById('upgrade-cost').textContent =
    `Nächstes Upgrade: ${c.dublonen || '?'}🪙 ${c.holz || '?'}🪵 ${c.rum || '?'}🍾`;
  const dailyBtn = document.getElementById('btn-daily');
  if (user.daily_claimed) {
    dailyBtn.disabled = true;
    dailyBtn.textContent = '✓ Tagesbonus abgeholt';
  } else {
    dailyBtn.disabled = false;
    dailyBtn.textContent = '🎁 Tagesbonus';
  }
}

document.querySelectorAll('.tab[data-tab]').forEach(tab => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.tab[data-tab]').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById('tab-' + tab.dataset.tab).classList.add('active');
    const t = tab.dataset.tab;
    if (t === 'inventory') loadInventory();
    if (t === 'raid') loadTargets();
    if (t === 'market') loadMarket();
    if (t === 'boss') loadBoss();
    if (t === 'ranks') loadLeaderboard();
    if (t === 'achievements') loadAchievements();
    if (t === 'activity') loadActivity();
    if (t === 'quests') { loadQuests(); loadCalendar(); updateMapUI(); }
    if (t === 'island') loadIsland();
    if (t === 'empire') loadEmpire();
    if (t === 'crew') loadCrew();
    if (t === 'craft') loadCraft();
    if (t === 'research') loadResearch();
    if (t === 'ships') loadShips();
    if (t === 'fish') {}
    if (t === 'naval') loadNaval();
    if (t === 'faction') loadFactions();
    if (t === 'shop') loadShop();
    if (t === 'profile') loadProfile();
    if (t === 'collection') loadCollection();
  });
});

let selectedRegion = null;
async function loadRoutes() {
  try {
    try {
      const regs = await api('/api/regions');
      const rf = document.getElementById('region-filter');
      if (rf && !rf.dataset.ready) {
        rf.dataset.ready = '1';
        const all = document.createElement('button');
        all.className = 'tab active'; all.textContent = 'Alle';
        all.onclick = () => { selectedRegion = null; document.querySelectorAll('#region-filter .tab').forEach(x=>x.classList.remove('active')); all.classList.add('active'); loadRoutes(); };
        rf.appendChild(all);
        regs.forEach(reg => {
          const b = document.createElement('button');
          b.className = 'tab'; b.textContent = reg.name + ' (' + reg.routes + ')';
          b.onclick = () => { selectedRegion = reg.id; document.querySelectorAll('#region-filter .tab').forEach(x=>x.classList.remove('active')); b.classList.add('active'); loadRoutes(); };
          rf.appendChild(b);
        });
      }
    } catch(e) {}
    try {
      const ev = await api('/api/event/roll', { method: 'POST', body: JSON.stringify({ token }) });
      const ban = document.getElementById('world-event-banner');
      if (ban && ev.event) ban.innerHTML = `🌍 <strong>${ev.event.name}</strong> – ${ev.event.desc}`;
    } catch(e) {}
    const q = selectedRegion ? ('?region=' + selectedRegion) : '';
    const routes = await api('/api/routes' + q);
    const box = document.getElementById('route-cards');
    box.innerHTML = '';
    routes.forEach(r => {
      let locked = user && user.ship_level < r.min_level;
      if (r.special) locked = !(user && user.treasure_ready);
      const div = document.createElement('div');
      div.className = 'route-card';
      if (locked) div.style.opacity = '0.45';
      const special = r.special ? ' · 🗺️' : '';
      div.innerHTML = `<h3>${r.name}${special}</h3><p>${r.desc || ''}<br>${r.special ? 'Karte nötig' : 'Lvl '+r.min_level+'+'} · ${dauer(r.duration)} · XP ${r.xp}</p>`;
      if (!locked) div.onclick = () => startExp(r.key);
      else div.onclick = () => toast(r.special ? 'Schatzkarte zusammensetzen!' : `Schiff Level ${r.min_level} nötig`, 'fail');
      box.appendChild(div);
    });
  } catch (e) { toast(e.message, 'fail'); }
}

async function startExp(route) {
  try {
    const data = await api('/api/expedition/start', { method: 'POST', body: JSON.stringify({ token, route }) });
    currentExp = data.expedition;
    showExp();
    toast(`Kaperfahrt: ${data.expedition.route_name}`);
    // ship leaves harbor – refresh island scene if visible
    if (document.getElementById('tab-island')?.classList.contains('active')) loadIsland();
    else {
      // subtle toast flavor
      toast('⛵ Schiff legt vom Hafen ab…');
    }
  } catch (e) { toast(e.message, 'fail'); }
}

function showExp() {
  if (!currentExp) { document.getElementById('exp-box').classList.add('hidden'); return; }
  document.getElementById('exp-box').classList.remove('hidden');
  document.getElementById('exp-name').textContent = currentExp.route_name || currentExp.route;
  startTimer();
}

function startTimer() {
  if (timerInterval) clearInterval(timerInterval);
  const end = Date.now() + (currentExp.remaining * 1000);
  const tick = () => {
    const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    currentExp.remaining = left;
    const m = String(Math.floor(left / 60)).padStart(2, '0');
    const s = String(left % 60).padStart(2, '0');
    document.getElementById('exp-timer').textContent = `${m}:${s}`;
    const btn = document.getElementById('btn-claim');
    if (left <= 0) { btn.disabled = false; btn.textContent = '🏴 Beute beanspruchen'; clearInterval(timerInterval); }
    else { btn.disabled = true; btn.textContent = 'Unterwegs…'; }
  };
  tick();
  timerInterval = setInterval(tick, 250);
}

async function claimExp() {
  if (!currentExp) return;
  try {
    const data = await api('/api/expedition/claim', { method: 'POST', body: JSON.stringify({ token, expedition_id: currentExp.id }) });
    user = data.user; renderResources();
    currentExp = null;
    document.getElementById('exp-box').classList.add('hidden');
    if (data.failed) toast(`Gescheitert! -${data.loss} Dublonen`, 'fail');
    else {
      const l = data.loot;
      toast(`+${l.dublonen}🪙 +${l.rum}🍾 +${l.holz}🪵 +${l.xp || 0}XP`, 'success');
      (data.new_items || []).forEach(it => toast(`Gefunden: ${it.name} (${it.rarity})`, 'legendary'));
    }
    showAchievements(data.new_achievements);
    loadInventory();
    if (document.getElementById('tab-island')?.classList.contains('active')) loadIsland();
    else if (!data.failed) toast('⛵ Schiff kehrt in den Hafen zurück');
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadExpeditions() {
  try {
    const list = await api('/api/expeditions?token=' + token);
    if (list.length) { currentExp = list[0]; showExp(); }
    else { currentExp = null; document.getElementById('exp-box').classList.add('hidden'); }
  } catch (e) {}
}

function filterInv(f) {
  invFilter = f;
  document.querySelectorAll('.filter-btn').forEach(b => b.classList.toggle('active', b.dataset.filter === f));
  renderInv();
}

function renderInv() {
  const grid = document.getElementById('inv-grid');
  const empty = document.getElementById('inv-empty');
  grid.innerHTML = '';
  let items = invCache;
  if (invFilter === 'chest') items = items.filter(i => i.is_chest && !i.opened);
  if (invFilter === 'relic') items = items.filter(i => !i.is_chest || i.opened);
  if (!items.length) { empty.classList.remove('hidden'); return; }
  empty.classList.add('hidden');
  items.forEach(it => {
    const div = document.createElement('div');
    div.className = 'inv-item ' + rarityClass(it.rarity);
    let action = '';
    if (it.is_chest && !it.opened) action = `<button class="btn btn-primary btn-sm mt-8" onclick="openChest(${it.id})">Öffnen</button>`;
    else if (!it.is_chest) action = `<button class="btn btn-ghost btn-sm mt-8" onclick="sellItem(${it.id}, '${(it.name||'').replace(/'/g,"\\'")}')">Verkaufen</button>
      <button class="btn btn-ghost btn-sm mt-8" onclick="salvageItem(${it.id})">♻️</button>`;
    else action = `<button class="btn btn-ghost btn-sm mt-8" onclick="salvageItem(${it.id})">♻️</button>`;
    const typeTag = it.item_type === 'map_piece' ? '🗺️ ' : '';
    div.innerHTML = `<div class="rar">${it.rarity}</div><div class="name">${typeTag}${it.name}</div><div class="sig">${it.signature || ''}</div>${action}`;
    grid.appendChild(div);
  });
}

async function loadInventory() {
  try {
    invCache = await api('/api/inventory?token=' + token);
    renderInv();
  } catch (e) { toast(e.message, 'fail'); }
}

async function openChest(id) {
  try {
    const data = await api('/api/chest/open', { method: 'POST', body: JSON.stringify({ token, item_id: id }) });
    user = data.user; renderResources();
    const r = data.revealed;
    showChestModal(r.name, r.rarity, r.bonus_dublonen);
    showAchievements(data.new_achievements);
    loadInventory();
  } catch (e) { toast(e.message, 'fail'); }
}

function showChestModal(name, rarity, bonus) {
  const modal = document.getElementById('chest-modal');
  document.getElementById('chest-icon').textContent = '📦';
  document.getElementById('chest-title').textContent = 'Kiste wird geöffnet…';
  document.getElementById('chest-reveal').style.display = 'none';
  document.getElementById('chest-bonus').textContent = '';
  modal.classList.add('show');
  setTimeout(() => {
    document.getElementById('chest-icon').textContent = '✨';
    document.getElementById('chest-title').textContent = 'Entdeckt!';
    const rev = document.getElementById('chest-reveal');
    rev.style.display = 'block';
    rev.textContent = name;
    rev.style.color = getRarityColor(rarity);
    document.getElementById('chest-bonus').textContent = `+${bonus} Dublonen · ${rarity}`;
  }, 900);
}
function closeChestModal() { document.getElementById('chest-modal').classList.remove('show'); }

async function sellItem(id, name) {
  const price = prompt(`Preis für "${name}" in Dublonen:`, '25');
  if (!price || isNaN(price) || +price < 1) return;
  try {
    const data = await api('/api/market/sell', { method: 'POST', body: JSON.stringify({ token, item_id: id, price: +price }) });
    toast(data.msg || 'Eingestellt');
    showAchievements(data.new_achievements);
    loadInventory(); loadMarket();
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadTargets() {
  try {
    const data = await api('/api/targets?token=' + token);
    const cd = Math.ceil(data.cooldown || 0);
    document.getElementById('raid-cd').textContent = cd > 0 ? `Cooldown: noch ${cd}s` : 'Cooldown: bereit';
    const list = document.getElementById('target-list');
    list.innerHTML = '';
    data.targets.forEach(t => {
      const row = document.createElement('div');
      row.className = 'target-row';
      const prot = t.raid_protection ? ' 🛡' : '';
      const live = t.is_live ? ' 🔴' : '';
      const title = t.title ? ` · ${t.title}` : '';
      row.innerHTML = `
        <div class="info"><strong>${t.display_name}</strong>${prot}${live}<div class="text-dim">Lvl ${t.ship_level} · ${t.dublonen}🪙 · ${t.role}${title}</div></div>
        <div class="actions">
          <button class="btn btn-sea btn-sm" onclick="doRaid(${t.id},'schleich')" ${t.raid_protection||cd>0?'disabled':''}>🤫 Schleich</button>
          <button class="btn btn-danger btn-sm" onclick="doRaid(${t.id},'tor')" ${t.raid_protection||cd>0?'disabled':''}>💥 Tor</button>
          <button class="btn btn-ghost btn-sm" onclick="doRaid(${t.id},'fliehen')">🏃 Fliehen</button>
        </div>`;
      list.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}

async function doRaid(targetId, action) {
  try {
    const data = await api('/api/raid', { method: 'POST', body: JSON.stringify({ token, target_id: targetId, action }) });
    if (data.user) { user = data.user; renderResources(); }
    toast(data.msg || data.result, data.result === 'success' ? 'success' : (data.result === 'fail' ? 'fail' : ''));
    showAchievements(data.new_achievements);
    loadTargets();
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadMarket() {
  try {
    const listings = await api('/api/market');
    const list = document.getElementById('market-list');
    const empty = document.getElementById('market-empty');
    list.innerHTML = '';
    if (!listings.length) { empty.classList.remove('hidden'); return; }
    empty.classList.add('hidden');
    listings.forEach(l => {
      const row = document.createElement('div');
      row.className = 'market-row';
      row.innerHTML = `<div><strong style="color:${getRarityColor(l.rarity)}">${l.item_name}</strong> <span class="text-dim">(${l.rarity})</span><div class="text-dim" style="font-size:0.75rem;">von ${l.seller}</div></div>
        <button class="btn btn-primary btn-sm" onclick="buyListing(${l.id})">${l.price}🪙</button>`;
      list.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}

async function buyListing(id) {
  try {
    const data = await api('/api/market/buy', { method: 'POST', body: JSON.stringify({ token, listing_id: id }) });
    user = data.user; renderResources();
    toast(data.msg, 'success');
    loadMarket(); loadInventory();
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadBoss() {
  try { updateBossUI(await api('/api/boss')); } catch (e) {}
}

function updateBossUI(boss) {
  const wrap = document.getElementById('boss-bar-wrap');
  const btn = document.getElementById('btn-fire');
  const panel = document.getElementById('boss-panel');
  if (boss && boss.active) {
    wrap.classList.add('active'); btn.disabled = false;
    const names = { kraken: '🦑 Kraken', geisterschiff: '👻 Geisterschiff', leviathan: '🐋 Leviathan' };
    document.getElementById('boss-name').textContent = names[boss.boss_type] || 'Boss';
    document.getElementById('boss-hp-text').textContent = `${boss.hp} / ${boss.max_hp}`;
    document.getElementById('boss-fill').style.width = (100 * boss.hp / Math.max(1, boss.max_hp)) + '%';
    panel.innerHTML = '<p>Boss aktiv! Feuert jetzt!</p>';
  } else {
    wrap.classList.remove('active'); btn.disabled = true;
    panel.innerHTML = '<p class="text-dim">Kein aktiver Boss. Der Kapitän kann einen rufen.</p>';
  }
}

async function fireBoss() {
  try {
    const data = await api('/api/boss/fire', { method: 'POST', body: JSON.stringify({ token }) });
    if (data.user) { user = data.user; renderResources(); }
    toast(`-${data.damage} Schaden!` + (data.killed ? ' BOSS BESIEGT!' : ''), data.killed ? 'success' : '');
    showAchievements(data.new_achievements);
    if (data.killed) loadInventory();
    loadBoss();
  } catch (e) { toast(e.message, 'fail'); }
}

async function doUpgrade() {
  try {
    const data = await api('/api/upgrade', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderResources();
    toast(data.msg, 'success');
    showAchievements(data.new_achievements);
    loadRoutes();
  } catch (e) { toast(e.message, 'fail'); }
}

async function claimDaily() {
  try {
    const data = await api('/api/daily', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderResources();
    const b = data.bonus;
    toast(`Tagesbonus: +${b.dublonen}🪙 +${b.rum}🍾 +${b.kanonen}💣 (Streak ${b.streak})`, 'success');
    showAchievements(data.new_achievements);
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadLeaderboard() {
  try {
    lbCache = await api('/api/leaderboard');
    showLb(lbKey);
  } catch (e) { toast(e.message, 'fail'); }
}

function showLb(key) {
  lbKey = key;
  document.querySelectorAll('.lb-tab').forEach(t => t.classList.toggle('active', t.dataset.lb === key));
  if (!lbCache) return;
  const list = document.getElementById('lb-list');
  list.innerHTML = '';
  const labels = { gold: '🪙', level: 'Lvl', raids: 'Raids', xp: 'XP', weekly: '📅', rep: '🏅' };
  (lbCache[key] || []).forEach((r, i) => {
    const row = document.createElement('div');
    row.className = 'target-row';
    row.innerHTML = `<div class="info"><strong>#${i+1} ${r.display_name}</strong>${r.title ? ' · '+r.title : ''}<div class="text-dim">Schiff Lvl ${r.ship_level} · ${r.role}</div></div>
      <div><strong>${labels[key]} ${r.stat}</strong></div>`;
    list.appendChild(row);
  });
}

async function loadAchievements() {
  try {
    const list = await api('/api/achievements?token=' + token);
    const grid = document.getElementById('ach-grid');
    grid.innerHTML = '';
    list.forEach(a => {
      const div = document.createElement('div');
      div.className = 'inv-item ' + (a.unlocked ? 'r-legendär' : '');
      div.style.opacity = a.unlocked ? '1' : '0.4';
      div.innerHTML = `<div style="font-size:1.6rem">${a.icon}</div><div class="name">${a.name}</div><div class="sig">${a.desc}</div>
        ${a.unlocked ? `<button class="btn btn-ghost btn-sm mt-8" onclick="equipTitle('${a.name.replace(/'/g,"\\'")}')">Titel tragen</button>` : ''}`;
      grid.appendChild(div);
    });
  } catch (e) { toast(e.message, 'fail'); }
}

async function equipTitle(name) {
  try {
    const data = await api('/api/title', { method: 'POST', body: JSON.stringify({ token, title: name }) });
    user = data.user;
    document.getElementById('user-label').textContent = user.display_name + (user.title ? ' · ' + user.title : '');
    toast('Titel angelegt: ' + name, 'success');
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadActivity() {
  try {
    const acts = await api('/api/activity');
    const list = document.getElementById('activity-list');
    list.innerHTML = '';
    if (!acts.length) { list.innerHTML = '<p class="text-dim">Noch keine Aktivität.</p>'; return; }
    acts.forEach(a => {
      const row = document.createElement('div');
      row.className = 'target-row';
      row.innerHTML = `<div class="info" style="font-size:0.88rem;">${a.text}</div>`;
      list.appendChild(row);
    });
  } catch (e) {}
}

async function loadWorld() {
  try {
    const w = await api('/api/world');
    document.getElementById('weather-badge').textContent = w.weather_label || w.weather;
  } catch (e) {}
}

function connectWs() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'boss_start' || msg.type === 'boss_damage' || msg.type === 'boss_dead') loadBoss();
      if (msg.type === 'weather') {
        document.getElementById('weather-badge').textContent = msg.label || msg.weather;
        toast('Wetter: ' + (msg.label || msg.weather));
      }
      if (msg.type === 'activity') {
        // soft update if on activity tab
      }
    } catch (e) {}
  };
  ws.onclose = () => setTimeout(connectWs, 3000);
}

async function refreshAll() {
  await loadExpeditions();
  await loadBoss();
}



async function loadQuests() {
  try {
    const me = await api('/api/me?token=' + token);
    user = me; renderResources();
    const list = document.getElementById('quest-list');
    if (!list) return;
    list.innerHTML = '';
    (me.quests || []).forEach(q => {
      const row = document.createElement('div');
      row.className = 'target-row';
      const pct = Math.min(100, Math.floor(100 * (q.progress || 0) / q.target));
      let btn = '';
      if (q.done && !q.claimed) btn = `<button class="btn btn-primary btn-sm" onclick="claimQuest('${q.id}')">Abholen</button>`;
      else if (q.claimed) btn = `<span class="text-dim">✓ Erledigt</span>`;
      else btn = `<span class="text-dim">${q.progress || 0}/${q.target}</span>`;
      row.innerHTML = `<div class="info"><strong>${q.desc}</strong>
        <div class="text-dim">Belohnung: ${q.reward_d}🪙 · ${q.reward_xp}XP · ${q.reward_rep} Ruf</div>
        <div style="margin-top:4px;height:6px;background:#1a2a38;border-radius:3px;overflow:hidden;"><div style="height:100%;width:${pct}%;background:linear-gradient(90deg,#d4a017,#f0c14b);"></div></div>
        </div><div>${btn}</div>`;
      list.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}

async function claimQuest(id) {
  try {
    const data = await api('/api/quest/claim', { method: 'POST', body: JSON.stringify({ token, quest_id: id }) });
    user = data.user; renderResources();
    toast('Quest-Belohnung abgeholt!', 'success');
    showAchievements(data.new_achievements);
    loadQuests();
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadCalendar() {
  try {
    const cal = await api('/api/calendar?token=' + token);
    const box = document.getElementById('calendar-box');
    if (!box) return;
    box.innerHTML = '';
    (cal.rewards || []).forEach((r, i) => {
      const div = document.createElement('div');
      div.className = 'route-card';
      const done = i < cal.day;
      const today = i === cal.day && !cal.claimed_today;
      if (done) div.style.borderColor = 'var(--success)';
      if (today) div.style.borderColor = 'var(--gold)';
      let reward = `${r.dublonen || 0}🪙`;
      if (r.chest) reward += ` + Kiste`;
      if (r.rum) reward += ` +${r.rum}🍾`;
      div.innerHTML = `<h3>${r.label}</h3><p>${reward}${done ? ' ✓' : ''}</p>`;
      box.appendChild(div);
    });
    const btn = document.getElementById('btn-calendar');
    if (btn) {
      btn.disabled = !cal.can_claim;
      btn.textContent = cal.claimed_today ? '✓ Heute abgeholt' : (cal.can_claim ? '🎁 Heutigen Tag holen' : 'Kalender voll');
    }
  } catch (e) {}
}

async function claimCalendar() {
  try {
    const data = await api('/api/calendar/claim', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderResources();
    toast('Kalender: ' + (data.reward.label || 'Belohnung'), 'success');
    loadCalendar(); loadInventory();
  } catch (e) { toast(e.message, 'fail'); }
}

function updateMapUI() {
  if (!user) return;
  const el = document.getElementById('map-status');
  if (el) el.textContent = `Fragmente: ${user.map_pieces || 0} / ${user.map_needed || 5}` + (user.treasure_ready ? ' · Schatzfahrt bereit!' : '');
  const btn = document.getElementById('btn-map');
  if (btn) btn.disabled = (user.map_pieces || 0) < (user.map_needed || 5);
}

async function assembleMap() {
  try {
    const data = await api('/api/map/assemble', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderResources(); updateMapUI();
    toast(data.msg, 'success');
    showAchievements(data.new_achievements);
    loadRoutes();
  } catch (e) { toast(e.message, 'fail'); }
}

async function loadCollection() {
  try {
    const data = await api('/api/collection?token=' + token);
    const prog = document.getElementById('codex-progress');
    if (prog) prog.textContent = `${data.found} / ${data.total} Relikte entdeckt (${Math.floor(100*data.found/Math.max(1,data.total))}%)`;
    const grid = document.getElementById('codex-grid');
    grid.innerHTML = '';
    data.items.forEach(it => {
      const div = document.createElement('div');
      div.className = 'inv-item ' + (it.found ? rarityClass(it.rarity) : '');
      div.style.opacity = it.found ? '1' : '0.35';
      div.innerHTML = `<div class="rar">${it.rarity}</div><div class="name">${it.found ? it.name : '???'}</div>`;
      grid.appendChild(div);
    });
  } catch (e) { toast(e.message, 'fail'); }
}

async function useConsumable(id) {
  try {
    const data = await api('/api/item/use', { method: 'POST', body: JSON.stringify({ token, item_id: id }) });
    user = data.user; renderResources();
    toast(data.msg, 'success');
    loadInventory();
  } catch (e) { toast(e.message, 'fail'); }
}


let islandSceneTimer = null;
let lastIslandBuildKey = null;

async function loadIsland() {
  try {
    const isl = await api('/api/island?token=' + token);
    const me = await api('/api/me?token=' + token);
    user = me; renderResources();
    renderIslandScene(isl);
    document.getElementById('island-title').textContent = isl.name;
    const job = me.build_job;
    let jobHtml = '';
    if (job && job.ends_at) {
      const left = Math.max(0, Math.ceil(job.ends_at - (me.now || Date.now()/1000)));
      jobHtml = `<div class="res-chip">🏗️ ${job.name} L${job.to_level} · ${left>0? left+'s':'FERTIG'}</div>
        ${left<=0 ? '<button class="btn btn-primary btn-sm" onclick="claimBuilding()">Abholen</button>' : ''}`;
    }
    document.getElementById('island-stats').innerHTML = `
      <div class="res-chip">👥 <strong>${isl.population}</strong> Bewohner</div>
      <div class="res-chip">✨ <strong>${isl.prosperity}</strong> Wohlstand</div>
      <div class="res-chip">🚢 <strong>${(isl.ships||[]).filter(s=>s.state==='docked').length}</strong> im Hafen</div>
      ${isl.at_sea ? '<div class="res-chip">🌊 unterwegs</div>' : ''}
      ${jobHtml}`;
    const grid = document.getElementById('buildings-grid');
    grid.innerHTML = '';
    Object.entries(isl.buildings || {}).forEach(([key, b]) => {
      const div = document.createElement('div');
      div.className = 'route-card';
      div.innerHTML = `<h3>${b.icon} ${b.name}</h3>
        <p>Stufe ${b.level}/${b.max}<br>${b.desc}<br>Next: ${b.next_cost_dublonen}🪙 ${b.next_cost_holz}🪵</p>
        <button class="btn btn-primary btn-sm mt-8" ${b.maxed?'disabled':''} onclick="buildBuilding('${key}')">${b.maxed?'Max':'Bauen'}</button>`;
      grid.appendChild(div);
    });
    // refresh scene while ship at sea
    if (islandSceneTimer) clearInterval(islandSceneTimer);
    if (isl.at_sea) {
      islandSceneTimer = setInterval(() => { if (document.getElementById('tab-island')?.classList.contains('active')) loadIsland(); }, 3000);
    }
  } catch (e) { toast(e.message, 'fail'); }
}

function renderIslandScene(isl) {
  const scene = document.getElementById('island-scene');
  if (!scene) return;
  scene.classList.toggle('prosperous', (isl.prosperity || 0) >= 40);
  scene.classList.toggle('busy-harbor', (isl.ships || []).filter(s => s.state === 'docked').length >= 3);

  // buildings on the island
  const box = document.getElementById('scene-buildings');
  box.innerHTML = '';
  const order = ['warehouse','farm','garden','tavern','market_stall','stable','shipyard','foundry','cannonyard','fishery','barracks','chapel','archive','arena','museum','dockyard','lookout','lighthouse','fort','vault','portal','harbor'];
  order.forEach(key => {
    const b = (isl.buildings || {})[key];
    if (!b || b.level <= 0) return;
    // harbor always shown as pier activity; still show icon if level > 0
    const el = document.createElement('div');
    el.className = 'scene-bldg' + (lastIslandBuildKey === key ? ' grow' : '');
    el.dataset.b = key;
    // scale icon slightly with level
    const scale = 0.9 + Math.min(b.level, 5) * 0.08;
    el.innerHTML = `<div class="ico" style="transform:scale(${scale})">${b.icon}</div><div class="lvl-pip">L${b.level}</div>`;
    box.appendChild(el);
  });
  // always show at least a small hut if nothing built
  if (!box.children.length) {
    const el = document.createElement('div');
    el.className = 'scene-bldg';
    el.dataset.b = 'tavern';
    el.innerHTML = `<div class="ico">🏕️</div><div class="lvl-pip">Camp</div>`;
    box.appendChild(el);
  }
  lastIslandBuildKey = null;

  // docked ships
  const shipsBox = document.getElementById('scene-ships');
  shipsBox.innerHTML = '';
  const docked = (isl.ships || []).filter(s => s.state === 'docked');
  docked.forEach((s, i) => {
    const ship = document.createElement('div');
    ship.className = 'ship docked bob';
    ship.style.animationDelay = (i * 0.4) + 's';
    // bigger ship if player ship level high
    const size = 1.2 + Math.min((isl.ship_level || 1), 8) * 0.05;
    ship.style.fontSize = size + 'rem';
    ship.textContent = i === 0 ? '⛵' : (i % 2 === 0 ? '🚤' : '🚢');
    ship.title = 'Im Hafen';
    shipsBox.appendChild(ship);
  });

  // sailing ship
  const sail = document.getElementById('sailing-ship');
  const label = document.getElementById('scene-label');
  if (isl.at_sea) {
    sail.classList.remove('hidden');
    sail.classList.add('sailing');
    sail.textContent = '⛵';
    const m = Math.floor((isl.sailing_remaining || 0) / 60);
    const sec = Math.floor((isl.sailing_remaining || 0) % 60);
    const pct = Math.floor((isl.ships || []).find(s => s.state === 'sailing')?.progress * 100 || 0);
    label.innerHTML = `<span class="sailing-info">⛵ Unterwegs: ${isl.sailing_route || 'Mission'}</span>
      · noch ${m}:${String(sec).padStart(2,'0')} · Fortschritt ~${pct}%`;
  } else {
    sail.classList.add('hidden');
    sail.classList.remove('sailing');
    const n = docked.length;
    label.innerHTML = n
      ? `⚓ ${n} Schiff${n > 1 ? 'e' : ''} im Hafen vor Anker · Bereit zur Kaperfahrt`
      : `🏝️ Insel bereit · Baue den Hafen aus, damit mehr Schiffe anlegen`;
  }
}
async function buildBuilding(building) {
  try {
    const data = await api('/api/island/build', { method: 'POST', body: JSON.stringify({ token, building }) });
    user = data.user; renderResources();
    lastIslandBuildKey = building;
    toast(data.msg, 'success');
    loadIsland();
  } catch (e) { toast(e.message, 'fail'); }
}
async function claimBuilding() {
  try {
    const data = await api('/api/island/build/claim', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderResources();
    toast(data.msg, 'success');
    loadIsland();
  } catch (e) { toast(e.message, 'fail'); }
}
async function collectIsland() {
  try {
    const data = await api('/api/island/collect', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; renderResources();
    const g = data.gain;
    toast(`Insel: +${g.dublonen}🪙 +${g.rum}🍾 +${g.holz}🪵`, 'success');
  } catch (e) { toast(e.message, 'fail'); }
}
async function renameIsland() {
  const name = prompt('Neuer Inselname:');
  if (!name) return;
  try {
    await api('/api/island/rename', { method: 'POST', body: JSON.stringify({ token, name }) });
    loadIsland();
  } catch (e) { toast(e.message, 'fail'); }
}
async function loadEmpire() {
  try {
    const data = await api('/api/empire?token=' + token);
    const box = document.getElementById('empire-box');
    const emp = data.empire;
    if (!emp) {
      box.innerHTML = `<p>Du bist in keiner Flotte.</p>
        <p class="text-dim">Tritt über einen Einladungslink bei (<code>/join?code=…</code>) oder bewirb dich als Streamer, um selbst eine Flotte zu gründen.</p>`;
      return;
    }
    const members = (emp.members || []).map(m => `${m.display_name} (${m.role}, L${m.ship_level})`).join('<br>');
    box.innerHTML = `<h3>${emp.name}</h3>
      <p class="text-dim">${emp.motto || ''}</p>
      <p>Kapitän: <strong>${emp.owner}</strong> · Level ${emp.level} · ${emp.member_count} Mitglieder · Schatzkammer ${emp.treasury}🪙</p>
      ${data.is_owner ? `<p class="mt-8">Einladungs-Code: <code style="color:var(--gold)">${emp.invite_code}</code><br>
        Link: <code style="color:var(--gold)">${location.origin}${emp.invite_url}</code></p>` : ''}
      <div class="mt-12 text-dim"><strong>Crew:</strong><br>${members}</div>`;
  } catch (e) { toast(e.message, 'fail'); }
}
async function applyStreamer() {
  const message = prompt('Warum willst du Streamer-Kapitän werden?', 'Ich streame Piraten-Content und will meine Crew anführen!');
  if (message === null) return;
  try {
    const data = await api('/api/streamer/apply', { method: 'POST', body: JSON.stringify({ token, message }) });
    toast(data.msg, 'success');
  } catch (e) { toast(e.message, 'fail'); }
}
async function leaveEmpire() {
  if (!confirm('Flotte wirklich verlassen?')) return;
  try {
    const data = await api('/api/empire/leave', { method: 'POST', body: JSON.stringify({ token }) });
    user = data.user; toast('Flotte verlassen'); loadEmpire();
  } catch (e) { toast(e.message, 'fail'); }
}


async function loadCrew() {
  try {
    const list = await api('/api/crew/roster?token=' + token);
    const box = document.getElementById('crew-list');
    box.innerHTML = '';
    list.forEach(c => {
      const row = document.createElement('div');
      row.className = 'target-row';
      row.innerHTML = `<div class="info"><strong>${c.name}</strong> · ${c.role}
        <div class="text-dim">${c.desc} · ${c.cost}🪙</div></div>
        ${c.hired ? '<span class="text-dim">✓ An Bord</span>' : `<button class="btn btn-primary btn-sm" onclick="hireCrew('${c.id}')">Anheuern</button>`}`;
      box.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}
async function hireCrew(id) {
  try {
    const d = await api('/api/crew/hire', { method: 'POST', body: JSON.stringify({ token, crew_id: id }) });
    user = d.user; renderResources(); toast('Angeheuert: ' + d.hired.name, 'success');
    showAchievements(d.new_achievements); loadCrew();
  } catch (e) { toast(e.message, 'fail'); }
}
async function loadCraft() {
  try {
    const list = await api('/api/craft/recipes');
    const box = document.getElementById('craft-list');
    box.innerHTML = '';
    list.forEach(r => {
      const row = document.createElement('div');
      row.className = 'target-row';
      const cost = [r.cost_d && (r.cost_d+'🪙'), r.cost_h && (r.cost_h+'🪵'), r.cost_r && (r.cost_r+'🍾')].filter(Boolean).join(' ');
      row.innerHTML = `<div class="info"><strong>${r.name}</strong><div class="text-dim">${cost}</div></div>
        <button class="btn btn-sea btn-sm" onclick="doCraft('${r.id}')">Herstellen</button>`;
      box.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}
async function doCraft(id) {
  try {
    const d = await api('/api/craft', { method: 'POST', body: JSON.stringify({ token, recipe_id: id }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); showAchievements(d.new_achievements);
  } catch (e) { toast(e.message, 'fail'); }
}
let researchTimer = null;
async function loadResearch() {
  try {
    const me = await api('/api/me?token=' + token);
    user = me; renderResources();
    const list = await api('/api/research?token=' + token);
    const box = document.getElementById('research-list');
    box.innerHTML = '';
    // job banner
    const job = me.research_job;
    if (job && job.ends_at) {
      const left = Math.max(0, Math.ceil(job.ends_at - (me.now || Date.now()/1000)));
      const banner = document.createElement('div');
      banner.className = 'target-row';
      banner.innerHTML = `<div class="info"><strong>🔬 Läuft: ${job.name}</strong>
        <div class="text-dim" id="research-countdown">${left > 0 ? 'Noch '+left+'s' : 'FERTIG – abholen!'}</div></div>
        <button class="btn btn-primary btn-sm" id="btn-res-claim" onclick="claimResearch()" ${left>0?'disabled':''}>Abholen</button>`;
      box.appendChild(banner);
      if (researchTimer) clearInterval(researchTimer);
      if (left > 0) {
        const end = job.ends_at;
        researchTimer = setInterval(() => {
          const l = Math.max(0, Math.ceil(end - Date.now()/1000));
          const el = document.getElementById('research-countdown');
          const btn = document.getElementById('btn-res-claim');
          if (el) el.textContent = l > 0 ? 'Noch '+l+'s' : 'FERTIG – abholen!';
          if (btn && l <= 0) btn.disabled = false;
          if (l <= 0) clearInterval(researchTimer);
        }, 500);
      }
    }
    list.forEach(r => {
      const row = document.createElement('div');
      row.className = 'target-row';
      let action = r.done ? '<span class="text-dim">✓ Erforscht</span>' :
        (r.locked ? '<span class="text-dim">🔒 Gesperrt</span>' :
        (job && job.ends_at && !job.claimed ? '<span class="text-dim">Labor belegt</span>' :
        `<button class="btn btn-primary btn-sm" onclick="doResearch('${r.id}')">${r.cost_xp}XP · ${r.cost_d}🪙 · Start</button>`));
      row.innerHTML = `<div class="info"><strong>${r.name}</strong><div class="text-dim">${r.desc}</div></div>${action}`;
      box.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}
async function doResearch(id) {
  try {
    const d = await api('/api/research', { method: 'POST', body: JSON.stringify({ token, research_id: id }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); loadResearch();
  } catch (e) { toast(e.message, 'fail'); }
}
async function claimResearch() {
  try {
    const d = await api('/api/research/claim', { method: 'POST', body: JSON.stringify({ token }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); showAchievements(d.new_achievements); loadResearch();
  } catch (e) { toast(e.message, 'fail'); }
}


async function doFish() {
  try {
    const d = await api('/api/fish', { method: 'POST', body: JSON.stringify({ token }) });
    user = d.user; renderResources();
    const c = d.catch;
    toast(`Fang: ${c.name} (${c.rarity}) +${c.value}🪙`, c.rarity === 'legendär' ? 'legendary' : 'success');
    const log = document.getElementById('fish-log');
    if (log) {
      const row = document.createElement('div');
      row.className = 'target-row';
      row.innerHTML = `<div class="info"><strong>${c.name}</strong> · ${c.rarity}<div class="text-dim">+${c.value}🪙</div></div>`;
      log.prepend(row);
    }
  } catch (e) { toast(e.message, 'fail'); }
}
async function loadNaval() {
  try {
    const list = await api('/api/naval');
    const box = document.getElementById('naval-list');
    box.innerHTML = '';
    list.forEach(b => {
      const row = document.createElement('div');
      row.className = 'target-row';
      row.innerHTML = `<div class="info"><strong>${b.name}</strong><div class="text-dim">Diff ${b.diff} · HP ${b.hp} · Belohnung ${b.reward_d}🪙 / ${b.xp}XP</div></div>
        <button class="btn btn-danger btn-sm" onclick="fightNaval('${b.id}')">Angreifen</button>`;
      box.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}
async function fightNaval(id) {
  try {
    const d = await api('/api/naval/fight', { method: 'POST', body: JSON.stringify({ token, battle_id: id }) });
    user = d.user; renderResources();
    document.getElementById('naval-log').textContent = (d.log || []).join('\n');
    toast(d.won ? `Sieg! +${d.reward}🪙` : 'Niederlage…', d.won ? 'success' : 'fail');
  } catch (e) { toast(e.message, 'fail'); }
}
async function loadFactions() {
  try {
    const list = await api('/api/factions?token=' + token);
    const box = document.getElementById('faction-list');
    box.innerHTML = '';
    list.forEach(f => {
      const row = document.createElement('div');
      row.className = 'target-row';
      row.innerHTML = `<div class="info"><strong>${f.name}</strong>${f.joined?' · ✓':''}<div class="text-dim">${f.desc}</div></div>
        ${f.joined ? '<span class="text-dim">Mitglied</span>' : `<button class="btn btn-primary btn-sm" onclick="joinFaction('${f.id}')">Beitreten</button>`}`;
      box.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}
async function joinFaction(id) {
  try {
    const d = await api('/api/factions/join', { method: 'POST', body: JSON.stringify({ token, faction_id: id }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); loadFactions();
  } catch (e) { toast(e.message, 'fail'); }
}
async function doPrestige() {
  if (!confirm('Prestige durchführen? Schiff-Level und XP werden stark reduziert, du erhältst permanenten Prestige-Rang.')) return;
  try {
    const d = await api('/api/prestige', { method: 'POST', body: JSON.stringify({ token }) });
    user = d.user; renderResources(); toast(d.msg, 'legendary');
  } catch (e) { toast(e.message, 'fail'); }
}


let shipBuildTimer = null;
async function loadShips() {
  try {
    const data = await api('/api/ships?token=' + token);
    const box = document.getElementById('ships-list');
    box.innerHTML = '';
    const jobBox = document.getElementById('ship-job-box');
    const job = data.job;
    if (job && job.ends_at) {
      jobBox.classList.remove('hidden');
      document.getElementById('ship-job-name').textContent = (job.icon||'🚢') + ' ' + job.name;
      const end = job.ends_at;
      const tick = () => {
        const left = Math.max(0, Math.ceil(end - Date.now()/1000));
        const m = String(Math.floor(left/60)).padStart(2,'0');
        const s = String(left%60).padStart(2,'0');
        document.getElementById('ship-job-timer').textContent = m+':'+s;
        const btn = document.getElementById('btn-ship-claim');
        btn.disabled = left > 0;
        btn.textContent = left > 0 ? 'Im Bau…' : '🚢 Stapellauf';
        if (left <= 0 && shipBuildTimer) clearInterval(shipBuildTimer);
      };
      tick();
      if (shipBuildTimer) clearInterval(shipBuildTimer);
      shipBuildTimer = setInterval(tick, 400);
    } else {
      jobBox.classList.add('hidden');
    }
    data.ships.forEach(sh => {
      const row = document.createElement('div');
      row.className = 'target-row';
      let action = '';
      if (sh.active) action = '<span class="text-dim">✓ Aktiv</span>';
      else if (sh.owned) action = `<button class="btn btn-sea btn-sm" onclick="selectShip('${sh.id}')">Aktivieren</button>`;
      else if (sh.locked) action = `<span class="text-dim">Werft L${sh.min_shipyard}+</span>`;
      else action = `<button class="btn btn-primary btn-sm" onclick="buildShip('${sh.id}')">Bauen ${dauer(sh.build_time_effective * 1)} · ${sh.cost_d}🪙</button>`;
      row.innerHTML = `<div class="info"><strong>${sh.icon} ${sh.name}</strong> · <span class="text-dim">${sh.class}</span>
        <div class="text-dim">${sh.desc}<br>💥${sh.firepower} · 📦${sh.cargo} · ⚡${sh.speed_bonus} · Beute +${Math.round(sh.loot_bonus*100)}%</div></div>${action}`;
      box.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}
async function buildShip(id) {
  try {
    const d = await api('/api/ships/build', { method: 'POST', body: JSON.stringify({ token, ship_id: id }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); loadShips();
  } catch (e) { toast(e.message, 'fail'); }
}
async function claimShip() {
  try {
    const d = await api('/api/ships/claim', { method: 'POST', body: JSON.stringify({ token }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); loadShips();
  } catch (e) { toast(e.message, 'fail'); }
}
async function selectShip(id) {
  try {
    const d = await api('/api/ships/select', { method: 'POST', body: JSON.stringify({ token, ship_id: id }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); loadShips();
  } catch (e) { toast(e.message, 'fail'); }
}


function showRedeemBox() {
  const b = document.getElementById('redeem-box');
  if (b) b.classList.toggle('hidden');
}
async function redeemCode() {
  const code = document.getElementById('redeem-input')?.value?.trim();
  if (!code) return toast('Code eingeben', 'fail');
  try {
    const d = await api('/api/codes/redeem', { method: 'POST', body: JSON.stringify({ token, code }) });
    user = d.user; renderResources();
    toast(d.msg + (d.from_streamer ? ' (von ' + d.from_streamer + ')' : ''), 'success');
    document.getElementById('redeem-box')?.classList.add('hidden');
    // refresh timers if on those tabs
    if (document.getElementById('tab-research')?.classList.contains('active')) loadResearch();
    if (document.getElementById('tab-ships')?.classList.contains('active')) loadShips();
    if (document.getElementById('tab-expeditions')?.classList.contains('active')) loadExpeditions();
  } catch (e) { toast(e.message, 'fail'); }
}


let timerPoll = null;
let knownReady = new Set();
async function pollTimers() {
  if (!token) return;
  try {
    const d = await api('/api/timers?token=' + token);
    const hud = document.getElementById('timer-hud');
    if (!hud) return;
    const ready = (d.timers || []).filter(t => t.ready);
    const running = (d.timers || []).filter(t => !t.ready);
    if (!(d.timers || []).length) {
      hud.classList.add('hidden');
      hud.innerHTML = '';
      return;
    }
    hud.classList.remove('hidden');
    hud.innerHTML = (d.timers || []).map(t => {
      const sec = Math.ceil(t.remaining);
      const label = t.ready ? '✅ abholen' : (Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0'));
      return `<span class="timer-chip ${t.ready?'ready':''}">${t.icon} ${t.name}: ${label}</span>`;
    }).join(' ');
    ready.forEach(t => {
      const key = t.kind + ':' + t.name;
      if (!knownReady.has(key)) {
        knownReady.add(key);
        toast(`${t.icon} ${t.name} ist fertig!`, 'success');
      }
    });
    // clear known for ones no longer ready/listed
    const cur = new Set((d.timers||[]).filter(t=>t.ready).map(t => t.kind+':'+t.name));
    [...knownReady].forEach(k => { if (!cur.has(k)) knownReady.delete(k); });
  } catch (e) {}
}
function startTimerPoll() {
  if (timerPoll) clearInterval(timerPoll);
  pollTimers();
  timerPoll = setInterval(pollTimers, 2500);
}


const TIPS = [
  "Tipp: Baue die Werft aus, bevor du Kriegsschiffe bestellst.",
  "Tipp: Streamer-Codes beschleunigen Forschung & Bau – Montag reset.",
  "Tipp: Handels-Schiffe bringen mehr Beute, Fregatten mehr Kampfkraft.",
  "Tipp: Insel-Ertrag abholen und in Gebäude investieren.",
  "Tipp: Fraktionen und Prestige sind Endgame-Schleifen.",
];
function showTip() {
  const el = document.getElementById('tip-bar');
  if (el) el.textContent = TIPS[Math.floor(Math.random()*TIPS.length)];
}


async function loadShop() {
  try {
    const d = await api('/api/shop');
    const box = document.getElementById('shop-list');
    box.innerHTML = '';
    (d.items || []).forEach(it => {
      const row = document.createElement('div');
      row.className = 'target-row';
      const g = Object.entries(it.gain).map(([k,v]) => k+':'+v).join(' · ');
      row.innerHTML = `<div class="info"><strong>${it.name}</strong><div class="text-dim">${g}</div></div>
        <button class="btn btn-primary btn-sm" onclick="buyShop('${it.id}')">${it.cost}🪙</button>`;
      box.appendChild(row);
    });
  } catch (e) { toast(e.message, 'fail'); }
}
async function buyShop(id) {
  try {
    const d = await api('/api/shop/buy', { method: 'POST', body: JSON.stringify({ token, item_id: id }) });
    user = d.user; renderResources(); toast(d.msg, 'success');
  } catch (e) { toast(e.message, 'fail'); }
}
async function salvageItem(id) {
  if (!confirm('Item wirklich verwerten?')) return;
  try {
    const d = await api('/api/item/salvage', { method: 'POST', body: JSON.stringify({ token, item_id: id }) });
    user = d.user; renderResources(); toast(d.msg + ' +' + JSON.stringify(d.gain), 'success');
    loadInventory();
  } catch (e) { toast(e.message, 'fail'); }
}
async function loadProfile() {
  try {
    const d = await api('/api/profile?token=' + token);
    user = d.user; renderResources();
    const st = d.stats || {};
    document.getElementById('profile-box').innerHTML = `
      <p><strong>${d.user.display_name}</strong> · ${d.user.rep_rank} · Schiff L${d.user.ship_level}
      · ${d.user.ship_stats?.ship_icon || ''} ${d.user.ship_stats?.ship_name || ''}</p>
      <div class="resources mt-8">
        <div class="res-chip">🏝️ ${d.island.name}</div>
        <div class="res-chip">👥 ${d.island.population}</div>
        <div class="res-chip">✨ ${d.island.prosperity}</div>
        <div class="res-chip">🚢 ${d.owned_ships.length} Schiffe</div>
        <div class="res-chip">👥 Crew ${d.crew_count}</div>
        <div class="res-chip">📖 Research ${d.research_count}</div>
        <div class="res-chip">💎 Items ${d.inventory_count}</div>
      </div>
      <h3 class="mt-12">Lifetime-Statistik</h3>
      <div class="resources mt-8">
        <div class="res-chip">⛵ ${st.expeditions||0} Fahrten</div>
        <div class="res-chip">📦 ${st.chests||0} Kisten</div>
        <div class="res-chip">⚔️ ${st.raid_wins||0} Raid-Siege</div>
        <div class="res-chip">🎣 ${st.fish||0} Fänge</div>
        <div class="res-chip">⚒️ ${st.craft||0} Crafts</div>
        <div class="res-chip">🏗️ ${st.builds||0} Bauten</div>
        <div class="res-chip">🛒 ${st.shop_buys||0} Käufe</div>
        <div class="res-chip">♻️ ${st.salvaged||0} verwertet</div>
      </div>`;
    const ch = d.challenge;
    const cb = document.getElementById('challenge-box');
    if (!ch) { cb.innerHTML = '<p class="text-dim">Keine Challenge</p>'; return; }
    cb.innerHTML = `<p><strong>${ch.desc}</strong><br>
      Fortschritt: ${ch.progress||0}/${ch.target}
      · Belohnung ${ch.reward_d}🪙 / ${ch.reward_xp}XP</p>
      ${ch.done && !ch.claimed ? '<button class="btn btn-primary" onclick="claimChallenge()">Belohnung holen</button>' :
        (ch.claimed ? '<span class="text-dim">✓ Erledigt</span>' : '<span class="text-dim">Noch unterwegs…</span>')}`;
  } catch (e) { toast(e.message, 'fail'); }
}
async function claimChallenge() {
  try {
    const d = await api('/api/challenge/claim', { method: 'POST', body: JSON.stringify({ token }) });
    user = d.user; renderResources(); toast(d.msg, 'success'); loadProfile();
  } catch (e) { toast(e.message, 'fail'); }
}

(async function init() {
  // 1) Twitch error return → show message, stop (prevents redirect loop)
  if (showTwitchErrorFromUrl()) {
    await showAuthHintOnLoad();
    return;
  }
  // 2) Successful OAuth return
  if (await handleTwitchReturn()) return;
  // 3) Existing session
  if (await restoreSession()) return;
  if (token) {
    try { user = await api('/api/me?token=' + token); showApp(); return; }
    catch (e) { localStorage.removeItem('cd_token'); token = ''; }
  }
  // 4) Stay on login screen – load hint only, NO redirect to Twitch
  await showAuthHintOnLoad();

})();

async function deleteAccount() {
  const name = prompt(`Dein Spielstand wird endgültig gelöscht. Tippe zur Bestätigung: ${user.username}`);
  if (name === null) return;
  try {
    await api('/api/account/delete', { method: 'POST', body: JSON.stringify({ token, confirm: name }) });
    localStorage.removeItem('cd_token'); location.reload();
  } catch (e) { toast(e.message, 'fail'); }
}
