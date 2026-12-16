// ===================================================================
// Fila Sistem: stare robot, resurse, servicii, comportamente, jurnal.
//
// Datele vin din /api/sistem. Pe robotul real, orice valoare care nu se
// poate citi vine ca null si se afiseaza ca o liniuta; in modul
// dezvoltator, valorile vin din simulator.
// Se actualizeaza doar cat timp fila e deschisa.
// ===================================================================
(function () {
'use strict';

let comportamente = [], activ = [], categorie = 'toate', filtru = 'toate', ultimJurnal = '';
let timer = null, timerJurnal = null;

const $ = id => document.getElementById(id);
const liniuta = '—';

function durata(sec) {
    if (sec === null || sec === undefined) return liniuta;
    const z = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
    if (z) return z + T(' z ', ' d ') + h + ' h';
    if (h) return h + ' h ' + m + ' min';
    return m + ' min';
}

function kpi(id, val, det, praguri) {
    const el = $(id), bar = $(id + 'Bar');
    el.textContent = (val === null || val === undefined) ? liniuta : Math.round(val);
    const v = (val === null || val === undefined) ? 0 : Math.max(0, Math.min(100, val));
    bar.style.width = v + '%';
    let cls = '';
    if (praguri && val !== null && val !== undefined) {
        if (praguri.invers ? v <= praguri.rau : v >= praguri.rau) cls = 'rau';
        else if (praguri.invers ? v <= praguri.atent : v >= praguri.atent) cls = 'atent';
    }
    bar.className = cls;
    $(id + 'Det').textContent = det;
}

function randeazaRobot(d) {
    const r = d.robot || {}, dev = d.mod === 'dezvoltator';
    const rand = (et, val) => '<dt>' + et + '</dt><dd>' + (val ?? liniuta) + '</dd>';
    $('sisRobot').innerHTML = [
        rand(T('Nume', 'Name'), esc(r.nume)),
        rand('NAOqi', esc(r.naoqi)),
        rand(T('Adresă', 'Address'), dev ? T('simulat, pe acest calculator', 'simulated, on this computer') : esc(r.adresa)),
        rand(T('Conectat de', 'Connected for'), durata(r.conectat_de)),
        rand(T('Robot pornit de', 'Robot up for'), durata(r.uptime)),
        rand(T('Procese', 'Processes'), r.procese ?? liniuta),
        rand(T('Latență', 'Latency'), r.latenta_ms !== null && r.latenta_ms !== undefined ? r.latenta_ms + ' ms' : liniuta),
    ].join('');
}

function randeazaServicii(lista) {
    $('sisServicii').innerHTML = (lista || []).map(s => {
        let st = s.stare === null || s.stare === undefined ? 'nec' : (s.stare ? 'pe' : 'off');
        if (s.detaliu === 'lipsa') st = 'lipsa';
        const det = { pornite: T('pornite', 'on'), oprite: T('oprite', 'off'), prezenta: T('prezentă', 'present'), lipsa: T('lipsă', 'missing') };
        const txt = st === 'nec' ? T('necunoscut', 'unknown') : (det[s.detaliu] || s.detaliu || (s.stare ? T('activ', 'on') : T('oprit', 'off')));
        return '<div class="srv"><span class="srv-punct ' + st + '"></span><span class="srv-nume">' +
               esc(numeServiciu(s)) + '</span><span class="srv-stare ' + st + '">' + esc(txt) + '</span></div>';
    }).join('');
    const viata = (lista || []).find(s => s.id === 'viata');
    document.querySelectorAll('#sisViata button').forEach(b =>
        b.classList.toggle('activ', !!viata && b.dataset.v === viata.detaliu));
}

function numeServiciu(s) {
    const en = { motoare: 'Motors (stiffness)', urmarire: 'Face tracking', conversatie: 'Gemini conversation',
                 gadilat: 'Tickle sensor', punte: 'Robot server (NAOqi bridge)', gemini: 'Gemini key (computer)',
                 google: 'Google STT/TTS key (computer)' };
    return T(s.nume, en[s.id] || s.nume);
}

function randeazaCalde(lista) {
    if (!lista || !lista.length) { $('sisCalde').innerHTML = '<div class="sis-gol">' + liniuta + '</div>'; return; }
    $('sisCalde').innerHTML = lista.map(a => {
        const p = Math.max(0, Math.min(100, (a.temp - 20) / 60 * 100));
        const cls = a.temp >= 70 ? 'rau' : a.temp >= 55 ? 'atent' : '';
        return '<div class="cald"><span>' + esc(a.nume) + '</span><div class="cald-bara"><i class="' + cls +
               '" style="width:' + p + '%"></i></div><b>' + a.temp.toFixed(0) + '°C</b></div>';
    }).join('');
}

function esc(t) {
    if (t === null || t === undefined) return null;
    return String(t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function actualizeaza() {
    fetch('/api/sistem').then(r => r.json()).then(d => {
        if (!d.conectat) { $('sisSub').textContent = T('Robot neconectat', 'Robot not connected'); return; }
        const r = d.resurse || {}, dev = d.mod === 'dezvoltator';
        $('sisMod').textContent = dev ? T('MOD DEZVOLTATOR · date simulate', 'DEVELOPER MODE · simulated data') : '';
        $('sisMod').style.display = dev ? '' : 'none';
        $('sisSub').textContent = [d.robot.nume, d.robot.naoqi ? 'NAOqi ' + d.robot.naoqi : null]
            .filter(Boolean).join(' · ') || liniuta;

        kpi('kBat', r.baterie, r.curent !== null && r.curent !== undefined
            ? (r.curent > 0.05 ? T('se încarcă', 'charging') : T('consum ', 'draw ') + Math.abs(r.curent).toFixed(2) + ' A') +
              (r.temp_baterie !== null && r.temp_baterie !== undefined ? ' · ' + r.temp_baterie.toFixed(0) + '°C' : '')
            : liniuta, { invers: true, rau: 15, atent: 30 });
        kpi('kCpu', r.cpu, r.temp_cpu !== null && r.temp_cpu !== undefined
            ? T('temperatură ', 'temperature ') + r.temp_cpu.toFixed(0) + '°C' : T('necesită serverul nou pe robot', 'needs the new robot server'),
            { rau: 90, atent: 70 });
        kpi('kRam', r.ram, r.ram !== null && r.ram !== undefined ? T('din memoria robotului', 'of robot memory') : liniuta, { rau: 90, atent: 75 });
        kpi('kWifi', r.wifi, r.wifi !== null && r.wifi !== undefined
            ? (r.wifi >= 60 ? T('semnal bun', 'good signal') : r.wifi >= 35 ? T('semnal mediu', 'fair signal') : T('semnal slab', 'weak signal'))
            : (dev ? liniuta : T('robot pe cablu sau server vechi', 'wired robot or old server')), { invers: true, rau: 25, atent: 45 });

        randeazaRobot(d);
        randeazaServicii(d.servicii);
        randeazaCalde(d.articulatii_calde);
        const noi = d.comportamente_active || [];
        if (noi.join('|') !== activ.join('|')) { activ = noi; randeazaComportamente(); }
    }).catch(() => {});
}

// ---------- comportamente ----------
function categorieDin(nume) {
    const p = nume.split('/');
    if (p[0] === 'animations' && p.length > 2) {
        const sub = { Gestures: T('Gesturi', 'Gestures'), Emotions: T('Emoții', 'Emotions'),
                      Waiting: T('Așteptare', 'Waiting') }[p[2]] || p[2];
        return (p[1] === 'Sit' ? T('Șezând · ', 'Sitting · ') : '') + sub;
    }
    if (p[0].startsWith('boot-config') || p[0].startsWith('dialog_')) return T('Sistem', 'System');
    return T('Aplicații', 'Apps');
}

function numeFrumos(nume) {
    const p = nume.split('/').filter(x => x && x !== '.' && x !== 'behavior_1');
    const ultim = p[p.length - 1] || nume;
    return ultim.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function sistemComportamente() {
    const lista = $('behList');
    if (!lista) return;
    lista.innerHTML = '<div class="sis-gol">' + T('Se încarcă...', 'Loading...') + '</div>';
    fetch('/api/behaviors').then(r => r.json()).then(nume => {
        comportamente = Array.isArray(nume) ? nume : [];
        randeazaChips();
        randeazaComportamente();
    }).catch(() => {
        lista.innerHTML = '<div class="sis-gol">' + T('Nu am putut citi lista de pe robot.', 'Could not read the list from the robot.') + '</div>';
    });
}

function randeazaChips() {
    const nr = {};
    comportamente.forEach(n => { const c = categorieDin(n); nr[c] = (nr[c] || 0) + 1; });
    const cats = Object.keys(nr).sort();
    $('behChips').innerHTML = ['toate', ...cats].map(c =>
        '<button class="' + (c === categorie ? 'activ' : '') + '" data-c="' + esc(c) + '">' +
        (c === 'toate' ? T('Toate', 'All') : esc(c)) + ' <small>' + (c === 'toate' ? comportamente.length : nr[c]) + '</small></button>').join('');
    $('behChips').querySelectorAll('button').forEach(b => b.onclick = () => {
        categorie = b.dataset.c; randeazaChips(); randeazaComportamente();
    });
}

function randeazaComportamente() {
    const lista = $('behList');
    if (!lista) return;
    const q = ($('behCauta').value || '').toLowerCase().trim();
    const vizibile = comportamente.filter(n =>
        (categorie === 'toate' || categorieDin(n) === categorie) && (!q || n.toLowerCase().includes(q)));
    lista.innerHTML = '';
    if (!comportamente.length) {
        lista.innerHTML = '<div class="sis-gol">' + T('Niciun comportament găsit pe robot.', 'No behavior found on the robot.') + '</div>';
        return;
    }
    if (!vizibile.length) {
        lista.innerHTML = '<div class="sis-gol">' + T('Nimic nu se potrivește căutării.', 'Nothing matches the search.') + '</div>';
        return;
    }
    vizibile.forEach(n => {
        const el = document.createElement('div');
        el.className = 'beh' + (activ.includes(n) ? ' ruleaza' : '');
        const play = document.createElement('span'); play.className = 'beh-play'; play.textContent = activ.includes(n) ? '■' : '▶';
        const txt = document.createElement('div'); txt.className = 'beh-txt';
        const t1 = document.createElement('b'); t1.textContent = numeFrumos(n);
        const t2 = document.createElement('small'); t2.textContent = n;
        txt.append(t1, t2); el.append(play, txt);
        el.title = n;
        el.onclick = () => ruleazaBehavior(n, el);
        lista.appendChild(el);
    });
}

// ---------- jurnal ----------
function filtruJurnal(n) {
    filtru = n;
    document.querySelectorAll('#jurnalFiltre button').forEach(b => b.classList.toggle('activ', b.dataset.n === n));
    afiseazaJurnal();
}
function afiseazaJurnal() {
    let linii = ultimJurnal.trim().split('\n').filter(Boolean);
    if (filtru !== 'toate') linii = linii.filter(l => l.includes(filtru) || (filtru === 'WARNING' && l.includes('WARN')));
    linii = linii.slice(-60);
    const el = $('sisJurnal');
    const jos = el.scrollTop + el.clientHeight >= el.scrollHeight - 20;
    el.innerHTML = linii.length ? linii.map(l => {
        const cls = /ERROR|EXCEPTIE/.test(l) ? 'er' : /WARN/.test(l) ? 'av' : '';
        return '<span class="' + cls + '">' + esc(l) + '</span>';
    }).join('\n') : T('Nimic de afișat.', 'Nothing to show.');
    if (jos) el.scrollTop = el.scrollHeight;
}
function incarcaJurnal() {
    fetch('/api/logs').then(r => r.ok ? r.text() : '').then(t => { ultimJurnal = t || ''; afiseazaJurnal(); }).catch(() => {});
}

// ---------- comenzi ----------
function sistemActiune(act, valoare) {
    fetch('/api/sistem/actiune', {
        method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: 'act=' + encodeURIComponent(act) + (valoare ? '&valoare=' + encodeURIComponent(valoare) : '')
    }).then(r => r.json()).then(d => {
        if (d.status !== 'ok' && typeof notifica === 'function') notifica(d.msg || T('Comanda a eșuat.', 'Command failed.'), 'eroare');
        setTimeout(actualizeaza, 700);
    }).catch(() => {});
}

function sistemReincarca() { actualizeaza(); sistemComportamente(); incarcaJurnal(); }

// Porneste actualizarea doar cand fila Sistem e vizibila.
function urmaresteFila() {
    const fila = $('adv');
    if (!fila) return;
    const vizibila = fila.classList.contains('active');
    if (vizibila && !timer) {
        sistemReincarca();
        timer = setInterval(actualizeaza, 2000);
        timerJurnal = setInterval(incarcaJurnal, 4000);
    } else if (!vizibila && timer) {
        clearInterval(timer); clearInterval(timerJurnal); timer = timerJurnal = null;
    }
}
document.addEventListener('DOMContentLoaded', () => {
    const fila = $('adv');
    if (fila) new MutationObserver(urmaresteFila).observe(fila, { attributes: true, attributeFilter: ['class'] });
});

window.sistemReincarca = sistemReincarca;
window.sistemActiune = sistemActiune;
window.filtruJurnal = filtruJurnal;
window.randeazaComportamente = randeazaComportamente;
window.sistemComportamente = sistemComportamente;
window.loadBeh = sistemComportamente;     // butonul vechi Refresh si alte apeluri
})();
