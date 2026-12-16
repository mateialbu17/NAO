# NAO Commander

Aplicație pentru controlul robotului NAO: un dashboard web pe care îl deschizi în browser și un server care rulează pe robot. Robotul poate purta o conversație (microfon + difuzor, prin Google Speech și Gemini) și poate face o evaluare scurtă pentru autism.

## Actualizarea la o versiune nouă

Rulezi același `1_instaleaza` (`.bat` pe Windows, `.command` pe macOS). Installerul caută singur o instalare
existentă — după ce scrie configurarea, după scurtătura de pe desktop, apoi
prin locurile obișnuite — și, dacă o găsește, trece în **mod actualizare**:

- îți arată unde e instalată și de la ce versiune la ce versiune trece
- înlocuiește doar programul
- **nu îți cere nimic** din ce ai completat deja
- la final îți propune să actualizezi și serverul de pe robot (scrii doar IP-ul; poți sări)

Rămân neatinse: cheia Gemini, credențialele Google, parola modului
dezvoltator, parola SSH, toate setările și fișele de evaluare.

Dacă vrei totuși o instalare curată în alt loc, ai un buton pentru asta chiar
pe primul ecran.

> Înainte, o reinstalare peste una existentă ștergea parola modului
> dezvoltator dacă săreai peste pasul respectiv. Acum, la actualizare, pasul
> nici nu apare, deci nu se mai poate întâmpla.

Închide aplicația înainte de a actualiza, și pornește-o din nou după.

## Oprirea aplicației

Pornită din scurtătură, aplicația se închide singură când închizi ultima filă din browser (inclusiv fereastra 3D): după circa 10 secunde, robotul e lăsat în siguranță (oprește mersul, remote mode și conversația, ca la Deconectare) și procesul se oprește. Un refresh nu o oprește. Dacă în acel moment se procesează o sesiune sau robotul execută o acțiune, așteaptă să se termine. Dacă browserul se închide brusc, fără să anunțe, aplicația se oprește după 3 minute fără semnal. Pornită manual cu `python app.py`, rămâne pornită ca înainte.

## Setări

Apeși **⚙️ Setări**, fie din bara laterală, fie din butonul din colțul
ecranului de conectare. Butonul de pe ecranul de conectare există special
pentru situația în care nu poți intra în aplicație — de exemplu n-ai pus
cheia la instalare, sau robotul nu răspunde.

Ce se poate schimba de acolo:

| Secțiune | Ce conține |
|---|---|
| Aspect | temă închisă / deschisă / după sistem, limba interfeței (RO/EN), densitate |
| Chei și acces | cheia Gemini (cu verificare la Google), fișierul de credențiale Google, parola modului dezvoltator |
| Robot și rețea | IP implicit, conectare automată, user și parolă SSH, porturi, acces din rețea |
| Comportamente | viteză, volum, limba conversației, sensibilitate microfon, prag de oprire la obstacol, urmărire facială |
| Cameră video | rezoluție, cadre pe secundă, calitatea imaginii |
| Date | dosarul de date, export/import setări, export și ștergere fișe, jurnal, **revenire la valorile prestabilite** |
| Despre | versiunea aplicației, mod portabil sau instalat, ce chei sunt puse |

Totul se salvează singur, în `config.json`, în dosarul tău de date.

### Cheia Gemini există în două locuri

Asta încurcă des. Sunt două copii separate ale cheii:

- **pe calculator**, în `config.json` — o folosește modul dezvoltator (chat scris cu Gemini)
- **pe robot**, scrisă în `naofinal2.py` — o folosește conversația reală, prin voce

Când schimbi cheia din Setări, se schimbă doar cea de pe calculator. Aplicația
îți spune asta și îți dă un buton **„Trimite cheia pe robot"**, care se
conectează prin SSH, înlocuiește linia din `naofinal2.py` și repornește
serverul. Nu retrimite tot scriptul, deci durează câteva secunde.

### Revenirea la valorile prestabilite

