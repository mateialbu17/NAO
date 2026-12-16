"""Vorbire cu Gemini direct de pe calculator, pentru modul admin.

Foloseste exact aceeasi persona si aceleasi modele ca serverul de pe robot,
ca raspunsurile sa fie identice cu ce ar spune robotul. Diferenta e ca aici
scrii mesajul in loc sa il rostesti.

Cheia se ia din config.json. Daca lipseste, functiile intorc un mesaj clar
in loc sa arunce exceptii.
"""

import json
import os
import urllib.error
import urllib.request

import cai

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = cai.fisier("config.json")

MODELE = ["gemini-2.5-flash", "gemini-flash-latest", "gemini-2.5-flash-lite"]

PERSONA_RO = (
    "Esti NAO, un robot umanoid creat de SoftBank Robotics, aflat la Universitatea "
    "de Vest din Timisoara. Nu esti un AI sau model Google - folosesti AI doar ca "
    "mijloc de comunicare. Esti curios, empatic, uneori glumet. Raspunde SCURT "
    "(1-2 propozitii maxim). Doar in romana. Daca nu intelegi, spune natural. "
    "Nu inventa informatii. Mesajul utilizatorului: "
)
PERSONA_EN = (
    "You are NAO, a humanoid robot by SoftBank Robotics, at a university lab. "
    "You are NOT an AI model or created by Google - you use AI only to communicate. "
    "You are curious, empathic, sometimes funny. Answer BRIEFLY (1-2 sentences max). "
    "Only in English. If you don't understand, say so naturally. Don't invent facts. "
    "User message: "
)

CONTEXT_RO = (
    "Comportament suplimentar: Daca observi ca vorbesti cu un copil, foloseste cuvinte "
    "simple. Daca sunt mai multe persoane, adreseaza-te grupului cu 'voi'. Daca "
    "utilizatorul vrea detalii, intreaba-l daca vrea varianta scurta sau detaliata."
)
CONTEXT_EN = (
    "Additional behavior: If talking to a child, use simple words. If multiple people, "
    "address the group with 'you all'. If user wants details, ask if they want short or "
    "detailed version."
)

PROMPT_ANALIZA_AUTISM = (
    "Esti un sistem de analiza conversationala pentru NAO. SCOP: Transforma raspunsurile "
    "verbale ale unui copil in scoruri. IMPORTANT: Fara diagnostic. INPUT: Vei primi 10 "
    "raspunsuri. PAS 1 - Atribuie scor: 0=fara semne, 1=usor, 2=moderat, 3=puternic. "
    "PAS 2 - scor_total = suma. procent=(scor_total/30)*100. PAS 3 - Nivel: 0-7=scazut, "
    "8-15=usor, 16-22=moderat, 23-30=ridicat. OUTPUT OBLIGATORIU JSON EXACT: "
    '{"scor_total": 0, "procent": 0, "nivel": "scazut", "scoruri_pe_intrebari": '
    '[0,0,0,0,0,0,0,0,0,0], "observatii": ["..."], "mesaj_final": "..."} '
    "Raspunsurile sunt: "
)

INTREBARI_AUTISM = [
    "Iti place sa petreci timp cu alte persoane?",
    "Te deranjeaza cand se schimba rutina ta zilnica?",
    "Iti este greu sa intelegi ce simt alte persoane?",
    "Ai interese sau hobby-uri despre care vorbesti mult?",
    "Te deranjeaza locurile zgomotoase sau aglomerate?",
    "Iti este greu sa porti o conversatie mai lunga?",
    "Repeti uneori aceleasi miscari sau obiceiuri?",
    "Eviti sa te uiti in ochii oamenilor cand vorbesti?",
    "Iti place sa faci lucrurile mereu in acelasi mod?",
    "Te simti diferit de ceilalti in situatii sociale?",
]

INTRO_AUTISM = ("Buna! Vreau sa stam un pic de vorba. Nu e niciun test, nu exista "
                "raspunsuri gresite. Doar vreau sa te cunosc mai bine. Esti gata sa incepem?")

INCURAJARI = [
    "Bine, multumesc!", "Am inteles, multumesc.", "Super, mergem mai departe.",
    "Bine, am notat asta.", "Multumesc pentru raspuns!", "Foarte bine, continuam.",
    "Perfect, multumesc.", "Am notat, mergem mai departe.",
    "Bine, multumesc ca mi-ai spus.", "Super! Urmatoarea.",
]


def citeste_cheia():
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return (json.load(f).get("gemini_api_key") or "").strip()
    except Exception:
        return ""


def cheie_disponibila():
    return bool(citeste_cheia())


