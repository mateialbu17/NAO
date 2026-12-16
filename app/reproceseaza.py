"""Re-procesarea offline a sesiunilor (fara robot, fara aplicatia pornita).

Exemple (din dosarul aplicatiei, cu Python-ul aplicatiei):

  # o sesiune: analiza video completa, rezultatul se scrie in dosarul sesiunii
  python reproceseaza.py "~/Library/Application Support/NAO Commander/sesiuni/20261210_183000"

  # doar re-punctarea cu pragurile din config_cv.json (milisecunde, fara retele)
  python reproceseaza.py DOSAR_SESIUNE --doar-scor

  # toate sesiunile
  python reproceseaza.py --toate [--doar-scor]

  # un video oarecare (cu sau fara jurnal de evenimente), fara sa scrie nimic in sesiuni
  python reproceseaza.py video.webm --evenimente events.json --iesire rez.json --csv cadre.csv

  # validarea punctata si cu profilul din calibrarea scurta de dinainte
  python reproceseaza.py DOSAR_VALIDARE --doar-scor --cu-profil DOSAR_CALIBRARE_SCURTA

  # calibrare: intervale etichetate manual -> distributia masuratorilor pe fiecare eticheta
  python reproceseaza.py DOSAR_SESIUNE --doar-scor --calibreaza 0:45-0:52=contact 0:56-1:00=sus 1:05-1:08=sus

  # alt fisier de praguri
  python reproceseaza.py DOSAR_SESIUNE --doar-scor --config praguri_test.json
"""
import argparse
import glob
import json
import os
import sys

AICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AICI)

import analiza      # noqa: E402
import config_cv    # noqa: E402
import ochi as modul_ochi   # noqa: E402


def _timp(s):
    if ":" in s:
        m, sec = s.split(":", 1)
        return int(m) * 60 + float(sec)
    return float(s)


def _citeste(cale, implicit=None):
    if cale and os.path.exists(cale):
        with open(cale, encoding="utf-8") as f:
            return json.load(f)
    return implicit


def _video_din(dosar):
    for nume in sorted(os.listdir(dosar)):
        if nume.startswith("video.") or nume.lower().endswith((".webm", ".mp4", ".mov", ".mkv", ".m4v", ".avi")):
            return os.path.join(dosar, nume)
    return None


def proceseaza(tinta, args, cfg):
    tinta = os.path.expanduser(tinta)
    dosar = tinta if os.path.isdir(tinta) else None
    video = _video_din(dosar) if dosar else tinta
    fis_ev = args.evenimente or (os.path.join(dosar, "events.json") if dosar else None)
    evenimente = (_citeste(fis_ev, {}) or {}).get("events", [])
    fis_rez = os.path.join(dosar, "rezultate.json") if dosar else None

    if args.doar_scor:
        rez = _citeste(args.rezultate or fis_rez)
        if not rez:
            print("  [!] nu exista rezultate.json: ruleaza fara --doar-scor")
            return None
        rez = analiza.rescoreaza(rez, evenimente, cfg)
    else:
        if not video or not os.path.exists(video):
            print("  [!] nu gasesc video-ul")
            return None
        ultim = [-10]

        def progres(p):
            if p - ultim[0] >= 10:
                ultim[0] = p
                print("  ... %d%%" % p)
        rez = analiza.analizeaza(video, evenimente, progres=progres, cfg=cfg)

    # calibrare: metricile fata de protocol (ca in aplicatie)
    meta = _citeste(os.path.join(dosar, "meta.json"), {}) if dosar else {}
    if meta.get("tip") == "calibrare" or any((e.get("name") or "").startswith("cal_") for e in evenimente):
        import calibrare
        ti, ts = (meta.get("tampon_cal") or [calibrare.TAMPON_INCEPUT_S, calibrare.TAMPON_SFARSIT_S])[:2]
        ev = calibrare.evalueaza(rez, evenimente, ti, ts)
        if ev:
            ev["profil"] = calibrare.invata_profil(rez, evenimente, cfg, ti, ts)
            ev["protocol"] = meta.get("protocol")
            rez["calibrare"] = ev
            g = ev["global"]["final"]["strict"]
            print("  CALIBRARE: acuratete %s, kappa %s (%s), F1 macro %s, %s cadre punctate"
                  % (g["acuratete"], g["kappa"], calibrare.interpreteaza_kappa(g["kappa"]), g["f1_macro"], g["cadre"]))
            for t, b in sorted((ev.get("pe_test") or {}).items()):
                if b:
                    f = b["final"]["strict"]
                    print("    test %s: acuratete %s, kappa %s, F1 macro %s" % (t, f["acuratete"], f["kappa"], f["f1_macro"]))
            if ev.get("episoade"):
                e = ev["episoade"]
                print("    episoade >= 3 s: %s/%s gasite, %s false; devieri scurte complet verzi %s/%s"
                      % (e["lungi_gasite"], e["lungi"], e["false"], e["scurte_ignorate"], e["scurte"]))
            if args.cu_profil:
                compara_cu_profil(rez, evenimente, args.cu_profil, ti, ts)

    iesire = args.iesire or (fis_rez if not args.nu_scrie else None)
    if iesire:
        with open(iesire, "w", encoding="utf-8") as f:
            json.dump(rez, f, indent=2, ensure_ascii=False)
        print("  scris: %s" % iesire)
    if args.csv:
        scrie_csv(rez, args.csv)
        print("  scris: %s" % args.csv)
    rezumat(rez)
    if args.calibreaza:
        calibreaza(rez, args.calibreaza, cfg)
    return rez


