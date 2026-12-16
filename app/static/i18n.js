// ===================================================================
// Traducerea interfetei: romana <-> engleza.
//
// Cum functioneaza
// ----------------
// Romana e limba din markup. Nu se dubleaza nicaieri: la prima aplicare
// textul romanesc din pagina se retine pe element, iar comutarea inapoi
// pe romana il pune la loc. Dictionarul de mai jos contine DOAR engleza.
//
// In HTML:
//     data-i18n="cheie"          -> textul elementului
//     data-i18n-ph="cheie"       -> placeholder-ul unui camp
//     data-i18n-titlu="cheie"    -> atributul title
//
// In JavaScript, pentru textele construite din cod:
//     T('Salvat.', 'Saved.')
//
// Asa nu exista cheie care sa lipseasca din romana, iar o cheie fara
// traducere in engleza lasa textul romanesc la locul lui, in loc sa
// scrie numele cheii pe ecran.
// ===================================================================
(function () {
'use strict';

const EN = {
  // ---- meniul principal ----
  'nav.control': 'Control',
  'nav.fun': 'Fun & Show',
  'nav.tele': 'Telemetry',
  'nav.chat': 'Conversation',
  'nav.autism': 'Autism Screening',
  'nav.sistem': 'System',
  'nav.sesiuni': 'Sessions',
  'cam.dev.titlu': 'Simulated robot',
  'cam.dev.text': 'The simulated robot has no camera. You can use this computer\'s camera instead, for example to try face tracking or recording.',
  'cam.dev.porneste': '📷 Use the laptop camera',
  'cam.dev.3d': '3D render',
  'cam.dev.eticheta': 'WEBCAM · DEVELOPER MODE',
  'cam.dev.opreste': '■ Stop camera',
  'ses.titlu': 'Recorded sessions',
  'ses.import': '⬆ Import',
  'ses.toate': '↻ Reprocess all',
  'ses.curata': 'Delete older than 30 days',
  'ses.import.titlu': 'Import a recording',
  'ses.import.sub': 'A video filmed with a phone or the robot. The event log (session_..._events.json, from the robot) is optional: without it, the whole video is analysed.',
  'ses.import.video': 'Video',
  'ses.import.jurnal': 'Event log (optional)',
  'ses.import.profil': 'Subject',
  'ses.import.t0': 'T0 in video (s)',
  'ses.import.trimite': 'Import and process',
  'ses.renunta': 'Cancel',
  'rec.stop': '■ Stop',
  'aut.rec': '📹 Record',
  'aut.cam': '📷 Laptop camera',
  'aut.cam.oprita': 'Camera is off',
  'aut.cam.porneste': 'Start camera',
  'aut.raspuns.ph': 'Start the screening, then answer here instead of the child...',
  'aut.rec.titlu': 'Film the session with this computer\'s camera, for eye-contact analysis',
  'nav.setari': 'Settings',
  'nav.baterie': 'Battery',
  'nav.deconectare': 'Disconnect',

  // ---- ecranul de conectare ----
  'login.sub': "Enter the robot's IP address.",
  'login.ip': '192.168.1.X',
  'login.parola': 'Developer password',
  'login.conectare': 'Connect',
  'login.recent': 'Recently used (click to fill in):',
  'login.indiciu': "Don't know the address? Press the robot's chest button once: it says it out loud.",
  'login.setari': 'Settings',

  // ---- fila Control ----
  'dash.deplasare': 'Movement Control',
  'dash.setari': 'Settings',
  'dash.viteza': 'Speed',
  'dash.volum': 'Volume',
  'dash.remote': '🚶 Enable movement',
  'dash.deplasare.indiciu': 'First press <b>Enable movement</b> (right), then hold: W forward, S back, A and D turn. The keyboard works too.',
  'dash.postura': 'Posture Commands',
  'dash.ridica': 'Stand Up',
  'dash.aseaza': 'Sit Down',
  'dash.oprire': '⏻ Shut down the robot',
  'dash.facetrack': '🎯 Face tracking: off',

  // ---- fila Fun & Show ----
  'fun.gadilat': '👋 Tickle Sensor',
  'fun.gadilat.desc': 'Enable reactions to head touch.',
  'fun.show': '🎭 Main Show',
  'fun.dans': '🎵 Dance + Music',
  'fun.dans.sub': 'Standard Show',
  'fun.dans_complex': '✨ Complex Dance',
  'fun.salut': 'Wave',
  'fun.artist': '🎸 Artist & Music',
  'fun.sax': '🎷 Play Saxophone',
  'fun.chitara': '🎸 Play Guitar',
  'fun.disco': '✨ Disco Eyes',
  'fun.social': '🤝 Social & Kids',
  'fun.mana': '🤝 Shake Hands',
  'fun.copii': '🤡 Funny Dance (Kids)',
  'fun.selfie': '📸 Selfie Pose',
  'fun.sport': '🏋️ Sport & Movement',
  'fun.genoflexiuni': '🏋️ 10 Squats (Balanced)',
  'fun.taichi': '🧘 Slow Tai Chi',

  // ---- fila Telemetrie ----
  'tele.hardware': 'Hardware Status',
  'tele.consum': 'CURRENT DRAW',
  'tele.indiciu': 'The numbers on the robot are the motor temperatures. Green = normal, yellow = warm, red = hot: let the robot rest.',
  'tele.software': 'Software Systems Status',
  'tele.life': 'Autonomous Life',
  'tele.face': 'Face tracking',
  'tele.voce': 'Native Voice (Force-disabled)',
  'tele.voce.stare': 'Off',
  'tele.tickle': 'Tickle Sensor',
  'tele.gemini': 'Gemini Assistant (Conversation)',
  'tele.autism': 'Autism Screening Session',

  // ---- fila Comunicare ----
  'chat.stare': 'Inactive',
  'chat.start': '▶ Start',
  'chat.stop': '■ Stop',
  'chat.gol': 'Press <strong>Start</strong> and talk to NAO',
  'chat.gol.sub': 'The robot listens automatically when you stop speaking',
  'chat.admin': 'DEVELOPER MODE',
  'chat.admin.desc': 'simulated robot · you type instead of speaking',
  'chat.randare': '3D Render',
  'chat.aviz_cheie': 'The Gemini key is missing, so NAO cannot answer. Add it in Settings → Keys and access.',
  'chat.scrie': 'Write a message for NAO...',
  'chat.trimite': 'Send',
  'chat.stare_curenta': 'CURRENT STATE',
  'chat.stare.desc': 'The voice server is not running',
  'chat.asculta': 'Listening',
  'chat.proceseaza': 'Processing',
  'chat.vorbeste': 'Speaking',
  'chat.sesiune': 'SESSION',
  'chat.mesaje': 'messages',
  'chat.durata': 'duration',
  'chat.salvare': '💾 SAVE CONVERSATION',
  'chat.salvare.desc': 'Attach and save the transcript to a subject profile.',
  'chat.alege_profil': '— Select profile —',
  'chat.salveaza_conv': '💾 Save conversation',
  'chat.microfon': 'MICROPHONE SENSITIVITY',
  'chat.prag': 'Sound threshold',

  // ---- fila Evaluare Autism ----
  'aut.subiecti': '👩‍⚕️ Screening Subjects',
  'aut.nume': 'Last name (e.g. Popescu)',
  'aut.prenume': 'First name (e.g. Andrei)',
  'aut.varsta': 'Age',
  'aut.adauga': '+ Add Profile',
  'aut.sesiune': 'Screening Session',
  'aut.niciun_profil': 'No profile selected',
  'aut.progres': '0 / 10 questions',
  'aut.reset': '🔄 Clear the screen',
  'aut.pauza': '⏸ Pause',
  'aut.opreste': '■ Stop',
  'aut.start': '▶ Start screening',
  'cal.titlu': 'Calibration',
  'dash.t.cap': 'Head direction',
  'dash.t.cam': 'Switch camera (top / bottom)',
  'dash.t.st': 'Distance to the nearest obstacle, left',
  'dash.t.dr': 'Distance to the nearest obstacle, right',
  'tele.oprita': 'Off',
  'chat.asteptare': 'Waiting',
  'chat.prag.t': 'How loud you must speak for the robot to hear you. Lower = it also hears quiet voices, but also noise.',
  'ap.actiune': 'Action...',
  'cal.cam.robot': 'Robot camera',
  'cal.cam.laptop': 'Laptop camera',
  'cal.inainte': 'Calibrate before the screening',
  'cal.ecran': '🖥 Student screen',
  'cal.tableta': '📱 Tablet',
  'cal.fisa': '📝 Rating sheet',
  'cal.doar': '▶ Calibration only',
  'cal.opreste': '■ Stop',
  'cal.tab.titlu': 'Connect the tablet',
  'cal.tab.sub': 'The tablet must be on the same Wi-Fi network as the laptop. Scan the code or type the address in the tablet browser. The tablet only sees the student screen and the rating sheet.',
  'cal.tab.adresa': 'Address',
  'cal.tab.cod': 'Code',
  'cal.tab.fisa': 'Sheet on the tablet',
  'cal.tab.nota': 'Not connecting? University networks often block device-to-device traffic: use your phone hotspot. On a Mac, the first time, press “Allow” when asked about incoming connections.',
  'cal.tab.opreste': 'Stop network access',
  'cal.tab.inchide': 'Close',
  'aut.gol': 'Pick a child on the left and press <strong>Start screening</strong>',
  'aut.gol.sub': 'NAO will lead the conversation and ask the questions automatically.',
  'aut.rezultat': '📊 Gemini Analysis Result',
  'aut.istoric': 'SCREENING HISTORY (click for details)',
  'aut.scor': 'TOTAL SCORE',
  'aut.nivel': 'ESTIMATED LEVEL',
  'aut.observatii': 'OBSERVATIONS',
  'aut.salveaza': '💾 Save to Profile Record',
  'aut.sterge_profil': 'Delete Profile',

  // ---- fila Sistem ----
  'sis.behaviors': 'Installed behaviors',
  'sis.refresh': 'Refresh',
  'sis.titlu': 'System',
  'sis.baterie': 'Battery',
  'sis.cpu': 'Processor',
  'sis.ram': 'Memory',
  'sis.retea': 'Wi-Fi network',
  'sis.robot': 'Robot',
  'sis.servicii': 'Services',
  'sis.cauta': 'Search...',
  'sis.control': 'Quick control',
  'sis.trezeste': 'Wake motors',
  'sis.repaus': 'Rest',
  'sis.viata': 'Autonomous Life',
  'sis.calde': 'Hottest joints',
  'sis.jurnal': 'Application log',
  'sis.toate': 'All',
  'sis.avert': 'Warnings',
  'sis.erori': 'Errors',
  'sis.gol': 'No behavior loaded. Connect to the robot and press Refresh.',

  // ---- panoul de setari ----
  'set.titlu': 'Settings',
  'set.sub': 'Saved automatically as you change them.',
  'set.nav.aspect': 'Appearance',
  'set.nav.chei': 'Keys and access',
  'set.nav.robot': 'Robot and network',
  'set.nav.implicite': 'Behavior',
  'set.nav.video': 'Camera',
  'set.nav.date': 'Data',
  'set.nav.despre': 'About',

  'set.aspect.titlu': 'Appearance',
  'set.tema': 'Theme',
  'set.tema.desc': '"Follow system" uses the Windows or macOS setting.',
  'set.tema.dark': 'Dark',
  'set.tema.light': 'Light',
  'set.tema.sistem': 'Follow system',
  'set.limba': 'Interface language',
  'set.limba.desc': 'Changes the application text. The language the robot speaks is set separately, under Behavior.',
  'set.densitate': 'Density',
  'set.densitate.desc': 'Compact fits more content on small screens.',
  'set.densitate.normal': 'Normal',
  'set.densitate.compact': 'Compact',

  'set.chei.titlu': 'Keys and access',
  'set.gemini.titlu': 'Gemini key',
  'set.gemini.desc': 'Without it the robot cannot answer in conversation. Everything else still works. Get one free at aistudio.google.com/apikey.',
  'set.gemini.ph': 'AIza...',
  'set.arata': 'Show',
  'set.ascunde': 'Hide',
  'set.gemini.verifica': 'Check key',
  'set.salveaza': 'Save',
  'set.gemini.sterge': 'Delete key',
  'set.gemini.robot.titlu': 'The robot still has the old key',
  'set.gemini.robot.desc': 'The key you just saved is used by the application (developer mode). The robot keeps its own copy, written into naofinal2.py. Until you send it over, it keeps answering with the old one.',
  'set.gemini.robot.ip': '192.168.1.10',
  'set.gemini.robot.parola': 'SSH password (if not saved)',
  'set.gemini.robot.trimite': 'Send key to robot',

  'set.google.titlu': 'Google credentials (voice)',
  'set.google.desc': 'The service account .json file from Google Cloud Console, with Speech-to-Text and Text-to-Speech enabled. Without it the robot cannot hear or speak.',
  'set.google.alege': 'Choose the .json file',

  'set.dev.titlu': 'Developer mode',
  'set.dev.desc': 'Lets you work without a robot: simulated robot, 3D render and typed conversation. You enter it by typing "admin" instead of an IP, with the password below. With no password, the mode does not exist at all.',
  'set.dev.curenta': 'Current password',
  'set.dev.noua': 'New password (at least 6 characters)',
  'set.dev.salveaza': 'Save password',
  'set.dev.dezactiveaza': 'Disable mode',

  'set.robot.titlu': 'Robot and network',
  'set.robot.ip': 'Default IP',
  'set.robot.ip.desc': 'Pre-filled on the connection screen.',
  'set.robot.auto': 'Connect automatically on start',
  'set.robot.auto.desc': 'Only if the default IP is filled in.',
  'set.robot.user': 'SSH user',
  'set.robot.user.desc': 'The account on the robot. Almost always "nao".',
  'set.robot.parola': 'SSH password',
  'set.robot.parola.desc': 'If you save it, you will not be asked every time something is sent to the robot.',
  'set.porturi': 'Ports',
  'set.porturi.desc': 'Change these only if you know why. The application must be restarted afterwards.',
  'set.port.naoqi': 'NAOqi',
  'set.port.server': 'Robot server',
  'set.port.dashboard': 'Dashboard',
  'set.retea': 'Network access',
  'set.retea.desc': 'By default the application is visible only on this computer. If you enable this, anyone on the same network can open the dashboard and command the robot, without a password. Enable it only on networks you trust.',

  'set.impl.titlu': 'Default behavior',
  'set.impl.desc': 'The values the robot starts from after every connection. They used to reset every time and had to be set again.',
  'set.impl.viteza': 'Movement speed',
  'set.impl.volum': 'Volume',
  'set.impl.limba': 'Conversation language',
  'set.impl.limba.desc': 'The language the robot listens and answers in.',
  'set.impl.vad': 'Microphone sensitivity',
  'set.impl.vad.desc': 'Lower means the robot starts listening more easily. In a noisy room, raise it.',
  'set.impl.sonar': 'Obstacle stop distance',
  'set.impl.sonar.desc': 'The distance, in metres, at which the robot stops by itself in front of an obstacle.',
  'set.impl.fata': 'Start face tracking automatically',
  'set.impl.fata.desc': 'The robot follows faces with its gaze right after connecting.',

  'set.video.titlu': 'Camera',
  'set.video.desc': 'The image comes from the robot over the network. Higher resolution looks better but loads the network and the robot processor. If the image stutters, lower the resolution before lowering the frame rate.',
  'set.video.rez': 'Resolution',
  'set.video.fps': 'Frames per second',
  'set.video.fps.desc': 'Above 12 frames you rarely notice a difference, but traffic grows.',
  'set.video.calitate': 'Image quality',
  'set.video.calitate.desc': 'The JPEG compression done by the robot.',
  'set.video.nota': 'Resolution and quality are requested from the robot. A robot running the old server version ignores them and sends the image as before — nothing breaks.',

  'set.date.titlu': 'Data',
  'set.date.dosar': 'Where your data is stored',
  'set.date.deschide': 'Open folder',
  'set.date.config': 'Configuration',
  'set.date.config.desc': 'The export contains only the settings, no keys and no passwords. You can send it to a colleague.',
  'set.date.export': 'Export settings',
  'set.date.import': 'Import settings',
  'set.date.fise': 'Screening records',
  'set.date.fise.desc': 'These are data about real people. Nothing leaves automatically — you download it yourself, when you want to.',
  'set.date.fise.export': 'Export records',
  'set.date.fise.sterge': 'Delete all records',
  'set.date.log': 'Log',
  'set.date.nivel': 'Detail level',
  'set.date.nivel.desc': 'DEBUG writes a lot and is only useful while chasing a problem.',
  'set.date.telemetrie': 'Telemetry interval',
  'set.date.telemetrie.desc': 'How often the sensors are read. Too often loads the robot for nothing.',
  'set.date.vezi_log': 'View log',
  'set.date.goleste_log': 'Clear log',
  'set.date.goleste_istoric': 'Clear IP history',

  'set.reset.titlu': 'Reset to defaults',
  'set.reset.desc': 'Restores every setting to its initial state and deletes the Gemini key, the developer mode password and the SSH password.',
  'set.reset.buton': 'Reset everything',
  'set.reset.conf.titlu': 'Reset everything?',
  'set.reset.conf.p1': 'This cannot be undone from the application. The following will be deleted:',
  'set.reset.conf.l1': 'the Gemini key',
  'set.reset.conf.l1b': '— you will have to enter a new one, otherwise the robot can no longer answer in conversation',
  'set.reset.conf.l2': 'the developer mode password (the mode gets disabled)',
  'set.reset.conf.l3': "the robot's SSH password",
  'set.reset.conf.l4': 'every other setting: theme, language, ports, default behavior',
  'set.reset.conf.p2': 'Screening records are NOT deleted. The Gemini key on the robot is left untouched too — the robot keeps answering with it until you change it.',
  'set.reset.conf.p3': 'The old configuration is saved next to it, as "config.json.inainte-de-reset".',
  'set.reset.conf.scrie': 'Type <strong>RESETEAZA</strong> to confirm:',
  'set.reset.conf.buton': 'Reset everything',
  'set.anuleaza': 'Cancel',

  'set.despre.titlu': 'About',
  'set.despre.nota': 'The application does not need the NAOqi SDK on the computer. Every command goes over the network to the server running on the robot.',
};

let limba = 'ro';

/** Textul potrivit pentru limba curenta. Se foloseste in cod, nu in markup. */
function T(ro, en) {
  return (limba === 'en' && en) ? en : ro;
}

function aplicaUnui(el, atribut, cheie, esteHtml) {
  const memorie = 'i18nOrig' + atribut;
  if (el.dataset[memorie] === undefined) {
    // Prima trecere: retinem romana asa cum e scrisa in pagina.
    el.dataset[memorie] = atribut === 'text'
      ? (esteHtml ? el.innerHTML : el.textContent)
      : (el.getAttribute(atribut) || '');
  }
  const tradus = (limba === 'en') ? EN[cheie] : el.dataset[memorie];
  // Fara traducere in engleza ramane textul romanesc, nu numele cheii.
  const valoare = (tradus === undefined) ? el.dataset[memorie] : tradus;

  if (atribut === 'text') {
    if (esteHtml) el.innerHTML = valoare; else el.textContent = valoare;
  } else {
    el.setAttribute(atribut, valoare);
  }
}

/** Traduce tot ce e marcat cu data-i18n in `radacina` (implicit toata pagina). */
function aplica(radacina) {
  const zona = radacina || document;
  zona.querySelectorAll('[data-i18n]').forEach(el => {
    const cheie = el.getAttribute('data-i18n');
    // Elementele cu marcaj interior (<strong>) se pun cu innerHTML.
    aplicaUnui(el, 'text', cheie, el.children.length > 0 || /[<>]/.test(EN[cheie] || ''));
  });
  zona.querySelectorAll('[data-i18n-ph]').forEach(el => {
    aplicaUnui(el, 'placeholder', el.getAttribute('data-i18n-ph'), false);
  });
  zona.querySelectorAll('[data-i18n-titlu]').forEach(el => {
    aplicaUnui(el, 'title', el.getAttribute('data-i18n-titlu'), false);
  });
}

/** Schimba limba si retraduce pagina.
 *
 * Iese devreme daca limba e deja cea ceruta. Fara verificarea asta, un
 * ascultator al evenimentului care reincarca setarile ar chema din nou
 * functia, la nesfarsit: pagina s-ar retraduce continuu, iar campurile in
 * care scrie cineva s-ar goli la fiecare tura.
 */
function seteazaLimba(noua) {
  const ceruta = (noua === 'en') ? 'en' : 'ro';
  if (ceruta === limba && document.documentElement.getAttribute('lang') === limba) {
    return;
  }
  limba = ceruta;
  document.documentElement.setAttribute('lang', limba);
  aplica();
  // Partile construite din cod se redeseneaza la acest eveniment.
  document.dispatchEvent(new CustomEvent('limba-schimbata', { detail: limba }));
}

function limbaCurenta() { return limba; }

window.T = T;
window.i18n = { aplica, seteazaLimba, limbaCurenta };

})();
