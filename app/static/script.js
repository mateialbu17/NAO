let currentSpd = 0.5;
let keys = {w:false, a:false, s:false, d:false, space:false};
let moveController = new AbortController();
let remoteModeActive = false;
let isToggling = false;

// --- ACTION STATE ---
let currentAction = { active: false, duration: 0, elapsed: 0 };

function setTab(id, e) {
    document.querySelectorAll('.main').forEach(el => el.classList.remove('active'));
    const pagina = document.getElementById(id);
    pagina.classList.add('active');
    // cardurile intra discret doar la schimbarea paginii, nu la fiecare reimprospatare
    pagina.classList.add('intrare');
    clearTimeout(pagina._intrare);
    pagina._intrare = setTimeout(() => pagina.classList.remove('intrare'), 700);
    document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    e.currentTarget.classList.add('active');
}

/** Completeaza IP-ul implicit si, daca e cerut, se conecteaza singur. */
function pregatesteConectarea() {
    fetch('/api/setari').then(r => r.json()).then(d => {
        if (d.status !== 'ok') return;
        const camp = document.getElementById('ipInput');
        const implicit = (d.setari.robot.ip_implicit || '').trim();
        if (camp && !camp.value && implicit) camp.value = implicit;
        if (implicit && d.setari.robot.autoconectare) connect();
    }).catch(() => {});
}

function loadHistory() {
    fetch('/api/history').then(r=>r.json()).then(l=>{
        let h = "";
        if(l) l.forEach(ip => h += `<div class="hist-item" onclick="document.getElementById('ipInput').value='${ip}'">${ip}</div>`);
        document.getElementById('historyList').innerHTML = h;
        const bloc = document.getElementById('recentBloc');
        if (bloc) bloc.style.display = h ? 'block' : 'none';
    }).catch(e=>{});
}
loadHistory();
pregatesteConectarea();

function connect() {
    let ip = document.getElementById('ipInput').value.trim();
    if (!ip) {
        document.getElementById('connMsg').innerText = T("Scrie adresa IP a robotului (de exemplu 192.168.1.20).", "Enter the robot's IP address (for example 192.168.1.20).");
        return;
    }
    const btn = document.getElementById('btnConectare');
    const campParola = document.getElementById('parolaRand');
    const parola = campParola && campParola.style.display !== 'none'
        ? document.getElementById('parolaInput').value : '';
    document.getElementById('connMsg').innerText = "";
    document.getElementById('connMsg').classList.remove('info');

    let corp = 'ip=' + encodeURIComponent(ip);
    if (parola) corp += '&parola=' + encodeURIComponent(parola);

    const cerere = fetch('/api/connect', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:corp})
    .then(r=>r.json()).then(d=>{
        if (d.status == 'need_password') {
            // Modul dezvoltator: cerem parola, fara sa dezvaluim nimic altcuiva.
            campParola.style.display = 'block';
            const inp = document.getElementById('parolaInput');
            inp.value = ''; inp.focus();
            const msg = document.getElementById('connMsg');
            msg.innerText = d.msg || T('Scrie parola modului dezvoltator.', 'Enter the developer mode password.');
            msg.classList.add('info');
            return;
        }
        if(d.status=='ok') {
            localStorage.setItem('nao_ip', ip); // salvam IP-ul pentru chat server
            document.getElementById('loginScreen').style.opacity = '0';
            setTimeout(() => { document.getElementById('loginScreen').style.display = 'none'; }, 500);
            startPolling(); startCam(); startHeartbeat(); startUIUpdate();
            verificaModAdmin();
            if (typeof notifica === 'function') notifica(d.msg || 'Conectat.', 'ok', 3);
        } else {
            document.getElementById('connMsg').innerText = d.msg;
        }
    }).catch(() => {
        document.getElementById('connMsg').innerText =
            T('Nu am putut vorbi cu aplicația. Închide fila și pornește din nou NAO Commander.', 'Could not reach the app. Close the tab and start NAO Commander again.');
    });
    if (typeof inLucru === 'function') inLucru(btn, cerere);
}

function disconnect() { fetch('/api/disconnect', {method:'POST'}); location.reload(); }
function startCam() { document.getElementById('camImg').src = "/video_feed?" + Date.now(); }
function switchCamera() { fetch('/api/switch_camera', {method:'POST'}).then(r=>r.json()); }

