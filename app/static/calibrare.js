// Calibrarea contactului vizual, din fila Evaluare autism.
// Doar calibrarea, sau calibrarea scurta urmata automat de evaluare (bifa "Calibrare inainte de evaluare").
const Calibrare = (function () {
    const $ = id => document.getElementById(id);
    const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    const anunt = (m, tip) => (typeof notifica === 'function') ? notifica(m, tip) : console.log(m);
    const modDev = () => typeof ADMIN_MODE !== 'undefined' && ADMIN_MODE;
    let protocoale = {}, poll = null, ruleaza = false, apoiEvaluare = false, profil = null, modCurent = null;

    function init() {
        fetch('/api/calibrare/protocoale').then(r => r.json()).then(p => { protocoale = p; optiuni(); }).catch(() => {});
        document.addEventListener('limba-schimbata', () => { optiuni(); arataProfil(); });
        const salvat = localStorage.getItem('calInainte');
        $('calInainte').checked = salvat === null ? true : salvat === '1';
        $('calInainte').onchange = e => localStorage.setItem('calInainte', e.target.checked ? '1' : '0');
        actualizeazaCamera();
        setInterval(actualizeazaCamera, 3000);
        arataProfil();
    }

    const TITLU_EN = { pacient: 'Short calibration (patient)', validare: 'Validation protocol (tests 1–5)' };
    function optiuni() {
        const sel = $('calProtocol'), v = sel.value;
        sel.innerHTML = Object.entries(protocoale).map(([n, x]) =>
            '<option value="' + n + '">' + esc(T(x.titlu, TITLU_EN[n] || x.titlu)) + ' · ~' + Math.max(1, Math.round(x.durata / 60 * 2) / 2) + ' min</option>').join('');
        if (v) sel.value = v;
        sel.title = T('Protocolul de calibrare', 'Calibration protocol');
        $('calCamera').title = T('Cine filmează calibrarea', 'Who films the calibration');
        const b = document.querySelector('.cal-bifa');
        if (b) b.title = T('La fiecare evaluare, robotul începe cu calibrarea scurtă. O poți debifa ca s-o sari.', 'Every screening starts with the short calibration. Untick to skip it.');
    }

    // in modul dezvoltator nu exista robot: doar camera laptopului
    function actualizeazaCamera() {
        const sel = $('calCamera');
        if (!sel) return;
        sel.querySelector('option[value="robot"]').disabled = modDev();
        if (modDev()) sel.value = 'webcam';
    }

    function numeProfil() {
        const lbl = $('lblSelectedProfile');
        return lbl ? (lbl.dataset.nume || lbl.textContent.replace(/^[^:]*:\s*/, '')) : '';
    }

    function laProfil(id) {
        profil = null; arataProfil();
        if (!id) return;
        fetch('/api/calibrare/profil/' + id).then(r => r.json()).then(d => { profil = d.profil; arataProfil(); }).catch(() => {});
    }

    function arataProfil() {
        if (ruleaza) return;
        const el = $('calInfo');
        if (typeof selectedProfileId === 'undefined' || !selectedProfileId) {
            el.textContent = T('Alege un copil din stânga: calibrarea îi învață profilul (unde privește când se uită la robot).',
                               'Pick a child on the left: the calibration learns their profile (where they look when looking at the robot).');
            return;
        }
        el.innerHTML = profil
            ? '✓ ' + T('Profil personal din ', 'Personal profile from ') + esc(profil.salvat) + ' · ' + T('calitate ', 'quality ') + Math.round(profil.calitate) +
              '% · ' + T('se aplică automat la evaluările lui.', 'applied automatically to their screenings.')
            : T('Fără profil personal încă: evaluarea folosește pragurile generale. Calibrarea scurtă îl creează.',
                'No personal profile yet: the screening uses the general thresholds. The short calibration creates one.');
    }

    function inainte() { return $('calInainte') && $('calInainte').checked; }

    async function porneste(urmeazaEvaluare) {
        if (ruleaza) return;
        if (window.VoceRO) VoceRO.deblocheaza();      // sunetul porneste doar dupa un clic (Safari)
        if (typeof selectedProfileId === 'undefined' || !selectedProfileId) { alert(T('Selectează întâi un profil.', 'Select a profile first.')); return; }
        // inainte de evaluare: mereu calibrarea scurta; "Doar calibrarea": protocolul ales
        const protocol = urmeazaEvaluare ? 'pacient' : $('calProtocol').value;
        const camera = modDev() ? 'webcam' : $('calCamera').value;
        apoiEvaluare = !!urmeazaEvaluare;
        modCurent = camera;
        try {
            let sid = null;
            if (camera === 'webcam') {
                if (!window.Inregistrare) throw new Error(T('înregistrarea nu e disponibilă', 'recording unavailable'));
                sid = await Inregistrare.porneste({ profil_id: selectedProfileId, profil: numeProfil() });
            }
            const r = await fetch('/api/calibrare/start', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ protocol, mod: camera, sid, profil_id: selectedProfileId, profil: numeProfil() })
            }).then(r => r.json());
            if (r.status !== 'ok') {
                if (camera === 'webcam' && window.Inregistrare) Inregistrare.anuleaza();
                throw new Error(r.msg || 'server');
            }
        } catch (e) {
            anunt(T('Calibrarea nu a pornit: ', 'Calibration did not start: ') + (e.message || e), 'eroare');
            return;
        }
        ruleaza = true;
        $('calStart').style.display = 'none'; $('calStop').style.display = '';
        $('calProgres').style.display = '';
        if (protocol === 'pacient' || camera === 'webcam')
            anunt(T('Calibrarea a pornit. Deschide „Ecran elev” sau tableta, întoarse spre elev.',
                    'Calibration started. Open “Student screen” or the tablet, facing the student.'), 'info');
        clearInterval(poll);
        poll = setInterval(urmareste, 500);
    }

    // camera laptopului fara ecran de elev deschis: instructiunile le rosteste chiar dashboard-ul
    let ultimaVorbire = 0, ultimaGen = -1;
    function rosteste(s) {
        if (s.generatie !== ultimaGen) { ultimaGen = s.generatie; ultimaVorbire = 0; }
        if (!s.activ || !s.vorbire || s.vorbire === ultimaVorbire) return;
        ultimaVorbire = s.vorbire;
        if (!s.voce_ecran || s.ecran_voce || !s.spune || !window.VoceRO) return;
        VoceRO.spune(s.spune, s.voce_google);
    }

    // ---------- pasii adaptivi: cadre din camera laptopului catre poarta de pe server ----------
    // Bucla fara temporizatoare: serverul raspunde dupa ~0.18 s, deci ~5 cadre/s si cand
    // fereastra dashboard-ului e in spatele ecranului elevului (acolo browserul incetineste setTimeout).
    let trimiteCadre = false;
    async function buclaCadre() {
        if (trimiteCadre || !window.CameraDev) return;
        trimiteCadre = true;
        const v = document.createElement('video'), c = document.createElement('canvas');
        v.muted = true; v.playsInline = true;
        try {
            v.srcObject = await CameraDev.obtine();
            await v.play().catch(() => {});
            let erori = 0;
            while (trimiteCadre) {
                if (!v.videoWidth) { await new Promise(r => setTimeout(r, 150)); continue; }
                const w = Math.min(1280, v.videoWidth), h = Math.round(v.videoHeight * w / v.videoWidth);
                if (c.width !== w) { c.width = w; c.height = h; }
                c.getContext('2d').drawImage(v, 0, 0, w, h);
                const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.85));
                const r = await fetch('/api/calibrare/cadru', {
                    method: 'POST', headers: { 'Content-Type': 'image/jpeg', 'X-Timp': String(Date.now()) }, body: blob
                }).then(x => x.json()).catch(() => null);
                if (r && r.status === 'stop') break;
                if (!r) { if (++erori > 20) break; await new Promise(x => setTimeout(x, 300)); } else erori = 0;
            }
        } catch (e) { /* fara camera: pasii raman pe timp fix */ }
        finally { trimiteCadre = false; v.srcObject = null; }
    }

    function urmareste() {
        fetch('/api/calibrare/stare').then(r => r.json()).then(s => {
            rosteste(s);
            if (s.cadre && modCurent === 'webcam') buclaCadre(); else trimiteCadre = false;
            const total = s.total || 1;
            $('calProgresBara').style.width = (100 * Math.max(0, s.pas + (s.faza === 'masurare' ? 0.5 : 0)) / total).toFixed(1) + '%';
            if (s.activ) {
                $('calInfo').innerHTML = '<b>' + T('Pasul ', 'Step ') + Math.max(1, s.pas + 1) + '/' + total + '</b> · ' +
                    esc(s.faza === 'confirmare' ? s.spune : ((window.mesajServer ? mesajServer(s.ecran || s.mesaj || '') : (s.ecran || s.mesaj)) || T('pregătire...', 'getting ready...'))) +
                    (s.faza === 'masurare' && s.adaptiv ? ' · ' + (s.detectat ? T('ține așa...', 'hold it...') : T('aștept mișcarea', 'waiting for the movement'))
                        : (s.faza === 'masurare' && s.ramas ? ' · ' + Math.ceil(s.ramas) + ' s' : ''));
                return;
            }
            if (s.faza === 'procesare' || s.faza === 'gata') { termina(true, s); return; }
            if (s.faza === 'oprit' || s.faza === 'eroare') { termina(false, s); return; }
        }).catch(() => {});
    }

    function termina(ok, s) {
        clearInterval(poll); poll = null;
        trimiteCadre = false;
        ruleaza = false;
        $('calStart').style.display = ''; $('calStop').style.display = 'none';
        $('calProgres').style.display = 'none';
        if (!ok) {
            anunt(T('Calibrarea nu s-a încheiat: ', 'Calibration did not finish: ') + ((s && s.mesaj) || ''), 'atentie');
            arataProfil();
            return;
        }
        $('calInfo').textContent = T('Calibrare încheiată. Rezultatul și profilul apar după analiză, în pagina Sesiuni.',
                                     'Calibration finished. The result and profile appear after analysis, in the Sessions page.');
        setTimeout(() => laProfil(selectedProfileId), 60000);
        if (apoiEvaluare) {
            apoiEvaluare = false;
            // camera laptopului: asteptam sa se inchida inregistrarea calibrarii, apoi porneste evaluarea
            const gata = () => !(window.Inregistrare && Inregistrare.activa());
            let incercari = 0;
            const t = setInterval(() => {
                if (gata() || ++incercari > 40) {
                    clearInterval(t);
                    startEvaluare(true);
                }
            }, 250);
        }
    }

    function opreste() {
        if (!confirm(T('Oprești calibrarea? Înregistrarea ei nu se păstrează.', 'Stop the calibration? Its recording is not kept.'))) return;
        apoiEvaluare = false;
        fetch('/api/calibrare/stop', { method: 'POST' }).catch(() => {});
        if (modCurent === 'webcam' && window.Inregistrare) Inregistrare.anuleaza();
        termina(false, { mesaj: T('oprită de tine', 'stopped by you') });
    }

    // ---------- ecranul elevului ----------
    function ecranLocal() {
        window.open('/ecran', 'ecranElev', 'popup,width=1100,height=720');
    }
    function fisa() {
        window.open('/fisa', '_blank');
    }
    function tableta() {
        $('calTableta').style.display = 'flex';
        $('calQr').innerHTML = '<div class="cal-qr-gol">' + T('Se pornește...', 'Starting...') + '</div>';
        fetch('/api/ecran/retea', { method: 'POST' }).then(r => r.json()).then(d => {
            if (d.status !== 'ok') { $('calQr').innerHTML = '<div class="cal-qr-gol">' + esc(d.msg) + '</div>'; return; }
            $('calQr').innerHTML = d.qr || '<div class="cal-qr-gol">' + T('(codul QR nu e disponibil: scrie adresa)', '(QR code unavailable: type the address)') + '</div>';
            $('calUrl').textContent = d.url_scurt;
            $('calCod').textContent = d.cod;
            $('calUrlFisa').textContent = d.url_scurt + '/fisa';
        }).catch(() => { $('calQr').innerHTML = '<div class="cal-qr-gol">' + T('Nu am putut porni accesul din rețea.', 'Could not start network access.') + '</div>'; });
    }
    function inchideTableta() { $('calTableta').style.display = 'none'; }
    function opresteTableta() {
        fetch('/api/ecran/retea', { method: 'DELETE' }).finally(() => {
            inchideTableta();
            anunt(T('Accesul din rețea pentru tabletă a fost oprit.', 'Network access for the tablet was stopped.'), 'info');
        });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
    return { porneste, opreste, inainte, laProfil, ecranLocal, fisa, tableta, inchideTableta, opresteTableta };
})();
window.Calibrare = Calibrare;
