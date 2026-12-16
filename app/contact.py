# din culorile pe cadre -> netezire in timp, episoade si scor pe fazele dialogului

import re

import ochi as modul_ochi

SCOR_OCHI = {2: 1.0, 1: 0.5, 0: 0.0}
ACOPERIRE_MINIMA_OCHI = 0.3
INCHISI = -1

FAZE = ("ascultare", "gandire", "vorbire", "asteptare")
_RE_FAZA = re.compile(r"^q(\d+)_(ask|think|answer|after)$")
_TIP_FAZA = {"ask": "ascultare", "think": "gandire", "answer": "vorbire", "after": "asteptare"}


# faza dialogului dupa numele evenimentului
def faza_evenimentului(nume):
    m = _RE_FAZA.match(nume or "")
    if m:
        return _TIP_FAZA[m.group(2)]
    if nume in ("intro", "outro"):
        return "ascultare"
    return None


# gaseste secventele de valori egale
def rulari(valori):
    out = []
    for i, v in enumerate(valori):
        if out and out[-1][2] == v:
            out[-1][1] = i
        else:
            out.append([i, i, v])
    return out


# durata unei secvente de cadre, in secunde
def _durata(T, i0, i1, pas):
    return T[i1] + pas - T[i0]


# o stare noua e acceptata doar daca dureaza macar min_s
def histerezis(T, stari, min_s, pas):
    if min_s <= 0 or not stari:
        return list(stari)
    out = list(stari)
    rr = rulari(stari)
    curent, k = None, 0
    while k < len(rr):
        i0, i1, v = rr[k]
        if _durata(T, i0, i1, pas) >= min_s - 1e-6:
            curent = v
            k += 1
            continue
        j = k
        while j < len(rr) and _durata(T, rr[j][0], rr[j][1], pas) < min_s - 1e-6:
            j += 1
        b0, b1 = rr[k][0], rr[j - 1][1]
        if _durata(T, b0, b1, pas) >= min_s - 1e-6 or curent is None:
            voturi = {}
            for a, b, val in rr[k:j]:
                voturi[val] = voturi.get(val, 0) + _durata(T, a, b, pas)
            val = max(voturi, key=voturi.get)
            if curent is None and j < len(rr) and _durata(T, b0, b1, pas) < min_s - 1e-6:
                val = rr[j][2]
            curent = val
        else:
            val = curent
        for i in range(b0, b1 + 1):
            out[i] = val
        k = j
    return out


# valoarea dinaintea (sau de dupa) unei secvente
def _completeaza(valori, i0, i1, inainte=True):
    for j in range(i0 - 1, -1, -1):
        if valori[j] is not None and valori[j] != INCHISI:
            return valori[j]
    for j in range(i1 + 1, len(valori)):
        if valori[j] is not None and valori[j] != INCHISI:
            return valori[j]
    return None


# procentele de contact pe un set de cadre
def procente(stari, ochi=None):
    n = len(stari)
    if not n:
        return {"cadre": 0, "contact": None, "contact_fata": None, "contact_ochi": None,
                "intoarsa": None, "lipsa": None}
    fata = round(100.0 * stari.count(2) / n, 1)
    r = {"cadre": n, "contact": fata, "contact_fata": fata, "contact_ochi": None,
         "intoarsa": round(100.0 * stari.count(1) / n, 1),
         "lipsa": round(100.0 * stari.count(0) / n, 1)}
    if ochi is None:
        return r
    scoruri, frontale, masurate = [], 0, 0
    for sf, so in zip(stari, ochi):
        if sf == 0:
            scoruri.append(0.0)
            continue
        if sf == 1:
            scoruri.append(SCOR_OCHI.get(so, 0.0))
            continue
        frontale += 1
        if so in SCOR_OCHI:
            masurate += 1
            scoruri.append(SCOR_OCHI[so])
    r["ochi_masurati"] = round(100.0 * masurate / frontale, 1) if frontale else None
    if scoruri and (not frontale or masurate >= ACOPERIRE_MINIMA_OCHI * frontale):
        r["contact_ochi"] = round(100.0 * sum(scoruri) / len(scoruri), 1)
        r["contact"] = round(0.5 * fata + 0.5 * r["contact_ochi"], 1)
    return r