def rezumat(rez):
    t, m = rez.get("total") or {}, rez.get("metrici") or {}
    lat, inat, ep = m.get("latenta") or {}, m.get("inatentie") or {}, m.get("contact_episoade") or {}

    def p(v):
        return "—" if v is None else "%s%%" % v
    print("  contact ponderat pe faze: %s   (brut: %s; fata %s, ochi %s; fata nu se vede %s)"
          % (p(t.get("contact_ponderat")), p(t.get("contact")), p(t.get("contact_fata")),
             p(t.get("contact_ochi")), p(t.get("lipsa"))))
    if m.get("cu_faze"):
        print("  pe faze: asculta %s | gandeste %s | raspunde %s | delta_mod %s"
              % (p(m.get("pct_ascultare")), p(m.get("pct_gandire")), p(m.get("pct_vorbire")),
                 "—" if m.get("delta_mod") is None else "%+.1f" % m["delta_mod"]))
        print("  inatentie (faze active): %s episoade >= prag, %s s, %s din timpul activ"
              % (inat.get("episoade"), inat.get("durata"), p(inat.get("pct"))))
        print("  latenta de orientare: medie %s s (masurate %s, se uita deja %s, fara orientare %s)"
              % (lat.get("medie"), lat.get("masurate"), lat.get("deja"), lat.get("fara_orientare")))
    print("  episoade de contact: %s (%s/min, medie %s s) | episoade fara contact: %s"
          % (ep.get("nr"), ep.get("pe_minut"), ep.get("durata_medie"), len(rez.get("episoade_lipsa") or [])))
    print("  pleoape (%s): obisnuit %s, praguri coborati/inchisi %s"
          % (rez.get("pleoape_masura"), rez.get("pleoape_referinta"), rez.get("pleoape_praguri")))


def scrie_csv(rez, cale):
    import csv
    mas = rez.get("masuratori") or []
    with open(cale, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timp_s", "contact", "fata", "ochi", "abatere", "marcaje", "fata_bruta", "ochi_bruti",
                    "scor_mesh", "rotire", "inclinare", "iris_t", "iris_v", "ear", "deschidere"])
        for i, (t, fata) in enumerate(rez["cronologie"]):
            o = (rez.get("ochi") or [[None, None]] * (i + 1))[i] or [None, None]
            m = list(mas[i]) + [None] * (7 - len(mas[i])) if i < len(mas) and mas[i] else [None] * 7
            w.writerow([t, rez["contact_final"][i], fata, o[0], o[1], rez["marcaje"][i],
                        rez["brut"]["fata"][i], (rez["brut"].get("ochi") or [None] * (i + 1))[i]] + list(m))


def _stat(valori):
    v = sorted(x for x in valori if x is not None)
    if not v:
        return "—"
    q = lambda f: v[min(len(v) - 1, int(f * (len(v) - 1) + 0.5))]   # noqa: E731
    return "n=%d  mediana %.3f  [p10 %.3f, p90 %.3f]" % (len(v), q(0.5), q(0.1), q(0.9))


def compara_cu_profil(rez, evenimente, sursa, ti, ts):
    """Aceeasi calibrare punctata si cu un profil personal: din rezultate.json-ul altei sesiuni de
    calibrare (de obicei calibrarea scurta dinaintea validarii) sau dintr-un profil salvat (.json)."""
    import copy
    import calibrare
    import config_cv
    cale = os.path.join(sursa, "rezultate.json") if os.path.isdir(sursa) else sursa
    date = _citeste(cale, {}) or {}
    prof = (date.get("calibrare") or {}).get("profil") or date
    if not prof.get("valid"):
        print("  [!] %s nu contine un profil valid" % cale)
        return
    r2 = analiza.rescoreaza(copy.deepcopy(rez), evenimente, config_cv.incarca(peste=calibrare.cfg_din_profil(prof)))
    ev2 = calibrare.evalueaza(r2, evenimente, ti, ts)
    g0, g1 = rez["calibrare"]["global"]["final"]["strict"], ev2["global"]["final"]["strict"]
    print("  CU PROFIL (t=%.3f, v=%.3f): acuratete %s (general %s), kappa %s (general %s), F1 macro %s (general %s)"
          % (prof["t_neutru"], prof["v_neutru"], g1["acuratete"], g0["acuratete"], g1["kappa"], g0["kappa"],
             g1["f1_macro"], g0["f1_macro"]))
    for t, b in sorted((ev2.get("pe_test") or {}).items()):
        b0 = (rez["calibrare"].get("pe_test") or {}).get(t)
        if b and b0:
            print("    test %s: %s -> %s" % (t, b0["final"]["strict"]["acuratete"], b["final"]["strict"]["acuratete"]))
    rez["calibrare"]["cu_profil"] = {"disponibil": True, "sursa": cale, "global": ev2["global"],
                                     "pe_test": ev2["pe_test"], "episoade": ev2["episoade"]}


