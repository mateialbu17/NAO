"""Inregistrarea facuta de robot -> video redabil in browser + evenimente pe timpul video-ului.

Robotul trimite (vezi robot/screening_media.py):
    video.avi    MJPG, de la camera de sus, cu ALVideoRecorder
    audio.wav    sunetul ascultat de robot in timpul raspunsurilor
    events.json  jurnalul screeningului; timpii sunt in secunde fata de T0 (inceputul screeningului),
                 pe ceasul robotului; contine video_start / video_stop (cu numarul
                 de cadre), audio_start, pause / resume

Alinierea: cadrele video se impart uniform intre video_start si video_stop (robotul
poate filma mai rar decat a cerut, iar antetul AVI ar da atunci timpi gresiti).
Pauzele screeningului se scot din video si din sunet, ca in modul dezvoltator, iar
evenimentele se muta pe timpul video-ului final:
    t_video = t - video_start - (pauzele dinainte de t)

Video-ul final e WebM (VP8, scris cu OpenCV). Daca exista ffmpeg (pachetul
imageio-ffmpeg sau ffmpeg din sistem), i se adauga si sunetul.
"""
import os
import shutil
import subprocess
import wave

NUME_RAMASE = ("pause", "resume", "session_end", "sync_marker", "fata_pierduta", "fata_gasita")


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def _punct(evenimente, nume):
    for e in evenimente:
        if e.get("name") == nume and isinstance(e.get("start"), (int, float)):
            return e
    return None


def pauzele(evenimente, sfarsit):
    """[[inceput, sfarsit], ...] din perechile pause / resume (secunde fata de T0)."""
    out, deschisa = [], None
    for e in sorted([e for e in evenimente if e.get("name") in ("pause", "resume")
                     and isinstance(e.get("start"), (int, float))], key=lambda e: e["start"]):
        if e["name"] == "pause" and deschisa is None:
            deschisa = e["start"]
        elif e["name"] == "resume" and deschisa is not None:
            out.append([deschisa, e["start"]])
            deschisa = None
    if deschisa is not None:
        out.append([deschisa, sfarsit])
    return out


def _scazut(t, pauze, vs):
    total = 0.0
    for a, b in pauze:
        a, b = max(a, vs), min(b, t)
        if b > a:
            total += b - a
    return total


def harta_timpului(vs, pauze, durata):
    def harta(t):
        if not isinstance(t, (int, float)):
            return None
        return round(max(0.0, min(durata, t - vs - _scazut(t, pauze, vs))), 3)
    return harta


def _in_pauza(t, pauze):
    return any(a <= t < b for a, b in pauze)


def converteste_video(avi, iesire, vs, ve, cadre, pauze, progres=None):
    """Scrie WebM-ul fara pauze. Returneaza (durata_s, cadre_pastrate, fps)."""
    import cv2
    cap = cv2.VideoCapture(avi)
    if not cap.isOpened():
        raise RuntimeError("Nu pot deschide video-ul robotului (%s)." % os.path.basename(avi))
    fps_antet = cap.get(cv2.CAP_PROP_FPS) or 15.0
    n = int(cadre or 0) or int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if n <= 0:                                   # unele AVI nu-si stiu numarul de cadre
        while cap.grab():
            n += 1
        cap.release()
        cap = cv2.VideoCapture(avi)
    if n <= 0:
        raise RuntimeError("Video-ul robotului nu are cadre.")
    if ve is None or ve <= vs:
        ve = vs + n / fps_antet
    pas = (ve - vs) / n                          # timpul real dintre doua cadre
    fps = 1.0 / pas
    scriere, pastrate, i = None, 0, 0
    while True:
        ok, cadru = cap.read()
        if not ok:
            break
        t = vs + i * pas
        i += 1
        if _in_pauza(t, pauze):
            continue
        if scriere is None:
            h, w = cadru.shape[:2]
            scriere = cv2.VideoWriter(iesire, cv2.VideoWriter_fourcc(*"VP80"), fps, (w, h))
            if not scriere.isOpened():
                raise RuntimeError("OpenCV nu poate scrie WebM (VP8).")
        scriere.write(cadru)
        pastrate += 1
        if progres and i % 30 == 0:
            progres(min(99.0, 100.0 * i / n))
    cap.release()
    if scriere is not None:
        scriere.release()
    if not pastrate:
        raise RuntimeError("Nu a ramas niciun cadru dupa scoaterea pauzelor.")
    return pastrate / fps, pastrate, fps