Butonul din **Setări → Date** readuce totul la starea inițială. Cere să scrii
`RESETEAZA` ca să confirmi, pentru că **șterge și cheia Gemini**, parola
modului dezvoltator și parola SSH. Fișele de evaluare nu se ating, iar
configurarea veche se păstrează alături, ca `config.json.inainte-de-reset`.

## Ce e diferit față de varianta veche

Înainte, dashboard-ul avea nevoie de **SDK-ul NAOqi instalat pe calculator**. Acela e un pachet de fișiere binare care merge doar cu Python 2.7 și doar dacă potrivești exact versiunea și arhitectura. De-aia mutarea pe alt calculator era un chin.

Acum calculatorul nu mai atinge deloc NAOqi. Toate comenzile pleacă prin rețea către robot, iar robotul le execută — el are NAOqi instalat din fabrică. Pe calculator rămâne Python 3 obișnuit și trei pachete din pip.

| | Înainte | Acum |
|---|---|---|
| Pe calculator | Python 2.7 + SDK NAOqi copiat manual | Python 3 + `pip install` |
| Pe robot | `naofinal2.py` | `naofinal2.py` (trimis automat prin SSH) |

## Instalare pe un robot nou

Pe robot faci manual un singur lucru. Restul îl face installerul.

### Ce pregătește fiecare utilizator

Cheile sunt **ale fiecărui utilizator**: le introduce el în wizard (sau mai târziu din Setări → Chei și acces). Pachetul de instalare nu conține nicio cheie.

- **Python 3.8+** pe calculator (pe Windows bifează „Add python.exe to PATH”)
- **cheia lui Gemini API**, gratuită: https://aistudio.google.com/apikey
- **fișierul lui `.json` de service account Google**, din proiectul în care sunt activate *Cloud Speech-to-Text API* și *Cloud Text-to-Speech API*. În Google Cloud Console: IAM → Service accounts → contul → ⋮ → Manage keys → Add key → Create new key → JSON. O cheie descărcată nu se mai poate descărca a doua oară; dacă e pierdută, se face una nouă.
- **robotul** pornit, în aceeași rețea cu calculatorul, cu IP-ul (butonul de pe piept) și parola (implicit `nao`)

### Pasul 1 — pe robot: Python 3 (manual, o dată)

Deschide IP-ul robotului în browser → **Store** → la **Python 3 for NAO** apasă **+**. Așteaptă până butonul devine gri (instalat).

### Pasul 2 — pe calculator: installerul

Windows: `1_instaleaza.bat`. macOS: `1_instaleaza.command` (dacă nu se deschide, citește `CITESTE-INTAI.txt`). Wizardul:

1. instalează pachetele de pe calculator (Flask, Pillow, paramiko)
2. cere **cheia Gemini** („Verifică cheia” o testează la Google)
3. cere **fișierul JSON Google** („Alege...”; verifică dacă e o cheie de service account și arată contul)
4. modul dezvoltator (opțional)
5. locul instalării
6. **robotul**: IP, parolă, **Configurează**. În 3–5 minute:
   - găsește Python 3 de pe robot (`runpy3.sh` din *Python 3 for NAO*)
   - instalează pachetele Python de pe robot, în ordinea care merge pe NAO (vezi mai jos)
   - trimite serverul, jurnalul de evenimente, cheia Google și fișierele audio
   - completează cheile, pornește serverul și pornirea automată la boot
   - verifică puntea NAOqi

Robotul se poate configura și mai târziu, cu `3_trimite_pe_robot`, care face exact aceiași pași cu cheile salvate. Parola robotului nu se salvează (doar dacă o pui tu în Setări → Robot și rețea); se încearcă `nao`, iar dacă e alta se cere.

| Mesaj la final | Ce faci |
|---|---|
| Robotul este configurat | gata |
| Robotul merge, dar au rămas probleme | citește ultimele linii |
| Serverul rulează, dar pachetele Google nu s-au instalat | robotul nu are internet; conectează-l și apasă din nou |
| Pe robot lipsește Python 3 | pasul 1 nu e făcut sau nu s-a terminat |
| Parola respinsă / Nu m-am putut conecta | parolă greșită / IP greșit, altă rețea, robot încă pornind |