# de la culorile brute la rezultat, in 7 pasi
def scoreaza(brut, evenimente, cfg, pas, cu_ochi=True):
    co, ct = cfg["ochi"], cfg["timp"]
    n = len(brut)
    T = [b["t"] for b in brut]
    fata_b = [b["fata"] for b in brut]

    # 1. ochii bruti si pleoapele
    cu_m = [b["m"] for b in brut if b["fata"] in (1, 2) and b.get("m")]
    are_desc = any(m.get("deschidere") is not None for m in cu_m)
    if are_desc:
        des = sorted(m["deschidere"] for b, m in ((b, b.get("m")) for b in brut)
                     if b["fata"] == 2 and m and m.get("deschidere") is not None)
        if co.get("deschidere_referinta"):
            ref = co["deschidere_referinta"]
        else:
            ref = des[int(0.7 * (len(des) - 1))] if len(des) >= 10 else co["deschidere_implicita"]
        prag_cob, prag_inc = co["deschidere_coborata"] * ref, co["deschidere_inchisa"] * ref
    else:
        ear = sorted(m["ear"] for m in cu_m if m.get("ear") is not None)
        ref = ear[int(0.8 * (len(ear) - 1))] if len(ear) >= 10 else co["ear_implicit"]
        prag_cob = prag_inc = max(co["ear_absolut"], co["ear_relativ"] * ref)

    # pleoapele: deschise, coborate (galben) sau inchise (rosu)
    def pleoape(m):
        if are_desc:
            x = m.get("deschidere")
            if x is None:
                return None
            return 0 if x < prag_inc else 1 if x < prag_cob else None
        x = m.get("ear")
        return 0 if x is not None and x < prag_inc else None

    ochi_b, abateri, nivel_pleoape = [], [], []
    for b in brut:
        m = b.get("m")
        nivel_pleoape.append(None)
        if not cu_ochi:
            ochi_b.append(None); abateri.append(None)
        elif b["fata"] == 0 or (b["fata"] == 1 and not m):
            ochi_b.append(0); abateri.append(None)
        elif not m:
            ochi_b.append(None); abateri.append(None)
        else:
            pl = pleoape(m)
            if pl is not None:
                ochi_b.append(INCHISI); abateri.append(None)
                nivel_pleoape[-1] = pl
                continue
            ab, sus = modul_ochi.abatere(m, co)
            ochi_b.append(modul_ochi.stare(ab, sus, co))
            abateri.append(None if ab is None else round(ab, 3))

    # 2. clipitul si cadrele scurte nemasurabile pastreaza starea de dinainte
    ochi_c, marcaje = list(ochi_b), [""] * n
    for i0, i1, v in rulari(ochi_b):
        d = _durata(T, i0, i1, pas)
        if v == INCHISI:
            if d <= co["clipit_max_s"] + 1e-6:
                val = _completeaza(ochi_b, i0, i1)
                for i in range(i0, i1 + 1):
                    ochi_c[i], marcaje[i] = val, "b"
            else:
                for i in range(i0, i1 + 1):
                    ochi_c[i] = nivel_pleoape[i]
                    marcaje[i] = "i" if nivel_pleoape[i] == 0 else "j"
        elif v is None and cu_ochi and d <= co["pastrare_nemasurat_s"] + 1e-6:
            val = _completeaza(ochi_b, i0, i1)
            for i in range(i0, i1 + 1):
                if fata_b[i] == 2:
                    ochi_c[i] = val

    # 3. histerezis: o culoare noua trebuie sa dureze macar 0.6 s
    fata_f = histerezis(T, fata_b, ct["histerezis_s"], pas)
    ochi_f = [0 if fata_f[i] == 0 and cu_ochi else ochi_c[i] for i in range(n)]
    ochi_f = histerezis(T, ochi_f, ct["histerezis_s"], pas)
    ochi_f = [0 if fata_f[i] == 0 and cu_ochi else ochi_f[i] for i in range(n)]

    # 4. culoarea finala pe cadru
    # combina fata si ochii intr-o singura culoare
    def combina(f, o):
        if f == 0:
            return 0
        if f == 1:
            return 1 if cu_ochi and o == 2 else 0
        if not cu_ochi:
            return 2
        return {2: 2, 1: 1, 0: 0}.get(o, 1)
    contact = [combina(fata_f[i], ochi_f[i]) for i in range(n)]

    # 5. punte: pauzele sub 1.2 s intre doua verzi devin verde
    rr = rulari([c == 2 for c in contact])
    for k in range(1, len(rr) - 1):
        i0, i1, verde = rr[k]
        if not verde and _durata(T, i0, i1, pas) < ct["punte_s"] - 1e-6:
            for i in range(i0, i1 + 1):
                contact[i], fata_f[i] = 2, 2
                if cu_ochi:
                    ochi_f[i] = 2
                marcaje[i] += "p"

    # 6. episoadele de neatentie (macar 3 s)
    sever = co["prag_galben_sever"]
    lipsa = [contact[i] == 0 or (contact[i] == 1 and abateri[i] is not None and abateri[i] >= sever)
             for i in range(n)]
    episoade_lipsa, episoade_contact = [], []
    for i0, i1, v in rulari(lipsa):
        d = _durata(T, i0, i1, pas)
        if v and d >= ct["episod_lipsa_s"] - 1e-6:
            episoade_lipsa.append({"start": T[i0], "end": round(T[i1] + pas, 2), "durata": round(d, 2),
                                   "lung": d >= ct["episod_lipsa_lung_s"] - 1e-6, "i0": i0, "i1": i1})
    for i0, i1, v in rulari([c == 2 for c in contact]):
        d = _durata(T, i0, i1, pas)
        if v and d >= ct["episod_contact_minim_s"] - 1e-6:
            episoade_contact.append({"start": T[i0], "end": round(T[i1] + pas, 2), "durata": round(d, 2),
                                     "i0": i0, "i1": i1})

    # 7. fazele dialogului si ponderile lor
    spans = [e for e in evenimente
             if e.get("kind") == "span" and e.get("start") is not None and e.get("end") is not None]
    faza = [None] * n
    for e in spans:
        f = faza_evenimentului(e["name"])
        if not f:
            continue
        for i in range(n):
            if e["start"] <= T[i] < e["end"]:
                faza[i] = f

    rez_ev = []
    grupe = {"intrebari": [], "raspunsuri": [], "gandire": [], "dupa_raspuns": []}
    for e in spans:
        idx = [i for i in range(n) if e["start"] <= T[i] < e["end"]]
        r = {"id": e.get("id"), "name": e["name"], "start": e["start"], "end": e["end"],
             "text": (e.get("meta") or {}).get("text"),
             "transcriere": (e.get("meta") or {}).get("transcript")}
        r.update(procente([fata_f[i] for i in idx], None if not cu_ochi else [ochi_f[i] for i in idx]))
        r["episoade_lipsa"] = sum(1 for ep in episoade_lipsa if ep["start"] < e["end"] and ep["end"] > e["start"])
        rez_ev.append(r)
        nm = e["name"]
        grupa = ("intrebari" if nm.endswith("_ask") else "raspunsuri" if nm.endswith("_answer") else
                 "gandire" if nm.endswith("_think") else "dupa_raspuns" if nm.endswith("_after") else None)
        if grupa:
            grupe[grupa].extend(idx)

    # procentele pe o lista de cadre
    def proc_idx(idx):
        return procente([fata_f[i] for i in idx], None if not cu_ochi else [ochi_f[i] for i in idx])

    total = proc_idx(range(n))
    for k, idx in grupe.items():
        total[k] = proc_idx(idx)["contact"] if idx else None

    metrici = _metrici(T, pas, faza, contact, lipsa, episoade_contact, spans, cfg, proc_idx, total)
    total["contact_ponderat"] = metrici["contact_ponderat"]

    for ep in episoade_lipsa + episoade_contact:
        ep.pop("i0", None); ep.pop("i1", None)
    return {
        "cronologie": [[T[i], fata_f[i]] for i in range(n)],
        "ochi": [[ochi_f[i], abateri[i]] for i in range(n)] if cu_ochi else None,
        "contact_final": contact,
        "marcaje": marcaje,
        "brut": {"fata": fata_b, "ochi": ochi_b if cu_ochi else None},
        "episoade_lipsa": episoade_lipsa,
        "episoade_contact": episoade_contact,
        "evenimente": rez_ev,
        "total": total,
        "metrici": metrici,
        "pleoape_referinta": round(ref, 3),
        "pleoape_praguri": [round(prag_cob, 3), round(prag_inc, 3)],
        "pleoape_masura": "deschidere" if are_desc else "ear",
    }


