// ===================================================================
// Panoul de setari: incarcare, salvare, si aplicarea temei.
//
// Setarile stau pe server, in config.json, ca sa fie aceleasi indiferent
// de browser. Tema si limba se tin SI intr-o copie locala, ca sa se
// aplice instantaneu la deschiderea paginii: altfel pagina ar clipi alb
// pana raspunde serverul.
// ===================================================================
(function () {
'use strict';

const CHEIE_LOCALA = 'nao_aspect';
let setariCurente = null;
let ultimulRaspuns = null;   // ultimul raspuns complet de la /api/setari
let cheieVizibila = false;

// ---------- 1. aspectul, aplicat cat mai devreme ----------
function aplicaAspect(tema, densitate, limba) {
    const radacina = document.documentElement;
    if (tema) radacina.setAttribute('data-theme', tema);
    if (densitate) radacina.setAttribute('data-densitate', densitate);
    if (limba && window.i18n) window.i18n.seteazaLimba(limba);
    try {
        localStorage.setItem(CHEIE_LOCALA, JSON.stringify({ tema, densitate, limba }));
    } catch (e) { /* fereastra privata: mergem mai departe fara memorie locala */ }
}

// Copia locala se aplica imediat, inainte de orice cerere la server.
try {
    const salvat = JSON.parse(localStorage.getItem(CHEIE_LOCALA) || '{}');
    document.documentElement.setAttribute('data-theme', salvat.tema || 'dark');
    document.documentElement.setAttribute('data-densitate', salvat.densitate || 'normal');
} catch (e) {
    document.documentElement.setAttribute('data-theme', 'dark');
}

// ---------- 2. ajutoare ----------
function el(id) { return document.getElementById(id); }

function mesaj(id, text, fel) {
    const zona = el(id);
    if (!zona) return;
    zona.textContent = text || '';
    zona.className = 'mesaj' + (fel ? ' ' + fel : '');
}

function cereJson(adresa, optiuni) {
    return fetch(adresa, optiuni).then(r => r.json().then(d => {
        // Erorile serverului vin tot ca JSON, cu un mesaj de aratat.
        if (!r.ok && !d.msg) d.msg = 'Eroare ' + r.status;
        return d;
    }));
}

function postJson(adresa, date) {
    return cereJson(adresa, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(date || {}),
    });
}

/** Trimite o singura setare la server. */
function salveazaSetare(cale, valoare) {
    const parti = cale.split('.');
    const pachet = {};
    pachet[parti[0]] = {};
    pachet[parti[0]][parti[1]] = valoare;
    return postJson('/api/setari', pachet).then(d => {
        if (d.status === 'ok') {
            setariCurente = d.setari;
        } else if (typeof notifica === 'function') {
            notifica(d.msg || T('Setarea nu a putut fi salvata.',
                                'The setting could not be saved.'), 'eroare');
        }
        return d;
    });
}

// ---------- 3. legarea comenzilor ----------
function ia(obiect, cale) {
    return cale.split('.').reduce((n, p) => (n == null ? n : n[p]), obiect);
}

/** Selectoarele segmentate (tema, limba, rezolutie...). */
function legaSegmentat(idGrup, cale, laSchimbare) {
    const grup = el(idGrup);
    if (!grup) return;
    grup.querySelectorAll('button').forEach(buton => {
        buton.onclick = () => {
            const brut = buton.dataset.val;
            // Rezolutia si alte optiuni numerice trebuie trimise ca numere.
            const valoare = /^-?\d+$/.test(brut) ? parseInt(brut, 10) : brut;
            grup.querySelectorAll('button').forEach(b => b.classList.remove('activ'));
            buton.classList.add('activ');
            salveazaSetare(cale, valoare);
            if (laSchimbare) laSchimbare(valoare);
        };
    });
}

function marcheazaSegmentat(idGrup, valoare) {
    const grup = el(idGrup);
    if (!grup) return;
    grup.querySelectorAll('button').forEach(b => {
        b.classList.toggle('activ', String(b.dataset.val) === String(valoare));
    });
}

/** Cursoarele si comutatoarele care au atributul data-setare. */
function legaCampuriSimple() {
    document.querySelectorAll('#panouSetari [data-setare]').forEach(camp => {
        const cale = camp.dataset.setare;
        const scrieValoarea = () => {
            const iesire = camp.parentElement &&
                           camp.parentElement.querySelector('output');
            if (iesire) iesire.textContent = formateaza(cale, camp.value);
        };

        if (camp.type === 'checkbox') {
            camp.onchange = () => salveazaSetare(cale, camp.checked);
        } else if (camp.type === 'range') {
            camp.oninput = scrieValoarea;
            // Salvam la eliberarea cursorului, nu la fiecare pixel: altfel ar
            // pleca zeci de cereri pe secunda catre server.
            camp.onchange = () => salveazaSetare(cale, camp.value);
        } else {
            let asteapta = null;
            camp.oninput = () => {
                clearTimeout(asteapta);
                asteapta = setTimeout(() => salveazaSetare(cale, camp.value), 500);
            };
        }
    });
}

function formateaza(cale, valoare) {
    if (cale === 'implicite.prag_protectie') return parseFloat(valoare).toFixed(2) + ' m';
    if (cale === 'avansat.interval_telemetrie') return valoare + ' ms';
    if (cale === 'implicite.viteza' || cale === 'implicite.volum') return valoare + '%';
    return valoare;
}

// ---------- 4. incarcarea setarilor de pe server ----------
function incarcaSetari() {
    return cereJson('/api/setari').then(d => {
        if (d.status !== 'ok') return;
        setariCurente = d.setari;
        const s = d.setari;

        aplicaAspect(s.interfata.tema, s.interfata.densitate, s.interfata.limba);
        marcheazaSegmentat('segTema', s.interfata.tema);
        marcheazaSegmentat('segLimba', s.interfata.limba);
        marcheazaSegmentat('segDensitate', s.interfata.densitate);
        marcheazaSegmentat('segLimbaConv', s.implicite.limba_conversatie);
        marcheazaSegmentat('segRezolutie', s.video.rezolutie);
        marcheazaSegmentat('segNivelLog', s.avansat.nivel_log);

        document.querySelectorAll('#panouSetari [data-setare]').forEach(camp => {
            const valoare = ia(s, camp.dataset.setare);
            if (valoare === undefined) return;
            // Campul in care tocmai scrie cineva nu se suprascrie: altfel
            // textul tastat dispare la prima reincarcare a setarilor.
            if (camp === document.activeElement) return;
            if (camp.type === 'checkbox') camp.checked = !!valoare;
            else camp.value = valoare;
            const iesire = camp.parentElement && camp.parentElement.querySelector('output');
            if (iesire) iesire.textContent = formateaza(camp.dataset.setare, valoare);
        });

        if (el('setRobotUser') && el('setRobotUser') !== document.activeElement) {
            el('setRobotUser').value = d.robot_user || 'nao';
        }
        ultimulRaspuns = d;
        aratStariSecrete(d);
        aratDespre(d.diagnostic);
        return d;
    }).catch(() => {});
}

function aratStariSecrete(d) {
    const cheie = d.secrete.gemini;
    const pastilaCheie = el('stareCheie');
    if (pastilaCheie) {
        pastilaCheie.textContent = cheie.setata
            ? T('pusă · ', 'set · ') + cheie.previzualizare
            : T('lipsește', 'missing');
        pastilaCheie.className = 'pastila ' + (cheie.setata ? 'bine' : 'lipsa');
    }

    const google = el('stareGoogle');
    if (google) {
        google.textContent = d.diagnostic.google_json_gasit
            ? T('găsit', 'found') : T('lipsește', 'missing');
        google.className = 'pastila ' + (d.diagnostic.google_json_gasit ? 'bine' : 'lipsa');
    }

    const dev = el('stareDev');
    if (dev) {
        dev.textContent = d.secrete.parola_dev.setata
            ? T('activ', 'enabled') : T('dezactivat', 'disabled');
        dev.className = 'pastila ' + (d.secrete.parola_dev.setata ? 'bine' : '');
    }

    const ssh = el('stareParolaSsh');
    if (ssh) {
        ssh.textContent = d.secrete.parola_ssh.setata
            ? T('O parolă este salvată. Scrie alta ca să o înlocuiești.',
                'A password is saved. Type another one to replace it.')
            : T('Dacă o salvezi, nu-ți mai e cerută la fiecare trimitere pe robot.',
                'If you save it, you will not be asked every time something is sent to the robot.');
    }
}

function aratDespre(diag) {
    const zona = el('tabelDespre');
    if (!zona || !diag) return;
    const da = T('da', 'yes'), nu = T('nu', 'no');
    const randuri = [
        [T('Versiune', 'Version'), diag.versiune +
            (diag.instalat_la ? T(' · instalată ', ' · installed ') + diag.instalat_la : '')],
        [T('Python', 'Python'), diag.versiune_python],
        [T('Sistem', 'System'), diag.sistem],
        [T('Mod', 'Mode'), diag.mod === 'instalat' ? T('instalat', 'installed')
                                                   : T('portabil', 'portable')],
        [T('Dosar program', 'Program folder'), diag.dosar_cod],
        [T('Dosar date', 'Data folder'), diag.dosar_date],
        [T('Cheie Gemini', 'Gemini key'), diag.cheie_gemini_setata
            ? diag.cheie_gemini_previzualizare : T('lipsește', 'missing')],
        [T('Credențiale Google', 'Google credentials'),
            diag.google_json_gasit ? diag.google_json_cale : T('lipsesc', 'missing')],
        [T('Mod dezvoltator', 'Developer mode'), diag.mod_dezvoltator_activ ? da : nu],
        [T('Parolă SSH salvată', 'SSH password saved'), diag.parola_ssh_setata ? da : nu],
    ];
    zona.innerHTML = '';
    randuri.forEach(([nume, valoare]) => {
        const dt = document.createElement('dt');
        dt.textContent = nume;
        const dd = document.createElement('dd');
        dd.textContent = valoare;
        zona.appendChild(dt);
        zona.appendChild(dd);
    });
    if (el('caleDosarDate')) el('caleDosarDate').textContent = diag.dosar_date;
}

// ---------- 5. deschidere si inchidere ----------
function deschideSetari(sectiune) {
    const panou = el('panouSetari');
    if (!panou) return;
    panou.hidden = false;
    incarcaSetari();
    if (sectiune) araticaSectiune(sectiune);
    const primul = panou.querySelector('.setari-tab');
    if (primul) primul.focus();
}

function inchideSetari() {
    const panou = el('panouSetari');
    if (panou) panou.hidden = true;
    inchideConfirmareReset();
}

function araticaSectiune(id) {
    document.querySelectorAll('#panouSetari .setari-sectiune')
        .forEach(s => s.classList.toggle('activa', s.id === id));
    document.querySelectorAll('#setariMeniu .setari-tab')
        .forEach(t => t.classList.toggle('activ', t.dataset.sectiune === id));
}

// ---------- 6. cheia Gemini ----------
function comutaVizibilitateCheie() {
    cheieVizibila = !cheieVizibila;
    el('campCheie').type = cheieVizibila ? 'text' : 'password';
    el('btnAratCheie').textContent = cheieVizibila ? T('Ascunde', 'Hide') : T('Arată', 'Show');
}

function verificaCheia() {
    const cheie = el('campCheie').value.trim();
    if (!cheie) {
        mesaj('mesajCheie', T('Scrie întâi cheia.', 'Type the key first.'), 'atentie');
        return;
    }
    mesaj('mesajCheie', T('Verific la Google...', 'Checking with Google...'));
    postJson('/api/setari/cheie/verifica', { cheie }).then(d => {
        const fel = d.status === 'ok' ? 'bine' : (d.status === 'gresita' ? 'rau' : 'atentie');
        mesaj('mesajCheie', d.msg, fel);
    }).catch(() => mesaj('mesajCheie', T('Nu am putut verifica.', 'Could not check.'), 'rau'));
}

function salveazaCheia() {
    const cheie = el('campCheie').value.trim();
    if (!cheie) {
        mesaj('mesajCheie', T('Câmpul e gol. Folosește „Șterge cheia" dacă vrei să o elimini.',
                              'The field is empty. Use "Delete key" if you want to remove it.'),
              'atentie');
        return;
    }
    postJson('/api/setari/cheie', { cheie }).then(d => {
        if (d.status !== 'ok') { mesaj('mesajCheie', d.msg, 'rau'); return; }
        mesaj('mesajCheie', T('Cheia a fost salvată.', 'The key has been saved.'), 'bine');
        el('campCheie').value = '';
        el('avizCheieRobot').hidden = false;
        completeazaIpRobot();
        incarcaSetari();
        // Avizul din fila Comunicare nu mai are motiv sa apara.
        if (typeof verificaModAdmin === 'function') verificaModAdmin();
    });
}

function stergeCheia() {
    if (!confirm(T('Ștergi cheia Gemini din aplicație? Robotul își păstrează copia lui.',
                   'Delete the Gemini key from the application? The robot keeps its own copy.'))) return;
    postJson('/api/setari/cheie', { cheie: '' }).then(() => {
        mesaj('mesajCheie', T('Cheia a fost ștearsă.', 'The key has been deleted.'), 'atentie');
        el('avizCheieRobot').hidden = true;
        incarcaSetari();
        if (typeof verificaModAdmin === 'function') verificaModAdmin();
    });
}

function completeazaIpRobot() {
    const camp = el('campIpRobot');
    if (!camp || camp.value) return;
    let ip = '';
    try { ip = localStorage.getItem('nao_ip') || ''; } catch (e) { /* fereastra privata */ }
    if (!ip && setariCurente) ip = setariCurente.robot.ip_implicit || '';
    camp.value = ip;
}

function trimiteCheiaPeRobot() {
    const ip = el('campIpRobot').value.trim();
    const parola = el('campParolaRobotCheie').value;
    if (!ip) {
        mesaj('mesajCheieRobot', T('Scrie IP-ul robotului.', "Type the robot's IP."), 'atentie');
        return;
    }
    mesaj('mesajCheieRobot', T('Mă conectez la robot...', 'Connecting to the robot...'));
    postJson('/api/setari/cheie/trimite-robot', { ip, parola }).then(d => {
        if (d.status === 'ok') {
            mesaj('mesajCheieRobot', d.msg, 'bine');
            el('campParolaRobotCheie').value = '';
            setTimeout(() => { el('avizCheieRobot').hidden = true; }, 4000);
        } else if (d.status === 'need_password') {
            mesaj('mesajCheieRobot', d.msg, 'atentie');
            el('campParolaRobotCheie').focus();
        } else {
            mesaj('mesajCheieRobot', d.msg, 'rau');
        }
    }).catch(() => mesaj('mesajCheieRobot',
        T('Nu am putut vorbi cu aplicația.', 'Could not reach the application.'), 'rau'));
}

// ---------- 7. credentialele Google ----------
function incarcaGoogleJson() {
    const camp = el('fisierGoogle');
    if (!camp.files || !camp.files[0]) return;
    const date = new FormData();
    date.append('fisier', camp.files[0]);
    mesaj('mesajGoogle', T('Verific fișierul...', 'Checking the file...'));
    cereJson('/api/setari/google-json', { method: 'POST', body: date }).then(d => {
        if (d.status === 'ok') {
            mesaj('mesajGoogle',
                  T('Salvat. Cont: ', 'Saved. Account: ') + (d.cont || '—'), 'bine');
            incarcaSetari();
        } else {
            mesaj('mesajGoogle', d.msg, 'rau');
        }
        camp.value = '';
    });
}

// ---------- 8. modul dezvoltator ----------
function salveazaParolaDev() {
    const curenta = el('campParolaDevCurenta').value;
    const noua = el('campParolaDevNoua').value;
    if (!noua) {
        mesaj('mesajDev', T('Scrie parola nouă.', 'Type the new password.'), 'atentie');
        return;
    }
    postJson('/api/setari/parola-dev', { curenta, noua }).then(d => {
        if (d.status !== 'ok') { mesaj('mesajDev', d.msg, 'rau'); return; }
        mesaj('mesajDev', T('Modul dezvoltator este activ. Intri scriind „admin" în loc de IP.',
                            'Developer mode is enabled. Enter it by typing "admin" instead of an IP.'),
              'bine');
        el('campParolaDevCurenta').value = '';
        el('campParolaDevNoua').value = '';
        incarcaSetari();
    });
}

function dezactiveazaDev() {
    const curenta = el('campParolaDevCurenta').value;
    if (!confirm(T('Dezactivezi modul dezvoltator? Nu se va mai putea intra deloc în el.',
                   'Disable developer mode? It will not be reachable at all afterwards.'))) return;
    postJson('/api/setari/parola-dev', { curenta, noua: '' }).then(d => {
        if (d.status !== 'ok') { mesaj('mesajDev', d.msg, 'rau'); return; }
        mesaj('mesajDev', T('Modul dezvoltator a fost dezactivat.',
                            'Developer mode has been disabled.'), 'atentie');
        el('campParolaDevCurenta').value = '';
        incarcaSetari();
    });
}

// ---------- 9. parola SSH ----------
function salveazaParolaSsh() {
    const parola = el('setRobotParola').value;
    postJson('/api/setari/parola-ssh', { parola }).then(() => {
        el('setRobotParola').value = '';
        incarcaSetari();
        if (typeof notifica === 'function') {
            notifica(parola ? T('Parola SSH a fost salvată.', 'SSH password saved.')
                            : T('Parola SSH a fost ștearsă.', 'SSH password removed.'), 'ok', 3);
        }
    });
}

// ---------- 10. date ----------
function deschideDosarDate() {
    postJson('/api/setari/deschide-dosar').then(d => {
        if (d.status !== 'ok' && typeof notifica === 'function') {
            notifica(d.msg || T('Nu am putut deschide dosarul.',
                                'Could not open the folder.'), 'eroare');
        }
    });
}

function importaSetari() {
    const camp = el('fisierImport');
    if (!camp.files || !camp.files[0]) return;
    const date = new FormData();
    date.append('fisier', camp.files[0]);
    cereJson('/api/setari/import', { method: 'POST', body: date }).then(d => {
        if (d.status === 'ok') {
            mesaj('mesajImport', T('Setările au fost importate.',
                                   'Settings have been imported.'), 'bine');
            incarcaSetari();
        } else {
            mesaj('mesajImport', d.msg, 'rau');
        }
        camp.value = '';
    });
}

function stergeFise() {
    const raspuns = prompt(T('Se șterg TOATE fișele de evaluare. Se păstrează o copie alături, pe disc.\n\nScrie STERGE ca să confirmi:',
                             'ALL screening records will be deleted. A copy is kept next to them on disk.\n\nType STERGE to confirm:'));
    if (!raspuns || raspuns.trim().toUpperCase() !== 'STERGE') return;
    postJson('/api/setari/fise/sterge-tot', { confirmare: 'STERGE' }).then(d => {
        if (d.status === 'ok') {
            mesaj('mesajFise', T('Fișele au fost șterse. Copia: ', 'Records deleted. Copy: ')
                               + d.copie, 'atentie');
            if (typeof loadProfiles === 'function') loadProfiles();
        } else {
            mesaj('mesajFise', d.msg, 'rau');
        }
    });
}

function golesteLog() {
    postJson('/api/setari/log/goleste').then(d => {
        mesaj('mesajDate', d.status === 'ok'
            ? T('Jurnalul a fost golit.', 'The log has been cleared.')
            : (d.msg || 'Eroare'), d.status === 'ok' ? 'bine' : 'rau');
    });
}

function golesteIstoric() {
    postJson('/api/setari/istoric/goleste').then(d => {
        mesaj('mesajDate', d.status === 'ok'
            ? T('Istoricul de IP-uri a fost golit.', 'The IP history has been cleared.')
            : (d.msg || 'Eroare'), d.status === 'ok' ? 'bine' : 'rau');
        if (typeof loadHistory === 'function') loadHistory();
    });
}

// ---------- 11. revenirea la valorile prestabilite ----------
function deschideConfirmareReset() {
    el('confirmareReset').hidden = false;
    el('campConfirmareReset').value = '';
    el('btnConfirmaReset').disabled = true;
    mesaj('mesajReset', '');
    el('campConfirmareReset').focus();
}

function inchideConfirmareReset() {
    const cutie = el('confirmareReset');
    if (cutie) cutie.hidden = true;
}

function verificaConfirmareReset() {
    const scris = el('campConfirmareReset').value.trim().toUpperCase();
    el('btnConfirmaReset').disabled = (scris !== 'RESETEAZA');
}

function executaReset() {
    const buton = el('btnConfirmaReset');
    buton.disabled = true;
    postJson('/api/setari/reset', { confirmare: 'RESETEAZA' }).then(d => {
        if (d.status !== 'ok') {
            mesaj('mesajReset', d.msg, 'rau');
            buton.disabled = false;
            return;
        }
        mesaj('mesajReset', d.msg, 'atentie');
        try { localStorage.removeItem(CHEIE_LOCALA); } catch (e) { /* fereastra privata */ }
        incarcaSetari().then(() => {
            setTimeout(() => {
                inchideConfirmareReset();
                araticaSectiune('s-chei');
                if (typeof notifica === 'function') {
                    notifica(T('Totul a fost resetat. Pune o cheie Gemini nouă ca robotul să poată răspunde.',
                               'Everything was reset. Add a new Gemini key so the robot can answer.'),
                             'atentie', 10);
                }
            }, 1400);
        });
    });
}

// ---------- 12. pornire ----------
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('#setariMeniu .setari-tab').forEach(tab => {
        tab.onclick = () => araticaSectiune(tab.dataset.sectiune);
    });

    legaSegmentat('segTema', 'interfata.tema', v => aplicaAspect(v, null, null));
    legaSegmentat('segLimba', 'interfata.limba', v => aplicaAspect(null, null, v));
    legaSegmentat('segDensitate', 'interfata.densitate', v => aplicaAspect(null, v, null));
    legaSegmentat('segLimbaConv', 'implicite.limba_conversatie', v => {
        // Se aplica si robotului acum, nu doar la urmatoarea conectare.
        fetch('/api/chat/language?lang=' + v).catch(() => {});
        if (typeof setLanguage === 'function') setLanguage(v);
    });
    legaSegmentat('segRezolutie', 'video.rezolutie', reporneteCamera);
    legaSegmentat('segNivelLog', 'avansat.nivel_log');
    legaCampuriSimple();

    const campUser = el('setRobotUser');
    if (campUser) {
        let asteapta = null;
        campUser.oninput = () => {
            clearTimeout(asteapta);
            asteapta = setTimeout(
                () => postJson('/api/setari', { robot_user: campUser.value }), 500);
        };
    }

    // Camera trebuie reluata cand se schimba imaginea ceruta.
    ['setFps', 'setCalitate'].forEach(id => {
        const camp = el(id);
        if (camp) camp.addEventListener('change', reporneteCamera);
    });

    // Intervalul de telemetrie se aplica imediat, nu la urmatoarea pornire.
    const campInterval = el('setIntervalTelemetrie');
    if (campInterval) campInterval.addEventListener('change', () => {
        if (typeof porneteTelemetria === 'function') {
            porneteTelemetria(parseInt(campInterval.value, 10));
        }
    });

    // Esc inchide intai confirmarea, apoi panoul.
    document.addEventListener('keydown', e => {
        if (e.key !== 'Escape') return;
        const conf = el('confirmareReset');
        if (conf && !conf.hidden) { inchideConfirmareReset(); return; }
        const panou = el('panouSetari');
        if (panou && !panou.hidden) inchideSetari();
    });

    // Click pe fundal inchide panoul, ca la orice fereastra de acest fel.
    const panou = el('panouSetari');
    if (panou) panou.addEventListener('mousedown', e => {
        if (e.target === panou) inchideSetari();
    });

    // La schimbarea limbii redesenam doar textele construite din cod.
    // Nu reincarcam setarile de pe server: incarcarea aplica din nou limba,
    // iar asta ar porni o bucla fara sfarsit.
    document.addEventListener('limba-schimbata', () => {
        if (ultimulRaspuns) {
            aratStariSecrete(ultimulRaspuns);
            aratDespre(ultimulRaspuns.diagnostic);
        }
    });

    incarcaSetari();
});

