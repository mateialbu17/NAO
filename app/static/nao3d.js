// ===================================================================
// Cinematica robotului NAO v6 (H25), fara desenare.
// Se poate testa separat, in Node, fara browser.
//
// Coordonatele robotului (ca in documentatia Aldebaran):
//     X = inainte     Y = stanga robotului     Z = sus
// Unitatea este metrul.
//
// Lantul articulatiilor si axele lor sunt cele din URDF-ul oficial ros-naoqi:
//     cap:    HeadYaw (Z) -> HeadPitch (Y)
//     brat:   ShoulderPitch (Y) -> ShoulderRoll (Z) -> ElbowYaw (X)
//             -> ElbowRoll (Z) -> WristYaw (X)
//     picior: HipYawPitch (axa la 45 de grade in planul Y-Z) -> HipRoll (X)
//             -> HipPitch (Y) -> KneePitch (Y) -> AnklePitch (Y) -> AnkleRoll (X)
//
// Fata de varianta veche:
//   - HipYawPitch se roteste pe axa ei reala, nu pe verticala
//   - glezna aplica intai AnklePitch, apoi AnkleRoll (ordinea reala)
//   - exista WristYaw si deschiderea mainii (LHand / RHand)
//   - robotul se sprijina pe sol dupa centrul de masa: se inclina, sta pe
//     fund cand sta jos, iar talpa de sprijin nu aluneca cand merge
// ===================================================================
(function (root) {
'use strict';

const mm = v => v / 1000;

// ---------- masuri oficiale (mm -> m) ----------
const D = {
    NeckOffsetZ:     mm(126.50),
    ShoulderOffsetY: mm(98.00),
    ShoulderOffsetZ: mm(100.00),
    ElbowOffsetY:    mm(15.00),
    UpperArmLength:  mm(105.00),
    LowerArmLength:  mm(55.95),
    HandOffsetX:     mm(57.75),
    HandOffsetZ:     mm(12.31),
    HipOffsetZ:      mm(85.00),
    HipOffsetY:      mm(50.00),
    ThighLength:     mm(100.00),
    TibiaLength:     mm(102.90),
    FootHeight:      mm(45.19),
    HeadHeight:      mm(114.41),      // 574 - restul lantului
};
const SQ = Math.SQRT1_2;

// ---------- matrice 4x4, pe randuri ----------
function ident() { return [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]; }
function mul(a, b) {
    const o = new Array(16);
    for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) {
        o[r*4+c] = a[r*4]*b[c] + a[r*4+1]*b[4+c] + a[r*4+2]*b[8+c] + a[r*4+3]*b[12+c];
    }
    return o;
}
function trans(x, y, z) { const m = ident(); m[3]=x; m[7]=y; m[11]=z; return m; }
function rotX(a) { const c=Math.cos(a), s=Math.sin(a); return [1,0,0,0, 0,c,-s,0, 0,s,c,0, 0,0,0,1]; }
function rotY(a) { const c=Math.cos(a), s=Math.sin(a); return [c,0,s,0, 0,1,0,0, -s,0,c,0, 0,0,0,1]; }
function rotZ(a) { const c=Math.cos(a), s=Math.sin(a); return [c,-s,0,0, s,c,0,0, 0,0,1,0, 0,0,0,1]; }
// Rotatie in jurul unei axe oarecare (formula lui Rodrigues). Axa trebuie normata.
function rotAxa(ax, ay, az, a) {
    const c = Math.cos(a), s = Math.sin(a), t = 1 - c;
    return [t*ax*ax + c,    t*ax*ay - s*az, t*ax*az + s*ay, 0,
            t*ax*ay + s*az, t*ay*ay + c,    t*ay*az - s*ax, 0,
            t*ax*az - s*ay, t*ay*az + s*ax, t*az*az + c,    0,
            0, 0, 0, 1];
}
function punct(m, p) {
    return [m[0]*p[0]+m[1]*p[1]+m[2]*p[2]+m[3],
            m[4]*p[0]+m[5]*p[1]+m[6]*p[2]+m[7],
            m[8]*p[0]+m[9]*p[1]+m[10]*p[2]+m[11]];
}

// ---------- lantul cinematic ----------
// t = pozitia articulatiei fata de parinte; axe = articulatiile, in ordine.
function brat(p) {            // p = 'L' sau 'R'
    const sy = p === 'L' ? 1 : -1;
    return [
        { id: p+'Shoulder', parinte: 'torso', t: [0, sy*D.ShoulderOffsetY, D.ShoulderOffsetZ],
          axe: [[p+'ShoulderPitch', 'y'], [p+'ShoulderRoll', 'z']] },
        { id: p+'Elbow', parinte: p+'Shoulder', t: [D.UpperArmLength, sy*D.ElbowOffsetY, 0],
          axe: [[p+'ElbowYaw', 'x'], [p+'ElbowRoll', 'z']] },
        { id: p+'Wrist', parinte: p+'Elbow', t: [D.LowerArmLength, 0, 0],
          axe: [[p+'WristYaw', 'x']] },
    ];
}
function picior(p) {
    const sy = p === 'L' ? 1 : -1;
    // Axa HipYawPitch, din URDF: L = (0, .707, -.707), R = (0, .707, .707)
    const axa = p === 'L' ? [0, SQ, -SQ] : [0, SQ, SQ];
    return [
        { id: p+'Hip', parinte: 'torso', t: [0, sy*D.HipOffsetY, -D.HipOffsetZ],
          axe: [[p+'HipYawPitch', axa], [p+'HipRoll', 'x'], [p+'HipPitch', 'y']] },
        { id: p+'Knee', parinte: p+'Hip', t: [0, 0, -D.ThighLength],
          axe: [[p+'KneePitch', 'y']] },
        { id: p+'Ankle', parinte: p+'Knee', t: [0, 0, -D.TibiaLength],
          axe: [[p+'AnklePitch', 'y'], [p+'AnkleRoll', 'x']] },
    ];
}
const LEGATURI = [
    { id: 'torso', parinte: null, t: [0, 0, 0], axe: [] },
    { id: 'head', parinte: 'torso', t: [0, 0, D.NeckOffsetZ],
      axe: [['HeadYaw', 'z'], ['HeadPitch', 'y']] },
    ...brat('L'), ...brat('R'), ...picior('L'), ...picior('R'),
];

// Cinematica directa: cadrul fiecarei legaturi, in coordonatele torsului.
function pozitii(unghiuri) {
    unghiuri = unghiuri || {};
    const g = n => (typeof unghiuri[n] === 'number' && isFinite(unghiuri[n])) ? unghiuri[n] : 0;
    const cadre = {};
    for (const l of LEGATURI) {
        let m = l.parinte ? cadre[l.parinte] : ident();
        m = mul(m, trans(l.t[0], l.t[1], l.t[2]));
        for (const [nume, axa] of l.axe) {
            const a = g(nume);
            if (axa === 'x') m = mul(m, rotX(a));
            else if (axa === 'y') m = mul(m, rotY(a));
            else if (axa === 'z') m = mul(m, rotZ(a));
            else m = mul(m, rotAxa(axa[0], axa[1], axa[2], a));
        }
        cadre[l.id] = m;
    }
    return cadre;
}

// ---------- puncte de contact cu solul ----------
// In coordonatele legaturii. Talpa: varf, calcai, margine exterioara si interioara.
function talpa(p) {
    const sy = p === 'L' ? 1 : -1, z = -D.FootHeight;
    return [[0.100, sy*0.044, z], [0.100, -sy*0.036, z], [-0.052, sy*0.042, z], [-0.052, -sy*0.034, z]]
        .map(q => ({ leg: p+'Ankle', p: q, picior: p }));
}
const CONTACTE = [
    ...talpa('L'), ...talpa('R'),
    // fundul si spatele bazinului, pentru sezut
    { leg: 'torso', p: [-0.050,  0.035, -0.108] }, { leg: 'torso', p: [-0.050, -0.035, -0.108] },
    { leg: 'torso', p: [-0.070,  0.000, -0.070] },
    // spatele si pieptul, pentru culcat
    { leg: 'torso', p: [-0.072,  0.050,  0.085] }, { leg: 'torso', p: [-0.072, -0.050,  0.085] },
    { leg: 'torso', p: [ 0.060,  0.050,  0.070] }, { leg: 'torso', p: [ 0.060, -0.050,  0.070] },
    // capul
    { leg: 'head', p: [0.000, 0, 0.118] }, { leg: 'head', p: [-0.065, 0, 0.060] }, { leg: 'head', p: [0.070, 0, 0.055] },
    // genunchii, mainile si umerii
    { leg: 'LKnee', p: [0.035, 0, 0] }, { leg: 'RKnee', p: [0.035, 0, 0] },
    { leg: 'LWrist', p: [0.085, 0, -0.005] }, { leg: 'RWrist', p: [0.085, 0, -0.005] },
    { leg: 'LShoulder', p: [0, 0.035, 0] }, { leg: 'RShoulder', p: [0, -0.035, 0] },
];

// Masele aproximative ale segmentelor (kg, fisa tehnica), puse la mijlocul lor.
const MASE = [
    { leg: 'torso', p: [-0.004, 0, 0.043], m: 1.05 },
    { leg: 'head',  p: [0, 0, 0.060], m: 0.60 },
    ...['L', 'R'].flatMap(p => [
        { leg: p+'Shoulder', p: [0.050, 0, 0], m: 0.23 },
        { leg: p+'Elbow',    p: [0.030, 0, 0], m: 0.08 },
        { leg: p+'Wrist',    p: [0.040, 0, 0], m: 0.19 },
        { leg: p+'Hip',      p: [0, 0, -0.045], m: 0.60 },
        { leg: p+'Knee',     p: [0, 0, -0.050], m: 0.29 },
        { leg: p+'Ankle',    p: [0.020, 0, -0.032], m: 0.29 },
    ]),
];

// ---------- sprijinul pe sol ----------
// Robotul se comporta ca un corp sub gravitatie: daca centrul de masa nu
// cade intre punctele care ating solul, se rastoarna spre partea aceea pana
// gaseste o pozitie stabila (talpa plata, sezut + calcaie, spate...).
// O pozitie in care sta doar pe o muchie (varfuri, calcaie) nu e stabila:
// ar cadea de pe ea, deci nu e acceptata.
const PAS = 0.004, LIMITA = 1.75, EPS = 0.0015, TOL = 0.002, LATIME_MIN = 0.012;

function evalueaza(pts, com, a, axa) {
    const c = Math.cos(a), s = Math.sin(a);
    let minz = 1e9;
    const n = pts.length, hz = new Float64Array(n), hx = new Float64Array(n);
    for (let i = 0; i < n; i++) {
        const p = pts[i];
        if (axa === 'pitch') { hz[i] = -s*p[0] + c*p[2]; hx[i] = c*p[0] + s*p[2]; }
        else                 { hz[i] =  s*p[1] + c*p[2]; hx[i] = c*p[1] - s*p[2]; }
        if (hz[i] < minz) minz = hz[i];
    }
    let lo = 1e9, hi = -1e9;
    for (let i = 0; i < n; i++) {
        if (hz[i] - minz < EPS) { if (hx[i] < lo) lo = hx[i]; if (hx[i] > hi) hi = hx[i]; }
    }
    const cx = axa === 'pitch' ? (c*com[0] + s*com[2]) : (c*com[1] - s*com[2]);
    // Centrul de masa e mereu deasupra sprijinului, deci daca unghiul creste,
    // la pitch se duce inainte (+x), iar la roll spre dreapta (-y).
    const dcx = axa === 'pitch' ? 1 : -1;
    const inauntru = cx >= lo - TOL && cx <= hi + TOL;
    const stabil = inauntru && (hi - lo) >= LATIME_MIN;
    let sens = 0;
    if (!stabil) {
        const centru = (lo + hi) / 2;
        // cade spre partea in care e centrul de masa fata de sprijin
        sens = Math.sign(cx - centru || 1) * dcx;
    }
    return { stabil, sens, iesire: Math.max(0, lo - TOL - cx, cx - hi - TOL) };
}

function echilibru(pts, com, anterior, axa) {
    let a = Math.max(-LIMITA, Math.min(LIMITA, anterior));
    const e = evalueaza(pts, com, a, axa);
    if (e.stabil) return a;
    let sens = e.sens, best = a, bestIes = e.iesire;
    for (let i = 0; i < 2 * LIMITA / PAS; i++) {
        a += sens * PAS;
        if (a > LIMITA || a < -LIMITA) break;
        const r = evalueaza(pts, com, a, axa);
        if (r.stabil) return a;
        if (r.iesire < bestIes) { best = a; bestIes = r.iesire; }
        // a trecut de punctul de sprijin si acum ar cadea inapoi: s-a oprit aici
        if (r.sens && r.sens !== sens) return a;
    }
    return best;
}

// stare: obiect pastrat intre cadre de cel care deseneaza.
//   { pitch, roll, yaw, off:[x,y], ancora:{tip, xy}, merge:[x,y,theta], sugestie }
// Returneaza matricea care asaza torsul in lume (coordonatele robotului, Z sus).
function aseaza(cadre, stare, dt) {
    dt = Math.min(0.1, Math.max(0, dt || 0));
    if (stare.pitch === undefined) Object.assign(stare, { pitch: 0, roll: 0, yaw: 0, off: [0, 0], ancora: null });

    const pts = CONTACTE.map(c => punct(cadre[c.leg], c.p));
    let mt = 0; const com = [0, 0, 0];
    for (const m of MASE) {
        const q = punct(cadre[m.leg], m.p);
        com[0] += q[0]*m.m; com[1] += q[1]*m.m; com[2] += q[2]*m.m; mt += m.m;
    }
    com[0] /= mt; com[1] /= mt; com[2] /= mt;

    // 1. inclinarea fata-spate
    const refP = (typeof stare.sugestie === 'number') ? stare.sugestie : stare.pitch;
    const tintaP = echilibru(pts, com, refP, 'pitch');
    // 2. inclinarea laterala, cu punctele deja inclinate fata-spate
    const Ry = rotY(tintaP);
    const ptsP = pts.map(p => punct(Ry, p)), comP = punct(Ry, com);
    const tintaR = echilibru(ptsP, comP, stare.roll, 'roll');

    // Robotul nu cade instantaneu: urmareste echilibrul in ~0,15 s.
    const k = dt > 0 ? Math.min(1, dt * 7) : 1;
    stare.pitch += (tintaP - stare.pitch) * k;
    stare.roll  += (tintaR - stare.roll)  * k;

    // 3. mersul roteste robotul (theta din moveToward, ~0,5 rad/s la maxim)
    const mers = stare.merge || [0, 0, 0];
    stare.yaw += (mers[2] || 0) * 0.5 * dt;

    const R = mul(rotX(stare.roll), rotY(stare.pitch));
    let minz = 1e9;
    for (const p of pts) { const q = punct(R, p); if (q[2] < minz) minz = q[2]; }
    const local = mul(trans(0, 0, -minz), R);
    const Rz = rotZ(stare.yaw);

    // 4. talpa care sprijina ramane pe loc (nu aluneca), ca la mersul real
    const lume = p => { const q = punct(mul(Rz, local), p); return [q[0] + stare.off[0], q[1] + stare.off[1], q[2]]; };
    function talpaLume(pf) {
        const sel = CONTACTE.map((c, i) => [c, i]).filter(([c]) => c.picior === pf).map(([, i]) => lume(pts[i]));
        const z = Math.min(...sel.map(q => q[2]));
        const x = sel.reduce((s, q) => s + q[0], 0) / sel.length, y = sel.reduce((s, q) => s + q[1], 0) / sel.length;
        return { z, xy: [x, y] };
    }
    const tL = talpaLume('L'), tR = talpaLume('R');
    // Talpa de sprijin ramane aceeasi cat timp atinge solul; se schimba abia
    // cand se ridica. Asa, cand ambele talpi ating solul, nu se "fura" pasul.
    const atL = tL.z < 0.003, atR = tR.z < 0.003;
    const vechi = stare.ancora ? stare.ancora.tip : null;
    let tip;
    if (vechi === 'L' && atL) tip = 'L';
    else if (vechi === 'R' && atR) tip = 'R';
    else if (vechi === 'ambele' && atL && atR) tip = 'ambele';
    else if (atL && atR) tip = vechi === 'L' ? 'R' : vechi === 'R' ? 'L' : 'ambele';
    else if (atL) tip = 'L';
    else if (atR) tip = 'R';
    else tip = 'ambele';
    const xy = tip === 'L' ? tL.xy : tip === 'R' ? tR.xy
             : [(tL.xy[0] + tR.xy[0]) / 2, (tL.xy[1] + tR.xy[1]) / 2];

    if (stare.ancora && stare.ancora.tip === tip) {
        stare.off[0] += stare.ancora.xy[0] - xy[0];
        stare.off[1] += stare.ancora.xy[1] - xy[1];
    } else {
        stare.ancora = { tip, xy };
    }
    return mul(trans(stare.off[0], stare.off[1], 0), mul(Rz, local));
}

// Limitele reale ale articulatiilor (radiani), din URDF-ul oficial.
const LIMITE = {
    HeadYaw: [-2.08567, 2.08567], HeadPitch: [-0.671952, 0.514872],
    LShoulderPitch: [-2.08567, 2.08567], LShoulderRoll: [-0.314159, 1.32645],
    LElbowYaw: [-2.08567, 2.08567], LElbowRoll: [-1.54462, -0.0349066], LWristYaw: [-1.82387, 1.82387],
    RShoulderPitch: [-2.08567, 2.08567], RShoulderRoll: [-1.32645, 0.314159],
    RElbowYaw: [-2.08567, 2.08567], RElbowRoll: [0.0349066, 1.54462], RWristYaw: [-1.82387, 1.82387],
    LHipYawPitch: [-1.14529, 0.740718], RHipYawPitch: [-1.14529, 0.740718],
    LHipRoll: [-0.379435, 0.79046], RHipRoll: [-0.79046, 0.379435],
    LHipPitch: [-1.53589, 0.48398], RHipPitch: [-1.53589, 0.48398],
    LKneePitch: [-0.0923279, 2.11255], RKneePitch: [-0.0923279, 2.11255],
    LAnklePitch: [-1.18944, 0.922581], RAnklePitch: [-1.1863, 0.932006],
    LAnkleRoll: [-0.397761, 0.768992], RAnkleRoll: [-0.768992, 0.397761],
    LHand: [0, 1], RHand: [0, 1],
};

root.NAO3D = {
    D, LEGATURI, CONTACTE, MASE, LIMITE,
    pozitii, aseaza, echilibru,
    mul, trans, rotX, rotY, rotZ, rotAxa, punct, ident,
};

})(typeof window !== 'undefined' ? window : globalThis);
