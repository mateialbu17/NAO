let currentSpd = 0.5;
let keys = {w:false, a:false, s:false, d:false, space:false};
let moveController = new AbortController();
let remoteModeActive = false;
let isToggling = false;

// --- ACTION STATE ---
let currentAction = { active: false, duration: 0, elapsed: 0 };

function setTab(id, e) {
    document.querySelectorAll('.main').forEach(el => el.classList.remove('active'));
    document.getElementById(id).classList.add('active');
    document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    e.currentTarget.classList.add('active');
}

function loadHistory() {
    fetch('/api/history').then(r=>r.json()).then(l=>{
        let h = "";
        if(l) l.forEach(ip => h += `<div class="hist-item" onclick="document.getElementById('ipInput').value='${ip}'">${ip}</div>`);
        document.getElementById('historyList').innerHTML = h;
    }).catch(e=>{});
}
loadHistory();

function connect() {
    let ip = document.getElementById('ipInput').value;
    document.getElementById('connMsg').innerText = "Conectare...";
    fetch('/api/connect', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:'ip='+ip})
    .then(r=>r.json()).then(d=>{
        if(d.status=='ok') {
            document.getElementById('loginScreen').style.opacity = '0';
            setTimeout(() => { document.getElementById('loginScreen').style.display = 'none'; }, 500);
            startPolling(); startCam(); startHeartbeat(); startUIUpdate();
        } else document.getElementById('connMsg').innerText = d.msg;
    });
}

function disconnect() { fetch('/api/disconnect', {method:'POST'}); location.reload(); }
function startCam() { document.getElementById('camImg').src = "/video_feed?" + Date.now(); }
function switchCamera() { fetch('/api/switch_camera', {method:'POST'}).then(r=>r.json()); }

let displayedMsgIds = new Set();

function startPolling() {
    setInterval(() => {
        fetch('/api/telemetry').then(r=>r.json()).then(d=>{
            updateHUD('zoneL', 'valL', d.sonar_left);
            updateHUD('zoneR', 'valR', d.sonar_right);
            if(document.getElementById('tele').classList.contains('active')) {
                updateDiagnostics(d);
            }
        }).catch(e=>{});
    }, 150);

    setInterval(() => {
        fetch('/api/update').then(r=>r.json()).then(d=>{
            let b = d.battery;
            document.getElementById('batVal').innerText = b+"%";
            document.getElementById('batFill').style.width = b+"%";
            document.getElementById('batFill').style.background = d.charging ? "#3b82f6" : (b<20?"#ef4444":"#10b981");
            document.getElementById('chargeState').innerText = d.charging ? "Se încarcă..." : "Baterie";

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

            if(d.obs) document.getElementById('zoneL').parentElement.style.borderBottom = "4px solid #ef4444";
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

// UI PENTRU TIMELINE (NOW PLAYING)
function updateActionPopup(actionData) {
    let popup = document.getElementById('actionPopup');
    if(actionData.active) {
        currentAction = {
            active: true,
            duration: actionData.duration,
            elapsed: actionData.elapsed // Primim timpul direct de la server
        };
        document.getElementById('apTitle').innerText = actionData.name;
        popup.classList.add('visible');
    } else {
        currentAction.active = false;
        popup.classList.remove('visible');
    }
}

function startUIUpdate() {
    // Animatie fluida locala
    setInterval(() => {
        if(currentAction.active) {
            // Estimam progresul (serverul trimite o data pe secunda, noi interpolam)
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
    if(d.current) document.getElementById('valCurrent').innerText = d.current + " A";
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
function say() { let t=document.getElementById('ttsMsg').value; fetch('/api/say', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:'text='+t}); document.getElementById('ttsMsg').value=""; }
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
function updateRemoteUI() { let btn = document.getElementById('btnRemote'); if(remoteModeActive) { btn.innerHTML="🎮 Mod Remote: <b>ACTIV</b>"; btn.className = "btn-act btn-remote-on"; } else { btn.innerHTML="Activare Remote Mode"; btn.className = "btn-act btn-remote-off"; } }
function setCfg(t,v){ fetch('/api/settings', {method:'POST', headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:'type='+t+'&val='+v}); }
function loadBeh() { fetch('/api/behaviors').then(r=>r.json()).then(l=>{ let h=""; l.forEach(b=> h+=`<div style="padding:10px; background:var(--sidebar); border:1px solid var(--border); border-radius:6px; cursor:pointer; color:var(--text-main); font-size:0.9rem;" onclick="fetch('/api/run_behavior',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'name=${b}'})">▶ ${b}</div>`); document.getElementById('behList').innerHTML=h; }); }