### Verificarea

`4_verifica_robot` arată dacă serverul rulează, dacă cheile sunt pe robot, starea conversației, erorile **de la ultima pornire a serverului** (cele mai vechi sunt ascunse, cu numărul lor) și dacă pornirea la boot e activă.

### De ce pachetele de pe robot se instalează într-o anumită ordine

NAO v6 rulează Python 3.9 pe 32 de biți, fără compilator, deci `pip` poate instala doar pachete precompilate. `google-auth` mai nou de 2.45 cere `cryptography`, care nu are variantă precompilată pentru robot. De aceea:

```
runpy3.sh -m pip install --user --only-binary=:all: google-auth==2.45.0
runpy3.sh -m pip install --user --only-binary=:all: requests google-cloud-speech google-cloud-texttospeech
```

Avertismentele `FutureWarning` despre Python 3.9 sunt normale. Robotul are nevoie de internet la acest pas.

## Fișierele audio

Comportamentele (chitară, saxofon, dans etc.) redau muzică de pe robot. Fișierele vin în pachetul de instalare (`app/robot/audio/`) și se trimit singure pe fiecare robot — doar cele care lipsesc sau diferă. Dacă vreunul lipsește din pachet, deploy-ul spune care.

## Comenzi utile

```
python deploy_robot.py --status        ce face serverul de pe robot (= 4_verifica_robot)
python deploy_robot.py --stop          opreste serverul si pornirea la boot
python deploy_robot.py --no-autostart  porneste doar acum, fara serviciu
python deploy_robot.py --ia-cheia      copiaza cheia Gemini de pe robot in config.json
```

### Varianta manuală (doar pentru depanare)

```
scp robot/naofinal2.py robot/session_logger.py google_key.json nao@IP_ROBOT:/home/nao/
ssh nao@IP_ROBOT
RUNPY=$(ls ~/.local/share/PackageManager/apps/*/bin/runpy3.sh | head -1)
$RUNPY -m pip install --user --only-binary=:all: google-auth==2.45.0
$RUNPY -m pip install --user --only-binary=:all: requests google-cloud-speech google-cloud-texttospeech
$RUNPY naofinal2.py
```

Cheile trebuie completate manual în `naofinal2.py`, iar varianta manuală nu supraviețuiește repornirii.

## Modul dezvoltator — lucru fără robot

Pornește aplicația din scurtătură și scrie **`admin`** în căsuța de IP, în loc de adresa robotului (modul trebuie activat cu parolă la instalare sau din Setări). Intri cu un robot simulat.

- **Toate butoanele și comportamentele** merg; nimic nu dă eroare că lipsește robotul.
- **Randare 3D** (butonul din fila Comunicare sau din panoul camerei). Modelul folosește dimensiunile și axele oficiale NAO v6 și toate cele 26 de articulații. Robotul stă pe sol după centrul de masă: se înclină, se așază pe șezut, cade pe spate dacă îi ceri `LyingBack`, iar când merge talpa de sprijin rămâne pe loc, deci chiar înaintează. Desenarea folosește Three.js, inclus în `static/vendor`, așa că merge și fără internet.
- **Camera**: robotul simulat nu are cameră; din panoul camerei poți folosi camera laptopului.
- **Chat cu Gemini** și **evaluarea autism**, scrise în loc de vorbite (au nevoie de cheia Gemini).
- **Sistem**: resurse, servicii, comportamente, jurnal — cu date simulate.
- **Sesiuni** (detecția contactului vizual): în fila Evaluare Autism, cu **📹 Înregistrează** bifat, camera laptopului filmează evaluarea simulată. Evenimentele (întrebare, răspuns) se notează pe același ceas cu video-ul; la final video-ul se analizează în fundal și apare în fila **Sesiuni**: procent de contact vizual pe toată sesiunea, pe întrebări și pe răspunsuri, cronologie, export CSV. Poți și importa un video filmat cu telefonul sau cu robotul, cu jurnalul robotului (`session_..._events.json`); T0 se găsește din bipul de sincronizare dacă există `ffmpeg`, altfel îl scrii tu.