def calibreaza(rez, intervale, cfg):
    """Pentru fiecare eticheta: distributia masuratorilor brute si a abaterii verticale."""
    import math
    co = cfg["ochi"]
    mas = rez.get("masuratori") or []
    pe_eticheta = {}
    for it in intervale:
        interval, _, eticheta = it.partition("=")
        a, _, b = interval.partition("-")
        pe_eticheta.setdefault(eticheta or "?", []).append((_timp(a), _timp(b)))
    print("\n  CALIBRARE (v = irisul fata de linia colturilor, + = mai jos; dv = abaterea verticala fata de camera,"
          " inainte de offset si ponderi)")
    rezumat_dv = {}
    for et, lista in pe_eticheta.items():
        idx = [i for i, (t, _) in enumerate(rez["cronologie"]) if any(a <= t < b for a, b in lista)]
        ms = [mas[i] for i in idx if i < len(mas) and mas[i]]
        dv, dh = [], []
        for m in ms:
            if m[3] is None:
                continue
            dh.append((m[3] - co["t_neutru"]) + co["raza_glob"] * math.sin(math.radians(m[1])))
            dv.append((m[4] - co["v_neutru"]) + co["raza_glob_vertical"] * math.sin(math.radians(m[2] - co["inclinare_neutra"])))
        stari = [rez["contact_final"][i] for i in idx]
        print("  [%s] %d cadre, %d cu ochii masurati; verde %d, galben %d, rosu %d"
              % (et, len(idx), len(dv), stari.count(2), stari.count(1), stari.count(0)))
        print("     inclinare cap: %s" % _stat([m[2] for m in ms]))
        print("     rotire cap   : %s" % _stat([m[1] for m in ms]))
        print("     iris v       : %s" % _stat([m[4] for m in ms]))
        print("     dh           : %s" % _stat(dh))
        print("     dv           : %s" % _stat(dv))
        print("     ear          : %s" % _stat([m[5] for m in ms]))
        print("     deschidere   : %s" % _stat([m[6] for m in ms if len(m) > 6]))
        if dv:
            rezumat_dv[et] = sorted(dv)[len(dv) // 2]
    if "contact" in rezumat_dv:
        c = rezumat_dv["contact"]
        print("\n  Sugestie: mediana dv la 'contact' = %.3f (ideal ~0). Daca e departe de 0, pune in config_cv.json "
              "\"offset_vertical\": %.3f; daca dh la 'contact' nu e ~0, ajusteaza \"t_neutru\" cu mediana lui dh."
              % (c, c))


def main():
    ap = argparse.ArgumentParser(description="Re-procesarea offline a sesiunilor NAO Commander.")
    ap.add_argument("tinte", nargs="*", help="dosare de sesiune sau fisiere video")
    ap.add_argument("--toate", action="store_true", help="toate sesiunile din dosarul de date")
    ap.add_argument("--doar-scor", action="store_true", help="doar re-punctarea, din masuratorile salvate")
    ap.add_argument("--config", help="fisier JSON cu praguri (implicit: config_cv.json din dosarul de date)")
    ap.add_argument("--evenimente", help="events.json (pentru un video fara dosar de sesiune)")
    ap.add_argument("--rezultate", help="rezultate.json de folosit cu --doar-scor")
    ap.add_argument("--iesire", help="unde se scrie rezultatul (implicit: rezultate.json din sesiune)")
    ap.add_argument("--nu-scrie", action="store_true", help="nu modifica rezultate.json din sesiune")
    ap.add_argument("--csv", help="scrie si un CSV cu toate cadrele")
    ap.add_argument("--cu-profil", metavar="DOSAR_SAU_JSON",
                    help="calibrare: compara si cu profilul din alta sesiune de calibrare (sau un profil .json)")
    ap.add_argument("--calibreaza", nargs="+", metavar="M:SS-M:SS=eticheta",
                    help="intervale etichetate manual (de ex. 0:45-0:52=contact 0:56-1:00=sus)")
    args = ap.parse_args()

    cfg = config_cv.incarca(args.config)
    tinte = list(args.tinte)
    if args.toate:
        import cai
        tinte += sorted(d for d in glob.glob(os.path.join(cai.dosar_date(), "sesiuni", "*")) if os.path.isdir(d))
    if not tinte:
        ap.print_help()
        return 1
    if modul_ochi.detector() is None and not args.doar_scor:
        print("[!] analiza ochilor nu e disponibila: %s" % modul_ochi.motiv())
    for t in tinte:
        print("\n== %s" % t)
        try:
            m = _citeste(os.path.join(t, "meta.json"), {}) if os.path.isdir(t) else {}
            # valorile generale ale camerei sesiunii (webcam / robot), ca in aplicatie
            proceseaza(t, args, config_cv.incarca(args.config, sursa=m.get("sursa")) if m.get("sursa") else cfg)
        except Exception as e:
            print("  [!] %s" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
