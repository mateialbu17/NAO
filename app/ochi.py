# unde se uita ochii: face mesh da capul, iris da privirea (retelele ruleaza prin opencv)

import math
import os
import threading

AICI = os.path.dirname(os.path.abspath(__file__))
DOSAR_MODELE = os.path.join(AICI, "modele")
MODEL_FATA = os.path.join(DOSAR_MODELE, "face_landmark.tflite")
MODEL_IRIS = os.path.join(DOSAR_MODELE, "iris_landmark.tflite")

# punctele face mesh ale fiecarui ochi: colturi, pleoape si cele 6 puncte ear
OCHI = ((33, 133, 159, 145, False, (33, 160, 158, 133, 153, 144)),
        (362, 263, 386, 374, True, (362, 385, 387, 263, 373, 380)))


# exista fisierele modelelor face mesh si iris?
def modele_prezente():
    return os.path.exists(MODEL_FATA) and os.path.exists(MODEL_IRIS)


# ruleaza retelele face mesh si iris
class DetectorOchi(object):
    # incarca cele doua retele tflite
    def __init__(self):
        import cv2
        import numpy as np
        self.cv2, self.np = cv2, np
        self.latime_minima = 7.0
        self._lacat = threading.Lock()
        if not hasattr(cv2.dnn, "readNetFromTFLite"):
            raise RuntimeError("OpenCV %s nu poate citi modele TFLite (e nevoie de 4.8+)." % cv2.__version__)
        self.fata = cv2.dnn.readNetFromTFLite(MODEL_FATA)
        self.iris = cv2.dnn.readNetFromTFLite(MODEL_IRIS)
        self.iesiri_fata = self.fata.getUnconnectedOutLayersNames()
        self.iesiri_iris = self.iris.getUnconnectedOutLayersNames()
        self.nchw = True
        try:
            self._ruleaza(self.fata, np.zeros((192, 192, 3), np.uint8), self.iesiri_fata)
        except Exception:
            self.nchw = False
            self._ruleaza(self.fata, np.zeros((192, 192, 3), np.uint8), self.iesiri_fata)

    # ruleaza o retea pe o imagine (o singura rulare odata)
    def _ruleaza(self, net, img_bgr, iesiri):
        t = self.cv2.cvtColor(img_bgr, self.cv2.COLOR_BGR2RGB).astype(self.np.float32) / 255.0
        with self._lacat:
            net.setInput(t.transpose(2, 0, 1)[None] if self.nchw else t[None])
            return [o.copy() for o in net.forward(iesiri)]

    # face mesh: decupeaza fata la 192x192 si da cele 468 de puncte
    def _puncte_fata(self, cadru, caseta):
        np, cv2 = self.np, self.cv2
        H, W = cadru.shape[:2]
        fx, fy, fw, fh = caseta
        cx, cy = (fx + fw / 2.0) * W, (fy + fh / 2.0) * H
        s = max(fw * W, fh * H) * 1.5
        x0, y0 = cx - s / 2.0, cy - s / 2.0
        A = np.float32([[192.0 / s, 0, -x0 * 192.0 / s], [0, 192.0 / s, -y0 * 192.0 / s]])
        decupaj = cv2.warpAffine(cadru, A, (192, 192), borderMode=cv2.BORDER_REPLICATE)
        out = self._ruleaza(self.fata, decupaj, self.iesiri_fata)
        steag = next(o for o in out if o.size == 1)
        puncte = next(o for o in out if o.size == 1404).reshape(468, 3).astype(np.float64)
        scor = 1.0 / (1.0 + math.exp(-float(steag.ravel()[0])))
        puncte *= s / 192.0
        puncte[:, 0] += x0
        puncte[:, 1] += y0
        return scor, puncte

    # iris: decupeaza ochiul la 64x64 si da centrul irisului si deschiderea ochiului
    def _iris(self, cadru, p1, p2, oglindit):
        np, cv2 = self.np, self.cv2
        c = (p1 + p2) / 2.0
        d = float(np.linalg.norm(p2 - p1))
        S = d * 2.3
        unghi = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
        R = cv2.getRotationMatrix2D((float(c[0]), float(c[1])), unghi, 64.0 / S)
        R[0, 2] += 32 - c[0]
        R[1, 2] += 32 - c[1]
        ochi = cv2.warpAffine(cadru, R, (64, 64), borderMode=cv2.BORDER_REPLICATE)
        if oglindit:
            ochi = cv2.flip(ochi, 1)
        out = self._ruleaza(self.iris, ochi, self.iesiri_iris)
        iris = next(o for o in out if o.size == 15).reshape(5, 3)[:, :2].astype(np.float64)
        contur = next(o for o in out if o.size == 213).reshape(71, 3)[:, :2].astype(np.float64)
        latime = float(np.linalg.norm(contur[8] - contur[0]))
        deschidere = sum(float(np.linalg.norm(contur[a] - contur[b])) for a, b in ((11, 3), (12, 4), (13, 5))) \
            / (3.0 * max(latime, 1e-6))
        if oglindit:
            iris[:, 0] = 64 - iris[:, 0]
        Ri = cv2.invertAffineTransform(R)
        return Ri @ np.array([iris[0][0], iris[0][1], 1.0]), deschidere

    # masoara un cadru: rotirea si inclinarea capului, pozitia irisului (t, v), deschiderea ochilor
    def masoara(self, cadru, caseta):
        np = self.np
        H, W = cadru.shape[:2]
        scor, p = self._puncte_fata(cadru, caseta)

        # unghiul dintre doua puncte ale fetei
        def unghi(a, b, axa):
            d = p[b] - p[a]
            return math.atan2(d[2], d[axa])
        # rotirea capului din colturile ochilor si marginile fetei
        rotire = (unghi(33, 263, 0) + unghi(234, 454, 0)) / 2.0
        inclinare = unghi(10, 152, 1)

        # distanta dintre doua puncte ale fetei
        def dist(a, b):
            return float(np.linalg.norm(p[a][:2] - p[b][:2]))

        cercuri, t_lista, v_lista, ear_lista, des_lista = [], [], [], [], []
        for a, b, sus, jos, oglindit, e in OCHI:
            p1, p2 = p[a][:2], p[b][:2]
            d = float(np.linalg.norm(p2 - p1))
            c = (p1 + p2) / 2.0
            cercuri.append([round(c[0] / W, 4), round(c[1] / H, 4), round(0.62 * d / W, 4)])
            ear_lista.append((dist(e[1], e[5]) + dist(e[2], e[4])) / (2.0 * max(dist(e[0], e[3]), 1e-6)))
            if d < self.latime_minima:
                continue
            ic, des = self._iris(cadru, p1, p2, oglindit)
            des_lista.append(des)
            u = (p2 - p1) / d
            # t: irisul intre colturi (0 = coltul stang, 1 = coltul drept)
            t_lista.append(float(np.dot(ic - p1, u)) / d)
            # v: irisul sus (-) sau jos (+) fata de linia colturilor
            v_lista.append(float(np.dot(ic - c, np.array([-u[1], u[0]]))) / d)
        x0, y0 = float(p[:, 0].min()), float(p[:, 1].min())
        x1, y1 = float(p[:, 0].max()), float(p[:, 1].max())
        fx, fy, fw, fh = caseta
        a, b = [x0 / W, y0 / H, (x1 - x0) / W, (y1 - y0) / H], [fx, fy, fw, fh]
        iw = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
        ih = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
        uni = a[2] * a[3] + b[2] * b[3] - iw * ih
        lat = [cc[2] for cc in cercuri]
        # respinge cadrul daca punctele nu cad pe fata gasita
        if (uni <= 0 or iw * ih / uni < 0.25
                or min(lat) <= 0 or max(lat) / min(lat) > 2.5
                or max(lat) > 0.3 * max(fw, a[2])):
            scor = 0.0
        return {
            "scor": round(scor, 3),
            "caseta": [round(max(0.0, x0) / W, 4), round(max(0.0, y0) / H, 4),
                       round((min(W, x1) - max(0.0, x0)) / W, 4), round((min(H, y1) - max(0.0, y0)) / H, 4)],
            "rotire": round(math.degrees(rotire), 1), "inclinare": round(math.degrees(inclinare), 1),
            "t": round(sum(t_lista) / len(t_lista), 4) if t_lista else None,
            "v": round(sum(v_lista) / len(v_lista), 4) if v_lista else None,
            "ear": round(sum(ear_lista) / len(ear_lista), 4),
            "deschidere": round(sum(des_lista) / len(des_lista), 4) if des_lista else None,
            "cercuri": cercuri,
        }