let displayedMsgIds = new Set();

let intervalTelemetrie = null;

function startPolling() {
    // Intervalul vine din Setari. Era fix la 150 ms, adica peste sase cereri
    // pe secunda catre robot, chiar si cand fereastra era minimizata.
    porneteTelemetria();

    setInterval(() => {
        // Cand fereastra nu se vede, nu are rost sa intrebam robotul.
        if (document.hidden) return;
        fetch('/api/update').then(r=>r.json()).then(d=>{
            let b = d.battery;
            document.getElementById('batVal').innerText = b+"%";
            document.getElementById('batFill').style.width = b+"%";
            document.getElementById('batFill').style.background =
                d.charging ? "var(--primary)" : (b < 20 ? "var(--danger)" : "var(--success)");
            document.getElementById('chargeState').innerText =
                d.charging ? T("Se încarcă...", "Charging...") : "";

            if(document.activeElement.id !== "volInput" && d.volume !== undefined) {
                document.getElementById('volInput').value = d.volume;
            }

            if(!isToggling && d.remote !== undefined && d.remote !== remoteModeActive) {
                remoteModeActive = d.remote;
                updateRemoteUI();
            }

            // ACTION POPUP UPDATE
            if(d.action) {
                updateActionPopup(d.action);
            }

            if(d.obs) document.getElementById('zoneL').parentElement.style.borderBottom = "4px solid var(--danger)";
            else if (!keys.space) document.getElementById('zoneL').parentElement.style.borderBottom = "none";

            if(d.logs.length > 0) {
                let chatArea = document.getElementById('chatArea');
                if(chatArea && chatArea.innerText.includes("Istoric gol")) chatArea.innerHTML = "";
                if(chatArea) {
                    d.logs.forEach(log => {
                        if(!displayedMsgIds.has(log.id)) {
                            displayedMsgIds.add(log.id);
                            let msg = `<div class="msg ${log.sender}"><b>${log.sender}</b><br>${log.msg}</div>`;
                            chatArea.innerHTML += msg;
                            chatArea.scrollTop = chatArea.scrollHeight;
                        }
                    });
                }
            }
            let bv = document.getElementById('btnVoice');
            if(bv) {
                if(d.voice_active) {
                    bv.innerHTML="🛑 Stop Microfon";
                    bv.style.background="rgba(239,68,68,0.1)"; bv.style.color="#ef4444"; bv.style.borderColor="#ef4444";
                } else {
                    bv.innerHTML="🎤 Microfon";
                    bv.style.background="#2c3036"; bv.style.color="var(--text-main)"; bv.style.borderColor="var(--border)";
                }
            }
        }).catch(e=>{});
    }, 1000);
}

function porneteTelemetria(msNou) {
    const ms = msNou || (window.setariAplicatie && window.setariAplicatie.curente()
        ? window.setariAplicatie.curente().avansat.interval_telemetrie : 500);
    if (intervalTelemetrie) clearInterval(intervalTelemetrie);
    intervalTelemetrie = setInterval(() => {
        if (document.hidden) return;
        fetch('/api/telemetry').then(r=>r.json()).then(d=>{
            updateHUD('zoneL', 'valL', d.sonar_left);
            updateHUD('zoneR', 'valR', d.sonar_right);
            if (document.getElementById('tele').classList.contains('active')) {
                updateDiagnostics(d);
            }
        }).catch(e=>{});
    }, ms);
}
window.porneteTelemetria = porneteTelemetria;

// UI PENTRU TIMELINE (NOW PLAYING)
function updateActionPopup(actionData) {
    let popup = document.getElementById('actionPopup');
    if(actionData.active) {
        currentAction = {
            active: true,
            duration: actionData.duration,
            elapsed: actionData.elapsed
        };
        document.getElementById('apTitle').innerText = actionData.name;
        popup.classList.add('visible');
    } else {
        currentAction.active = false;
        popup.classList.remove('visible');
    }
}