# metricile clinice: contactul ponderat pe faze si episoadele
def _metrici(T, pas, faza, contact, lipsa, episoade_contact, spans, cfg, proc_idx, total):
    ct, cf = cfg["timp"], cfg["faze"]
    n = len(T)
    cu_faze = any(f is not None for f in faza)
    pe_faza = {}
    for f in FAZE:
        idx = [i for i in range(n) if faza[i] == f]
        p = proc_idx(idx) if idx else {"contact": None}
        pe_faza[f] = {"cadre": len(idx), "durata": round(len(idx) * pas, 1), "contact": p["contact"],
                      "verde": round(100.0 * sum(1 for i in idx if contact[i] == 2) / len(idx), 1) if idx else None}

    num = den = 0.0
    for f, d in pe_faza.items():
        w = cf["ponderi"].get(f, 0.0)
        if w and d["contact"] is not None and d["durata"]:
            num += w * d["durata"] * d["contact"]
            den += w * d["durata"]
    ponderat = round(num / den, 1) if den else total.get("contact")

    pa, pg = pe_faza["ascultare"]["contact"], pe_faza["gandire"]["contact"]
    delta = round(pa - pg, 1) if pa is not None and pg is not None else None

    active = set(cf["faze_active"])
    act = [faza[i] in active for i in range(n)]
    durata_activa = sum(pas for a in act if a)
    inat = []
    for i0, i1, v in rulari([act[i] and lipsa[i] for i in range(n)]):
        d = _durata(T, i0, i1, pas)
        if v and d >= ct["episod_lipsa_s"] - 1e-6:
            inat.append([T[i0], round(T[i1] + pas, 2)])
    d_inat = sum(b - a for a, b in inat)

    utile = [i for i in range(n) if faza[i] in ("ascultare", "gandire", "vorbire")] if cu_faze else list(range(n))
    utile_set = set(utile)
    bouts = [b for b in episoade_contact if any(i in utile_set for i in range(b["i0"], b["i1"] + 1))]
    durata_utila = len(utile) * pas

    lat, deja, fara = [], 0, 0
    for e in spans:
        m = _RE_FAZA.match(e["name"])
        if not m or m.group(2) != "ask":
            continue
        idx = [i for i in range(n) if e["start"] <= T[i] < e["end"]]
        if not idx:
            continue
        inceput = [i for i in idx if T[i] < e["start"] + max(ct["latenta_deja_s"], pas)]
        if inceput and contact[inceput[0]] == 2:
            deja += 1
            continue
        b = next((b for b in episoade_contact if e["start"] <= b["start"] < e["end"]), None)
        if b:
            lat.append([int(m.group(1)), round(b["start"] - e["start"], 2)])
        else:
            fara += 1
            lat.append([int(m.group(1)), None])
    valori = sorted(v for _, v in lat if v is not None)

    return {
        "faze": pe_faza,
        "pct_ascultare": pa, "pct_gandire": pg, "pct_vorbire": pe_faza["vorbire"]["contact"],
        "delta_mod": delta,
        "contact_ponderat": ponderat,
        "inatentie": {"episoade": len(inat), "durata": round(d_inat, 1),
                      "pct": round(100.0 * d_inat / durata_activa, 1) if durata_activa else None,
                      "durata_activa": round(durata_activa, 1), "lista": inat},
        "contact_episoade": {
            "nr": len(bouts),
            "pe_minut": round(len(bouts) / (durata_utila / 60.0), 2) if durata_utila else None,
            "durata_medie": round(sum(b["durata"] for b in bouts) / len(bouts), 2) if bouts else None,
            "durata_max": max((b["durata"] for b in bouts), default=None)},
        "latenta": {"medie": round(sum(valori) / len(valori), 2) if valori else None,
                    "mediana": valori[len(valori) // 2] if valori else None,
                    "masurate": len(valori), "deja": deja, "fara_orientare": fara, "lista": lat},
        "cu_faze": cu_faze,
    }
