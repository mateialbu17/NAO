// ===================================================================
// Ii spune serverului ca fila e deschisa. Cand se inchide ultima fila,
// aplicatia pornita din scurtatura se opreste singura (vezi app.py,
// "OPRIRE AUTOMATA"). La un refresh, fila noua anunta imediat ca a revenit.
// ===================================================================
(function () {
    'use strict';
    const fila = Math.random().toString(36).slice(2) + Date.now().toString(36);
    const date = extra => new URLSearchParams(Object.assign({ fila: fila }, extra || {}));

    function semnal() {
        fetch('/api/prezenta', { method: 'POST', body: date(), keepalive: true }).catch(() => {});
    }
    function plec() {
        // sendBeacon ajunge la server si cand pagina se inchide
        if (navigator.sendBeacon) navigator.sendBeacon('/api/prezenta', date({ plec: '1' }));
        else fetch('/api/prezenta', { method: 'POST', body: date({ plec: '1' }), keepalive: true }).catch(() => {});
    }

    semnal();
    setInterval(semnal, 10000);
    // la revenirea dintr-o fila din fundal, browserul poate fi intarziat semnalele
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') semnal(); });
    window.addEventListener('pagehide', plec);
    // pagina restaurata din cache (inapoi/inainte): e din nou deschisa
    window.addEventListener('pageshow', e => { if (e.persisted) semnal(); });
})();
