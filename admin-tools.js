(() => {
const el = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
async function search() {
  const list = await api(`/api/admin/search?token=${token}&q=${encodeURIComponent(el('adm-q').value)}`);
  el('adm-list').innerHTML = list.map(p => `<div class="target-row" data-id="${p.id}">
    <span><b>${esc(p.name)}</b> ${p.banned ? '(gesperrt: ' + esc(p.banned) + ')' : ''}<br>${p.dublonen} Dublonen, ${p.rum} Rum, ${p.holz} Holz, ${p.kanonen} Kugeln</span>
    <span>${[['give', 'Gutschreiben'], [p.banned ? 'unban' : 'ban', p.banned ? 'Entsperren' : 'Sperren'], ['reset', 'Zurücksetzen'], ['delete', 'Löschen']]
      .map(([a, t]) => `<button class="btn btn-ghost btn-sm" data-a="${a}">${t}</button>`).join(' ')}</span></div>`).join('') || 'Niemand gefunden.';
  const log = await api('/api/admin/log?token=' + token);
  el('adm-log').textContent = log.map(l => `${new Date(l.at * 1000).toLocaleString('de-DE')}  ${l.admin}  ${l.entry}`).join('\n');
}
const run = () => search().catch(e => toast(e.message, 'fail'));
el('adm-go').onclick = run;
el('adm-list').onclick = async e => {
  const action = e.target.dataset.a; if (!action) return;
  const body = { token, action, player_id: +e.target.closest('[data-id]').dataset.id };
  if (action === 'give') {
    body.resource = el('adm-res').value; body.amount = parseInt(el('adm-amount').value, 10) || 0;
  } else if (action === 'ban') {
    const reason = prompt('Grund der Sperre?'); if (reason === null) return; body.reason = reason;
  } else if (action !== 'unban' && !confirm('Wirklich? Das lässt sich nicht rückgängig machen.')) return;
  try { await api('/api/admin/action', { method: 'POST', body: JSON.stringify(body) }); toast('Erledigt', 'success'); run(); }
  catch (err) { toast(err.message, 'fail'); }
};
})();

document.getElementById('adm-go').addEventListener('click', async () => {
  try {
    const list = await api('/api/admin/errors?token=' + token);
    document.getElementById('adm-errors').textContent = list.map(e =>
      `${new Date(e.last * 1000).toLocaleString('de-DE')}  ${e.hits}x  ${e.msg}`).join('\n') || 'Keine Fehler gemeldet.';
  } catch (e) { toast(e.message, 'fail'); }
});
