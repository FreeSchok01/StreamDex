/* Reise-Tab: Story-Kapitel, Tagesaufträge, Abgrund */
(() => {
const first = document.querySelector('.tab[data-tab]'); if (!first) return;
const tab = document.createElement('button'); tab.className = 'tab'; tab.dataset.tab = 'voyage'; tab.textContent = '🗺️ Reise';
first.before(tab);
const box = document.createElement('div'); box.id = 'tab-voyage'; box.className = 'tab-content';
document.querySelector('.tab-content').before(box);

const row = (g, extra = '') => `<div class="goal"><span>${g.label}</span><b>${g.have}/${g.goal}</b>${extra}<progress max="${g.goal}" value="${g.have}"></progress></div>`;
const btn = (action, text, on = true) => `<button class="btn btn-primary btn-sm" data-v="${action}" ${on ? '' : 'disabled'}>${text}</button>`;

async function load(action = '') {
  try {
    const d = await api('/api/voyage', { method: 'POST', body: JSON.stringify({ token, action }) });
    user = d.user; renderResources();
    if (d.msg) toast(d.msg, d.msg.startsWith('Der Kraken') ? 'fail' : 'success');
    const c = d.chapter, ready = !c.opens_in && c.goals.every(g => g.have >= g.goal);
    box.innerHTML = `
    <div class="panel"><h2>Kapitel ${c.no}: ${c.name}</h2>
      <p class="text-dim">${c.story}</p>
      <p>Tag ${d.day} deiner Reise, Saison ${c.season}. Rang: <b>${d.rank}</b> (${d.ruhm} Ruhm)</p>
      ${c.goals.map(g => row(g)).join('')}
      ${btn('chapter', c.opens_in ? `Abschluss möglich in ${c.opens_in} Tagen` : 'Kapitel abschließen', ready)}</div>
    <div class="panel"><h2>Wochen-Expedition der Crew</h2>
      <p class="text-dim">${d.crew.sailors} Seeleute dabei, dein Anteil: ${d.crew.mine} Taten. Ab 5 eigenen Taten darfst du Truhen öffnen.</p>
      ${d.crew.tiers.map((t, i) => row({ label: t.gold + ' Dublonen für jeden', have: Math.min(t.goal, d.crew.total), goal: t.goal },
        btn('crew:' + i, t.claimed ? 'Geöffnet' : 'Truhe öffnen', !t.claimed && d.crew.mine >= 5 && d.crew.total >= t.goal))).join('')}</div>
    <div class="panel"><h2>Heutige Aufträge</h2>
      ${d.tasks.map((t, i) => row(t, btn('task:' + i, t.done ? 'Erledigt' : 'Abholen', !t.done && t.have >= t.goal))).join('')}</div>
    <div class="panel abyss"><h2>Der Abgrund</h2>
      <p class="text-dim">Tiefer bringt mehr Gold, aber auch mehr Gefahr. Rekord: ${d.record * 10} Faden.</p>
      ${d.dive ? `<p class="depth">${d.dive.depth * 10} Faden, ${d.dive.loot} Dublonen</p>
        ${btn('dive:deeper', 'Tiefer tauchen')} ${btn('dive:up', 'Auftauchen und sichern', d.dive.depth > 0)}`
      : btn('dive:start', `Tauchen (${d.dives_left} heute übrig)`, d.dives_left > 0)}</div>`;
  } catch (e) { toast(e.message, 'fail'); }
}
box.onclick = e => { const a = e.target.dataset.v; if (a) { e.target.disabled = true; load(a); } };
tab.onclick = () => {
  document.querySelectorAll('.tab[data-tab], .tab-content').forEach(n => n.classList.remove('active'));
  tab.classList.add('active'); box.classList.add('active'); load();
};
})();