function startUIUpdate() {
    setInterval(() => {
        if(currentAction.active) {
            currentAction.elapsed += 0.1;
            if(currentAction.elapsed > currentAction.duration) currentAction.elapsed = currentAction.duration;
            let progress = (currentAction.elapsed / currentAction.duration) * 100;
            if(progress > 100) progress = 100;
            document.getElementById('apBar').style.width = progress + "%";
            let secondsLeft = Math.max(0, Math.ceil(currentAction.duration - currentAction.elapsed));
            let m = Math.floor(secondsLeft / 60);
            let s = secondsLeft % 60;
            document.getElementById('apTime').innerText = `-${m}:${s<10?'0':''}${s}`;
        }
    }, 100);
}

function stopAction() {
    fetch('/api/stop_action', {method:'POST'}).then(r=>r.json()).then(d=>{
        let btn = document.querySelector('.ap-stop-btn');
        btn.innerText = "Oprire...";
        setTimeout(()=>{ btn.innerText = "⏹ STOP"; }, 2000);
    });
}

function updateHUD(zoneId, txtId, val) {
    let el = document.getElementById(txtId); if(el) el.innerText = val + " m";
    let zone = document.getElementById(zoneId); if(!zone) return;
    let bars = zone.children;
    for(let b of bars) b.className = 'park-bar';
    if(val < 1.2) bars[0].classList.add('active-g');
    if(val < 0.7) bars[1].classList.add('active-g');
    if(val < 0.45) { bars[0].className='park-bar active-y'; bars[1].className='park-bar active-y'; bars[2].className='park-bar active-y'; }
    if(val < 0.29) { for(let b of bars) b.className = 'park-bar active-r'; }
}

function updateTrajectory(x, t) {
    let track = document.getElementById('trackPath');
    let needle = document.getElementById('headNeedle');
    if(!track) return;
    if(Math.abs(x) > 0 || Math.abs(t) > 0 || keys.space) track.style.opacity = "1.0";
    else track.style.opacity = "0.3";
    let rotAngle = 0;
    if (remoteModeActive) {
        if(t > 0.05) rotAngle = -25;
        else if(t < -0.05) rotAngle = 25;
        needle.style.transform = `rotate(${rotAngle}deg)`;
        let curveFactor = t * 60;
        let moveFactor = t * 150;
        track.style.transform = `translateX(${moveFactor}px) rotateZ(${-curveFactor}deg)`;
        if(t > 0) { track.style.borderTopRightRadius = "100%"; track.style.borderTopLeftRadius = "0"; }
        else if (t < 0) { track.style.borderTopLeftRadius = "100%"; track.style.borderTopRightRadius = "0"; }
        else { track.style.borderTopRightRadius = "0"; track.style.borderTopLeftRadius = "0"; }
    } else {
        needle.style.transform = "rotate(0deg)";
        track.style.transform = "translateX(0) rotateZ(0deg)";
        track.style.borderTopRightRadius = "0"; track.style.borderTopLeftRadius = "0";
    }
}

function updateDiagnostics(d) {
    if(d.current !== undefined && d.current !== null) document.getElementById('valCurrent').innerText = Math.abs(parseFloat(d.current)).toFixed(2) + " A";
    let wb = document.getElementById('warnBox');
    if(d.warnings && d.warnings.length > 0) {
        wb.style.display = "block";
        wb.innerHTML = "<b>Alerte:</b><br>" + d.warnings.join("<br>");
    } else { wb.style.display = "none"; }
    if(d.joints) {
        setTemp('t_Head', d.joints.HeadYaw);
        setTemp('t_LShoulder', d.joints.LShoulderPitch); setTemp('t_RShoulder', d.joints.RShoulderPitch);
        setTemp('t_LElbow', d.joints.LElbowYaw); setTemp('t_RElbow', d.joints.RElbowYaw);
        setTemp('t_LHip', d.joints.LHipPitch); setTemp('t_RHip', d.joints.RHipPitch);
        setTemp('t_LKnee', d.joints.LKneePitch); setTemp('t_RKnee', d.joints.RKneePitch);
        setTemp('t_LAnkle', d.joints.LAnklePitch); setTemp('t_RAnkle', d.joints.RAnklePitch);
    }
}
function setTemp(id, val) {
    let el = document.getElementById(id); if(!el) return;
    el.innerText = (val || 0) + "°";
    if(val < 55) el.style.background = "var(--success)";
    else if(val < 70) el.style.background = "var(--warning)";
    else el.style.background = "var(--danger)";
}

