// ===================================================================
// Sesiuni inregistrate: inregistrarea cu webcam-ul, lista, detaliile,
// cronologia evenimentelor si a privirii, importul si exportul.
//
// Inregistrare: camera porneste inaintea evaluarii; momentul exact in care
// incepe video-ul (T0) e trimis serverului, care noteaza evenimentele
// evaluarii pe acelasi ceas. La final video-ul e trimis si procesat.
// ===================================================================
(function () {
'use strict';

const $ = id => document.getElementById(id);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const formular = o => Object.entries(o).map(([k, v]) => encodeURIComponent(k) + '=' + encodeURIComponent(v ?? '')).join('&');
const anunta = (m, tip) => (typeof notifica === 'function') ? notifica(m, tip) : console.log(m);

function mmss(s) {
    if (s === null || s === undefined || !isFinite(s)) return '—';
    s = Math.max(0, s);
    return Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
}
function marime(b) {
    if (!b) return '0 MB';
    return b > 1e9 ? (b / 1e9).toFixed(1) + ' GB' : (b / 1e6).toFixed(b > 1e8 ? 0 : 1) + ' MB';
}
// textele pasilor de calibrare (salvate in romana in sesiune), in engleza dupa id
const PASI_EN = {
    centru1: 'Look at the robot\'s eyes', sus: 'Look up', centru2: 'Back to the robot', jos: 'Look down', centru3: 'Back to the robot',
    stanga: 'Look left', centru4: 'Back to the robot', dreapta: 'Look right', centru5: 'Look at the robot',
    t1_camera: 'Look at the camera · blink normally', t2_1: 'Head straight · look at the camera', t2_2: 'Head slightly left · eyes on the camera',
    t2_3: 'Head slightly right · eyes on the camera', t2_4: 'Head fully left (profile)', t2_5: 'Head fully right (profile)',
    t2_6: 'Chin up · look at the ceiling', t2_7: 'Head down · look at the floor', t2_8: 'Head straight · look at the camera',
    t3_2: 'Eyes only up', t3_4: 'Eyes only down', t3_6: 'Eyes only left', t3_8: 'Eyes only right',
    t4_scurt1: 'Short: a glance left, then back', t4_scurt2: 'Short: a glance up, then back', t4_scurt3: 'Short: a glance right, then back',
    t4_lung1: 'Long: keep looking left', t4_lung2: 'Long: keep looking up', t5_intro: 'Test 5 · Sit at ~50 cm',
    t5_camera_50: '50 cm · look at the camera', t5_postit_50: '50 cm · look at the note under the camera', t5_muta: 'Move to ~1 m',
    t5_camera_100: '1 m · look at the camera', t5_postit_100: '1 m · look at the note under the camera',
};
function textPas(id, ro) {
    if (T('ro', 'en') === 'ro') return ro || id;
    return PASI_EN[id] || (/^t3_\d$|^t4_camera\d$/.test(id) ? 'Look at the camera' : (ro || id));
}
// mesaje venite de pe server (in romana)
const MESAJE_EN = {
    'Nu există o calibrare scurtă a acestui pacient înaintea validării.': 'This patient has no short calibration before the validation.',
    'Ai ales valorile generale pentru această sesiune.': 'You chose the general values for this session.',
    'fără pași măsurați': 'no measured steps',
    'Calibrarea s-a încheiat.': 'The calibration has finished.', 'Calibrarea a fost oprită.': 'The calibration was stopped.',
    'Pregătesc vocea...': 'Preparing the voice...',
};
const mesajServer = m => (T('ro', 'en') === 'en' && MESAJE_EN[m]) || m;
window.mesajServer = mesajServer;

function numeEveniment(n) {
    let m = /^q(\d+)_(ask|think|answer|after)$/.exec(n);
    if (m) return T('Întrebarea ', 'Question ') + m[1] + ' · ' + ({
        ask: T('robotul întreabă', 'robot asks'), think: T('gândire', 'thinking'),
        answer: T('răspuns', 'answer'), after: T('așteaptă robotul', 'waits for the robot') })[m[2]];
    m = /^cal_spune_(.+)$/.exec(n);
    if (m) return T('Calibrare · instrucțiunea ', 'Calibration · instruction ') + m[1];
    m = /^cal_(.+)$/.exec(n);
    if (m) return T('Calibrare · ', 'Calibration · ') + textPas(m[1], m[1]);
    return { intro: T('Introducere', 'Introduction'), outro: T('Încheiere', 'Closing') }[n] || n;
}
const tipEveniment = n => /_answer$/.test(n) ? 'raspuns' : /_think$/.test(n) ? 'gandire' : /_after$/.test(n) ? 'asteptare' : 'robot';

// ===================================================================
// Camera laptopului (modul dezvoltator): un singur flux, folosit de
// panoul camerei din Control, de previzualizarea din Evaluare si de
// inregistrare. Se cere o singura data permisiunea.
// ===================================================================
const CameraDev = (function () {
    let flux = null, cerere = null;

    function anuntaToti() {
        const v = $('autCamVideo');
        if (v) { v.srcObject = flux; if (flux) v.play().catch(() => {}); }
        if ($('autCamGol')) $('autCamGol').style.display = flux ? 'none' : 'flex';
        if ($('autCamBtn')) $('autCamBtn').textContent = flux ? T('Oprește camera', 'Stop camera') : T('Pornește camera', 'Start camera');
        if (typeof camDevSchimbata === 'function') camDevSchimbata(flux);
    }

    function obtine() {
        if (flux && flux.active) return Promise.resolve(flux);
        if (cerere) return cerere;
        if (!navigator.mediaDevices) return Promise.reject(new Error(T('browserul nu are acces la cameră', 'no camera access')));
        const video = { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } };
        cerere = navigator.mediaDevices.getUserMedia({ video: video, audio: true })
            .catch(() => navigator.mediaDevices.getUserMedia({ video: video }))      // fara microfon, macar video
            .then(f => { flux = f; cerere = null; anuntaToti(); return f; })
            .catch(e => { cerere = null; throw e; });
        return cerere;
    }

    function opreste() {
        if (Inregistrare.activa()) { anunta(T('Camera filmează acum. Oprește întâi înregistrarea.', 'The camera is recording. Stop the recording first.'), 'atentie'); return; }
        if (flux) flux.getTracks().forEach(t => t.stop());
        flux = null; anuntaToti();
    }

    function comuta() {
        if (flux) opreste();
        else obtine().catch(e => anunta(T('Nu am putut porni camera: ', 'Could not start the camera: ') + (e.message || e.name), 'eroare'));
    }

    return { obtine, opreste, comuta, activa: () => !!flux };
})();

// ===================================================================
// Inregistrarea cu webcam-ul
// ===================================================================
const Inregistrare = (function () {
    let flux = null, rec = null, bucati = [], t0 = 0, sid = null, ceas = null, verificare = null, oprire = null;
    let pauzat = 0, pauzaDin = 0, anulata = false;   // ms petrecute pe pauza; inceputul pauzei curente

    const filmat = () => (pauzaDin || Date.now()) - t0 - pauzat;      // ms de video filmat
    // pe fila Evaluare camera se vede deja in cardul ei; widget-ul plutitor apare doar in rest
    function arataWidget() {
        const peEvaluare = $('autism') && $('autism').classList.contains('active');
        $('recWidget').style.display = rec && !peEvaluare ? 'flex' : 'none';
    }

    function tipMedia() {
        const variante = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm', 'video/mp4'];
        return variante.find(t => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || '';
    }

    async function porneste(profil) {
        if (rec) throw new Error(T('o înregistrare rulează deja', 'a recording is already running'));
        if (!navigator.mediaDevices || !window.MediaRecorder)
            throw new Error(T('browserul nu poate înregistra', 'this browser cannot record'));
        flux = await CameraDev.obtine();
        const tip = tipMedia();
        rec = new MediaRecorder(flux, tip ? { mimeType: tip, videoBitsPerSecond: 2500000 } : undefined);
        bucati = []; pauzat = 0; pauzaDin = 0; anulata = false;
        rec.ondataavailable = e => { if (e.data && e.data.size) bucati.push(e.data); };
        await new Promise(gata => { rec.onstart = gata; rec.start(1000); });
        t0 = Date.now();

        const r = await fetch('/api/sesiuni/start', {
            method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: formular({ t0: t0, profil_id: profil.profil_id, profil: profil.profil, sursa: 'webcam' })
        }).then(r => r.json());
        if (r.status !== 'ok') { try { rec.stop(); } catch (e) { /* */ } rec = null; throw new Error(r.msg || 'server'); }
        sid = r.id;
        if ($('autCamRec')) { $('autCamRec').style.display = 'inline'; $('autCamRec').textContent = '● REC'; }

        const v = $('recPreview'); v.srcObject = flux; v.play().catch(() => {});
        arataWidget();
        ceas = setInterval(() => {
            $('recTimp').textContent = mmss(filmat() / 1000) + (pauzaDin ? ' ⏸' : '');
            arataWidget();
        }, 500);
        verificare = setInterval(() => {
            fetch('/api/sesiuni/activa').then(r => r.json()).then(d => {
                if (d.activa && d.id === sid) $('recEv').textContent = d.evenimente + T(' evenimente', ' events');
                if (!d.activa || d.id !== sid) anuleaza();       // sesiunea nu mai exista pe server
                else if (d.terminata) opreste();
            }).catch(() => {});
        }, 1000);
        return sid;
    }

    function opresteFlux() {
        // camera ramane pornita pentru previzualizare; o opresti din butonul ei
        flux = null;
        if ($('autCamRec')) $('autCamRec').style.display = 'none';
    }

    function opreste() {
        if (!rec || oprire) return oprire;
        clearInterval(ceas); clearInterval(verificare);
        oprire = new Promise(gata => {
            rec.onstop = () => {
                if (pauzaDin) { pauzat += Date.now() - pauzaDin; pauzaDin = 0; }
                const durata = Date.now() - t0 - pauzat;
                const aruncata = anulata;
                const blob = new Blob(bucati, { type: rec.mimeType || 'video/webm' });
                const id = sid;
                opresteFlux();
                rec = null; sid = null; bucati = []; oprire = null;
                arataWidget();
                if (aruncata) { gata(); return; }          // evaluare oprita: video-ul nu se trimite
                trimite(id, blob, durata).then(gata);
            };
            try { rec.stop(); } catch (e) { rec.onstop(); }
        });
        return oprire;
    }

    // pauza evaluarii opreste si filmarea (serverul scade pauza din timpii evenimentelor)
    function pauza() {
        if (!rec || pauzaDin || rec.state !== 'recording') return;
        try { rec.pause(); } catch (e) { return; }
        pauzaDin = Date.now();
        if ($('autCamRec')) $('autCamRec').textContent = '⏸ ' + T('PAUZĂ', 'PAUSED');
    }
    function reluare() {
        if (!rec || !pauzaDin) return;
        try { rec.resume(); } catch (e) { /* */ }
        pauzat += Date.now() - pauzaDin; pauzaDin = 0;
        if ($('autCamRec')) $('autCamRec').textContent = '● REC';
    }
    // evaluarea a fost oprita: filmarea se opreste si video-ul se arunca
    function anuleaza() {
        if (!rec) return Promise.resolve();
        anulata = true;
        return opreste();
    }

    function trimite(id, blob, durata) {
        const fd = new FormData();
        fd.append('video', blob, 'sesiune' + (blob.type.includes('mp4') ? '.mp4' : '.webm'));
        fd.append('durata', durata);
        return fetch('/api/sesiuni/' + id + '/video', { method: 'POST', body: fd })
            .then(r => r.json()).then(d => {
                if (d.anulata) return;
                if (!d.procesare) anunta(T('Înregistrarea nu se poate analiza: ', 'The recording cannot be analysed: ') + (d.msg || ''), 'atentie');
            }).catch(() => anunta(T('Nu am putut salva înregistrarea.', 'Could not save the recording.'), 'eroare'));
    }

    window.addEventListener('beforeunload', e => { if (rec) { e.preventDefault(); e.returnValue = ''; } });
    return { porneste, opreste, pauza, reluare, anuleaza, activa: () => !!rec };
})();

// ===================================================================
// Pagina Sesiuni
// ===================================================================
const Sesiuni = (function () {
    let lista = [], selectat = null, detaliu = null, poll = null, motor = null, ocupat = false;

    function incarca(selecteaza) {
        if (selecteaza) selectat = selecteaza;
        return fetch('/api/sesiuni').then(r => r.json()).then(d => {
            lista = d.sesiuni || []; motor = d.motor;
            randeazaLista();
            randeazaMotor(d);
            $('sesSpatiu').textContent = lista.length + T(' sesiuni · ', ' sessions · ') + marime(d.total_marime);
            if (selectat && selectat.startsWith('profil:')) { /* tabelul calibrarilor ramane deschis */ }
            else if (selectat && lista.some(s => s.id === selectat)) deschide(selectat, true);
            else if (!selectat && lista.length) deschide(lista[0].id);
            else if (!lista.length) randeazaGol();
            const eraOcupat = ocupat;
            ocupat = !!d.procesare_activa;
            const bt = $('sesToate');
            if (bt) { bt.disabled = ocupat; bt.title = ocupat ? T('Se procesează o sesiune: așteaptă să se termine.', 'A session is being processed: wait for it to finish.') : ''; }
            if (eraOcupat !== ocupat && detaliu && selectat && !selectat.startsWith('profil:')) deschide(selectat, true);
            const lucreaza = lista.some(s => ['procesare', 'de_procesat', 'inregistrare', 'inregistrare_robot', 'conversie'].includes(s.stare)) ||
                             (d.instalare && d.instalare.stare === 'lucru');
            if (lucreaza && !poll) poll = setInterval(() => incarca(), 2000);
            if (!lucreaza && poll) { clearInterval(poll); poll = null; }
        }).catch(() => {});
    }

    function randeazaMotor(d) {
        const el = $('sesMotor');
        if (d.motor) { el.style.display = 'none'; return; }
        const inst = d.instalare || {};
        el.style.display = 'block';
        el.innerHTML = '<b>' + T('Lipsește motorul de analiză', 'Analysis engine missing') + '</b><br>' +
            (d.motor_motiv ? esc(d.motor_motiv) + ' ' : '') +
            T('Analiza provizorie folosește OpenCV 4 (~40 MB).', 'The provisional analysis uses OpenCV 4 (~40 MB).') +
            (inst.stare === 'lucru' || inst.stare === 'gata' ? '<div class="ses-motor-st">' + esc(inst.mesaj) + '</div>'
             : '<button class="btn-mic" onclick="Sesiuni.instaleazaMotor()">' + T('Instalează OpenCV 4', 'Install OpenCV 4') + '</button>' +
               (inst.stare === 'eroare' ? '<div class="ses-motor-st er">' + esc(inst.mesaj) + '</div>' : ''));
    }

    const STARI = {
        inregistrare: ['rec', () => T('se înregistrează', 'recording')],
        inregistrare_robot: ['rec', () => T('filmează robotul', 'robot filming')],
        conversie: ['lucru', () => T('se pregătește', 'preparing')],
        de_procesat: ['asteapta', () => T('în așteptare', 'queued')],
        procesare: ['lucru', () => T('se procesează', 'processing')],
        asteapta_motor: ['asteapta', () => T('așteaptă motorul', 'needs engine')],
        gata: ['gata', () => T('procesată', 'processed')],
        eroare: ['eroare', () => T('eroare', 'error')],
    };

    // ---------- lista: un folder pe pacient; evaluarile si calibrarile se disting ----------
    let foldere = {};
    try { foldere = JSON.parse(localStorage.getItem('sesFoldere') || '{}'); } catch (e) { foldere = {}; }
    const cheieFolder = s => s.profil_id ? 'p:' + s.profil_id : 'n:' + (s.profil || '');
    const TIP = s => s.tip !== 'calibrare' ? ['eval', T('Evaluare', 'Screening')]
        : s.protocol === 'validare' ? ['valid', T('Validare', 'Validation')] : ['cal', T('Calibrare', 'Calibration')];
    const ora = s => (s.creat || '').slice(11, 16);

    function itemHtml(s, legat) {
        const st = STARI[s.stare] || ['asteapta', () => s.stare || '—'];
        const tip = TIP(s);
        // acelasi procent ca in detaliu: contactul ponderat pe faze (doar la evaluari)
        const rz = s.rezumat || {}, val = rz.contact_ponderat !== null && rz.contact_ponderat !== undefined ? rz.contact_ponderat : rz.contact;
        const pct = tip[0] === 'eval' && val !== null && val !== undefined ? Math.round(val) : null;
        const prog = s.stare === 'procesare' ? '<div class="ses-mini-bara"><i style="width:' + (s.progres || 0) + '%"></i></div>' : '';
        return '<div class="ses-item ses-fel-' + tip[0] + (s.id === selectat ? ' activ' : '') + '" onclick="Sesiuni.deschide(\'' + s.id + '\')">' +
            '<div class="ses-item-sus"><span><span class="ses-fel ' + tip[0] + '">' + tip[1] + '</span>' +
            (s.salvata === false ? ' <em class="ses-nesalv">' + T('nesalvată', 'unsaved') + '</em>' : '') + '</span>' +
            (pct !== null ? '<span class="ses-pct">' + pct + '%</span>' : '') + '</div>' +
            (legat ? '<div class="ses-legat">↳ ' + T('după calibrarea de la ', 'after the calibration at ') + esc(legat) + '</div>' : '') +
            '<div class="ses-item-jos"><span>' + esc((s.creat || '').slice(0, 16)) + ' · ' + mmss(s.durata) + '</span>' +
            '<span class="ses-st ' + st[0] + '">' + st[1]() + '</span></div>' + prog + '</div>';
    }

    function randeazaLista() {
        const grupuri = [], dupaCheie = {};
        lista.forEach(s => {          // lista vine de la cea mai noua la cea mai veche
            const k = cheieFolder(s);
            if (!dupaCheie[k]) { dupaCheie[k] = { cheie: k, nume: s.profil || T('Fără subiect', 'No subject'), pid: s.profil_id, sesiuni: [] }; grupuri.push(dupaCheie[k]); }
            dupaCheie[k].sesiuni.push(s);
        });
        const selFolder = selectat && selectat.startsWith('profil:') ? 'p:' + selectat.slice(7)
            : (lista.find(s => s.id === selectat) ? cheieFolder(lista.find(s => s.id === selectat)) : null);
        $('sesLista').innerHTML = grupuri.map((g, i) => {
            const deschis = foldere[g.cheie] !== undefined ? foldere[g.cheie] : (g.cheie === selFolder || (i === 0 && !selFolder));
            const nCal = g.sesiuni.filter(s => s.tip === 'calibrare' && s.protocol !== 'validare').length;
            const nVal = g.sesiuni.filter(s => s.tip === 'calibrare' && s.protocol === 'validare').length;
            const nEv = g.sesiuni.length - nCal - nVal;
            let corp = '';
            if (deschis) {
                if (g.pid && nCal) corp += '<div class="ses-item ses-item-profil' + (selectat === 'profil:' + g.pid ? ' activ' : '') +
                    '" onclick="Sesiuni.deschideProfil(\'' + esc(g.pid) + '\')">⚙ ' + T('Calibrările pacientului', 'Patient calibrations') +
                    '<small>' + T('valorile algoritmului: general vs. fiecare calibrare', 'algorithm values: general vs. each calibration') + '</small></div>';
                corp += g.sesiuni.map((s, j) => {
                    // evaluare facuta imediat dupa o calibrare (in 15 min): le legam vizual
                    let legat = null;
                    if (s.tip !== 'calibrare') {
                        const c = g.sesiuni.slice(j + 1).find(x => x.tip === 'calibrare');
                        const dt = c ? (new Date((s.creat || '').replace(' ', 'T')) - new Date((c.creat || '').replace(' ', 'T'))) / 60000 : null;
                        if (c && dt !== null && dt >= 0 && dt <= 15 && g.sesiuni.slice(j + 1, g.sesiuni.indexOf(c)).every(x => x.tip === 'calibrare')) legat = ora(c);
                    }
                    return itemHtml(s, legat);
                }).join('');
            }
            return '<div class="ses-folder' + (deschis ? ' deschis' : '') + '"><div class="ses-folder-cap" onclick="Sesiuni.comutaFolder(\'' + esc(g.cheie).replace(/'/g, "\\'") + '\')">' +
                '<span class="ses-folder-sageata">' + (deschis ? '▾' : '▸') + '</span>📁 <b>' + esc(g.nume) + '</b>' +
                '<span class="ses-folder-nr">' + nEv + ' ' + T('eval.', 'scr.') + (nCal ? ' · ' + nCal + ' ' + T('calib.', 'calib.') : '') +
                (nVal ? ' · ' + nVal + ' ' + T('valid.', 'valid.') : '') + '</span></div>' +
                (deschis ? '<div class="ses-folder-corp">' + corp + '</div>' : '') + '</div>';
        }).join('') || '<div class="ses-gol-mic">' + T('Nicio sesiune încă.', 'No sessions yet.') + '</div>';
    }

    function comutaFolder(k) {
        const el = [...document.querySelectorAll('.ses-folder-cap')].find(x => x.getAttribute('onclick').includes("'" + k.replace(/'/g, "\\'") + "'"));
        const deschis = el ? el.parentElement.classList.contains('deschis') : false;
        foldere[k] = !deschis;
        try { localStorage.setItem('sesFoldere', JSON.stringify(foldere)); } catch (e) { /* */ }
        randeazaLista();
    }

    // ---------- calibrarile unui pacient: valorile generale si corectiile (+/-) ----------
    let profilDate = null;
    function deschideProfil(pid) {
        selectat = 'profil:' + pid;
        randeazaLista();
        return fetch('/api/profiluri/' + encodeURIComponent(pid) + '/calibrari').then(r => r.json()).then(d => { profilDate = d; randeazaProfil(); });
    }
    function trimiteProfil(corp) {
        const pid = profilDate.profil_id;
        return fetch('/api/profiluri/' + encodeURIComponent(pid) + '/calibrari', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corp)
        }).then(r => r.json()).then(d => { if (d.status === 'ok') { profilDate = d; randeazaProfil(); } });
    }
    function folosesteCalibrarea(sid) { trimiteProfil({ fixeaza: sid || null }); }
    function stergeCalibrarea(sid) {
        const toate = sid === 'toate';
        if (!confirm(toate ? T('Ștergi TOATE calibrările acestui pacient (și sesiunile lor)? Evaluările revin la valorile generale. Validările rămân.',
                               'Delete ALL calibrations of this patient (and their sessions)? Screenings go back to the general values. Validations stay.')
                           : T('Ștergi această calibrare și sesiunea ei? Evaluările care o foloseau se recalculează.',
                               'Delete this calibration and its session? Screenings that used it are recomputed.'))) return;
        const pid = profilDate.profil_id;
        fetch('/api/profiluri/' + encodeURIComponent(pid) + '/sterge_calibrari', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sesiune: sid })
        }).then(r => r.json()).then(() => { incarca(); deschideProfil(pid); });
    }
    function redenumesteCalibrarea(sid) {
        const c = profilDate.calibrari.find(x => x.sesiune === sid);
        const nume = prompt(T('Numele calibrării (ex. „cu ochelari”):', 'Calibration name (e.g. “with glasses”):'), (c && c.eticheta) || '');
        if (nume !== null) trimiteProfil({ sesiune: sid, eticheta: nume });
    }

    function randeazaProfil() {
        const d = profilDate, g = d.general;
        const s0 = lista.find(s => s.profil_id === d.profil_id);
        const numar = v => v.toFixed(1).replace('.', ',');
        const semn = v => (v > 0.05 ? '+' : v < -0.05 ? '−' : '±') + numar(Math.abs(v));
        // marimea corectiei: fata de pragul pentru verde (10% din latimea ochiului)
        const nivel = (a, mic, mediu) => a < mic ? ['mica', T('mică', 'small')] : a < mediu ? ['medie', T('medie', 'medium')] : ['mare', T('mare', 'large')];
        const celula = (txt, niv, brut) => '<td class="pc-val"><span class="pc-delta ' + (niv ? niv[0] : '') + '">' + txt + '</span>' +
            (brut ? '<small>' + brut + '</small>' : '') + '</td>';
        const cal = d.calibrari.slice().reverse();     // cea mai noua prima, langa valorile generale
        const randuri = [
            [T('Privirea spre robot · stânga–dreapta', 'Gaze at the robot · left–right'),
             T('Unde stă irisul între colțurile ochiului când copilul privește robotul. Diferența e în procente din lățimea ochiului.',
               'Where the iris sits between the eye corners when the child looks at the robot. Difference in % of eye width.'),
             g.t_neutru.toFixed(3), c => { const v = (c.t_neutru - g.t_neutru) * 100; return celula(semn(v) + '%', nivel(Math.abs(v), 3, 7), c.t_neutru.toFixed(3)); }],
            [T('Privirea spre robot · sus–jos', 'Gaze at the robot · up–down'),
             T('La fel, pe verticală: − = irisul mai sus decât media, + = mai jos (de obicei din poziția camerei față de ochi).',
               'Same, vertically: − = iris higher than average, + = lower (usually from where the camera sits).'),
             g.v_neutru.toFixed(3), c => { const v = (c.v_neutru - g.v_neutru) * 100; return celula(semn(v) + '%' + (Math.abs(v) >= 0.5 ? ' <em>' + (v < 0 ? T('mai sus', 'higher') : T('mai jos', 'lower')) + '</em>' : ''), nivel(Math.abs(v), 3, 7), c.v_neutru.toFixed(3)); }],
            [T('Deschiderea ochilor', 'Eye opening'),
             T('Cât de deschiși sunt ochii de obicei. De aici algoritmul știe când pleoapele coboară (privire în jos) sau ochii se închid.',
               'How open the eyes usually are. This tells the algorithm when the lids drop (looking down) or the eyes close.'),
             g.deschidere_referinta.toFixed(3), c => { if (!c.deschidere_referinta) return '<td class="pc-val">—</td>'; const v = (c.deschidere_referinta / g.deschidere_referinta - 1) * 100;
                 return celula(semn(v) + '%' + (Math.abs(v) >= 1 ? ' <em>' + (v > 0 ? T('mai deschiși', 'more open') : T('mai închiși', 'less open')) + '</em>' : ''), nivel(Math.abs(v), 15, 30), c.deschidere_referinta.toFixed(3)); }],
            [T('Ochi măsurați', 'Eyes measured'), T('Din cadrele în care privea robotul. Sub 60%, calibrarea e mai puțin sigură (lumină, distanță, ochelari).',
               'Of the frames looking at the robot. Below 60% the calibration is less reliable (light, distance, glasses).'),
             '—', c => '<td class="pc-val">' + (c.calitate == null ? '—' : Math.round(c.calitate) + '%') + (c.cadre ? '<small>' + c.cadre + T(' cadre', ' frames') + '</small>' : '') + '</td>'],
        ];
        const total = c => { const a = Math.max(Math.abs(c.t_neutru - g.t_neutru), Math.abs(c.v_neutru - g.v_neutru)) * 100; return nivel(a, 3, 7); };
        const TEXT_TOTAL = { mica: T('aproape de valorile generale', 'close to the general values'), medie: T('corecție utilă', 'useful correction'),
                             mare: T('fără calibrare, contactul real ar ieși des galben', 'without it, real contact would often show yellow') };
        const numeCal = c => c.eticheta || (c.salvat || c.sesiune || '').slice(0, 16);
        const cap = c => '<th class="pc-col' + (c.sesiune === d.folosita ? ' folosita' : '') + '"><div class="pc-nume">' + esc(numeCal(c)) +
            ' <button class="pc-btn-link" title="' + T('Redenumește', 'Rename') + '" onclick="Sesiuni.redenumesteCalibrarea(\'' + c.sesiune + '\')">✎</button></div>' +
            '<small>' + esc((c.salvat || '').slice(0, 16)) + ' · ' + (c.protocol === 'validare' ? T('validare', 'validation') : T('calibrare scurtă', 'short calibration')) + '</small>' +
            '<button class="pc-btn-link pc-sterge" title="' + T('Șterge calibrarea', 'Delete calibration') + '" onclick="Sesiuni.stergeCalibrarea(\'' + c.sesiune + '\')">🗑</button>' +
            (c.sesiune === d.folosita ? '<div class="pc-folosita">✓ ' + (d.fixat ? T('aleasă manual', 'chosen manually') : T('folosită acum', 'in use')) + '</div>'
                : '<button class="btn-mic pc-foloseste" onclick="Sesiuni.folosesteCalibrarea(\'' + c.sesiune + '\')">' + T('Folosește aceasta', 'Use this one') + '</button>') + '</th>';

        let h = '<div class="ses-antet"><div><h2 class="ses-h">' + esc((s0 && s0.profil) || d.profil_id) + '</h2><div class="ses-sub">' +
            T('Calibrările pacientului · ', 'Patient calibrations · ') + d.calibrari.length + '</div></div></div>';
        if (!d.calibrari.length) {
            $('sesDetaliu').innerHTML = h + '<div class="card"><p>' + T('Acest pacient nu are încă o calibrare reușită.', 'This patient has no successful calibration yet.') + '</p></div>';
            return;
        }
        h += '<div class="card pc-card"><h2>' + T('Valorile algoritmului: general și după fiecare calibrare', 'Algorithm values: general and after each calibration') + '</h2>' +
            '<ul class="pc-cum"><li>' + T('<b>General</b> = valorile cu care algoritmul pornește pentru oricine.', '<b>General</b> = the values the algorithm starts with for anyone.') + '</li>' +
            '<li>' + T('Fiecare coloană = o calibrare. <b>+ / −</b> arată cât a trebuit mutat punctul „privește robotul” pentru acest copil, ca la geometria roților.',
                       'Each column = one calibration. <b>+ / −</b> shows how far the “looking at the robot” point had to move for this child, like wheel alignment.') + '</li>' +
            '<li>' + T('<span class="pc-delta mica">verde</span> corecție mică · <span class="pc-delta medie">galben</span> medie · <span class="pc-delta mare">roșu</span> mare. Pentru verde, privirea poate devia cel mult 10% din lățimea ochiului.',
                       '<span class="pc-delta mica">green</span> small correction · <span class="pc-delta medie">yellow</span> medium · <span class="pc-delta mare">red</span> large. For green, the gaze may deviate at most 10% of eye width.') + '</li></ul>' +
            '<div class="pc-scroll"><table class="pc-tabel"><thead><tr><th class="pc-param"></th><th class="pc-col pc-general"><div class="pc-nume">' + T('General', 'General') + '</div><small>' + T('toți pacienții · camera laptopului', 'all patients · laptop camera') + '</small></th>' +
            cal.map(cap).join('') + '</tr></thead><tbody>' +
            randuri.map(r => '<tr><td class="pc-param"><b>' + r[0] + '</b><small>' + r[1] + '</small></td><td class="pc-val pc-general">' + r[2] + '</td>' + cal.map(r[3]).join('') + '</tr>').join('') +
            '<tr class="pc-total"><td class="pc-param"><b>' + T('Corecția pentru privire', 'Gaze correction') + '</b></td><td class="pc-val pc-general">—</td>' +
            cal.map(c => { const n = total(c); return '<td class="pc-val"><span class="pc-delta ' + n[0] + '">' + n[1] + '</span><small>' + TEXT_TOTAL[n[0]] + '</small></td>'; }).join('') +
            '</tr></tbody></table></div>' +
            '<p class="pc-nota">' + (d.fixat
                ? T('Evaluările acestui pacient folosesc calibrarea aleasă manual. ', 'This patient\'s screenings use the manually chosen calibration. ') +
                  '<button class="btn-mic" onclick="Sesiuni.folosesteCalibrarea(null)">' + T('Revino la automat', 'Back to automatic') + '</button>'
                : T('Automat: fiecare evaluare folosește ultima calibrare făcută înaintea ei. O calibrare nouă o înlocuiește pe cea veche, dar cele vechi rămân aici și le poți alege oricând cu „Folosește aceasta”.',
                    'Automatic: each screening uses the latest calibration made before it. A new calibration replaces the old one, but older ones stay here and you can pick one anytime with “Use this one”.')) +
            ' ' + T('După ce schimbi calibrarea, apasă „Aplică pragurile” la evaluările deja procesate ca să fie recalculate.', 'After changing the calibration, press “Apply thresholds” on already processed screenings to recompute them.') + '</p>' +
            '<p class="pc-nota"><button class="btn-mic ses-sterge" onclick="Sesiuni.stergeCalibrarea(\'toate\')">🗑 ' + T('Șterge toate calibrările', 'Delete all calibrations') + '</button> ' +
            T('pentru un nou început: evaluările revin la valorile generale, validările rămân.', 'to start over: screenings go back to the general values, validations stay.') + '</p></div>';
        $('sesDetaliu').innerHTML = h;
    }

    function randeazaGol() {
        $('sesDetaliu').innerHTML = '<div class="ses-gol">' +
            '<div class="ses-gol-icon">📹</div>' +
            '<h3>' + T('Nicio sesiune înregistrată', 'No recorded session') + '</h3>' +
            '<p>' + T('În fila <b>Evaluare Autism</b>, cu <b>📹 Înregistrează</b> bifat, camera acestui calculator filmează evaluarea. ' +
                      'La final, video-ul se analizează aici: cât timp a privit copilul spre robot, la fiecare întrebare.',
                      'In the <b>Autism Screening</b> tab, with <b>📹 Record</b> ticked, this computer\'s camera films the screening. ' +
                      'Afterwards the video is analysed here: how long the child looked at the robot, for each question.') + '</p>' +
            '<p class="ses-mic">' + T('Poți și importa un video filmat cu telefonul sau cu robotul.',
                                      'You can also import a video filmed with a phone or the robot.') + '</p></div>';
    }

    function deschide(id, liniste) {
        selectat = id;
        randeazaLista();
        return fetch('/api/sesiuni/' + id).then(r => r.json()).then(d => {
            if (d.status !== 'ok') return;
            const schimbat = !detaliu || detaliu.sesiune.id !== id ||
                             detaliu.sesiune.stare !== d.sesiune.stare || (!detaliu.rezultate && d.rezultate) ||
                             detaliu.sesiune.salvata !== d.sesiune.salvata || JSON.stringify(detaliu.evaluare) !== JSON.stringify(d.evaluare);
            detaliu = d;
            if (schimbat || !liniste) randeazaDetaliu();
            else actualizeazaProgres();
        });
    }

    function actualizeazaProgres() {
        const b = $('sesProgresBara');
        if (b) b.style.width = (detaliu.sesiune.progres || 0) + '%';
    }

    function durataTotala() {
        const r = detaliu.rezultate, s = detaliu.sesiune;
        const ultim = Math.max(0, ...detaliu.evenimente.map(e => e.end || e.start || 0));
        return (r && r.durata_video) || s.durata || ultim || 1;
    }

    function kpi(et, val, sub, cls) {
        return '<div class="ses-kpi ' + (cls || '') + '"><div class="ses-kpi-et">' + et + '</div>' +
               '<div class="ses-kpi-val">' + val + '</div><div class="ses-kpi-sub">' + sub + '</div></div>';
    }
    const pctTxt = v => (v === null || v === undefined) ? '—' : Math.round(v) + '<small>%</small>';

    // tipul sesiunii si, la evaluari si validari, cu ce valori se puncteaza (alegerea terapeutului)
    function liniaCalibrare(s, r) {
        const tip = TIP(s);
        let t = '<span class="ses-fel ' + tip[0] + '">' + tip[1] + '</span> ';
        const alege = r && s.profil_id && (tip[0] === 'eval' || tip[0] === 'valid');
        if (alege) {
            const val = s.calibrare_aleasa || 'auto';
            t += '<label class="ses-cal-alege">' + (tip[0] === 'eval' ? T('Punctată cu: ', 'Scored with: ') : T('Comparată cu: ', 'Compared with: ')) +
                '<select id="sesCalAlegere" onchange="Sesiuni.alegeCalibrarea(this.value)">' +
                '<option value="auto"' + (val === 'auto' ? ' selected' : '') + '>' + (tip[0] === 'eval' ? T('automat (ultima calibrare dinainte)', 'automatic (latest calibration before)') : T('automat (calibrarea scurtă dinainte)', 'automatic (short calibration before)')) + '</option>' +
                '<option value="general"' + (val === 'general' ? ' selected' : '') + '>' + T('valorile generale', 'the general values') + '</option>' +
                (val !== 'auto' && val !== 'general' ? '<option value="' + esc(val) + '" selected>' + esc(val) + '</option>' : '') +
                '</select></label>';
            if (tip[0] === 'eval') {
                const p = r.profil_personal;
                t += ' <span class="ses-cal-folosita">' + (p ? '→ ' + T('calibrarea ', 'calibration ') + '<b>' + esc(p.eticheta || (p.salvat || p.sesiune_calibrare || '').slice(0, 16)) + '</b>'
                                                         : '→ ' + T('valorile generale', 'the general values')) + '</span>';
            }
            // optiunile cu calibrarile pacientului vin dupa randare
            fetch('/api/profiluri/' + encodeURIComponent(s.profil_id) + '/calibrari').then(x => x.json()).then(d => {
                const sel = $('sesCalAlegere');
                if (!sel || !d.calibrari) return;
                [...sel.options].filter(o => o.value !== 'auto' && o.value !== 'general').forEach(o => o.remove());
                d.calibrari.slice().reverse().filter(c => c.sesiune !== s.id).forEach(c => {
                    const o = document.createElement('option');
                    o.value = c.sesiune; o.textContent = T('calibrarea ', 'calibration ') + (c.eticheta ? c.eticheta + ' · ' : '') + (c.salvat || c.sesiune).slice(0, 16);
                    if (c.sesiune === s.calibrare_aleasa) o.selected = true;
                    sel.appendChild(o);
                });
            }).catch(() => {});
        }
        return '<div class="ses-sub ses-cal-linie">' + t + '</div>';
    }

    function alegeCalibrarea(v) {
        if (!detaliu) return;
        const id = detaliu.sesiune.id, sel = $('sesCalAlegere');
        if (sel) sel.disabled = true;
        fetch('/api/sesiuni/' + id + '/calibrare', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ alegere: v }) })
            .then(x => x.json()).then(() => { detaliu = null; return deschide(id); }).catch(() => { if (sel) sel.disabled = false; });
    }

    function randeazaDetaliu() {
        const s = detaliu.sesiune, r = detaliu.rezultate, t = r ? r.total : null;
        const st = STARI[s.stare] || ['asteapta', () => s.stare];
        const actiuni =
            (s.are_video && s.stare !== 'procesare' && s.stare !== 'de_procesat' && s.stare !== 'inregistrare'
                ? '<button class="btn-mic" onclick="Sesiuni.proceseaza()"' + (ocupat ? ' disabled title="' + T('Se procesează altă sesiune: așteaptă să se termine.', 'Another session is being processed: wait for it to finish.') + '"' : '') + '>' +
                  (r ? T('Reprocesează', 'Reprocess') : T('Procesează', 'Process')) + '</button>' : '') +
            (r && r.versiune_algoritm >= 2 && s.stare !== 'procesare'
                ? '<button class="btn-mic" onclick="Sesiuni.repuncteaza()" title="' + T('Recalculează stările și statisticile cu pragurile din config_cv.json, fără să reanalizeze video-ul', 'Recompute states and statistics with the thresholds in config_cv.json, without re-analysing the video') + '">' + T('Aplică pragurile', 'Apply thresholds') + '</button>' : '') +
            (r ? '<a class="btn-mic" href="/api/sesiuni/' + s.id + '/export.csv">' + T('Export CSV', 'Export CSV') + '</a>' : '') +
            '<button class="btn-mic ses-sterge" onclick="Sesiuni.sterge()">' + T('Șterge', 'Delete') + '</button>';

        let html = '<div class="ses-antet"><div><h2 class="ses-h">' + esc(s.profil || T('Fără subiect', 'No subject')) + '</h2>' +
            '<div class="ses-sub">' + esc(s.creat || '') + ' · ' + mmss(durataTotala()) + ' · ' +
            esc({ webcam: T('webcam (mod dezvoltator)', 'webcam (developer mode)'), import: T('importat', 'imported') + (s.fisier_original ? ': ' + s.fisier_original : ''), robot: T('camera robotului', 'robot camera') }[s.sursa] || s.sursa || '') +
            '</div>' + liniaCalibrare(s, r) + '</div><div class="ses-actiuni"><span class="ses-st ' + st[0] + '">' + st[1]() + '</span>' + actiuni + '</div></div>';

        if (s.stare === 'procesare' || s.stare === 'de_procesat') {
            html += '<div class="ses-proc"><div>' + T('Se analizează video-ul...', 'Analysing the video...') +
                    '</div><div class="ses-bara-inc"><i id="sesProgresBara" style="width:' + (s.progres || 0) + '%"></i></div></div>';
        }
        if (s.stare === 'eroare') html += '<div class="ses-eroare">' + esc(s.eroare || T('Procesarea a eșuat.', 'Processing failed.')) + '</div>';
        if (s.stare === 'asteapta_motor') html += '<div class="ses-eroare atent">' +
            T('Instalează motorul de analiză (stânga) ca să procesezi sesiunea.', 'Install the analysis engine (left) to process the session.') + '</div>';

        const M = r && r.metrici, areOchi = t && t.contact_ochi !== null && t.contact_ochi !== undefined;
        const faceOchi = areOchi ? T('față ', 'face ') + Math.round(t.contact_fata) + '% · ' + T('ochi ', 'eyes ') + Math.round(t.contact_ochi) + '%' : '';
        const CAL = r && r.calibrare;
        if (CAL) {
            // doar ce intra in prezentare: Kappa, F1, acuratetea si (la validare) diferenta facuta de profil
            const g = ((CAL.global || {}).final || {}).strict || {};
            const P = CAL.cu_profil && CAL.cu_profil.disponibil ? (((CAL.cu_profil.global || {}).final || {}).strict || {}) : null;
            html += '<div class="ses-kpis">' +
                kpi('Kappa (Cohen)', nr2(g.kappa), acordKappa(g.kappa), 'mare') +
                kpi(T('F1 mediu', 'Macro F1'), nr2(g.f1_macro), T('contact ', 'contact ') + nr2(g.f1_contact) + ' · ' + T('fără contact ', 'no contact ') + nr2(g.f1_fara)) +
                kpi(T('Acuratețe', 'Accuracy'), g.acuratete == null ? '—' : Math.round(g.acuratete * 100) + '<small>%</small>', g.cadre + T(' cadre punctate', ' scored frames')) +
                (CAL.protocol === 'validare'
                    ? kpi(T('Cu calibrare', 'With calibration'), P ? nr2(P.kappa) : '—',
                          P ? 'Kappa · F1 ' + nr2(P.f1_macro) + ' · ' + esc(CAL.cu_profil.eticheta || (CAL.cu_profil.salvat || '').slice(0, 16))
                            : esc(mesajServer((CAL.cu_profil && CAL.cu_profil.motiv) || T('fără calibrare scurtă', 'no short calibration'))))
                    : kpi(T('Viteză', 'Speed'), CAL.viteza ? CAL.viteza.ms_pe_cadru + '<small> ms</small>' : '—', T('pe cadru analizat', 'per analysed frame'))) +
                '</div>';
        } else if (M && M.cu_faze) {
            html += '<div class="ses-kpis">' +
                kpi(T('Contact vizual pe faze', 'Eye contact by phase'), pctTxt(M.contact_ponderat),
                    T('brut pe toată sesiunea: ', 'raw, whole session: ') + (t.contact === null ? '—' : Math.round(t.contact) + '%') + (faceOchi ? ' · ' + faceOchi : ''), 'mare') +
                kpi(T('Când robotul vorbește', 'While the robot speaks'), pctTxt(M.pct_ascultare), T('pondere maximă · tipic ~70–75%', 'full weight · typical ~70–75%')) +
                kpi(T('Când răspunde', 'While answering'), pctTxt(M.pct_vorbire), T('pondere medie · tipic ~40–50%', 'half weight · typical ~40–50%')) +
                kpi(T('Modulație Δ', 'Modulation Δ'), M.delta_mod === null || M.delta_mod === undefined ? '—' : (M.delta_mod > 0 ? '+' : '') + Math.round(M.delta_mod),
                    T('ascultare − gândire (gândire: ', 'listening − thinking (thinking: ') + (M.pct_gandire === null ? '—' : Math.round(M.pct_gandire) + '%') + ')') +
                '</div>';
        } else {
            html += '<div class="ses-kpis">' +
                kpi(T('Contact vizual', 'Eye contact'), pctTxt(t && t.contact), faceOchi || T('din toată sesiunea', 'over the whole session'), 'mare') +
                kpi(T('Când robotul vorbește', 'While the robot speaks'), pctTxt(t && t.intrebari), T('întrebările', 'the questions')) +
                kpi(T('Când răspunde', 'While answering'), pctTxt(t && t.raspunsuri), T('răspunsurile', 'the answers')) +
                kpi(T('Fața întoarsă', 'Face turned'), pctTxt(t && t.intoarsa), T('fața nu se vede: ', 'face not visible: ') + (t && t.lipsa !== null && t.lipsa !== undefined ? Math.round(t.lipsa) + '%' : '—')) +
                '</div>';
        }

        html += '<div class="card ses-player">' +
            (s.are_video ? '<div class="ses-video-wrap" id="sesVideoWrap"><video id="sesVideo" src="/api/sesiuni/' + s.id + '/fisier_video" controls controlslist="nofullscreen" disablepictureinpicture preload="metadata" playsinline></video>' +
                           '<canvas id="sesOverlay"></canvas><div class="ses-verdict" id="sesVerdict"></div>' +
                           '<button class="ses-ecran-complet" id="sesEcranComplet" onclick="Sesiuni.ecranComplet()" title="' + T('Ecran complet, cu rezultatul algoritmului', 'Full screen, with the algorithm output') + '">⛶</button></div>' +
                           (r ? '<label class="ses-arata"><input type="checkbox" id="sesArata" ' + (arataAnaliza ? 'checked' : '') +
                                ' onchange="Sesiuni.arataAnaliza(this.checked)"> ' + T('Arată rezultatul algoritmului peste video', 'Show the algorithm output on the video') +
                                (r.casete ? '' : ' <small>(' + T('fără chenarul feței: apasă Reprocesează ca să-l ai', 'no face box: press Reprocess to get it') + ')</small>') + '</label>' +
                                (r.brut ? '<label class="ses-arata"><input type="checkbox" ' + (semnalBrut ? 'checked' : '') +
                                    ' onchange="Sesiuni.semnalBrut(this.checked)"> ' + T('Semnal brut (cadru cu cadru, fără netezire)', 'Raw signal (frame by frame, no smoothing)') + '</label>' : '') : '')
                         : '<div class="ses-fara-video">' + T('Video-ul nu a ajuns încă.', 'The video has not arrived yet.') + '</div>') +
            '<canvas id="sesCrono" height="104"></canvas>' +
            '<div class="ses-legenda" id="sesLegenda">' + legenda() + '</div></div>';

        html += cardEvaluare();
        if (CAL) html += cardCalibrare(s, r, CAL);
        if (!CAL) html += cardStatistici();
        if (!CAL) html += '<div class="ses-vederi" role="tablist">' + [
                ['tot', T('Mesaje + contact vizual', 'Messages + eye contact')],
                ['mesaje', T('Doar mesajele', 'Messages only')],
                ['contact', T('Doar contactul vizual', 'Eye contact only')]]
            .map(([k, et]) => '<button class="' + (vedere === k ? 'activ' : '') + '" onclick="Sesiuni.vedere(\'' + k + '\')">' + et + '</button>').join('') +
            '</div>';
        if (!CAL) html += '<div id="sesVedere">' + continutVedere() + '</div>';

        if (r) html += '<div class="ses-nota">' + T('Motor: ', 'Engine: ') + esc(T(r.motor, String(r.motor || '').replace('fata (Haar, urmarita)', 'face (Haar, tracked)').replace('ochii', 'eyes').replace(' si ', ' and '))) + ' · ' + r.fps_analiza +
            T(' cadre/s analizate · procesat în ', ' frames/s analysed · processed in ') + (r.durata_procesare ?? '—') + ' s. ' +
            (r.ochi && r.metrici
                ? T('Contactul vizual = 50% fața orientată spre cameră + 50% ochii îndreptați spre robot, urmărind o singură față. Clipitul păstrează starea anterioară; o stare nouă contează după ' + r.config_cv.timp.histerezis_s + ' s; abaterile mai scurte de ' + r.config_cv.timp.punte_s + ' s dintre două priviri spre robot fac parte din același episod; lipsa contactului de cel puțin ' + r.config_cv.timp.episod_lipsa_s + ' s e un episod (marcat pe cronologie). Scorul ponderează fazele: robotul vorbește ×1, răspuns ×0,5, gândirea și așteptarea nu se punctează. Pragurile: config_cv.json.',
                    'Eye contact = 50% face toward the camera + 50% eyes on the robot, tracking a single face. Blinks keep the previous state; a new state counts after ' + r.config_cv.timp.histerezis_s + ' s; look-aways shorter than ' + r.config_cv.timp.punte_s + ' s between two looks at the robot belong to the same bout; no contact for at least ' + r.config_cv.timp.episod_lipsa_s + ' s is an episode (marked on the timeline). The score weights phases: robot speaks ×1, answer ×0.5, thinking and waiting are not scored. Thresholds: config_cv.json.')
                : r.ochi
                ? T('Contactul vizual = 50% fața orientată spre cameră + 50% ochii îndreptați spre robot (cercurile de pe video: verde = spre robot, galben = aproape, roșu = în altă parte; marja: 10% din lățimea ochiului). Analizată cu versiunea veche: apasă Reprocesează pentru urmărirea feței, clipit, episoade și fazele dialogului.',
                    'Eye contact = 50% face toward the camera + 50% eyes on the robot (circles on the video: green = on the robot, yellow = close, red = elsewhere; margin: 10% of the eye width). Analysed with the old version: press Reprocess for face tracking, blinks, episodes and dialogue phases.')
                : T('Sesiunea a fost procesată fără analiza ochilor: contactul vizual ține cont doar de orientarea feței. Apasă Reprocesează ca să adaugi ochii.',
                    'This session was processed without the eye analysis: eye contact only reflects the face orientation. Press Reprocess to add the eyes.')) + '</div>';

        $('sesDetaliu').innerHTML = html;
        pregatestePlayer();
    }

    // ---------- vederi, statistici, evaluare ----------
    let vedere = 'tot';
    function schimbaVederea(v) {
        vedere = v;
        document.querySelectorAll('.ses-vederi button').forEach((b, i) => b.classList.toggle('activ', ['tot', 'mesaje', 'contact'][i] === v));
        $('sesVedere').innerHTML = continutVedere();
        $('sesLegenda').innerHTML = legenda();
        deseneaza();
    }

    function legenda() {
        const ev = '<span><i class="lg robot"></i>' + T('robotul vorbește', 'robot speaks') + '</span>' +
                   '<span><i class="lg gandire"></i>' + T('gândire', 'thinking') + '</span>' +
                   '<span><i class="lg raspuns"></i>' + T('răspuns', 'answer') + '</span>' +
                   '<span><i class="lg asteptare"></i>' + T('așteaptă robotul', 'waits for robot') + '</span>';
        const r = detaliu && detaliu.rezultate;
        const pr = r && r.versiune_algoritm >= 2
            ? '<span><i class="lg contact"></i>' + T('fața spre robot', 'face toward the robot') + '</span>' +
              '<span><i class="lg lipsa"></i>' + T('fața întoarsă / nu se vede', 'face turned / not visible') + '</span>' +
              '<span><i class="lg episod"></i>' + T('fără contact ≥ ', 'no contact ≥ ') + r.config_cv.timp.episod_lipsa_s + ' s</span>'
            : '<span><i class="lg contact"></i>' + T('contact vizual', 'eye contact') + '</span>' +
              '<span><i class="lg intoarsa"></i>' + T('contact parțial (fața din profil)', 'partial contact (face in profile)') + '</span>' +
              '<span><i class="lg lipsa"></i>' + T('fără contact (nicio față)', 'no contact (no face)') + '</span>';
        const oc = r && r.ochi ? '<span class="lg-ochi"><i class="lg ochi2"></i><i class="lg ochi1"></i><i class="lg ochi0"></i>' +
            T('ochii: spre robot / aproape / în altă parte', 'eyes: at the robot / close / elsewhere') + '</span>' : '';
        return vedere === 'mesaje' ? ev : vedere === 'contact' ? pr + oc : ev + pr + oc;
    }

    // segmentele continue ale privirii: [[start, end, stare], ...]
    function segmente() {
        const r = detaliu.rezultate;
        if (!r || !r.cronologie.length) return [];
        const pas = 1 / r.fps_analiza, out = [];
        const cf = r.contact_final;
        for (const [i, [t, st0]] of r.cronologie.entries()) {
            const st = cf ? cf[i] : st0;
            const u = out[out.length - 1];
            if (u && u[2] === st && t - u[1] < pas * 1.6) u[1] = t + pas;
            else out.push([t, t + pas, st]);
        }
        return out;
    }

    function statistici() {
        const ev = detaliu.evenimente.filter(e => e.kind === 'span' && e.end !== null);
        const dur = n => ev.filter(e => n.test(e.name)).reduce((a, e) => a + (e.end - e.start), 0);
        const raspunsuri = ev.filter(e => /_answer$/.test(e.name));
        const medie = re => { const l = ev.filter(e => re.test(e.name)); return l.length ? dur(re) / l.length : null; };
        const seg = segmente(), priviri = seg.filter(x => x[2] === 2).map(x => x[1] - x[0]);
        const D = durataTotala();
        return {
            durata: D,
            intrebari: ev.filter(e => /^q\d+_ask$/.test(e.name)).length,
            vorbireRobot: dur(/_ask$|^intro$|^outro$/),
            timpRaspuns: dur(/_answer$/),
            raspunsMediu: raspunsuri.length ? dur(/_answer$/) / raspunsuri.length : null,
            gandireMedie: medie(/_think$/), gandireTotal: dur(/_think$/),
            gandireMax: Math.max(0, ...ev.filter(e => /_think$/.test(e.name)).map(e => e.end - e.start)) || null,
            asteptareMedie: medie(/_after$/),
            pauze: detaliu.evenimente.filter(e => e.name === 'pause').length,
            priviri: priviri.length,
            privireMax: priviri.length ? Math.max(...priviri) : null,
            privireMedie: priviri.length ? priviri.reduce((a, b) => a + b, 0) / priviri.length : null,
            pePrivireMin: priviri.length && D ? priviri.length / (D / 60) : null,
            intoarceri: seg.filter((x, i) => x[2] === 2 && seg[i + 1] && seg[i + 1][2] !== 2).length,
        };
    }

    const sec = v => (v === null || v === undefined) ? '—' : v < 60 ? v.toFixed(1) + ' s' : mmss(v);
    function stat(et, val) { return '<div class="ses-stat"><span>' + et + '</span><b>' + val + '</b></div>'; }

    // ---------- calibrare: algoritmul fata de eticheta asteptata din protocol ----------
    function acordKappa(k) {
        if (k === null || k === undefined) return '—';
        const praguri = [[0.81, T('acord aproape perfect', 'almost perfect agreement')], [0.61, T('acord substanțial', 'substantial agreement')],
                         [0.41, T('acord moderat', 'moderate agreement')], [0.21, T('acord rezonabil', 'fair agreement')], [0, T('acord slab', 'slight agreement')]];
        for (const [p, txt] of praguri) if (k >= p) return txt + ' (Landis & Koch)';
        return T('sub întâmplare', 'below chance');
    }
    const _TESTE = () => ({ 0: T('Calibrare', 'Calibration'), 1: T('1 · Privire constantă', '1 · Steady gaze'), 2: T('2 · Rotiri de cap', '2 · Head turns'),
                         3: T('3 · Doar ochii', '3 · Eyes only'), 4: T('4 · Devieri scurte / lungi', '4 · Short / long look-aways'), 5: T('5 · Paralaxă și distanță', '5 · Parallax and distance') });
    const TESTE_NUME = new Proxy({}, { get: (o, k) => _TESTE()[k] });   // se traduce la fiecare citire
    const pc = v => v === null || v === undefined ? '—' : Math.round(v * 100) + '%';
    const nr2 = v => v === null || v === undefined ? '—' : v.toFixed(2);

    function matriceHtml(m, titlu) {
        if (!m) return '';
        const c = (g, p) => (m[g] || {})[p] || 0;
        const rand = (g, et) => '<tr><th>' + et + '</th>' + [2, 1, 0].map(p => '<td class="num' + ((g === 2 && p === 2) || (g === 0 && p === 0) ? ' corect' : '') + '">' + c(g, p) + '</td>').join('') + '</tr>';
        return '<div class="cal-matrice"><div class="cal-mic">' + titlu + '</div><table class="ses-tabel"><thead><tr><th>' + T('așteptat ↓ / algoritm →', 'expected ↓ / algorithm →') +
            '</th><th class="num">' + T('verde', 'green') + '</th><th class="num">' + T('galben', 'yellow') + '</th><th class="num">' + T('roșu', 'red') + '</th></tr></thead><tbody>' +
            rand(2, T('contact', 'contact')) + rand(0, T('fără contact', 'no contact')) + '</tbody></table></div>';
    }

    function cardCalibrare(s, r, C) {
        const adaptiv = (C.pasi || []).some(p => p.adaptiv);
        const P = C.cu_profil && C.cu_profil.disponibil ? C.cu_profil : null;
        const st = (bl, fel) => ((bl || {})[fel] || {}).strict || {};
        const asteptat = a => a === 2 ? '<span class="cal-et verde">' + T('contact', 'contact') + '</span>' : a === 0 ? '<span class="cal-et rosu">' + T('fără', 'none') + '</span>' : '<span class="cal-et">—</span>';
        let h = '<div class="card ses-cal"><div class="ses-cal-antet"><h2>' + T('Algoritmul față de ce i s-a cerut persoanei', 'Algorithm vs. what the person was asked') + '</h2></div>' +
            '<p class="cal-mic">' + T('Verde = contact; galben și roșu = fără contact. Prima ', 'Green = contact; yellow and red = no contact. The first ') + C.tampon[0] +
            T(' s după fiecare instrucțiune nu se punctează.', ' s after each instruction is not scored.') +
            (adaptiv ? ' ' + T('Calibrare scurtă: se punctează doar momentele ținute, deci scorul e orientativ.', 'Short calibration: only the held moments are scored, so the score is indicative.') : '') + '</p>';
        // 1. pe teste: F1 si Kappa (si cu profil, la validare)
        const teste = Object.keys(C.pe_test || {}).filter(k => C.pe_test[k]);
        if (teste.length > 1 || P) {
            h += '<table class="ses-tabel cal-teste"><thead><tr><th>' + T('Test', 'Test') + '</th><th class="num">F1</th><th class="num">Kappa</th>' +
                (P ? '<th class="num cal-cp">F1 ' + T('cu calibrare', 'w/ calibration') + '</th><th class="num cal-cp">Kappa ' + T('cu calibrare', 'w/ calibration') + '</th>' : '') + '</tr></thead><tbody>' +
                [['tot', T('Toată sesiunea', 'Whole session'), C.global, P && P.global]].concat(teste.map(k => [k, TESTE_NUME[k] || k, C.pe_test[k], P && (P.pe_test || {})[k]]))
                .map(([k, nume, b0, b1]) => {
                    const f = st(b0, 'final'), f1 = st(b1, 'final');
                    return '<tr' + (k === 'tot' ? ' class="cal-tot"' : '') + '><td>' + nume + '</td><td class="num">' + nr2(f.f1_macro) + '</td><td class="num">' + nr2(f.kappa) + '</td>' +
                        (P ? '<td class="num cal-cp"><b>' + nr2(f1.f1_macro) + '</b></td><td class="num cal-cp"><b>' + nr2(f1.kappa) + '</b></td>' : '') + '</tr>';
                }).join('') + '</tbody></table>' +
                '<p class="cal-mic">' + T('Kappa „—”: testul cere doar contact, deci Kappa nu se poate calcula.', 'Kappa “—”: the test asks only for contact, so Kappa cannot be computed.') +
                (P ? ' ' + T('„Cu calibrare”: aceleași cadre, punctate cu calibrarea ', '“With calibration”: same frames, scored with the calibration ') + '<b>' +
                     esc(P.eticheta || (P.salvat || P.sesiune_calibrare || '').slice(0, 16)) + '</b>.' : '') + '</p>';
        }
        // 2. brut vs. netezit (pentru prezentare)
        const gb = st(C.global, 'brut'), gf = st(C.global, 'final'), sw = C.schimbari_pe_minut || {};
        h += '<div class="cal-doua"><div><div class="cal-mic">' + T('Fără netezire vs. cu netezire în timp', 'Without vs. with temporal smoothing') + '</div>' +
            '<table class="ses-tabel"><thead><tr><th></th><th class="num">' + T('Brut', 'Raw') + '</th><th class="num">' + T('Netezit', 'Smoothed') + '</th></tr></thead><tbody>' +
            '<tr><td>F1</td><td class="num">' + nr2(gb.f1_macro) + '</td><td class="num"><b>' + nr2(gf.f1_macro) + '</b></td></tr>' +
            '<tr><td>Kappa</td><td class="num">' + nr2(gb.kappa) + '</td><td class="num"><b>' + nr2(gf.kappa) + '</b></td></tr>' +
            '<tr><td>' + T('Acuratețe', 'Accuracy') + '</td><td class="num">' + pc(gb.acuratete) + '</td><td class="num"><b>' + pc(gf.acuratete) + '</b></td></tr>' +
            '<tr><td>' + T('Schimbări de stare / min', 'State switches / min') + '</td><td class="num">' + (sw.brut == null ? '—' : sw.brut) + '</td><td class="num"><b>' + (sw.final == null ? '—' : sw.final) + '</b></td></tr>' +
            '</tbody></table>' +
            (C.viteza ? '<div class="cal-mic">' + T('Viteză: ', 'Speed: ') + C.viteza.ms_pe_cadru + T(' ms pe cadru', ' ms per frame') + '</div>' : '') + '</div>' +
            // 3. matricea de confuzie (erorile)
            '<div>' + matriceHtml(((C.global || {}).final || {}).matrice, T('Erorile (matricea de confuzie)', 'Errors (confusion matrix)')) +
            '<div class="cal-mic">' + T('Fals pozitiv = verde când nu trebuia contact. Fals negativ = galben sau roșu când trebuia contact.',
                                        'False positive = green when no contact was expected. False negative = yellow or red when contact was expected.') +
            (C.episoade ? ' ' + T('Devieri lungi găsite: ', 'Long look-aways found: ') + '<b>' + C.episoade.lungi_gasite + '/' + C.episoade.lungi + '</b>' +
                (C.episoade.false ? ', ' + C.episoade.false + T(' false', ' false') : '') + '.' : '') + '</div></div></div>';
        // 4. pe pasi (ascuns) si profilul invatat (o linie)
        h += '<details class="cal-pasi"><summary>' + T('Fiecare pas (', 'Every step (') + C.pasi.length + ')</summary><table class="ses-tabel"><thead><tr><th>' + T('Pas', 'Step') +
            '</th><th>' + T('Așteptat', 'Expected') + '</th><th class="num">' + T('Verde', 'Green') + '</th><th class="num">' + T('Corect', 'Correct') + '</th>' +
            (adaptiv ? '<th class="num">' + T('Mișcarea', 'Movement') + '</th>' : '') + '</tr></thead><tbody>' +
            C.pasi.map(p => '<tr onclick="Sesiuni.sari(' + p.start + ')" class="cal-rand-pas"><td>' + esc(textPas(p.id, p.text)) + (p.deviere ? ' <small>(' + (p.deviere === 'scurta' ? T('scurtă', 'short') : T('lungă', 'long')) + ')</small>' : '') +
                '</td><td>' + asteptat(p.asteptat) + '</td><td class="num">' + (p.verde_final == null ? '—' : Math.round(p.verde_final) + '%') + '</td><td class="num">' +
                (p.corect_final == null ? '—' : '<b>' + Math.round(p.corect_final) + '%</b>') + '</td>' +
                (adaptiv ? '<td class="num">' + (!p.adaptiv ? '—' : p.reusit ? '✓ ' + (p.reactie_s == null ? '' : p.reactie_s.toFixed(1) + ' s') : '<span class="cal-et rosu">' + T('nereușit', 'missed') + '</span>') + '</td>' : '') +
                '</tr>').join('') + '</tbody></table></details>';
        const PR = C.profil;
        if (PR) {
            h += '<div class="cal-profil">' + (PR.valid
                ? (C.protocol === 'validare' ? T('Abaterea măsurată în această validare (informativ, nu devine calibrare): ', 'Offset measured in this validation (for information, not saved as a calibration): ')
                                             : T('Calibrarea învățată din această sesiune: ', 'Calibration learned from this session: ')) + '<b>' + (PR.diferenta_t >= 0 ? '+' : '−') + Math.abs(PR.diferenta_t * 100).toFixed(1) + '%</b> ' +
                  T('stânga–dreapta, ', 'left–right, ') + '<b>' + (PR.diferenta_v >= 0 ? '+' : '−') + Math.abs(PR.diferenta_v * 100).toFixed(1) + '%</b> ' + T('sus–jos față de valorile generale', 'up–down vs. the general values') +
                  (s.profil_id ? ' · <a href="#" onclick="Sesiuni.deschideProfil(\'' + esc(s.profil_id) + '\');return false;">' + T('toate calibrările pacientului', 'all patient calibrations') + '</a>' : '')
                : T('Calibrarea nu s-a putut învăța din această sesiune.', 'No calibration could be learned from this session.')) +
                (PR.avertismente && PR.avertismente.length ? '<ul>' + PR.avertismente.map(a => '<li>' + esc(a) + '</li>').join('') + '</ul>' : '') + '</div>';
        }
        return h + '</div>';
    }

    // metricile pe fazele dialogului (evaluare contextuala, repere TSA / ADOS-2)
    function colContext(r, M) {
        const cfgT = r.config_cv.timp, in_ = M.inatentie || {}, ep = M.contact_episoade || {}, lat = M.latenta || {};
        const pc = v => v === null || v === undefined ? '—' : Math.round(v) + '%';
        return '<div class="ses-stat-col"><h4>' + T('Context clinic', 'Clinical context') + '</h4>' +
            (M.cu_faze
                ? stat(T('Contact când se gândește', 'Contact while thinking'), pc(M.pct_gandire) + ' <small>' + T('(nu se punctează)', '(not scored)') + '</small>') +
                  stat(T('Inatenție susținută (≥ ', 'Sustained inattention (≥ ') + cfgT.episod_lipsa_s + ' s)',
                       (in_.episoade || 0) + T(' ep. · ', ' ep. · ') + sec(in_.durata) + ' · ' + pc(in_.pct)) +
                  stat(T('Latența de orientare (medie)', 'Orienting latency (mean)'), sec(lat.medie)) +
                  stat(T('Se uita deja / fără orientare', 'Already looking / never oriented'), (lat.deja || 0) + ' / ' + (lat.fara_orientare || 0))
                : '<div class="ses-gol-mic">' + T('Fără fazele dialogului: metricile pe faze apar la sesiunile de evaluare.', 'No dialogue phases: phase metrics appear for screening sessions.') + '</div>') +
            stat(T('Episoade de contact', 'Contact bouts'), (ep.nr || 0) + (ep.pe_minut !== null && ep.pe_minut !== undefined ? ' · ' + ep.pe_minut.toFixed(1) + T('/min', '/min') : '')) +
            stat(T('Durata medie a unui episod', 'Average bout length'), sec(ep.durata_medie)) +
            stat(T('Episoade fără contact (≥ ', 'No-contact episodes (≥ ') + cfgT.episod_lipsa_s + ' s)',
                 (r.episoade_lipsa || []).length + ' <small>(' + (r.episoade_lipsa || []).filter(e => e.lung).length + ' ≥ ' + cfgT.episod_lipsa_lung_s + ' s)</small>') +
            '</div>';
    }

    function cardStatistici() {
        const st = statistici(), r = detaliu.rezultate;
        const M = r && r.metrici, cal = !!(r && r.calibrare);   // la calibrare nu exista conversatie
        let html = '<div class="card ses-stat-card"><h2>' + T('Statistici', 'Statistics') + '</h2><div class="ses-stat-grid' + (M && !cal ? ' trei' : '') + '">' +
            (cal ? '' : '<div class="ses-stat-col"><h4>' + T('Conversația', 'Conversation') + '</h4>' +
                stat(T('Durata sesiunii', 'Session length'), mmss(st.durata)) +
                stat(T('Întrebări puse', 'Questions asked'), st.intrebari) +
                stat(T('Robotul a vorbit', 'Robot spoke'), sec(st.vorbireRobot)) +
                stat(T('Timp de gândire mediu', 'Average thinking time'), sec(st.gandireMedie)) +
                stat(T('Cel mai lung timp de gândire', 'Longest thinking time'), sec(st.gandireMax)) +
                stat(T('Durata medie a unui răspuns', 'Average answer length'), sec(st.raspunsMediu)) +
                stat(T('Așteptare medie după răspuns', 'Average wait after answer'), sec(st.asteptareMedie)) +
                stat(T('Pauze', 'Pauses'), st.pauze) + '</div>') +
            '<div class="ses-stat-col"><h4>' + T('Privirea', 'Gaze') + '</h4>' +
                (r ? stat(T('Priviri spre robot', 'Looks at the robot'), st.priviri) +
                     stat(T('Cea mai lungă privire', 'Longest look'), sec(st.privireMax)) +
                     stat(T('Durata medie a unei priviri', 'Average look'), sec(st.privireMedie)) +
                     stat(T('Priviri pe minut', 'Looks per minute'), st.pePrivireMin === null ? '—' : st.pePrivireMin.toFixed(1)) +
                     stat(T('Și-a mutat privirea de', 'Looked away'), st.intoarceri + T(' ori', ' times')) +
                     stat(T('Fața nu s-a văzut', 'Face not visible'), r.total.lipsa === null ? '—' : Math.round(r.total.lipsa) + '%') +
                     (r.ochi ? stat(T('Ochii spre robot', 'Eyes on the robot'), r.total.contact_ochi === null || r.total.contact_ochi === undefined ? T('nemăsurat', 'not measured') : Math.round(r.total.contact_ochi) + '%') +
                               stat(T('Ochi măsurabili (când fața e spre robot)', 'Eyes measurable (face toward robot)'), r.total.ochi_masurati === null || r.total.ochi_masurati === undefined ? '—' : Math.round(r.total.ochi_masurati) + '%') : '')
                   : '<div class="ses-gol-mic">' + T('Se completează după procesarea video-ului.', 'Filled in after the video is processed.') + '</div>') +
            '</div>' + (M ? colContext(r, M) : '') + '</div>';
        // contactul pe fiecare intrebare: cand robotul intreaba si cand copilul raspunde
        const pe = {};
        for (const e of (r ? r.evenimente : [])) {
            const m = /^q(\d+)_(ask|think|answer)$/.exec(e.name);
            if (m) (pe[m[1]] = pe[m[1]] || {})[m[2]] = e.contact;
        }
        const nr = Object.keys(pe).sort((a, b) => a - b);
        if (nr.length) {
            const bara = (v, c) => '<i class="' + c + '" style="height:' + (v === null || v === undefined ? 0 : Math.max(2, v)) + '%" title="' +
                                   (v === null || v === undefined ? '—' : Math.round(v) + '%') + '"></i>';
            html += '<h4 class="ses-pe-h">' + T('Contact vizual pe întrebări', 'Eye contact per question') +
                '<span><i class="lg robot"></i>' + T('când e întrebat', 'while asked') + ' <i class="lg gandire"></i>' + T('când se gândește', 'while thinking') +
                ' <i class="lg raspuns"></i>' + T('când răspunde', 'while answering') + '</span></h4>' +
                '<div class="ses-pe">' + nr.map(n => '<div class="ses-pe-col" onclick="Sesiuni.sariLa(\'q' + n + '_ask\')"><div class="ses-pe-bare">' +
                    bara(pe[n].ask, 'robot') + (pe[n].think !== undefined ? bara(pe[n].think, 'gandire') : '') + bara(pe[n].answer, 'raspuns') +
                    '</div><span>Q' + n + '</span></div>').join('') + '</div>';
        }
        // durata fazelor pe fiecare intrebare
        const faze = {};
        for (const e of detaliu.evenimente) {
            const m = /^q(\d+)_(ask|think|answer|after)$/.exec(e.name);
            if (m && e.kind === 'span' && e.end !== null) (faze[m[1]] = faze[m[1]] || {})[m[2]] = Math.max(0, e.end - e.start);
        }
        const nf = Object.keys(faze).sort((a, b) => a - b);
        if (nf.length) {
            const maxT = Math.max(...nf.map(n => ['ask', 'think', 'answer', 'after'].reduce((a, k) => a + (faze[n][k] || 0), 0))) || 1;
            const seg = (n, k, c, et) => faze[n][k] ? '<i class="' + c + '" style="width:' + (100 * faze[n][k] / maxT) + '%" title="' + et + ': ' + faze[n][k].toFixed(1) + ' s"></i>' : '';
            html += '<h4 class="ses-pe-h">' + T('Durata pe întrebări', 'Timing per question') +
                '<span><i class="lg robot"></i>' + T('întrebarea', 'question') + ' <i class="lg gandire"></i>' + T('gândire', 'thinking') +
                ' <i class="lg raspuns"></i>' + T('răspuns', 'answer') + ' <i class="lg asteptare"></i>' + T('așteaptă robotul', 'waits for robot') + '</span></h4>' +
                '<div class="ses-faze">' + nf.map(n => '<div class="ses-faza" onclick="Sesiuni.sariLa(\'q' + n + '_ask\')"><span>Q' + n + '</span><div class="ses-faza-bara">' +
                    seg(n, 'ask', 'robot', T('întrebarea', 'question')) + seg(n, 'think', 'gandire', T('gândire', 'thinking')) +
                    seg(n, 'answer', 'raspuns', T('răspuns', 'answer')) + seg(n, 'after', 'asteptare', T('așteaptă robotul', 'waits for robot')) +
                    '</div><b>' + (faze[n].think !== undefined ? faze[n].think.toFixed(1) + ' s' : '—') + '</b></div>').join('') +
                '</div><div class="ses-nota">' + T('În dreapta: timpul de gândire (de la finalul întrebării până începe răspunsul).',
                                                  'On the right: thinking time (from the end of the question to the start of the answer).') + '</div>';
        }
        return html + '</div>';
    }

    function cardEvaluare() {
        const s = detaliu.sesiune, ev = detaliu.evaluare;
        let html = '';
        if (s.salvata === false) html += '<div class="ses-eroare atent">' +
            T('Sesiune <b>nesalvată</b>: se păstrează doar dacă salvezi evaluarea (butonul <b>Salvează în Fișa Profilului</b> din Evaluare Autism). Altfel se șterge la următoarea evaluare.',
              '<b>Unsaved</b> session: it is kept only if you save the screening (<b>Save to profile</b> in Autism Screening). Otherwise it is deleted at the next screening.') + '</div>';
        if (!ev) return html;
        const c = ev.contact_vizual;
        return html + '<div class="card ses-eval"><div class="ses-eval-sus"><h2>' + T('Evaluarea salvată', 'Saved screening') + '</h2>' +
            (ev.raspunsuri ? '<button class="btn-mic" id="sesReanaliza" onclick="Sesiuni.reanalizeaza()">' + T('Reanalizează evaluarea', 'Re-analyse the screening') + '</button>' : '') + '</div>' +
            '<div class="ses-eval-val"><div><span>' + T('Scor', 'Score') + '</span><b>' + esc(ev.scor_total) + '<small>/' + (ev.scor_maxim || 30) + '</small></b></div>' +
            '<div><span>' + T('Nivel', 'Level') + '</span><b class="niv ' + esc(String(ev.nivel || '').toLowerCase()) + '">' + esc(ev.nivel || '—') + '</b></div>' +
            '<div><span>' + T('Contact vizual (item)', 'Eye contact (item)') + '</span><b>' + (ev.scor_contact_vizual !== undefined ? ev.scor_contact_vizual + '<small>/3</small>' : '—') + '</b></div>' +
            '<div><span>' + T('Contact măsurat', 'Measured contact') + '</span><b>' + (c && c.contact !== null && c.contact !== undefined ? Math.round(c.contact) + '<small>%</small>' : '—') + '</b></div></div>' +
            (ev.observatii && ev.observatii.length ? '<ul class="ses-eval-obs">' + ev.observatii.map(o => '<li>' + esc(o) + '</li>').join('') + '</ul>' : '') +
            '<div class="ses-nota">' + T('Salvată: ', 'Saved: ') + esc(ev.data || '—') + (ev.reanalizat ? T(' · reanalizată: ', ' · re-analysed: ') + esc(ev.reanalizat) : '') +
            '. ' + T('Reanaliza trimite din nou răspunsurile și contactul vizual procesat acum la Gemini și actualizează și fișa profilului.',
                     'Re-analysis sends the answers and the current eye-contact results to Gemini again and updates the profile too.') + '</div></div>';
    }

    function continutVedere() {
        if (vedere === 'mesaje') return vedereMesaje();
        if (vedere === 'contact') return vedereContact();
        return tabelEvenimente();
    }

    function tabelEvenimente() {
        const r = detaliu.rezultate;
        const ev = r ? r.evenimente : detaliu.evenimente.filter(e => e.kind === 'span' && e.end !== null);
        return '<div class="card ses-tabel-card"><h2>' + T('Pe evenimente', 'By event') + '</h2>' +
            (ev.length ? '<table class="ses-tabel"><thead><tr><th>' + T('Eveniment', 'Event') + '</th><th>' + T('Interval', 'Interval') +
            '</th><th>' + T('Durată', 'Duration') + '</th><th class="lat">' + T('Contact vizual', 'Eye contact') + '</th><th>' +
            T('Întoarsă', 'Turned') + '</th><th>' + T('Lipsă', 'Missing') + '</th>' + (r && r.metrici ? '<th title="' + T('episoade fără contact de cel puțin ', 'no-contact episodes of at least ') + r.config_cv.timp.episod_lipsa_s + ' s">' + T('Ep. fără contact', 'No-contact ep.') + '</th>' : '') + '</tr></thead><tbody>' +
            ev.map(e => {
                const c = e.contact;
                const det = e.transcriere ? '„' + e.transcriere + '”' : (e.text || (e.meta && (e.meta.transcript ? '„' + e.meta.transcript + '”' : e.meta.text)) || '');
                return '<tr class="' + tipEveniment(e.name) + '" onclick="Sesiuni.sari(' + e.start + ')" title="' + esc(det) + '">' +
                    '<td><span class="ses-tip ' + tipEveniment(e.name) + '"></span>' + esc(numeEveniment(e.name)) +
                    (det ? '<small>' + esc(det.length > 90 ? det.slice(0, 90) + '…' : det) + '</small>' : '') + '</td>' +
                    '<td class="num">' + mmss(e.start) + '–' + mmss(e.end) + '</td>' +
                    '<td class="num">' + (e.end - e.start).toFixed(1) + ' s</td>' +
                    '<td><div class="ses-cbara"><i style="width:' + (c || 0) + '%"></i></div><b>' + (c === null || c === undefined ? '—' : Math.round(c) + '%') + '</b></td>' +
                    '<td class="num">' + (e.intoarsa === null || e.intoarsa === undefined ? '—' : Math.round(e.intoarsa) + '%') + '</td>' +
                    '<td class="num">' + (e.lipsa === null || e.lipsa === undefined ? '—' : Math.round(e.lipsa) + '%') + '</td>' +
                    (r && r.metrici ? '<td class="num">' + (e.episoade_lipsa || '—') + '</td>' : '') + '</tr>';
            }).join('') + '</tbody></table>'
            : '<div class="ses-gol-mic">' + T('Sesiunea nu are evenimente: analiza acoperă tot video-ul.', 'The session has no events: the analysis covers the whole video.') + '</div>') +
            '</div>';
    }

    function vedereMesaje() {
        const mesaje = [];
        for (const e of detaliu.evenimente) {
            if (e.kind === 'span' && e.meta && e.meta.text) mesaje.push({ t: e.start, cine: 'robot', text: e.meta.text, nume: e.name });
            else if (e.kind === 'span' && /_answer$/.test(e.name) && e.meta && e.meta.transcript) mesaje.push({ t: e.end ?? e.start, cine: 'copil', text: e.meta.transcript, nume: e.name });
            else if (e.name === 'pause' || e.name === 'resume') mesaje.push({ t: e.start, cine: 'sistem', text: e.name === 'pause' ? T('evaluarea a fost pusă pe pauză', 'screening paused') : T('evaluarea a fost reluată', 'screening resumed') });
        }
        mesaje.sort((a, b) => a.t - b.t);
        if (!mesaje.length) return '<div class="card"><div class="ses-gol-mic">' + T('Sesiunea nu are mesaje înregistrate.', 'No messages recorded in this session.') + '</div></div>';
        return '<div class="card ses-mesaje"><h2>' + T('Mesajele sesiunii', 'Session messages') + '</h2>' + mesaje.map(m =>
            '<div class="ses-msg ' + m.cine + '" onclick="Sesiuni.sari(' + m.t + ')"><span class="ses-msg-t">' + mmss(m.t) + '</span>' +
            '<div class="ses-msg-b"><small>' + (m.cine === 'robot' ? 'NAO' : m.cine === 'copil' ? T('Copilul', 'Child') : '') +
            (m.nume && /^q\d+/.test(m.nume) ? ' · Q' + m.nume.match(/^q(\d+)/)[1] : '') + '</small>' + esc(m.text) + '</div></div>').join('') + '</div>';
    }

    function vedereContact() {
        const r = detaliu.rezultate;
        if (!r) return '<div class="card"><div class="ses-gol-mic">' + T('Contactul vizual apare după procesarea video-ului.', 'Eye contact appears after the video is processed.') + '</div></div>';
        const nou = !!r.contact_final;
        const nume = nou ? { 2: T('contact vizual', 'eye contact'), 1: T('contact parțial (ochii aproape)', 'partial contact (eyes close)'), 0: T('fără contact', 'no contact') }
                         : { 2: T('contact vizual', 'eye contact'), 1: T('contact parțial (fața din profil)', 'partial contact (face in profile)'), 0: T('fără contact (nicio față)', 'no contact (no face)') };
        const cls = nou ? { 2: 'ochi2', 1: 'ochi1', 0: 'ochi0' } : { 2: 'contact', 1: 'intoarsa', 0: 'lipsa' };
        const seg = segmente();
        return '<div class="card ses-tabel-card"><h2>' + T('Jurnalul privirii', 'Gaze log') +
            ' <small class="ses-mic">' + seg.length + T(' segmente', ' segments') + '</small></h2>' +
            '<table class="ses-tabel"><thead><tr><th>' + T('Interval', 'Interval') + '</th><th>' + T('Durată', 'Duration') + '</th><th>' + T('Stare', 'State') + '</th></tr></thead><tbody>' +
            seg.map(x => '<tr onclick="Sesiuni.sari(' + x[0] + ')"><td class="num">' + mmss(x[0]) + '–' + mmss(x[1]) + '</td>' +
                '<td class="num">' + (x[1] - x[0]).toFixed(1) + ' s</td><td><i class="lg ' + cls[x[2]] + '"></i> ' + nume[x[2]] + '</td></tr>').join('') +
            '</tbody></table></div>';
    }

    function sariLa(nume) {
        const e = detaliu.evenimente.find(x => x.name === nume);
        if (e) sari(e.start);
    }

    function reanalizeaza() {
        const b = $('sesReanaliza');
        if (b) { b.disabled = true; b.textContent = T('Se reanalizează...', 'Re-analysing...'); }
        fetch('/api/sesiuni/' + selectat + '/reanalizeaza', { method: 'POST' }).then(r => r.json()).then(d => {
            if (d.status === 'ok') { anunta(T('Evaluarea a fost reanalizată și actualizată în fișa profilului.', 'The screening was re-analysed and updated in the profile.'), 'ok'); detaliu = null; deschide(selectat); if (typeof loadProfiles === 'function') loadProfiles(); }
            else { anunta(d.msg || T('Reanaliza a eșuat.', 'Re-analysis failed.'), 'eroare'); if (b) { b.disabled = false; b.textContent = T('Reanalizează evaluarea', 'Re-analyse the screening'); } }
        }).catch(() => { anunta(T('Reanaliza a eșuat.', 'Re-analysis failed.'), 'eroare'); if (b) b.disabled = false; });
    }

    // ---------- cronologia ----------
    function pregatestePlayer() {
        const v = $('sesVideo'), cv = $('sesCrono');
        if (!cv) return;
        if (v) {
            // video-urile WebM inregistrate in browser nu-si scriu durata; o aflam sarind la final
            v.addEventListener('loadedmetadata', () => {
                if (v.duration === Infinity) {
                    v.currentTime = 1e101;
                    v.addEventListener('timeupdate', function o() { v.removeEventListener('timeupdate', o); v.currentTime = 0; deseneaza(); });
                }
            });
            v.addEventListener('timeupdate', deseneaza);
            v.addEventListener('seeked', deseneaza);
            v.addEventListener('loadeddata', deseneaza);
            if (window.ResizeObserver) new ResizeObserver(() => deseneazaVerdict()).observe(v);
            v.addEventListener('play', function bucla() { deseneaza(); if (!v.paused) requestAnimationFrame(bucla); });
            v.addEventListener('dblclick', e => { e.preventDefault(); ecranComplet(); });
            // Safari: ecranul complet nativ al video-ului (fara desen) -> chenarul nostru
            v.addEventListener('webkitbeginfullscreen', () => { try { v.webkitExitFullscreen(); } catch (e) { /* */ } setTimeout(ecranComplet, 150); });
        }
        // cronologia se redeseneaza cand isi schimba marimea (de exemplu cand fila
        // devine vizibila: cat timp e ascunsa, latimea ei e 0)
        if (window.ResizeObserver) new ResizeObserver(() => deseneaza()).observe(cv);
        cv.onclick = e => {
            const r = cv.getBoundingClientRect();
            sari(Math.max(0, (e.clientX - r.left - 8) / (r.width - 16)) * durataTotala());
        };
        deseneaza();
    }
    window.addEventListener('resize', () => { if ($('sesCrono')) deseneaza(); });

    // ---------- rezultatul algoritmului peste video ----------
    let arataAnaliza = true, semnalBrut = false;
    const VERDICT = {
        2: { cls: 'contact', culoare: '#10b981', titlu: () => T('CONTACT VIZUAL', 'EYE CONTACT'), sub: () => T('fața e orientată spre cameră', 'face turned toward the camera') },
        1: { cls: 'partial', culoare: '#f59e0b', titlu: () => T('CONTACT PARȚIAL', 'PARTIAL CONTACT'), sub: () => T('fața e văzută din profil', 'face seen in profile') },
        0: { cls: 'fara', culoare: '#ef4444', titlu: () => T('FĂRĂ CONTACT', 'NO CONTACT'), sub: () => T('nicio față detectată', 'no face detected') },
    };
    const CULORI_OCHI = { 2: '#22c55e', 1: '#facc15', 0: '#ef4444', '-1': '#ef4444' };

    // cadrul analizat care se vede acum (analiza are 5 cadre pe secunda)
    function cadrulCurent(t) {
        const r = detaliu && detaliu.rezultate;
        if (!r || !r.cronologie.length) return null;
        const cr = r.cronologie;
        let lo = 0, hi = cr.length - 1, gasit = -1;
        while (lo <= hi) { const m = (lo + hi) >> 1; if (cr[m][0] <= t + 0.001) { gasit = m; lo = m + 1; } else hi = m - 1; }
        if (gasit < 0 || t - cr[gasit][0] > 1.6 / r.fps_analiza) return null;
        const i = gasit, brut = semnalBrut && r.brut;
        const fata = brut ? r.brut.fata[i] : cr[i][1];
        let ochi = r.ochi && r.ochi[i] ? r.ochi[i][0] : null;
        if (brut && r.brut.ochi) ochi = r.brut.ochi[i];
        let contact = null;
        if (r.contact_final) {
            contact = brut ? (fata === 0 ? 0 : fata === 1 ? (ochi === 2 ? 1 : 0) : ochi === 2 ? 2 : ochi === 0 || ochi === -1 ? 0 : 1) : r.contact_final[i];
        }
        const t0 = cr[i][0];
        // chenarul si cercurile arata ce a vazut algoritmul in cadrul acesta (brut);
        // verdictul arata starea finala (cu clipit, histerezis si punte)
        const fataVazuta = r.brut ? r.brut.fata[i] : fata;
        const ochiVazuti = r.brut && r.brut.ochi ? r.brut.ochi[i] : ochi;
        return { i, t: t0, stare: fata, ochi, contact, fataVazuta, ochiVazuti, marcaj: brut ? '' : ((r.marcaje || [])[i] || ''),
                 episod: !brut && (r.episoade_lipsa || []).some(e => e.start <= t0 && t0 < e.end),
                 caseta: r.casete ? r.casete[i] : undefined, cercuri: r.cercuri_ochi ? r.cercuri_ochi[i] : null };
    }

    function textVerdict(c) {
        // versiunea noua: verdictul vine din contactul final (fata + ochi, netezit)
        if (c.contact !== null && c.contact !== undefined) {
            const d = VERDICT[c.contact];
            let sub;
            if (c.contact === 2) sub = c.marcaj.includes('p') ? T('privire scurtă în altă parte, inclusă în episodul de contact', 'brief look-away, part of the contact bout')
                                     : c.marcaj.includes('b') ? T('clipit: se păstrează starea anterioară', 'blink: previous state kept')
                                     : c.ochi === null || c.ochi === undefined ? T('fața spre robot', 'face toward the robot')
                                     : T('fața și ochii spre robot', 'face and eyes on the robot');
            else if (c.contact === 1) sub = c.stare === 1 ? T('fața întoarsă, ochii spre robot', 'face turned, eyes on the robot')
                                     : c.marcaj.includes('j') ? T('privire în jos (pleoapele coborâte)', 'looking down (lowered eyelids)')
                                     : c.ochi === null || c.ochi === undefined ? T('fața spre robot, ochii nu se văd', 'face toward the robot, eyes not visible')
                                     : T('fața spre robot, ochii aproape', 'face toward the robot, eyes close');
            else sub = c.stare === 1 ? T('fața e întoarsă', 'face turned away')
                     : c.stare === 0 ? T('fața nu se vede', 'face not visible')
                     : c.marcaj.includes('i') || c.ochi === -1 ? T('ochi închiși sau privire mult în jos', 'eyes closed or looking far down')
                     : T('fața spre robot, ochii în altă parte', 'face toward the robot, eyes elsewhere');
            if (c.episod) sub += ' · ' + T('episod fără contact', 'no-contact episode');
            return [d, sub];
        }
        // versiunea veche
        let d = VERDICT[c.stare], sub = d.sub();
        if (c.stare === 2 && c.ochi === 2) sub = T('fața și ochii spre robot', 'face and eyes on the robot');
        else if (c.stare === 2 && (c.ochi === 1 || c.ochi === 0)) {
            d = VERDICT[1];
            sub = c.ochi === 1 ? T('fața spre robot, ochii aproape', 'face toward the robot, eyes close')
                               : T('fața spre robot, ochii în altă parte', 'face toward the robot, eyes elsewhere');
        }
        return [d, sub];
    }

    function deseneazaVerdict() {
        const v = $('sesVideo'), cv = $('sesOverlay'), et = $('sesVerdict');
        if (!v || !cv || !et) return;
        const ctx = cv.getContext('2d');
        const dpr = window.devicePixelRatio || 1, W = v.clientWidth, H = v.clientHeight;
        if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
        cv.style.width = W + 'px'; cv.style.height = H + 'px';
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
        const c = arataAnaliza ? cadrulCurent(v.currentTime) : null;
        if (!c) { et.style.display = 'none'; return; }
        const [d, sub] = textVerdict(c);
        et.className = 'ses-verdict ' + d.cls;
        et.innerHTML = '<b>' + d.titlu() + '</b><span>' + sub + '</span><small>' +
            T('cadrul analizat ', 'analysed frame ') + '#' + (c.i + 1) + ' · ' + timpZecimi(c.t) + (semnalBrut ? T(' · brut', ' · raw') : '') + '</small>';
        et.style.display = 'flex';
        const nou = c.contact !== null && c.contact !== undefined;
        // chenarul fetei, peste imaginea propriu-zisa (video-ul e incadrat cu benzi negre)
        if (c.caseta && v.videoWidth) {
            const k = Math.min(W / v.videoWidth, H / v.videoHeight), iw = v.videoWidth * k, ih = v.videoHeight * k;
            const ox = (W - iw) / 2, oy = (H - ih) / 2;
            const [fx, fy, fw, fh] = c.caseta;
            const x = ox + fx * iw, y = oy + fy * ih, w = fw * iw, h = fh * ih;
            const fv = nou ? c.fataVazuta : c.stare;
            const cf = nou ? (fv === 2 ? VERDICT[2].culoare : VERDICT[0].culoare) : VERDICT[c.stare].culoare;
            ctx.lineWidth = 3; ctx.strokeStyle = cf; ctx.shadowColor = 'rgba(0,0,0,.6)'; ctx.shadowBlur = 4;
            ctx.strokeRect(x, y, w, h);
            ctx.shadowBlur = 0;
            ctx.font = '600 12px Inter, sans-serif';
            const txt = fv === 2 ? T('frontal', 'frontal') : nou ? T('întoarsă', 'turned') : T('profil', 'profile');
            const tw = ctx.measureText(txt).width + 10;
            ctx.fillStyle = cf; ctx.fillRect(x - 1.5, Math.max(0, y - 18), tw, 18);
            ctx.fillStyle = '#fff'; ctx.fillText(txt, x + 4, Math.max(13, y - 5));
        }
        // ochii: doar cercuri colorate (verde = spre robot, galben = aproape, rosu = in alta parte / inchisi)
        const ov = nou ? c.ochiVazuti : c.ochi;
        if (c.cercuri && ov !== null && ov !== undefined && (c.stare === 2 || nou) && v.videoWidth) {
            const k = Math.min(W / v.videoWidth, H / v.videoHeight), iw = v.videoWidth * k, ih = v.videoHeight * k;
            const ox = (W - iw) / 2, oy = (H - ih) / 2;
            ctx.lineWidth = 2.5; ctx.strokeStyle = ov === -1 && c.marcaj.includes('j') ? CULORI_OCHI[1] : CULORI_OCHI[ov];
            ctx.shadowColor = 'rgba(0,0,0,.65)'; ctx.shadowBlur = 3;
            for (const [ex, ey, er] of c.cercuri) {
                ctx.beginPath(); ctx.arc(ox + ex * iw, oy + ey * ih, Math.max(4, er * iw), 0, Math.PI * 2); ctx.stroke();
            }
            ctx.shadowBlur = 0;
        }
    }

    function arata(v) { arataAnaliza = v; deseneazaVerdict(); }

    // ecran complet: pe tot chenarul (video + desenul algoritmului), nu doar pe video,
    // altfel browserul ar arata video-ul singur, fara cercuri si verdict
    function ecranComplet() {
        const w = $('sesVideoWrap');
        if (!w) return;
        const activ = document.fullscreenElement || document.webkitFullscreenElement;
        if (activ) { (document.exitFullscreen || document.webkitExitFullscreen).call(document); return; }
        const cere = w.requestFullscreen || w.webkitRequestFullscreen;
        if (cere) cere.call(w);
    }
    function laSchimbareEcran() {
        const v = $('sesVideo');
        // daca browserul a pus video-ul singur pe ecran complet (din controalele lui), il mutam pe chenar
        if (v && (document.fullscreenElement === v || document.webkitFullscreenElement === v)) {
            (document.exitFullscreen || document.webkitExitFullscreen).call(document);
            setTimeout(ecranComplet, 150);
            return;
        }
        setTimeout(deseneazaVerdict, 60);
    }
    document.addEventListener('fullscreenchange', laSchimbareEcran);
    document.addEventListener('webkitfullscreenchange', laSchimbareEcran);
    function brut(v) { semnalBrut = v; deseneaza(); }
    function timpZecimi(t) {            // 71.97 -> "1:12.0"
        const z = Math.round(t * 10);
        return Math.floor(z / 600) + ':' + ((z % 600) / 10).toFixed(1).padStart(4, '0');
    }

    function deseneaza() {
        deseneazaVerdict();
        const cv = $('sesCrono');
        if (!cv || !detaliu) return;
        const r = detaliu.rezultate;
        const cuOchi = !!(r && r.ochi) && vedere !== 'mesaje';
        const cuEp = !!(r && r.episoade_lipsa) && vedere !== 'mesaje';
        const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = (cuOchi ? 124 : 104) + (cuEp ? 22 : 0);
        if (!W) return;
        if (cv.width !== Math.round(W * dpr) || cv.height !== H * dpr) { cv.width = Math.round(W * dpr); cv.height = H * dpr; cv.style.height = H + 'px'; }
        const x = cv.getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, W, H);
        const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
        const D = durataTotala(), st = 8, lat = W - 16, px = t => st + Math.max(0, Math.min(1, t / D)) * lat;
        const C = { robot: css('--primary') || '#0ea5e9', raspuns: css('--success') || '#10b981',
                    gandire: '#a78bfa', asteptare: css('--neutru') || '#64748b',
                    contact: css('--success') || '#10b981', intoarsa: css('--warning') || '#f59e0b',
                    lipsa: css('--danger') || '#ef4444', text: css('--text-muted') || '#999', fond: css('--card-2') || 'rgba(0,0,0,.2)' };
        const rand = (y, h, et) => { x.fillStyle = C.fond; x.fillRect(st, y, lat, h); x.fillStyle = C.text;
            x.font = '10px Inter, sans-serif'; x.fillText(et, st, y - 3); };
        const cuEv = vedere !== 'contact', cuPriv = vedere !== 'mesaje';
        if (cuEv) rand(14, 14, r && r.calibrare ? T('protocol (ce trebuia: verde = contact, roșu = fără)', 'protocol (expected: green = contact, red = none)') : T('evenimente', 'events'));
        const esteCal = !!(r && r.calibrare);
        for (const e of (cuEv ? detaliu.evenimente : [])) {
            if (e.kind !== 'span' || e.end === null) continue;
            if (esteCal && /^cal_/.test(e.name)) {
                const a = (e.meta || {}).asteptat;
                x.fillStyle = /^cal_spune_/.test(e.name) ? C.robot : a === 2 ? C.contact : a === 0 ? C.lipsa : C.asteptare;
                x.globalAlpha = /^cal_spune_/.test(e.name) ? 0.35 : 0.85;
                x.fillRect(px(e.start), 14, Math.max(1.5, px(e.end) - px(e.start)), 14);
                continue;
            }
            x.fillStyle = C[tipEveniment(e.name)]; x.globalAlpha = 0.85;
            x.fillRect(px(e.start), 14, Math.max(1.5, px(e.end) - px(e.start)), 14);
        }
        x.globalAlpha = 1;
        const yF = 46, hF = cuOchi ? 16 : 22, yO = 78, hO = 16;
        const yE = (cuOchi ? 110 : 78), hE = 8;
        const yAx = (cuOchi ? 98 : 72) + (cuEp ? 22 : 0);
        const nou = !!(r && r.versiune_algoritm >= 2), brutAct = semnalBrut && r && r.brut;
        if (cuPriv) rand(yF, hF, (cuOchi ? T('fața', 'face') : T('privirea', 'gaze')) + (brutAct ? T(' (brut)', ' (raw)') : ''));
        const cr = cuPriv && r ? r.cronologie : [];
        const pas = r ? 1 / r.fps_analiza : 0.2;
        cr.forEach(([t, s0], i) => {
            const s = brutAct ? r.brut.fata[i] : s0;
            if (nou) { x.fillStyle = s === 2 ? C.contact : C.lipsa; x.globalAlpha = s === 0 ? 0.55 : 0.9; }
            else { x.fillStyle = s === 2 ? C.contact : s === 1 ? C.intoarsa : C.lipsa; x.globalAlpha = s === 0 ? 0.6 : 0.9; }
            x.fillRect(px(t), yF, Math.max(1, px(t + pas) - px(t) + 0.5), hF);
        });
        x.globalAlpha = 1;
        if (cuOchi) {
            rand(yO, hO, T('ochii', 'eyes') + (brutAct ? T(' (brut)', ' (raw)') : ''));
            cr.forEach(([t], i) => {
                const o = brutAct && r.brut.ochi ? r.brut.ochi[i] : (r.ochi[i] ? r.ochi[i][0] : null);
                if (o === null || o === undefined) return;     // fara masurare: gol
                x.fillStyle = CULORI_OCHI[o]; x.globalAlpha = o === -1 ? 0.45 : 0.9;
                x.fillRect(px(t), yO, Math.max(1, px(t + pas) - px(t) + 0.5), hO);
            });
            x.globalAlpha = 1;
        }
        if (cuEp) {
            rand(yE + 6, hE, '');
            x.fillStyle = C.text; x.font = '10px Inter, sans-serif';
            x.fillText(T('fără contact ≥ ', 'no contact ≥ ') + r.config_cv.timp.episod_lipsa_s + ' s', st, yE + 3);
            for (const e of r.episoade_lipsa) {
                x.fillStyle = C.lipsa; x.globalAlpha = e.lung ? 1 : 0.7;
                x.fillRect(px(e.start), yE + 6, Math.max(2, px(e.end) - px(e.start)), hE);
                // si o umbra discreta peste randurile fetei si ochilor
                x.globalAlpha = 0.12; x.fillRect(px(e.start), yF, Math.max(2, px(e.end) - px(e.start)), (cuOchi ? yO + hO : yF + hF) - yF);
            }
            x.globalAlpha = 1;
        }
        // axa timpului
        x.fillStyle = C.text; x.font = '10px Inter, sans-serif';
        const pasAx = D > 600 ? 60 : D > 180 ? 30 : D > 60 ? 10 : 5;
        for (let t = 0; t <= D; t += pasAx) { x.fillRect(px(t), yAx, 1, 4); x.fillText(mmss(t), px(t) - 8, yAx + 16); }
        // pozitia curenta
        const v = $('sesVideo');
        if (v && isFinite(v.currentTime)) {
            const p = px(v.currentTime);
            x.fillStyle = css('--text-strong') || '#fff'; x.fillRect(p - 1, 6, 2, yAx - 4);
            x.beginPath(); x.arc(p, 6, 4, 0, Math.PI * 2); x.fill();
        }
    }

    function sari(t) {
        const v = $('sesVideo');
        if (!v) return;
        v.currentTime = t; deseneaza();
    }

    // ---------- actiuni ----------
    function repuncteaza() {
        fetch('/api/sesiuni/' + selectat + '/repuncteaza', { method: 'POST' }).then(r => r.json()).then(d => {
            if (d.status === 'ok') { anunta(T('Am recalculat cu pragurile actuale.', 'Recomputed with the current thresholds.'), 'ok'); detaliu = null; deschide(selectat); }
            else anunta(d.msg || T('Recalcularea a eșuat.', 'Recompute failed.'), 'eroare');
        });
    }
    function reproceseazaToate() {
        if (!confirm(T('Reprocesez toate sesiunile, pe rând? Poate dura câteva minute.', 'Reprocess all sessions, one after another? It may take a few minutes.'))) return;
        fetch('/api/sesiuni/reproceseaza_toate', { method: 'POST' }).then(r => r.json()).then(d => {
            anunta(d.status === 'ok' ? T('Am pus la rând ', 'Queued ') + d.n + T(' sesiuni.', ' sessions.') : d.msg, d.status === 'ok' ? 'ok' : 'eroare');
            incarca(selectat);
        });
    }
    function proceseaza() {
        fetch('/api/sesiuni/' + selectat + '/proceseaza', { method: 'POST' }).then(r => r.json()).then(d => {
            if (d.status !== 'ok') anunta(d.msg, 'eroare');
            incarca(selectat).then(() => deschide(selectat));
        });
    }
    function sterge() {
        if (!confirm(T('Ștergi definitiv sesiunea, cu video cu tot?', 'Delete the session for good, video included?'))) return;
        fetch('/api/sesiuni/' + selectat, { method: 'DELETE' }).then(() => { selectat = null; detaliu = null; incarca(); });
    }
    function curata() {
        if (!confirm(T('Ștergi sesiunile mai vechi de 30 de zile?', 'Delete sessions older than 30 days?'))) return;
        fetch('/api/sesiuni/curata', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: 'zile=30' })
            .then(r => r.json()).then(d => { anunta(T('Șterse: ', 'Deleted: ') + d.sterse, 'ok'); incarca(); });
    }
    function instaleazaMotor() {
        fetch('/api/sesiuni/instaleaza_motor', { method: 'POST' }).then(() => incarca());
    }

    // ---------- import ----------
    function deschideImport() { $('sesImport').style.display = 'flex'; }
    function inchideImport() { $('sesImport').style.display = 'none'; $('impProgres').style.display = 'none'; }
    function importa() {
        const v = $('impVideo').files[0];
        if (!v) { anunta(T('Alege un fișier video.', 'Choose a video file.'), 'eroare'); return; }
        const fd = new FormData();
        fd.append('video', v);
        if ($('impJurnal').files[0]) fd.append('jurnal', $('impJurnal').files[0]);
        fd.append('profil', $('impProfil').value);
        fd.append('t0_video', $('impT0').value);
        const xhr = new XMLHttpRequest(), bara = $('impProgres');
        bara.style.display = 'block';
        xhr.upload.onprogress = e => { if (e.lengthComputable) bara.firstElementChild.style.width = (e.loaded / e.total * 100) + '%'; };
        xhr.onload = () => {
            let d = {}; try { d = JSON.parse(xhr.responseText); } catch (e) { /* */ }
            if (d.status === 'ok') { inchideImport(); anunta(T('Importat.', 'Imported.'), 'ok'); incarca(d.id); }
            else anunta(d.msg || T('Importul a eșuat.', 'Import failed.'), 'eroare');
        };
        xhr.open('POST', '/api/sesiuni/import'); xhr.send(fd);
    }

    // se incarca doar cand fila e deschisa
    document.addEventListener('DOMContentLoaded', () => {
        const fila = $('sesiuni');
        if (!fila) return;
        new MutationObserver(() => { if (fila.classList.contains('active')) incarca(); })
            .observe(fila, { attributes: true, attributeFilter: ['class'] });
    });

    document.addEventListener('limba-schimbata', () => {
        incarca();                    // lista si contorul de sesiuni, cu textele in limba noua
        if (selectat && selectat.startsWith('profil:') && profilDate) randeazaProfil();
        else if (detaliu) randeazaDetaliu();
    });

    return { incarca, deschide, alegeCalibrarea, stergeCalibrarea, deschideProfil, comutaFolder, folosesteCalibrarea, redenumesteCalibrarea, proceseaza, sterge, curata, instaleazaMotor, sari, sariLa, reanalizeaza, vedere: schimbaVederea, arataAnaliza: arata, semnalBrut: brut, repuncteaza, ecranComplet, deschideImport, inchideImport, importa, reproceseazaToate };
})();

window.Inregistrare = Inregistrare;
window.CameraDev = CameraDev;
window.Sesiuni = Sesiuni;
})();
