(() => {
  const wert = document.getElementById('wert'), art = document.getElementById('art'), kasten = document.getElementById('hinweis');
  const titel = document.getElementById('h-titel'), text = document.getElementById('h-text');
  const zeigen = () => {
    const roh = wert.value.replace(/[\s€]/g, ''), deutsch = /^(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?$/.test(roh);
    const n = deutsch ? Number(roh.replace(/\./g, '').replace(',', '.')) : /^\d+\.\d{1,2}$/.test(roh) ? Number(roh) : 0;
    if (!(n > 0)) {
      if (roh) { kasten.classList.remove('stopp'); titel.textContent = 'Ist ein direkter Kauf möglich?'; text.textContent = 'Bitte einen Betrag wie 7.800 eingeben.'; document.getElementById('balken').value = 0; }
      return;
    }
    const grenze = art.selectedOptions[0].dataset.grenze / 100, ueber = n > grenze, euro = (x) => x.toLocaleString('de-DE') + '\u00a0€';
    kasten.classList.toggle('stopp', ueber);
    titel.textContent = ueber ? 'Direkter Kauf reicht hier nicht' : 'Direkter Kauf ist möglich';
    text.textContent = euro(n) + ' von ' + euro(grenze) + '. ' + (ueber ? 'Bitte die Vergabestelle einbeziehen.' : 'Wirtschaftlichkeit und Auswahl müssen Sie trotzdem festhalten, dabei hilft Ihnen der nächste Schritt.');
    document.getElementById('balken').value = Math.min(100, n / grenze * 100);
  };
  wert.addEventListener('input', zeigen); art.addEventListener('change', zeigen); zeigen();
})();