function sendMoveNow() {
    let x=0, y=0, t=0;
    if (keys.w || keys.a || keys.s || keys.d) avertizeazaDeplasarea();
    if(keys.w) x = currentSpd; if(keys.s) x = -currentSpd;
    if(keys.a) t = currentSpd * 0.8; if(keys.d) t = -currentSpd * 0.8;
    updateTrajectory(x, t);
    if (moveController) moveController.abort();
    moveController = new AbortController();
    fetch('/api/move_vector', { method: 'POST', headers: {'Content-Type':'application/x-www-form-urlencoded'}, body: `x=${x}&y=${y}&t=${t}&high_step=${keys.space}`, signal: moveController.signal }).catch(err => {});
}
function startHeartbeat() { setInterval(() => { if(keys.w || keys.a || keys.s || keys.d || keys.space) sendMoveNow(); }, 300); }

document.addEventListener('keydown', e=>{
    if(document.activeElement.tagName=='INPUT') return;
    if(e.repeat) return;
    let k=e.key.toLowerCase();
    if(e.code === 'Space') { e.preventDefault(); keys.space = true; try { document.getElementById('trackPath').style.borderColor = "#ff4444"; } catch(err){} sendMoveNow(); return; }
    if(keys.hasOwnProperty(k)) { keys[k]=true; document.getElementById('btn-'+k).classList.add('pressed'); sendMoveNow(); }
});
document.addEventListener('keyup', e=>{
    let k=e.key.toLowerCase();
    if(e.code === 'Space') { keys.space = false; try { document.getElementById('trackPath').style.borderColor = "rgba(255, 170, 0, 0.85)"; } catch(err){} sendMoveNow(); return; }
    if(keys.hasOwnProperty(k)) { keys[k]=false; document.getElementById('btn-'+k).classList.remove('pressed'); sendMoveNow(); }
});
['w','a','s','d'].forEach(k => {
    let b=document.getElementById('btn-'+k); if(!b) return;
    b.onmousedown=()=>{ keys[k]=true; b.classList.add('pressed'); sendMoveNow(); };
    b.onmouseup=()=>{ keys[k]=false; b.classList.remove('pressed'); sendMoveNow(); };
    b.onmouseleave=()=>{ if(keys[k]){ keys[k]=false; b.classList.remove('pressed'); sendMoveNow(); }};
    b.ontouchstart=(e)=>{ e.preventDefault(); keys[k]=true; b.classList.add('pressed'); sendMoveNow(); };
    b.ontouchend=(e)=>{ e.preventDefault(); keys[k]=false; b.classList.remove('pressed'); sendMoveNow(); };
});
function updateSpeed(val) { currentSpd = val / 100.0; document.getElementById('lblSpeed').innerText = val + "%"; fetch('/api/settings', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:'type=speed&val='+val}); }
function act(a) { fetch('/api/action', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:'act='+a}); }
// ---- MOD ADMIN (robot simulat) ----
// Cand nu esti in mod admin, ADMIN_MODE ramane false si totul se comporta ca inainte.
let ADMIN_MODE = false;

function verificaModAdmin() {
    fetch('/api/admin/info').then(r=>r.json()).then(d=>{
        ADMIN_MODE = !!d.admin;
        const bara = document.getElementById('adminBar');
        if (bara) bara.style.display = ADMIN_MODE ? 'flex' : 'none';
        // inregistrarea: camera laptopului in modul dezvoltator, camera robotului pe robot
        const rt = document.getElementById('recToggle');
        if (rt) {
            rt.style.display = 'inline-flex';
            rt.title = ADMIN_MODE ? T('Filmează sesiunea cu camera acestui calculator, pentru analiza contactului vizual',
                                      'Film the session with this computer\'s camera, for the eye-contact analysis')
                                  : T('Robotul filmează screeningul cu camera lui; la final înregistrarea se analizează pe acest calculator',
                                      'The robot films the screening with its camera; afterwards the recording is analysed on this computer');
        }
        ['autCam', 'autRaspuns'].forEach(id => { const e = document.getElementById(id); if (e) e.style.display = ADMIN_MODE ? 'flex' : 'none'; });
        if (!ADMIN_MODE && window.CameraDev) CameraDev.opreste();
        const inp = document.getElementById('ttsMsg');
        if (ADMIN_MODE && inp) inp.placeholder = T('Scrie-i lui NAO (răspunde Gemini)...', 'Write to NAO (Gemini answers)...');
        const av = document.getElementById('adminCheieAviz');
        if (av) av.style.display = (ADMIN_MODE && !d.cheie_gemini) ? 'block' : 'none';
        // camera: in modul dezvoltator, in locul imaginii statice, propunem webcam-ul
        const dev = document.getElementById('camDev'), img = document.getElementById('camImg');
        if (dev && !webcamDev) dev.style.display = ADMIN_MODE ? 'flex' : 'none';
        if (img) img.style.visibility = ADMIN_MODE ? 'hidden' : '';
        if (!ADMIN_MODE) opresteWebcamDev();
    }).catch(()=>{});
}