def taie_audio(wav_in, wav_out, a0, vs, ve, pauze):
    """Pastreaza din sunet doar intervalul filmat, fara pauze, aliniat cu video-ul."""
    with wave.open(wav_in, "rb") as w:
        rata, latime, canale = w.getframerate(), w.getsampwidth(), w.getnchannels()
        date = w.readframes(w.getnframes())
    pe_esantion = latime * canale
    total = len(date) // pe_esantion
    segmente, cur = [], vs
    for a, b in sorted(pauze):
        if b <= vs or a >= ve:
            continue
        if a > cur:
            segmente.append((cur, a))
        cur = max(cur, b)
    if cur < ve:
        segmente.append((cur, ve))
    with wave.open(wav_out, "wb") as o:
        o.setnchannels(canale)
        o.setsampwidth(latime)
        o.setframerate(rata)
        for a, b in segmente:
            i0, i1 = int(round((a - a0) * rata)), int(round((b - a0) * rata))
            inainte = max(0, -i0)                    # inainte de inceputul sunetului: liniste
            dupa = max(0, i1 - total)
            o.writeframes(b"\x00" * pe_esantion * min(inainte, i1 - i0))
            j0, j1 = max(0, i0), min(total, i1)
            if j1 > j0:
                o.writeframes(date[j0 * pe_esantion:j1 * pe_esantion])
            o.writeframes(b"\x00" * pe_esantion * min(dupa, i1 - i0))


def adauga_sunet(video, wav, iesire):
    exe = ffmpeg_exe()
    if not exe:
        return False, "ffmpeg lipseste"
    r = subprocess.run([exe, "-y", "-loglevel", "error", "-i", video, "-i", wav,
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "libopus", "-b:a", "64k",
                        iesire], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0 or not os.path.exists(iesire):
        return False, r.stdout.decode("utf-8", "replace").strip()[-300:]
    return True, ""


def pregateste(dosar_robot, dosar_sesiune, progres=None):
    """Din fisierele robotului (dosar_robot) scrie in dosar_sesiune video.webm si
    returneaza (evenimente pe timpul video-ului, durata, info)."""
    import json
    with open(os.path.join(dosar_robot, "events.json"), encoding="utf-8") as f:
        jurnal = json.load(f)
    ev = jurnal.get("events", [])
    p_vs, p_ve, p_a0 = _punct(ev, "video_start"), _punct(ev, "video_stop"), _punct(ev, "audio_start")
    if not p_vs:
        raise RuntimeError("Jurnalul robotului nu are momentul de pornire al camerei (video_start). "
                           "Camera robotului nu a pornit.")
    vs = p_vs["start"]
    ve = p_ve["start"] if p_ve else None
    cadre = (p_ve or {}).get("meta", {}).get("cadre")
    pauze = pauzele(ev, ve if ve is not None else max([e.get("end") or e.get("start") or 0 for e in ev] + [vs]))

    tmp = os.path.join(dosar_sesiune, "video_fara_sunet.webm")
    durata, pastrate, fps = converteste_video(os.path.join(dosar_robot, "video.avi"), tmp, vs, ve, cadre,
                                              pauze, progres)
    if ve is None:
        ve = vs + durata + sum(b - a for a, b in pauze)
    info = {"cadre_robot": cadre, "cadre_pastrate": pastrate, "fps_real": round(fps, 2),
            "pauze": [[round(a, 3), round(b, 3)] for a, b in pauze], "sunet": False}

    final = os.path.join(dosar_sesiune, "video.webm")
    wav = os.path.join(dosar_robot, "audio.wav")
    if p_a0 and os.path.exists(wav) and os.path.getsize(wav) > 100:
        try:
            taiat = os.path.join(dosar_robot, "audio_aliniat.wav")
            taie_audio(wav, taiat, p_a0["start"], vs, ve, pauze)
            ok, motiv = adauga_sunet(tmp, taiat, final)
            info["sunet"] = ok
            if not ok:
                info["sunet_motiv"] = motiv
        except Exception as e:
            info["sunet_motiv"] = str(e)
    if info["sunet"]:
        os.remove(tmp)
    else:
        os.replace(tmp, final)

    harta = harta_timpului(vs, pauze, durata)
    evenimente = []
    for e in ev:
        if e.get("name") in ("video_start", "video_stop", "audio_start"):
            continue
        if e.get("kind") == "point" and e.get("name") not in NUME_RAMASE:
            continue
        s = harta(e.get("start"))
        if s is None:
            continue
        evenimente.append({"id": len(evenimente) + 1, "name": e["name"], "kind": e.get("kind", "point"),
                           "start": s, "end": harta(e.get("end")), "meta": e.get("meta") or {}})
    info["t0"] = jurnal.get("t0")
    return evenimente, durata, info
