"""Probabilites du marchand selon la carte, le mode et le prix.

Donnees du jeu (abibuilder.com, d'apres abi-tracker) dans marchand_donnees.json :
10 profils de tirage (un profil = des cartes + un mode), 310 tables de tirage
(profil, type de cargaison, prix, objets ponderes) et 189 objets.
"""
import collections
import json
import threading

from .config import RACINE
from .donnees import norm
from .journal import log

FICHIER = RACINE / "marchand_donnees.json"
# meme donnees, compressees (gzip + base64) : c'est cette version qui est sur GitHub
FICHIER_COMPRESSE = RACINE / "marchand_donnees.json.gz.b64"
FICHIER_PARTIE = RACINE / "partie.txt"

# modes affiches a l'utilisateur -> modes des donnees du jeu (meme table de tirage)
MODES = ("Normal", "Lockdown", "Forbidden")
MODES_DONNEES = {"Normal": ("Normal",),
                 "Lockdown": ("Lockdown", "Anomaly", "Infection"),
                 "Forbidden": ("Forbidden", "DeepAnomaly", "SevereInfection")}
NOMS_FR = {"Normal": "Normal", "Lockdown": "Confinement", "Forbidden": "Interdit"}
CARTES_FR = {"Farm": "Ferme", "Valley": "Vallee", "Armory": "Arsenal", "Northridge": "Northridge",
             "TV Station": "Station TV", "Airport": "Aeroport",
             "Distorted Valley": "Vallee deformee"}


class Donnees:
    def __init__(self, chemin=FICHIER):
        if chemin.exists():
            d = json.loads(chemin.read_text(encoding="utf-8"))
        else:
            import base64
            import gzip
            brut = base64.b64decode("".join(FICHIER_COMPRESSE.read_text(encoding="ascii").split()))
            d = json.loads(gzip.decompress(brut).decode("utf-8"))
        self.version = d.get("version")
        self.types = {tid: nom for tid, nom in d["types"]}
        # id -> (cle norm, nom, rarete, (l, h), son, prix de reference)
        self.objets = {i[0]: (norm(i[1]), i[1], i[2], tuple(i[3]), i[4], i[5]) for i in d["items"]}
        self.profils = {}
        for pid, label, total, cartes in d["profiles"]:
            self.profils[pid] = {"label": label, "cartes": [(c, m) for c, m, _ in cartes]}
        self.tables = collections.defaultdict(list)       # (profil, type) -> [table]
        for pid_t, prof, poids, tid, prix, total, objets in d["pools"]:
            self.tables[(prof, self.types[tid])].append(
                {"poids": poids, "prix": prix, "total": total, "objets": objets})
        self.rouges = {o[0] for o in self.objets.values() if o[2] == 6}

    # --- profils ------------------------------------------------------------
    def profils_pour(self, carte=None, mode=None):
        """Profils de tirage pour une carte et un mode (None = inconnu)."""
        modes = MODES_DONNEES.get(mode, ()) if mode else None
        res = []
        for pid, p in self.profils.items():
            if not p["cartes"]:
                continue                          # profils sans carte connue : ignores
            ok = any((carte is None or c == carte) and (modes is None or m in modes)
                     for c, m in p["cartes"])
            if ok:
                res.append(pid)
        if not res and carte is not None:          # carte inconnue des donnees
            return self.profils_pour(None, mode)
        return res

    def prix_possibles(self, typ):
        return sorted({t["prix"] for (p, ty), ts in self.tables.items() if ty == typ for t in ts})

    # --- probabilites -------------------------------------------------------
    def distribution(self, profils, typ, prix=None):
        """{norm(nom): %} pour une case de ce type (et de ce prix si connu).
        Chaque profil compte autant (carte ou mode pas sur)."""
        acc, total = collections.defaultdict(float), 0.0
        for pid in profils:
            tables = [t for t in self.tables.get((pid, typ), [])
                      if prix is None or t["prix"] == prix]
            somme = sum(t["poids"] for t in tables)
            if somme <= 0:
                continue
            for t in tables:
                part = t["poids"] / somme
                for oid, w in t["objets"]:
                    if oid in self.objets:
                        acc[self.objets[oid][0]] += part * w / t["total"]
                total += part
        if total <= 0:
            return {} if prix is None else self.distribution(profils, typ, None)
        return {k: 100 * v / total for k, v in acc.items()}

    def cargaisons(self, profils):
        """Comme cargaisons.json : type -> {norm(nom): %}, pour ces profils."""
        return {typ: d for typ in set(self.types.values())
                if (d := self.distribution(profils, typ))}

    def chance_rouge(self, profils, typ, prix=None):
        d = self.distribution(profils, typ, prix)
        return sum(p for k, p in d.items() if k in self.rouges)