// Webcam-ul calculatorului in locul camerei robotului (doar in modul dezvoltator).
// Aceeasi camera (CameraDev, din sesiuni.js) e folosita si in fila Evaluare si la inregistrare.
let webcamDev = null;
function pornesteWebcamDev() {
    if (!window.CameraDev) return;
    CameraDev.obtine().catch(e => notifica(T('Nu am putut porni camera: ', 'Could not start the camera: ') + (e.message || e.name), 'eroare'));
}
function opresteWebcamDev() {
    if (window.CameraDev) CameraDev.opreste();
}
// panoul camerei din fila Control urmeaza starea camerei
function camDevSchimbata(flux) {
    webcamDev = flux;
    const v = document.getElementById('camWebcam'), dev = document.getElementById('camDev'), et = document.getElementById('camEticheta');
    if (!v) return;
    v.srcObject = flux || null;
    v.style.display = flux ? 'block' : 'none';
    if (flux) v.play().catch(() => {});
    if (et) et.style.display = flux ? 'flex' : 'none';
    if (dev) dev.style.display = (!flux && ADMIN_MODE) ? 'flex' : 'none';
}

function deschideRandare3D() {
    // Fereastra 3D e o pagina separata, deci nu vede setarile de aici.
    // Ii trimitem tema in adresa, ca sa nu arate altfel decat aplicatia.
    const tema = document.documentElement.getAttribute('data-theme') || 'dark';
    window.open('/admin/robot?tema=' + encodeURIComponent(tema), 'nao3d',
                'width=1180,height=760');
}

function trimiteMesajAdmin(text) {
    addChatMsg('user', text, 'chatFeed');
    addChatMsg('nao', '', 'chatFeed', true);
    fetch('/api/admin/chat', {method:'POST',
        headers:{'Content-Type':'application/x-www-form-urlencoded'},
        body:'text=' + encodeURIComponent(text)})
    .then(r=>r.json()).then(d=>{
        removeThinking('chatFeed');
        if (d.status !== 'ok') { addChatMsg('nao', d.msg || 'Eroare.', 'chatFeed'); return; }
        addChatMsg('nao', d.raspuns, 'chatFeed');
        if (d.eroare) addChatMsg('nao', '[Gemini] ' + d.eroare, 'chatFeed');
    }).catch(()=>{ removeThinking('chatFeed'); });
}