function reporneteCamera() {
    // Fluxul curent foloseste inca vechile valori; il cerem din nou.
    const img = el('camImg');
    if (img && img.src && img.src.indexOf('/video_feed') !== -1) {
        setTimeout(() => { img.src = '/video_feed?' + Date.now(); }, 350);
    }
}

// Functiile chemate direct din HTML.
window.deschideSetari = deschideSetari;
window.inchideSetari = inchideSetari;
window.comutaVizibilitateCheie = comutaVizibilitateCheie;
window.verificaCheia = verificaCheia;
window.salveazaCheia = salveazaCheia;
window.stergeCheia = stergeCheia;
window.trimiteCheiaPeRobot = trimiteCheiaPeRobot;
window.incarcaGoogleJson = incarcaGoogleJson;
window.salveazaParolaDev = salveazaParolaDev;
window.dezactiveazaDev = dezactiveazaDev;
window.salveazaParolaSsh = salveazaParolaSsh;
window.deschideDosarDate = deschideDosarDate;
window.importaSetari = importaSetari;
window.stergeFise = stergeFise;
window.golesteLog = golesteLog;
window.golesteIstoric = golesteIstoric;
window.deschideConfirmareReset = deschideConfirmareReset;
window.inchideConfirmareReset = inchideConfirmareReset;
window.verificaConfirmareReset = verificaConfirmareReset;
window.executaReset = executaReset;
window.setariAplicatie = { incarca: incarcaSetari, curente: () => setariCurente };

})();