**Motorul de analiză e provizoriu**: OpenCV 4 (detectoarele Haar) — fața orientată spre cameră = contact, fața din profil = întoarsă. Se instalează din fila Sesiuni, cu un buton (~40 MB, doar în modul dezvoltator). OpenCV 5 nu mai are detectoarele Haar, de aceea se cere versiunea 4. În etapa următoare motorul se înlocuiește cu MediaPipe (orientarea capului), fără să se schimbe restul.

**Ce se păstrează:** doar evaluările complete pe care le salvezi cu **Salvează în Fișa Profilului**. Pauza evaluării pune pe pauză și filmarea (timpii evenimentelor țin cont de pauză). O evaluare oprită cu **Oprește** nu păstrează nimic din video. O evaluare terminată, dar nesalvată, apare în Sesiuni ca „nesalvată” și se șterge la următoarea evaluare sau la următoarea pornire a aplicației.

**Rezultatul final** ține cont de contactul vizual: Gemini primește răspunsurile și măsurătorile din video; contactul vizual devine itemul 11 (0–3, praguri provizorii în `analiza.py`, `PRAGURI_CONTACT`), iar scorul devine din 33. În fila Sesiuni, o sesiune salvată are evaluarea alături, statistici (conversație, priviri, contact pe întrebări), trei vederi (mesaje + contact, doar mesajele, doar jurnalul privirii) și butonul **Reanalizează evaluarea**, care trimite din nou răspunsurile și contactul procesat acum la Gemini și actualizează și fișa profilului.

**Fazele fiecărei întrebări:** robotul întreabă (`qN_ask`) → gândire (`qN_think`, de la finalul întrebării până începe răspunsul) → răspuns (`qN_answer`) → așteaptă robotul (`qN_after`, până robotul vorbește din nou). Pe robot, începutul și sfârșitul vocii vin din VAD-ul care ascultă răspunsul (`naofinal2.py`, `VAD_VOCE`); în modul dezvoltator răspunsul e scris, deci durata lui e estimată din lungimea textului, ca vorbirea robotului simulat. Fila Sesiuni arată timpii de gândire, durata pe întrebări și contactul vizual pe fiecare fază; Gemini primește și timpul de gândire.

**Contactul ochilor (de la versiunea 1.4).** Pe lângă orientarea feței, analiza măsoară unde privesc ochii (`ochi.py`): fața găsită trece prin rețeaua MediaPipe Face Mesh (468 de puncte: colțurile ochilor, pleoapele, orientarea capului), iar fiecare ochi prin rețeaua MediaPipe Iris (centrul irisului). Poziția irisului între colțurile ochiului se compară cu poziția în care ar fi dacă ochii ar privi exact spre cameră, ținând cont de cât e întors capul. Abaterea, în procente din lățimea ochiului: până la 10% = ochii spre robot (verde), până la 20% = aproape (galben), peste = în altă parte (roșu); un ochi închis (clipit) sau prea mic în imagine nu se măsoară. Verdictul e netezit pe 3 cadre analizate (0,6 s). Rețelele rulează prin OpenCV (`cv2.dnn`), fără pachetul mediapipe; modelele sunt în `modele/` (licență Apache 2.0). **Contactul vizual = 50% față + 50% ochi**; dacă ochii s-au putut măsura în mai puțin de 30% din cadrele cu fața spre cameră, contactul rămâne cel al feței. În pagina Sesiuni ochii sunt încercuiți pe video cu verde, galben sau roșu, iar cronologia are un rând separat pentru ochi. Sesiunile procesate înainte de 1.4 se pot reprocesa ca să primească și ochii.