function say() {
    let t = document.getElementById('ttsMsg').value.trim();
    if (!t) return;
    document.getElementById('ttsMsg').value = "";
    if (ADMIN_MODE) { trimiteMesajAdmin(t); return; }
    // Textul trebuie codat: fara asta, un mesaj care contine & sau + ajungea
    // trunchiat la robot, iar acesta rostea doar prima parte a propozitiei.
    fetch('/api/say', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'},
                       body:'text=' + encodeURIComponent(t)});
}
function togVoice() {
    let btn = document.getElementById('btnVoice');
    let isCurrentlyRed = btn.innerText.includes("Stop");
    let wantToStart = !isCurrentlyRed;
    if (wantToStart) { btn.innerHTML = "⏳ Pornire..."; btn.className = "btn-act danger"; btn.style.background = "rgba(239,68,68,0.1)"; btn.style.color = "#ef4444"; btn.style.borderColor = "#ef4444"; }
    else { btn.innerHTML = "🎤 Microfon"; btn.className = "btn-act sec"; btn.style.background = "#2c3036"; btn.style.color = "var(--text-main)"; btn.style.borderColor = "var(--border)"; }
    fetch('/api/toggle_voice', { method: 'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body: 'state=' + wantToStart })
    .then(r => r.json()).then(data => { if (wantToStart) { btn.innerHTML = "🛑 Stop Microfon"; } });
}
function toggleRemote() {
    let btn = document.getElementById('btnRemote'); if(btn) btn.blur();
    isToggling = true; remoteModeActive = !remoteModeActive; updateRemoteUI();
    fetch('/api/toggle_protection', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:'state='+remoteModeActive})
    .then(r => { setTimeout(() => { isToggling = false; }, 500); }).catch(e => { isToggling = false; });
}
function updateRemoteUI() {
    let btn = document.getElementById('btnRemote');
    if (remoteModeActive) { btn.innerHTML = T("🚶 Deplasare: <b>ACTIVĂ</b> (apasă ca s-o oprești)", "🚶 Movement: <b>ON</b> (click to turn off)"); btn.className = "btn-act btn-remote-on"; }
    else { btn.innerHTML = T("🚶 Activează deplasarea", "🚶 Enable movement"); btn.className = "btn-act btn-remote-off"; }
    const ind = document.getElementById('indiciuDeplasare');
    if (ind) ind.classList.toggle('activ', remoteModeActive);
}
// Inchiderea robotului e definitiva (porneste doar din butonul de pe piept): cere confirmare.
function inchideRobotul() {
    if (!confirm(T("Robotul se va închide complet, ca de la butonul de pe piept.\nCa să-l pornești din nou, trebuie să apeși butonul de pe pieptul lui.\n\nÎl închizi acum?",
                   "The robot will shut down completely, like from its chest button.\nTo start it again you have to press the button on its chest.\n\nShut it down now?"))) return;
    act('shutdown');
}
// W/A/S/D fara deplasarea activata nu misca robotul: spunem asta o data.
let avertizatDeplasare = false;
function avertizeazaDeplasarea() {
    if (remoteModeActive || avertizatDeplasare) return;
    avertizatDeplasare = true;
    if (typeof notifica === 'function') notifica(T('Ca robotul să meargă, apasă întâi „Activează deplasarea” (în dreapta).', 'To make the robot walk, first press “Enable movement” (on the right).'), 'atentie', 6);
}
function setCfg(t,v){ fetch('/api/settings', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:'type='+t+'&val='+v}); }
function loadBeh() {
    const lista = document.getElementById('behList');
    if (!lista) return;
    lista.textContent = T('Se încarcă...', 'Loading...');
    fetch('/api/behaviors').then(r => r.json()).then(nume => {
        lista.innerHTML = '';
        if (!nume || !nume.length) {
            const gol = document.createElement('div');
            gol.style.cssText = 'grid-column:1/-1; color:var(--text-muted); font-size:0.88rem;';
            gol.textContent = T('Niciun behavior încărcat. Conectează-te la robot și apasă Refresh.',
                                'No behavior loaded. Connect to the robot and press Refresh.');
            lista.appendChild(gol);
            return;
        }
        nume.forEach(b => {
            // Numele vine de pe robot: il punem ca text, nu ca HTML, ca sa nu
            // poata ajunge marcaj in pagina.
            const item = document.createElement('div');
            item.style.cssText = 'padding:10px; background:var(--card-2); border:1px solid var(--border); border-radius:6px; cursor:pointer; color:var(--text-main); font-size:0.9rem;';
            item.textContent = '▶ ' + b;
            item.title = b;
            item.onclick = () => ruleazaBehavior(b, item);
            lista.appendChild(item);
        });
    }).catch(() => {
        lista.textContent = T('Nu am putut citi lista de pe robot.',
                              'Could not read the list from the robot.');
    });
}

function ruleazaBehavior(nume, element) {
    const cerere = fetch('/api/run_behavior', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'name=' + encodeURIComponent(nume)
    }).then(r => r.json()).then(d => {
        if (d.status !== 'ok' && typeof notifica === 'function') {
            notifica(d.msg || T('Behavior-ul nu a pornit.', 'The behavior did not start.'), 'eroare');
        }
    }).catch(() => {});
    if (typeof inLucru === 'function') inLucru(element, cerere);
}