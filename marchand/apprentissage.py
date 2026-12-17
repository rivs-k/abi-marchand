"""Apprentissage automatique des sons inconnus, pendant le jeu.

Quand un objet glisse donne un son que la bibliotheque ne connait pas (« ? »),
le son est garde avec le type et la taille de la case. Les sons identiques
sont regroupes. Pour chaque groupe on cherche les familles de sons pas encore
enregistrees qui ont un objet de ce type et de cette taille :
  - une seule famille possible -> le son est appris (copie dans sons/<famille>/,
    comme avec APPRENDRE) ;
  - plusieurs familles possibles -> en attendant, les objets de ces familles
    sont proposes au lieu d'un « ? ».
"""
import json
import threading
import time

import numpy as np
import soundfile as sf

from .audio import correlation
from .config import DOSSIER, RACINE, SR
from .journal import log

DOSSIER_APP = RACINE / "apprentissage"
SIM_GROUPE = 0.80        # ressemblance mini pour dire « meme son »
MIN_SONS = 3             # sons d'un groupe avant d'apprendre pour de bon
MAX_GARDES = 8           # sons gardes par groupe pour comparer


def gabarit(son, duree=0.2):
    """Morceau le plus fort du son (0,2 s) : c'est lui qu'on cherche ailleurs."""
    son = np.asarray(son, dtype=np.float64)
    n = int(duree * SR)
    if len(son) <= n:
        return son
    e = np.convolve(son ** 2, np.ones(n // 5), mode="same")
    k = int(np.argmax(e))
    debut = min(max(0, k - n // 2), len(son) - n)
    return son[debut:debut + n]


class Apprenti:
    def __init__(self, infos, cargaisons, sons_connus, dossier=None, dossier_sons=None):
        self.infos = infos                    # norm(nom) -> (nom, famille, taille, rouge)
        self.cargaisons = cargaisons          # type -> {norm(nom): %}
        self.sons_connus = sons_connus        # familles deja dans la bibliotheque (partage)
        self.dossier = dossier or DOSSIER_APP
        self.dossier_sons = dossier_sons or DOSSIER
        self.index = self.dossier / "groupes.json"
        self.lock = threading.Lock()
        self.groupes = []                     # [{"id", "sons": [{"f", "typ", "taille"}], "appris"}]
        self.signaux = {}                     # id -> [gabarits]
        self._charger()

    # --- sauvegarde -------------------------------------------------------
    def _charger(self):
        try:
            self.groupes = json.loads(self.index.read_text(encoding="utf-8"))
        except Exception:
            self.groupes = []
        for g in self.groupes:
            sig = []
            for s in g["sons"][-MAX_GARDES:]:
                try:
                    x, _ = sf.read(self.dossier / s["f"], dtype="float32")
                    sig.append(gabarit(x.mean(axis=1) if x.ndim > 1 else x))
                except Exception:
                    pass
            self.signaux[g["id"]] = sig

    def _sauver(self):
        try:
            self.dossier.mkdir(parents=True, exist_ok=True)
            self.index.write_text(json.dumps(self.groupes, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
        except Exception as e:
            log.info(f"(apprentissage : sauvegarde impossible : {e})")

    # --- familles possibles -------------------------------------------------
    def familles_possibles(self, typ, taille):
        """Familles PAS encore enregistrees ayant un objet de cette taille exacte
        dans ce type de cargaison."""
        if taille:
            a, b = sorted(int(v) for v in taille.split("x"))
        objets = self.cargaisons.get(typ) if typ else None
        res = set()
        for cle, (nom, fam, t, rouge) in self.infos.items():
            if fam in self.sons_connus:
                continue
            if objets is not None and objets.get(cle, 0) <= 0:
                continue
            if taille:
                c, d = sorted(int(v) for v in t.split("x"))
                if (c, d) != (a, b):
                    continue
            res.add(fam)
        return res

    def familles(self, g):
        """Familles compatibles avec (presque) tous les sons du groupe."""
        if g.get("appris"):
            return {g["appris"]}
        n = len(g["sons"])
        compte = {}
        for s in g["sons"]:
            for f in self.familles_possibles(s.get("typ"), s.get("taille")):
                compte[f] = compte.get(f, 0) + 1
        tolere = n // 5                       # une case mal lue de temps en temps
        return {f for f, k in compte.items() if k >= n - tolere}

    # --- reconnaissance -----------------------------------------------------
    def reconnaitre(self, son):
        """(groupe, ressemblance 0-1) du groupe le plus proche, ou (None, 0)."""
        son = np.asarray(son, dtype=np.float64)
        meilleur = (None, 0.0)
        with self.lock:
            for g in self.groupes:
                for ref in self.signaux.get(g["id"], []):
                    r = correlation(ref, son)     # le morceau fort glisse dans le son
                    if r > meilleur[1]:
                        meilleur = (g, r)
        return meilleur

    def ajouter(self, son, typ, taille):
        """Garde un son inconnu. Renvoie la famille si elle vient d'etre apprise."""
        son = np.asarray(son, dtype=np.float32)
        g, r = self.reconnaitre(son)
        with self.lock:
            if g is None or r < SIM_GROUPE:
                g = {"id": f"g{int(time.time() * 1000)}", "sons": [], "appris": None}
                self.groupes.append(g)
                self.signaux[g["id"]] = []
            nom_f = f"{g['id']}_{int(time.time() * 1000)}.wav"
            try:
                self.dossier.mkdir(parents=True, exist_ok=True)
                sf.write(self.dossier / nom_f, son, SR)
            except Exception:
                return None
            g["sons"].append({"f": nom_f, "typ": typ, "taille": taille})
            sig = self.signaux[g["id"]]
            sig.append(gabarit(son))
            del sig[:-MAX_GARDES]
            appris = None
            if not g.get("appris") and len(g["sons"]) >= MIN_SONS:
                fams = self.familles(g)
                if len(fams) == 1:
                    appris = fams.pop()
                    self._apprendre(g, appris)
            self._sauver()
        return appris

    def _apprendre(self, g, famille):
        """Copie les meilleurs sons du groupe dans sons/<famille>/ (bibliotheque)."""
        dossier = self.dossier_sons / famille
        dossier.mkdir(parents=True, exist_ok=True)
        for s in g["sons"][-3:]:
            try:
                x, sr = sf.read(self.dossier / s["f"], dtype="float32")
                sf.write(dossier / f"appris_{s['f']}", x, sr)
            except Exception:
                pass
        g["appris"] = famille
        self.sons_connus.add(famille)
        exemples = [n for (n, f, _, _) in self.infos.values() if f == famille][:3]
        log.info(f"Nouveau son appris : famille {famille} ({', '.join(exemples)})")

    def echantillons(self, famille):
        """Sons appris pour une famille, a ajouter a la bibliotheque en direct."""
        dossier = self.dossier_sons / famille
        res = []
        for w in sorted(dossier.glob("appris_*.wav")):
            x, _ = sf.read(w, dtype="float32")
            res.append((famille, (x.mean(axis=1) if x.ndim > 1 else x).astype(np.float64)))
        return res
