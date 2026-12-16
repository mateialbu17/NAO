// Ecranul pentru elev: arata (si, cu camera laptopului, rosteste) instructiunea curenta a calibrarii.
// Merge si pe tableta (server separat, cu cod) si pe laptop (/ecran).
(function () {
    const $ = id => document.getElementById(id);
    let ultimaVorbire = 0, ultimaGen = -1, vocePornita = false, ultimaFaza = '', audio = null;

    // ---------- pictogramele tintei ----------
    const sageata = rot => '<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#161b22" stroke="#30363d" stroke-width="4"/>' +
        '<g transform="rotate(' + rot + ' 100 100)"><g class="pulsa"><path d="M100 38 L148 98 H118 V160 H82 V98 H52 Z" fill="#2f81f7"/></g></g></svg>';
    const robot = '<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#161b22" stroke="#30363d" stroke-width="4"/>' +
        '<g class="pulsa"><rect x="46" y="58" width="108" height="84" rx="30" fill="#e6edf3"/>' +
        '<circle cx="78" cy="100" r="14" fill="#2f81f7"/><circle cx="122" cy="100" r="14" fill="#2f81f7"/>' +
        '<rect x="96" y="30" width="8" height="24" rx="4" fill="#e6edf3"/><circle cx="100" cy="28" r="8" fill="#3fb950"/></g></svg>';
    const cap = rot => '<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#161b22" stroke="#30363d" stroke-width="4"/>' +
        '<ellipse cx="100" cy="104" rx="44" ry="54" fill="#e6edf3"/>' +
        '<g transform="rotate(' + rot + ' 100 100)"><g class="pulsa"><path d="M100 18 L124 46 H110 V64 H90 V46 H76 Z" fill="#2f81f7"/></g></g></svg>';
    const bilet = '<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#161b22" stroke="#30363d" stroke-width="4"/>' +
        '<rect x="62" y="40" width="76" height="26" rx="8" fill="#8b949e"/><rect x="70" y="90" width="60" height="60" rx="6" fill="#d29922" class="pulsa"/></svg>';
    const distanta = txt => '<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#161b22" stroke="#30363d" stroke-width="4"/>' +
        '<text x="100" y="118" text-anchor="middle" font-size="46" font-weight="700" fill="#e6edf3">' + txt + '</text></svg>';
    const bifa = '<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#16351f" stroke="#3fb950" stroke-width="4"/>' +
        '<path d="M58 104 L88 134 L144 72" fill="none" stroke="#3fb950" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    const TINTE = {
        centru: robot, sus: sageata(0), jos: sageata(180), stanga: sageata(-90), dreapta: sageata(90),
        cap_stanga_usor: cap(-35), cap_dreapta_usor: cap(35), cap_stanga: cap(-90), cap_dreapta: cap(90),
        cap_sus: cap(0), cap_jos: cap(180), postit: bilet, aproape: distanta('50 cm'), departe: distanta('1 m'),
        gata: bifa,
    };

    // ---------- sunet ----------
    function bip() {
        try {
            audio = audio || new (window.AudioContext || window.webkitAudioContext)();
            const o = audio.createOscillator(), g = audio.createGain();
            o.frequency.value = 740; g.gain.value = 0.0001;
            o.connect(g); g.connect(audio.destination);
            const t = audio.currentTime;
            g.gain.exponentialRampToValueAtTime(0.25, t + 0.02);
            g.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
            o.start(t); o.stop(t + 0.2);
        } catch (e) { /* fara sunet */ }
    }
    $('ecSunetBtn').onclick = () => {
        vocePornita = true;
        $('ecSunet').hidden = true;
        VoceRO.deblocheaza();
        bip();
    };

    // ---------- ecran complet ----------
    $('ecComplet').onclick = () => {
        const d = document.documentElement;
        if (document.fullscreenElement || document.webkitFullscreenElement)
            (document.exitFullscreen || document.webkitExitFullscreen).call(document);
        else (d.requestFullscreen || d.webkitRequestFullscreen || (() => {})).call(d);
    };

    // ---------- afisarea ----------
    function textNou(el, text) {
        if (el.textContent === text) return;
        el.classList.add('schimbat');
        setTimeout(() => { el.textContent = text; el.classList.remove('schimbat'); }, 180);
    }

    function arata(s) {
        document.body.classList.toggle('gata', s.faza === 'gata');
        $('ecTitlu').textContent = s.titlu || 'NAO Commander';
        $('ecProgres').textContent = s.activ && s.total ? 'Pasul ' + Math.max(1, s.pas + 1) + ' din ' + s.total : '';
        $('ecSunet').hidden = !(s.activ && s.voce_ecran && !vocePornita);
        // fara vocea Google si fara voce romaneasca in browser: instructiunile s-ar citi cu accent englezesc
        const faraVoce = s.activ && s.voce_ecran && !s.voce_google && !VoceRO.areVoceRomana();
        $('ecAvert').hidden = !faraVoce;
        if (faraVoce) $('ecAvert').textContent = 'Nu am voce românească pe acest dispozitiv: adaugă cheia Google în Setări ' +
            '(aceeași ca pentru robot) sau instalează vocea „Ioana” din setările de accesibilitate.';

        let text, sub = '', tinta = null;
        if (!s.activ && (s.faza === 'inactiv' || !s.faza)) {
            text = 'Ecranul e pregătit'; sub = 'Instrucțiunile apar aici când pornește calibrarea.';
        } else if (s.faza === 'pornire') {
            text = 'Pregătește-te'; sub = 'Calibrarea începe acum.'; tinta = 'centru';
        } else if (s.faza === 'gata' || s.faza === 'procesare') {
            text = 'Gata, mulțumesc!'; sub = s.faza === 'procesare' ? 'Rezultatul se analizează pe laptop.' : ''; tinta = 'gata';
        } else if (s.faza === 'oprit' || s.faza === 'eroare') {
            text = s.faza === 'oprit' ? 'Calibrarea s-a oprit' : 'A apărut o problemă'; sub = s.mesaj || '';
        } else {
            text = s.ecran || ''; tinta = s.tinta;
            if (s.faza === 'instructiune') sub = 'Ascultă instrucțiunea...';
            else if (s.faza === 'confirmare') sub = '';
            else if (s.adaptiv) sub = s.detectat ? 'Foarte bine, ține așa...' : 'Fă mișcarea când ești gata.';
            else sub = s.durata ? 'Ține privirea așa până se termină cercul.' : '';
            if (s.faza === 'confirmare') { text = s.spune || text; tinta = 'gata'; }
        }
        textNou($('ecText'), text);
        $('ecSub').textContent = sub;
        const t = TINTE[tinta] || '';
        if ($('ecTinta').dataset.t !== (tinta || '')) { $('ecTinta').innerHTML = t; $('ecTinta').dataset.t = tinta || ''; }

        const masoara = s.activ && s.faza === 'masurare' && s.durata;
        $('ecCerc').classList.toggle('vizibil', !!masoara);
        if (masoara && s.adaptiv) {
            // pasul asteapta miscarea: cercul se umple cat timp persoana o tine
            $('ecRamas').textContent = s.detectat ? '✓' : '';
            $('ecArc').style.strokeDashoffset = (326.7 * (1 - (s.progres || 0))).toFixed(1);
        } else if (masoara) {
            const ramas = Math.max(0, s.ramas || 0);
            $('ecRamas').textContent = Math.ceil(ramas);
            $('ecArc').style.strokeDashoffset = (326.7 * (1 - ramas / s.durata)).toFixed(1);
        }

        // vocea (doar cand calibrarea ruleaza cu camera laptopului; pe robot vorbeste robotul)
        // fiecare replica (instructiune sau "multumesc") are un numar nou: o rostim o singura data
        if (s.generatie !== ultimaGen) { ultimaGen = s.generatie; ultimaVorbire = 0; }
        if (s.activ && s.vorbire && s.vorbire !== ultimaVorbire) {
            ultimaVorbire = s.vorbire;
            if (s.voce_ecran && vocePornita && s.spune) VoceRO.spune(s.spune, s.voce_google);
        }
        if (!s.activ && ultimaFaza && ultimaFaza !== s.faza && (s.faza === 'oprit' || s.faza === 'eroare')) VoceRO.opreste();
        if (s.activ && s.faza === 'masurare' && ultimaFaza !== 'masurare' && s.voce_ecran && vocePornita) bip();
        ultimaFaza = s.faza;
    }

    function citeste() {
        fetch('/api/ecran/stare' + (vocePornita ? '?voce=1' : ''), { cache: 'no-store' }).then(r => r.json()).then(arata)
            .catch(() => { $('ecSub').textContent = 'Nu ajung la laptop. Verifică rețeaua.'; })
            .finally(() => setTimeout(citeste, 300));
    }
    citeste();
})();