def _apel(payload, timeout=20):
    """Incearca modelele pe rand. Returneaza (text, model) sau (None, motiv)."""
    cheie = citeste_cheia()
    if not cheie:
        return None, ("Cheia Gemini lipseste din config.json. Pune-o acolo "
                      "(sau ia-o de pe robot cu: python deploy_robot.py --ia-cheia).")

    corp = json.dumps(payload).encode("utf-8")
    ultima = "niciun model nu a raspuns"
    for model in MODELE:
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               + model + ":generateContent?key=" + cheie)
        req = urllib.request.Request(
            url, data=corp, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                date = json.loads(resp.read().decode("utf-8"))
            return date["candidates"][0]["content"]["parts"][0]["text"], model
        except urllib.error.HTTPError as e:
            detaliu = ""
            try:
                detaliu = e.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            ultima = "%s -> HTTP %s %s" % (model, e.code, detaliu)
        except Exception as e:
            ultima = "%s -> %s" % (model, e)
    return None, ultima


def raspunde(mesaj, istoric=None, limba="RO"):
    """Un tur de conversatie. istoric = lista de {"role","parts"} ca la robot.

    Returneaza (raspuns, model_folosit, eroare).
    """
    istoric = list(istoric or [])
    if not istoric:
        istoric.append({"role": "user", "parts": [
            {"text": CONTEXT_EN if limba == "EN" else CONTEXT_RO}]})
        istoric.append({"role": "model", "parts": [{"text": "Inteleg."}]})

    istoric.append({"role": "user", "parts": [{"text": mesaj}]})
    if len(istoric) > 22:
        istoric = istoric[-22:]

    payload = {
        "systemInstruction": {"parts": [
            {"text": PERSONA_EN if limba == "EN" else PERSONA_RO}]},
        "contents": istoric,
    }
    text, info = _apel(payload, timeout=20)
    if text is None:
        implicit = "I didn't understand." if limba == "EN" else "Nu am inteles."
        return implicit, None, info

    raspuns = text.replace("*", "").strip()
    istoric.append({"role": "model", "parts": [{"text": raspuns}]})
    return raspuns, info, None


NIVELURI_30 = [(23, "ridicat"), (16, "moderat"), (8, "usor"), (0, "scazut")]
NIVELURI_33 = [(26, "ridicat"), (18, "moderat"), (9, "usor"), (0, "scazut")]


def _text_contact(contact):
    """Masurarea contactului vizual, ca text pentru prompt."""
    def p(v):
        return "nemasurat" if v is None else "%s%%" % v
    cu_ochi = contact.get("contact_ochi") is not None
    linii = [
        "\n\nMASURAREA CONTACTULUI VIZUAL (automata, din inregistrarea video a sesiunii; "
        + ("contactul = 50% fata orientata spre camera robotului + 50% ochii (irisurile) indreptati spre robot"
           if cu_ochi else "aproximare: fata copilului orientata spre camera robotului")
        + "; nu este o masurare clinica a privirii):",
        "- contact vizual pe toata sesiunea: %s; fata intoarsa: %s; fata nu se vede: %s"
        % (p(contact.get("contact")), p(contact.get("intoarsa")), p(contact.get("lipsa"))),
        "- contact cand robotul vorbeste: %s; cat se gandeste (dupa intrebare, inainte sa raspunda): %s; "
        "cand copilul raspunde: %s"
        % (p(contact.get("intrebari")), p(contact.get("gandire")), p(contact.get("raspunsuri"))),
    ]
    if cu_ochi:
        linii.insert(2, "- din care: fata spre camera %s din timp, ochii spre robot %s"
                     % (p(contact.get("contact_fata")), p(contact.get("contact_ochi"))))
    met = contact.get("metrici")
    if met:
        def s(v):
            return "nemasurat" if v is None else "%s s" % v
        inat, ep, lat = met.get("inatentie") or {}, met.get("contact_episoade") or {}, met.get("latenta") or {}
        linii[1] = ("- contact vizual PONDERAT pe faze (robotul vorbeste x1, copilul raspunde x0.5, gandirea si "
                    "asteptarea nu se puncteaza): %s; brut pe toata sesiunea: %s; fata intoarsa: %s; fata nu se vede: %s"
                    % (p(contact.get("contact")), p(contact.get("contact_brut")),
                       p(contact.get("intoarsa")), p(contact.get("lipsa"))))
        linii += [
            "- context clinic (repere TSA / ADOS-2): la tipic, contactul e ridicat cand robotul vorbeste (~70-75%), "
            "moderat cand copilul raspunde (~40-50%, cu reveniri spre interlocutor) si scazut cand se gandeste "
            "(privirea se muta in 70-85% din timp, normal, NU e un semn).",
            "- modulatia contextuala delta_mod = contact cand asculta - contact cand se gandeste: %s "
            "(pozitiv = modulatie naturala; aproape de 0 sau negativ = evitare generalizata sau privire rigida)"
            % ("nemasurat" if met.get("delta_mod") is None else "%+.1f puncte" % met["delta_mod"]),
            "- inatentie sustinuta (cand robotul vorbeste si cand raspunde): %s episoade fara contact de cel putin "
            "3 s, in total %s, adica %s din timpul activ"
            % (inat.get("episoade", 0), s(inat.get("durata")), p(inat.get("pct"))),
            "- episoade de contact vizual: %s, adica %s pe minut, durata medie %s"
            % (ep.get("nr", 0), "nemasurat" if ep.get("pe_minut") is None else ep["pe_minut"], s(ep.get("durata_medie"))),
            "- latenta de orientare (de la inceputul intrebarii pana se uita la robot, cand nu se uita deja): "
            "medie %s; la %s intrebari se uita deja, la %s nu s-a uitat deloc cat a vorbit robotul"
            % (s(lat.get("medie")), lat.get("deja", 0), lat.get("fara_orientare", 0)),
        ]
    for q in contact.get("pe_intrebari") or []:
        gand = ""
        if q.get("timp_gandire") is not None:
            gand = ", timp de gandire %.1f s (contact %s)" % (q["timp_gandire"], p(q.get("cand_gandeste")))
        linii.append("- intrebarea %d: contact cand e intrebat %s%s, cand raspunde %s"
                     % (q["nr"], p(q.get("cand_intreaba")), gand, p(q.get("cand_raspunde"))))
    if contact.get("scor") is not None:
        linii.append(
            "ITEMUL 11 'contact vizual' are scorul deja calculat: %d (0=fara semne ... 3=puternic). "
            "Nu il schimba. scor_total = suma celor 10 scoruri + %d; procent=(scor_total/33)*100; "
            "nivel: 0-8=scazut, 9-17=usor, 18-25=moderat, 26-33=ridicat. Adauga in JSON campul "
            "\"scor_contact_vizual\": %d." % (contact["scor"], contact["scor"], contact["scor"]))
    else:
        linii.append("Masurarea nu e de incredere (%s): NU o puncta, pastreaza scorul din 10 "
                     "intrebari, dar mentioneaz-o in observatii." % (contact.get("motiv") or "date insuficiente"))
    linii.append(
        "Tine cont de masurare in observatii: include o observatie despre contactul vizual si "
        "spune daca masurarea confirma sau contrazice raspunsul copilului la intrebarea 8 "
        "(despre privitul in ochi). Pastreaza exact formatul JSON cerut.")
    return "\n".join(linii)


def _verifica_scorul(rez, contact):
    """Recalculeaza totalul, procentul si nivelul dupa regulile din prompt
    (Gemini mai greseste la adunare)."""
    scoruri = rez.get("scoruri_pe_intrebari")
    if not (isinstance(scoruri, list) and len(scoruri) == len(INTREBARI_AUTISM)):
        return rez
    try:
        scoruri = [max(0, min(3, int(round(float(x))))) for x in scoruri]
    except (TypeError, ValueError):
        return rez
    total, maxim, praguri = sum(scoruri), 30, NIVELURI_30
    if contact and contact.get("scor") is not None:
        total += contact["scor"]
        maxim, praguri = 33, NIVELURI_33
        rez["scor_contact_vizual"] = contact["scor"]
    rez["scoruri_pe_intrebari"] = scoruri
    rez["scor_total"] = total
    rez["scor_maxim"] = maxim
    rez["procent"] = round(100.0 * total / maxim)
    rez["nivel"] = next(n for prag, n in praguri if total >= prag)
    return rez


def analizeaza_autism(raspunsuri, contact=None):
    """Aceeasi analiza ca pe robot, plus (optional) contactul vizual masurat
    din video (vezi analiza.contact_pentru_evaluare). Returneaza (rezultat_dict, eroare)."""
    text = "".join("%d. %s -> %s\n" % (i + 1, q, a)
                   for i, (q, a) in enumerate(zip(INTREBARI_AUTISM, raspunsuri)))
    if contact:
        text += _text_contact(contact)
    payload = {"contents": [{"role": "user", "parts": [
        {"text": PROMPT_ANALIZA_AUTISM + text}]}]}
    brut, info = _apel(payload, timeout=40)
    if brut is None:
        return {}, info
    try:
        curat = brut.replace("```json", "").replace("```", "").strip()
        rez = _verifica_scorul(json.loads(curat), contact)
    except Exception as e:
        return {}, "raspuns JSON invalid de la Gemini: %s" % e
    if contact:
        rez["contact_vizual"] = contact
    return rez, None