# cat de departe e privirea de robot, in latimi de ochi
def abatere(m, cfg):
    if not m or m.get("t") is None or m.get("v") is None:
        return None, False
    rotire = math.radians(m["rotire"])
    inclinare = math.radians(m["inclinare"] - cfg["inclinare_neutra"])
    # unde ar fi irisul daca s-ar uita la robot, cu capul asa cum e
    dh = (m["t"] - cfg["t_neutru"]) + cfg["raza_glob"] * math.sin(rotire)
    dv = (m["v"] - cfg["v_neutru"]) + cfg["raza_glob_vertical"] * math.sin(inclinare) - cfg["offset_vertical"]
    # pe verticala: in jos tolerant, in sus strict
    if dv > cfg["toleranta_jos"]:
        dv_ef = (dv - cfg["toleranta_jos"]) * cfg["pondere_jos"]
    elif dv < -cfg["toleranta_sus"]:
        dv_ef = (-dv - cfg["toleranta_sus"]) * cfg["pondere_sus"]
    else:
        dv_ef = 0.0
    prag_sus = cfg.get("prag_iris_sus")
    in_sus = prag_sus is not None and (m["v"] - cfg["v_neutru"]) < -prag_sus
    return math.sqrt(dh * dh + dv_ef * dv_ef), in_sus


# abaterea -> culoare: 2 verde, 1 galben, 0 rosu
def stare(ab, in_sus, cfg):
    if ab is None:
        return None
    if in_sus:
        return 0
    return 2 if ab <= cfg["prag_verde"] else 1 if ab <= cfg["prag_galben"] else 0


_detector = None
_eroare = None


# detectorul de ochi, incarcat o singura data
def detector():
    global _detector, _eroare
    if _detector is None and _eroare is None:
        if not modele_prezente():
            _eroare = "lipsesc modelele din dosarul modele/"
        else:
            try:
                _detector = DetectorOchi()
            except Exception as e:
                _eroare = str(e)
    return _detector


# de ce detectorul nu s-a putut incarca
def motiv():
    return _eroare
