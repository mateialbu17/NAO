// Fisa de evaluare: note 1-5 pe fiecare pas al calibrarii, apoi comparatia cu acuratetea masurata.
(function () {
    const $ = id => document.getElementById(id);
    const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    const pct = v => v == null ? '—' : Math.round(v * 100) + '%';
    let curent = null, note = {};

    function listeaza() {
        fetch('/api/fisa/sesiuni', { cache: 'no-store' }).then(r => r.json()).then(d => {
            const s = d.sesiuni || [];
            const din = new URLSearchParams(location.search).get('sesiune');
            $('fiSesiune').innerHTML = s.length
                ? '<option value="">Alege sesiunea...</option>' + s.map(x =>
                    '<option value="' + x.id + '"' + (x.id === din ? ' selected' : '') + '>' + esc(x.profil || 'Fără subiect') + ' · ' +
                    esc(x.creat || x.id) + ' · ' + (x.protocol === 'validare' ? 'validare (testele 1–5)' : 'calibrare scurtă') +
                    (x.are_fisa ? ' · ✓ completată' : '') + '</option>').join('')
                : '<option value="">Nicio sesiune de calibrare încă</option>';
            if (din) incarca(din);
        });
    }
    $('fiSesiune').onchange = e => e.target.value ? incarca(e.target.value) : ($('fiFormular').innerHTML = $('fiComparatie').innerHTML = '');

    function incarca(sid) {
        fetch('/api/fisa/' + sid, { cache: 'no-store' }).then(r => r.json()).then(d => {
            curent = d; note = Object.assign({}, (d.fisa && d.fisa.note) || {});
            const obs = (d.fisa && d.fisa.observatii) || {};
            let h = '';
            for (const t of d.teste) {
                h += '<div class="fi-card"><h2>' + esc(t.titlu) + '</h2>' +
                    '<p class="intrebare">Cât de bine a corespuns rezultatul algoritmului (culoarea, cercurile, chenarul) cu ce s-a întâmplat la acest pas?</p>' +
                    '<div class="fi-note">' + [1, 2, 3, 4, 5].map(n =>
                        '<button class="fi-nota' + (note[t.id] === n ? ' ales' : '') + '" data-t="' + t.id + '" data-n="' + n + '"><b>' + n + '</b><small>' +
                        esc(d.note[n]) + '</small></button>').join('') + '</div>' +
                    '<textarea class="fi-text" data-obs="' + t.id + '" placeholder="Observații (opțional)">' + esc(obs[t.id] || '') + '</textarea></div>';
            }
            h += '<div class="fi-card"><h2>Evaluator</h2><input class="fi-input" id="fiEvaluator" placeholder="Numele tău" value="' +
                esc((d.fisa && d.fisa.evaluator) || '') + '"></div>' +
                '<button class="fi-trimite" id="fiTrimite">' + (d.fisa ? 'Actualizează fișa' : 'Salvează fișa') + '</button><p class="fi-mesaj" id="fiMesaj"></p>';
            $('fiFormular').innerHTML = h;
            document.querySelectorAll('.fi-nota').forEach(b => b.onclick = () => {
                note[b.dataset.t] = +b.dataset.n;
                document.querySelectorAll('.fi-nota[data-t="' + b.dataset.t + '"]').forEach(x => x.classList.toggle('ales', x === b));
            });
            $('fiTrimite').onclick = salveaza;
            arataComparatia(d.comparatie);
        });
    }

    function salveaza() {
        const lipsa = curent.teste.filter(t => !note[t.id]);
        if (lipsa.length) { $('fiMesaj').textContent = 'Lipsește nota la: ' + lipsa.map(t => t.titlu).join(', '); return; }
        const observatii = {};
        document.querySelectorAll('[data-obs]').forEach(x => { if (x.value.trim()) observatii[x.dataset.obs] = x.value.trim(); });
        fetch('/api/fisa/' + curent.id, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ note, observatii, evaluator: $('fiEvaluator').value })
        }).then(r => r.json()).then(d => {
            if (d.status !== 'ok') { $('fiMesaj').textContent = d.msg || 'Nu s-a putut salva.'; return; }
            $('fiMesaj').textContent = 'Fișa a fost salvată.';
            incarca(curent.id);
            listeaza();
        });
    }

    function arataComparatia(c) {
        if (!c) { $('fiComparatie').innerHTML = curent && curent.fisa ? '<div class="fi-card"><p class="fi-nota-mica">Sesiunea nu e încă analizată: comparația apare după procesare.</p></div>' : ''; return; }
        const rand = r => '<tr><td>' + esc(r.titlu) + '</td><td class="num">' + (r.nota == null ? '—' : r.nota + ' (' + r.nota_procent + '%)') +
            '</td><td class="num">' + pct(r.acuratete) + '</td><td class="num">' + (r.kappa == null ? '—' : r.kappa.toFixed(2)) + '</td></tr>';
        $('fiComparatie').innerHTML = '<div class="fi-card"><h2>Nota ta vs. acuratețea măsurată</h2>' +
            '<table class="fi-tabel"><thead><tr><th>Pas</th><th class="num">Nota ta</th><th class="num">Acuratețe</th><th class="num">Kappa</th></tr></thead><tbody>' +
            c.randuri.map(rand).join('') + '</tbody></table>' +
            '<p class="fi-nota-mica">Nota în procente: (nota − 1) × 25. Diferența medie dintre nota ta și acuratețea măsurată: <b>' +
            (c.diferenta_medie == null ? '—' : c.diferenta_medie + ' puncte procentuale') + '</b>. ' +
            'Corelația Spearman între note și acuratețe: <b>' + (c.spearman == null ? '— (prea puține perechi)' : c.spearman.toFixed(2)) +
            '</b> pe ' + c.n + ' pași; cu atât de puțini pași e orientativă: devine solidă când aduni fișele mai multor sesiuni.</p></div>';
    }
    listeaza();
})();