class Partie:
    """Carte et mode de la partie en cours : detectes a l'ecran, ou choisis
    a la main dans la fenetre (clic sur la ligne du mode)."""

    def __init__(self, donnees):
        self.donnees = donnees
        self.carte = None
        self.mode_auto = None
        self.mode_manuel = None
        self.version = 0
        self.lock = threading.Lock()
        try:
            c, m = FICHIER_PARTIE.read_text(encoding="utf-8").split("|")[:2]
            self.carte = c or None
            self.mode_auto = m if m in MODES else None
        except Exception:
            pass

    @property
    def mode(self):
        return self.mode_manuel or self.mode_auto

    def profils(self):
        return self.donnees.profils_pour(self.carte, self.mode)

    def detecte(self, carte, mode):
        """Lu a l'ecran avant le raid. Une nouvelle detection annule le choix manuel."""
        with self.lock:
            if (carte, mode) == (self.carte, self.mode_auto) and self.mode_manuel is None:
                return False
            self.carte, self.mode_auto, self.mode_manuel = carte, mode, None
            self.version += 1
        try:
            FICHIER_PARTIE.write_text(f"{carte or ''}|{mode or ''}", encoding="utf-8")
        except Exception:
            pass
        log.info(f"(partie detectee : {CARTES_FR.get(carte, carte)} - {NOMS_FR.get(mode, mode)})")
        return True

    def suivant(self):
        """Clic dans la fenetre : auto -> Normal -> Confinement -> Interdit -> auto."""
        with self.lock:
            ordre = [None] + list(MODES)
            i = ordre.index(self.mode_manuel) if self.mode_manuel in ordre else 0
            self.mode_manuel = ordre[(i + 1) % len(ordre)]
            self.version += 1

    def texte(self):
        mode = self.mode
        if not mode:
            return "Mode : ?  (clic pour choisir)"
        carte = f" \u00b7 {CARTES_FR.get(self.carte, self.carte)}" if self.carte else ""
        origine = "choisi" if self.mode_manuel else "auto"
        return f"Mode : {NOMS_FR.get(mode, mode)}{carte}  ({origine})"


# --- reconnaissance de la carte et du mode dans un texte lu a l'ecran ---------
_MOTS_CARTES = (("vallee deformee", "Distorted Valley"), ("distorted", "Distorted Valley"),
                ("ferme", "Farm"), ("farm", "Farm"), ("vallee", "Valley"), ("valley", "Valley"),
                ("arsenal", "Armory"), ("armurerie", "Armory"), ("armory", "Armory"),
                ("northridge", "Northridge"), ("station tv", "TV Station"),
                ("tv station", "TV Station"), ("station de television", "TV Station"),
                ("aeroport", "Airport"), ("airport", "Airport"))
_MOTS_MODES = (("interdit", "Forbidden"), ("forbidden", "Forbidden"),
               ("confinement", "Lockdown"), ("lockdown", "Lockdown"),
               ("infect", "Lockdown"), ("anomal", "Lockdown"), ("normal", "Normal"))


def lire_partie(texte):
    """(carte, mode) reconnus dans un texte d'ecran, ou (None, None).
    Il faut la carte ET le mode, pour ne pas se tromper sur un mot isole."""
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFD", texte.lower())
                if unicodedata.category(c) != "Mn")
    t = " ".join(t.split())
    carte = next((c for mot, c in _MOTS_CARTES if mot in t), None)
    mode = next((m for mot, m in _MOTS_MODES if mot in t), None)
    if "severe" in t or "grave" in t or "profond" in t or "deep" in t:
        if mode == "Lockdown" and ("infect" in t or "anomal" in t):
            mode = "Forbidden"                       # infection grave / anomalie profonde
    return (carte, mode) if carte and mode else (None, None)