**Rezultatul algoritmului peste video:** când redai o sesiune procesată, în colțul imaginii apare verdictul cadrului analizat care se vede acum — verde *contact vizual* (fața spre cameră), portocaliu *contact parțial* (fața din profil), roșu *fără contact* (nicio față) — plus chenarul feței găsite. Se poate ascunde din bifa de sub video. Sesiunile procesate înainte de versiunea 1.2.6 au doar verdictul; **Reprocesează** adaugă și chenarul.

**Screening cu robotul real (camera robotului).** Cu **📹 Înregistrează** bifat, robotul doar filmează: camera de sus (din frunte, 640×480, 15 cadre/s, `ALVideoRecorder`), plus sunetul ascultat în timpul răspunsurilor, toate pe ceasul robotului (`robot/screening_media.py`), fără niciun semnal de sincronizare: nici bip, nici gest. La final, dashboard-ul descarcă video-ul, sunetul și jurnalul (rutele `/sesiune/<id>/...` ale serverului de pe robot), le șterge de pe robot, aliniază cadrele cu evenimentele (cadrele se împart uniform între pornirea și oprirea camerei, pauzele se scot), scrie un WebM redabil (`conversie.py`, cu sunetul dacă există ffmpeg), analizează contactul vizual pe calculator și reface analiza Gemini cu el; rezultatul înlocuiește analiza făcută de robot. Un screening oprit nu păstrează nimic, nici pe robot, nici pe calculator. Pe tot screeningul robotul se uită la fața copilului (`ALTracker`, doar capul); dacă o pierde mai mult de 1,5 s, își întoarce încet capul spre vocea auzită (`ALSoundLocalization`) și caută fața în jurul ei, iar fără voce o caută lent în fața lui. Momentele în care pierde și regăsește fața se notează în jurnal (`fata_pierduta`, `fata_gasita`). Necesită serverul nou pe robot („Trimite pe robot”).

Înregistrările stau doar pe calculatorul tău, în dosarul de date (`sesiuni/`). Din fila Sesiuni le poți șterge una câte una sau pe cele mai vechi de 30 de zile.

Modul dezvoltator nu afectează funcționarea cu robotul real — sunt căi separate în cod.

## Cum e împărțit codul

- `app.py` — dashboard-ul Flask care rulează pe calculator
- `nao_bridge.py` — traduce apelurile NAOqi în cereri HTTP către robot; `ALProxy` de aici se comportă la fel ca cel din SDK
- `robot/naofinal2.py` — serverul de pe robot: voce, Gemini, evaluare autism, plus puntea NAOqi
- `deploy_robot.py` — configurează robotul: pachete Python, server, chei, audio, pornire la boot; `--status` e verificarea
- `robot_pasi.py` — pașii de wizard pentru cheia Google și configurarea robotului
- `robot/session_logger.py` — jurnalul de evenimente al evaluării (modulul de contact vizual)
- `robot/audio/` — fișierele audio trimise pe fiecare robot
- `sesiuni.py` — sesiunile înregistrate: stocare, jurnal de evenimente, import, export, procesare în fundal
- `analiza.py` — analiza video: fața (OpenCV Haar), ochii (prin `ochi.py`) și procentele de contact vizual
- `ochi.py` — contactul ochilor: MediaPipe Face Mesh + Iris prin OpenCV; modelele în `modele/`
- `sync_detect.py` — găsește bipul de sincronizare al robotului în audio-ul unui video importat
- `static/sistem.js`, `static/sesiuni.js` — filele Sistem și Sesiuni
- `static/nao3d.js` — cinematica NAO și sprijinul pe sol (fără desenare, se poate testa separat)
- `static/vendor/three-nao.min.js` — Three.js (licență MIT), doar părțile folosite de randare
- `static/prezenta.js` — semnalul „fila e deschisă” pentru oprirea automată
- `porneste.py` — pornirea din scurtătură (activează oprirea automată); alege alt port dacă 5000 e ocupat de alt program (pe macOS, AirPlay)
- `nao_simulator.py` — robotul simulat pentru modul admin (aceeași interfață ca `nao_bridge`)
- `gemini_client.py` — vorbirea cu Gemini de pe calculator, în modul admin
- `setari.py` — citirea, validarea și scrierea setărilor în `config.json`
- `rute_setari.py` — rutele HTTP ale panoului de setări
- `templates/`, `static/` — interfața web; `templates/admin_robot.html` conține randarea 3D
- `static/i18n.js` — traducerea interfeței în engleză; româna e cea din markup
- `static/setari.js`, `templates/setari_panou.html` — panoul de setări

