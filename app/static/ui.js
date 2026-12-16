// ===================================================================
// Mici imbunatatiri de interfata. Nu schimba nicio functie existenta,
// doar adauga: notificari in loc de alert(), stari de incarcare pe
// butoane si un indicator cand se pierde legatura cu serverul.
// ===================================================================
(function () {
'use strict';

// ---------- notificari ----------
let zonaNotificari = null;

function creeazaZona() {
    if (zonaNotificari) return zonaNotificari;
    zonaNotificari = document.createElement('div');
    zonaNotificari.className = 'notificari';
    document.body.appendChild(zonaNotificari);
    return zonaNotificari;
}

const ICOANE = { info: 'i', ok: '✓', eroare: '!', atentie: '!' };

/**
 * Notificare neblocanta, in coltul din dreapta jos.
 * @param {string} mesaj
 * @param {'info'|'ok'|'eroare'|'atentie'} fel
 * @param {number} secunde  cat sta pe ecran; 0 = pana o inchizi
 */
function notifica(mesaj, fel, secunde) {
    fel = fel || 'info';
    const zona = creeazaZona();
    const el = document.createElement('div');
    el.className = 'notificare ' + fel;
    el.innerHTML = '<span class="notif-icon">' + (ICOANE[fel] || 'i') + '</span>' +
                   '<span class="notif-text"></span>' +
                   '<button class="notif-x" aria-label="Inchide">&times;</button>';
    el.querySelector('.notif-text').textContent = mesaj;
    el.querySelector('.notif-x').onclick = () => inchide(el);
    zona.appendChild(el);
    requestAnimationFrame(() => el.classList.add('intra'));

    const durata = secunde === undefined ? (fel === 'eroare' ? 8 : 4) : secunde;
    if (durata > 0) setTimeout(() => inchide(el), durata * 1000);
    return el;
}

function inchide(el) {
    if (!el || el.dataset.plecat) return;
    el.dataset.plecat = '1';
    el.classList.remove('intra');
    setTimeout(() => el.remove(), 220);
}

// Preia alert() ca sa nu mai apara ferestre de sistem care blocheaza pagina.
const alertVechi = window.alert;
window.alert = function (mesaj) {
    const text = String(mesaj);
    const pareEroare = /eroare|error|nu a|nu s-a|esuat|imposibil/i.test(text);
    notifica(text, pareEroare ? 'eroare' : 'atentie');
};
window.alertNativ = alertVechi;

// ---------- stari de incarcare pe butoane ----------
/**
 * Marcheaza un buton ca "in lucru" cat timp ruleaza o promisiune.
 * Butonul se blocheaza, ca sa nu se apese de doua ori din greseala.
 */
function inLucru(buton, promisiune) {
    if (!buton) return promisiune;
    const textVechi = buton.innerHTML;
    buton.classList.add('lucreaza');
    buton.disabled = true;
    const gata = () => {
        buton.classList.remove('lucreaza');
        buton.disabled = false;
        buton.innerHTML = textVechi;
    };
    return Promise.resolve(promisiune).then(
        r => { gata(); return r; },
        e => { gata(); throw e; });
}

// ---------- indicator de legatura cu serverul ----------
let ratari = 0, indicator = null;

function arataDeconectat(da) {
    if (da && !indicator) {
        indicator = document.createElement('div');
        indicator.className = 'bara-offline';
        indicator.textContent = 'Nu mai am legatura cu aplicatia. Verifica fereastra in care ruleaza.';
        document.body.appendChild(indicator);
    } else if (!da && indicator) {
        indicator.remove();
        indicator = null;
    }
}

// Urmareste toate cererile fetch si semnaleaza cand serverul nu mai raspunde.
const fetchVechi = window.fetch;
window.fetch = function () {
    return fetchVechi.apply(this, arguments).then(r => {
        ratari = 0; arataDeconectat(false); return r;
    }, e => {
        if (++ratari >= 3) arataDeconectat(true);
        throw e;
    });
};

// ---------- comenzi de la tastatura ----------
document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
        const n = document.querySelector('.notificare');
        if (n) inchide(n);
    }
});

window.notifica = notifica;
window.inLucru = inLucru;

})();
