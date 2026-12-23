(() => {
  const f = document.getElementById('anfrage');
  if (!f) return;
  const meldung = document.getElementById('meldung'), knopf = f.querySelector('button');
  f.hidden = false;
  let sendung = crypto.randomUUID();
  f.addEventListener('submit', async (e) => {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(f));
    knopf.disabled = true; meldung.className = ''; meldung.textContent = 'Wird gesendet …';
    try {
      const r = await fetch('https://termine.wp-workers.de/formulare/kontakt', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...d, betreff: 'Kostenloser Test Vergabehelfer', datenschutz: d.datenschutz === 'ja', sendung }) });
      const a = await r.json();
      if (!r.ok || !a.success) throw new Error(a.message || '');
      f.reset(); sendung = crypto.randomUUID(); meldung.className = 'hinweis'; meldung.textContent = 'Vielen Dank. Ihre Anfrage ist angekommen, wir melden uns bei Ihnen.';
    } catch (x) {
      meldung.className = 'fehler';
      meldung.textContent = (x instanceof TypeError || !x.message ? 'Das hat nicht geklappt.' : x.message) + ' Sie erreichen uns auch unter anfrage@procurement-ai.de.';
    }
    knopf.disabled = false; meldung.focus();
  });
})();