Randarea 3D e scrisă de la zero, fără biblioteci externe. Așa folderul rămâne autonom și merge și fără internet.

Robotul ascultă pe portul `8085`, dashboard-ul pe `5000` (sau următorul liber, dacă 5000 e luat de alt program). Ambele se pot
schimba din Setări → Robot și rețea.

Dashboard-ul ascultă **doar pe calculatorul tău**. Dacă vrei să-l deschizi de
pe alt dispozitiv din aceeași rețea, activezi „Acces din rețea" în setări —
dar ține minte că oricine ajunge la adresă poate comanda robotul, fără parolă.

## Probleme frecvente

**„Serverul de pe robot nu răspunde"**
Serverul nu rulează pe robot sau IP-ul e greșit. Rulează din nou `3_trimite_pe_robot`. Verifică și că robotul și calculatorul sunt pe aceeași rețea.

**Robotul spune mereu „nu am înțeles"**
De obicei cheia Gemini de **pe robot** lipsește sau e greșită. Deschide
Setări → Chei și acces, pune cheia și apasă „Trimite cheia pe robot". Ca să
vezi eroarea exactă:

```
ssh nao@IP_ROBOT
cat /home/nao/naofinal2.log
```

**Imaginea de la cameră nu apare**
Camera merge doar după conectare. Dacă robotul nu are Pillow instalat, trimite imaginea necomprimată și calculatorul o comprimă — merge, dar consumă mai multă rețea.

**Robotul vorbește singur peste tine**
E comportamentul lui nativ (Autonomous Life). Codul îl oprește când pornești conversația; dacă reapare, redeploy.

**„Nu am găsit Python 3" sau `pip` zice că nu găsește Flask 3.0**

Ai pe calculator vechiul Python 2.7 rămas de la SDK-ul NAOqi, iar comanda `python` duce la el. Instalează Python 3 de pe python.org și **bifează „Add python.exe to PATH"** la instalare. Nu șterge Python 2 — scripturile `.bat` caută singure versiunea 3 și nu se încurcă între ele.

**`pip install` dă eroare la paramiko**
`paramiko` e necesar pentru configurarea robotului. Dacă nu se instalează, configurează robotul manual (vezi „Varianta manuală”).

**`No module named 'google'` în log**
Pachetele Python de pe robot lipsesc. Rulează din nou `3_trimite_pe_robot` — le instalează. Dacă eșuează, robotul nu are internet.

**„Nu am găsit robotul” după un update NAOqi**
Update-ul resetează rețeaua și tot ce era în `/home/nao` (inclusiv Python 3). Reconectează robotul la Wi-Fi, refă pasul 1, apoi `3_trimite_pe_robot`. Ca IP-ul să nu se schimbe, rezervă-l în router după adresa MAC a robotului.

**macOS: „Access to 127.0.0.1 was denied”**
Portul 5000 e ocupat de AirPlay Receiver. Aplicația trece singură pe alt port; pornește-o din scurtătură, nu deschide manual adresa cu 5000.

## Notă despre fișiere

- `autism_profiles.json` pornește gol (`[]`) și se completează pe măsură ce faci evaluări
- Cheile API **nu** sunt în cod și nu sunt în repository — le pui din Setări, iar ele ajung în `config.json`, care e în `.gitignore`
- La resetarea setărilor, versiunea veche a configurării rămâne ca `config.json.inainte-de-reset`
- `robot/audio/` poate conține muzică cu drepturi de autor: nu-l publica pe git
