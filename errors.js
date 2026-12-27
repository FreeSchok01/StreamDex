/* Meldet Browserfehler an den Server (ohne Token und Adressparameter) */
(() => {
  let sent = 0;
  const report = m => {
    if (sent++ < 5) fetch('/api/client-error', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: String(m).slice(0, 400), page: location.pathname }) }).catch(() => {});
  };
  addEventListener('error', e => report(`${e.message} (${(e.filename || '').split('/').pop()}:${e.lineno})`));
  addEventListener('unhandledrejection', e => report(e.reason?.message || e.reason));
})();

/* Token aus der Adresse in den Header verschieben */
(() => {
  const send = window.fetch.bind(window);
  window.fetch = (input, opts = {}) => {
    if (typeof input === 'string' && (opts.method || 'GET') === 'GET' && input.includes('token=')) {
      const url = new URL(input, location.href), t = url.searchParams.get('token');
      url.searchParams.delete('token');
      const headers = new Headers(opts.headers); headers.set('Authorization', 'Bearer ' + t);
      return send(url.href, { ...opts, headers });
    }
    return send(input, opts);
  };
})();
