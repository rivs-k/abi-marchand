"""ABI - reconnaissance des objets du Field Merchant par le son.

Usage :
  python abi_son.py enregistrer <nom_objet>   # enregistre des exemples de son
  python abi_son.py tester                     # verifie si les sons sont distinguables
  python abi_son.py                            # mode normal : encadre au-dessus du jeu
  python abi_son.py ecouter                    # meme chose dans la console

Ctrl+C pour arreter.
"""
import sys
import time

# la console Windows ne sait pas ecrire certains caracteres (ex : ★)
for _flux in (sys.stdout, sys.stderr):
    try:
        _flux.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import threading
import collections
from pathlib import Path

import numpy as np
import soundcard as sc
import soundfile as sf
import librosa

SR = 48000
BLOC = 1024
DOSSIER = Path(__file__).parent / "sons"
SEUIL_FACTEUR = 4.0   # seuil = bruit de fond x ce facteur
SILENCE_FIN = 0.15    # secondes de silence pour terminer un son
DUREE_MAX = 1.5
DUREE_MIN = 0.05

CONFIG = Path(__file__).parent / "config.txt"
FPS_ECRAN = 12
SEUIL_DIFF = 25       # difference de luminosite (0-255) pour "pixel change"
MARGE_AVANT = 0.15    # s : image prise avant le debut du son
DELAI_APRES = 0.30    # s : attente apres le son avant l'image "apres"
SEUIL_ROUGE = 22      # rougeur minimale (R - max(G,B)) des cases surlignees
COLONNES_MARCHAND = 9  # la grille du marchand fait toujours 9 cases de large
LIGNES_MARCHAND = 30   # hauteur totale (il faut defiler pour voir le bas)
LIGNES_VISIBLES = 11   # lignes visibles sans defiler
FENETRE_AVANT = 1.0   # s : images analysees avant le debut du son
FENETRE_APRES = 0.8   # s : images analysees apres la fin du son


# ---------- Capture audio (son du PC, pas le micro) ----------

def micro_loopback():
    """Capture de la SORTIE audio par defaut (jamais un vrai micro)."""
    hp = sc.default_speaker()
    boucles = [m for m in sc.all_microphones(include_loopback=True)
               if getattr(m, "isloopback", False)]
    for m in boucles:
        if m.id == hp.id:
            break
    else:
        m = next((m for m in boucles if m.name == hp.name), None)
    if m is None:
        raise RuntimeError(f"Impossible de capter la sortie audio '{hp.name}'")
    print(f"Son capte depuis : {hp.name}")
    return m


def _capture_audio(sortie_q):
    """Thread : ecoute en continu (sans jamais bloquer) et met chaque son
    detecte dans la file, avec l'heure de fin."""
    import warnings
    warnings.filterwarnings("ignore", message="data discontinuity")
    mic = micro_loopback()
    n_sil = int(SILENCE_FIN * SR / BLOC)
    n_max = int(DUREE_MAX * SR / BLOC)
    with mic.recorder(samplerate=SR, channels=2, blocksize=BLOC) as rec:
        print("Calibrage du bruit de fond (1 s), ne touche a rien...")
        fond = [np.sqrt(np.mean(rec.record(BLOC).mean(axis=1) ** 2))
                for _ in range(int(SR / BLOC))]
        seuil = max(float(np.median(fond)), 1e-4) * SEUIL_FACTEUR
        print(f"Pret (seuil {seuil:.4f}).\n")
        actif, tampon, pre, silence = False, [], [], 0
        while True:
            bloc = rec.record(BLOC).mean(axis=1).astype(np.float32)
            rms = np.sqrt(np.mean(bloc ** 2))
            if not actif:
                pre = (pre + [bloc])[-2:]
                if rms > seuil:
                    actif, tampon, silence = True, pre[:], 0
            else:
                tampon.append(bloc)
                silence = silence + 1 if rms < seuil else 0
                if silence >= n_sil or len(tampon) >= n_max:
                    son = np.concatenate(tampon)
                    actif, pre = False, []
                    if len(son) / SR >= DUREE_MIN:
                        sortie_q.put((son, time.time()))


def evenements_t():
    """Renvoie (son, heure_de_fin) pour chaque son detecte."""
    import queue
    q = queue.Queue()
    threading.Thread(target=_capture_audio, args=(q,), daemon=True).start()
    while True:
        yield q.get()


def evenements():
    for son, _ in evenements_t():
        yield son


# ---------- Ecran : detection de la taille de l'objet deplace ----------

class Ecran(threading.Thread):
    """Capture l'ecran en continu et garde les ~2 dernieres secondes."""

    def __init__(self, conf=None, carte=None):
        super().__init__(daemon=True)
        self.conf = conf or {}
        self.carte = carte
        self.defil = collections.deque(maxlen=int(FPS_ECRAN * 5))
        self.souris = collections.deque(maxlen=400)      # (t, x, y) ~8 s a 50 Hz
        self._lectures = collections.deque(maxlen=4)     # dernieres lectures du defilement
        threading.Thread(target=self._suivre_souris, daemon=True).start()
        self.origine_ecran = (0, 0)
        self.buf = collections.deque(maxlen=int(FPS_ECRAN * 5))
        self.lock = threading.Lock()

    def run(self):
        import mss
        with mss.mss() as sct:
            ecran = sct.monitors[1]
            self.origine_ecran = (ecran["left"], ecran["top"])
            while True:
                t = time.time()
                img = np.asarray(sct.grab(ecran))[::2, ::2, :3].astype(np.int16)
                b, g, r = img[..., 0], img[..., 1], img[..., 2]   # mss = BGRA
                # cases rouges affichees pendant qu'on glisse un objet
                rouge = (r - np.maximum(g, b) > SEUIL_ROUGE) & (r > 40)
                defil = self._lire_defilement(img)
                ouvert = defil is not None and self._grille_visible(img)
                if self.carte is not None:
                    self.carte.maj_ouvert(ouvert)
                with self.lock:
                    self.buf.append((t, rouge))
                    self.defil.append((t, defil))
                if self.carte is not None and defil is not None:
                    self._lectures.append(defil)
                    if (len(self._lectures) == self._lectures.maxlen
                            and max(self._lectures) - min(self._lectures) < 0.06
                            and not self._glissement_en_cours(rouge)
                            and time.time() - self.carte.dernier > 1.0):
                        self.carte.maj_defilement(float(np.median(self._lectures)))
                time.sleep(max(0.0, 1 / FPS_ECRAN - (time.time() - t)))

    def image_a(self, t):
        """Derniere image prise avant l'instant t."""
        with self.lock:
            images = list(self.buf)
        if not images:
            return None
        avant = [g for (ti, g) in images if ti <= t]
        return avant[-1] if avant else images[0][1]

    def derniere(self):
        with self.lock:
            return self.buf[-1][1] if self.buf else None

    def _glissement_en_cours(self, rouge):
        """Cases rouges dans la grille du marchand = un objet est en train d'etre glisse."""
        try:
            gx, gy = int(self.conf["grille_x"]), int(self.conf["grille_y"])
            return rouge[gy:gy + 352, gx:gx + 300].sum() > 30
        except Exception:
            return False

    def _suivre_souris(self):
        while True:
            p = souris_windows()
            if p:
                self.souris.append((time.time(), p[0], p[1]))
            time.sleep(0.02)

    def souris_a(self, t):
        """Position (pixels reels) de la souris a l'instant t."""
        avant = [(x, y) for (ti, x, y) in list(self.souris) if ti <= t]
        return avant[-1] if avant else None

    def _lire_defilement(self, img):
        """Lignes defilees dans la grille du marchand, lues sur sa barre de
        defilement (curseur clair sur la piste sombre). None si invisible."""
        c = self.conf
        cellule = c.get("cellule")
        try:
            x = int(c.get("barre_x", 918))
            haut, bas = float(c.get("barre_haut", 95.5)), float(c.get("barre_bas", 443.5))
            visible = float(c.get("grille_visible", 348.5))
            col = img[int(haut):int(bas) + 1, x].mean(axis=1)
        except Exception:
            return None
        if not cellule or len(col) == 0:
            return None
        clair = col > 45
        if not clair.any():
            return None
        # plus longue suite de pixels clairs = le curseur
        meilleur, debut, cur = (0, 0), None, 0
        for i, v in enumerate(np.append(clair, False)):
            if v and debut is None:
                debut = i
            elif not v and debut is not None:
                if i - debut > meilleur[1] - meilleur[0]:
                    meilleur = (debut, i)
                debut = None
        h = meilleur[1] - meilleur[0]
        if h < 10 or h > (bas - haut) * 0.98:
            return None
        self.defil_en_bas = meilleur[1] >= len(col) - 3     # tout en bas de la liste
        return meilleur[0] * (visible / h) / cellule

    def _grille_visible(self, img):
        """Vrai si les lignes verticales de la grille du marchand sont a
        l'ecran (beaucoup plus claires que le milieu des cases)."""
        try:
            x0 = float(self.conf.get("grille_x", 626.5))
            y0 = int(self.conf.get("grille_y", 95))
            zone = img[y0 + 5:y0 + 340].mean(axis=2)
            milieux = zone[:, [int(round(x0 + 32 * k + 16)) for k in range(9)]].mean()
            lignes = max(zone[:, [int(round(x0 + 32 * k)) + dx for k in range(10)]].mean()
                         for dx in (0, 1, 2))
            return lignes - milieux > 12
        except Exception:
            return False

    def defilement_a(self, t):
        with self.lock:
            vals = [d for (ti, d) in self.defil if ti <= t and d is not None]
        return vals[-1] if vals else 0.0

    def images_entre(self, t0, t1):
        with self.lock:
            return [g for (ti, g) in self.buf if t0 <= ti <= t1]

    def zones_glissement(self, duree_son, t_fin):
        """Zones qui changent pendant que l'objet est glisse : chaque image
        de la periode est comparee a la premiere et a la derniere (objet en
        place avant et apres, puisqu'il revient a sa case)."""
        t_debut = t_fin - duree_son
        attente = t_fin + FENETRE_APRES - time.time()
        if attente > 0:
            time.sleep(attente)
        images = self.images_entre(t_debut - FENETRE_AVANT, t_fin + FENETRE_APRES)
        defil = self.carte.defil if self.carte is not None else self.defilement_a(t_debut)
        if len(images) < 3:
            return [], []
        debut, fin = images[0], images[-1]
        zones, rects = [], []
        for img in images[1:-1]:
            nouveau = img & ~debut
            if not nouveau.any():
                nouveau = img & ~fin
            for x, y, w, h in rectangles_rouges(nouveau, avec_position=True):
                zones.append((w, h))
                rects.append((x, y, w, h, defil))
        return zones, rects   # rects dans l'ordre du temps

    def avant_apres(self, duree_son, t_fin=None):
        """Images avant et apres le son (t_fin = heure de fin du son)."""
        t_fin = t_fin or time.time()
        avant = self.image_a(t_fin - duree_son - MARGE_AVANT)
        attente = t_fin + DELAI_APRES - time.time()
        if attente > 0:
            time.sleep(attente)
        return avant, self.image_a(t_fin + DELAI_APRES + 0.2)


def rectangles_rouges(masque, cote_min=12, avec_position=False):
    """Rectangles (largeur, hauteur) pleins de rouge dans le masque
    (ou (x, y, largeur, hauteur) si avec_position)."""
    from scipy import ndimage
    m = ndimage.binary_closing(masque, iterations=2)
    lab, _ = ndimage.label(m)
    zones = []
    for sl in ndimage.find_objects(lab):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if min(w, h) >= cote_min and m[sl].mean() >= 0.85:
            zones.append((sl[1].start, sl[0].start, w, h) if avec_position else (w, h))
    return zones


def zones_changees(avant, apres, cellule_min=12):
    """Rectangles (largeur, hauteur) en pixels des zones qui ont change."""
    from scipy import ndimage
    if avant is None or apres is None:
        return []
    d = np.abs(avant.astype(np.int16) - apres.astype(np.int16)) > SEUIL_DIFF
    d = ndimage.binary_closing(d, iterations=3)
    lab, _ = ndimage.label(d)
    zones = []
    for sl in ndimage.find_objects(lab):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if min(h, w) >= cellule_min:
            zones.append((w, h))
    return zones


def taille_objet(zones, cellule):
    """Taille 'AxB' (A<=B) de l'objet glisse : la plus grande zone rouge
    entiere vue (une partie des cases peut sortir de la grille)."""
    meilleure, aire = None, 0
    for w, h in zones:
        if min(w, h) < 0.6 * cellule:
            continue
        tw, th = w / cellule, h / cellule
        rw, rh = round(tw), round(th)
        if rw < 1 or rh < 1 or max(rw, rh) > 6:
            continue
        if abs(tw - rw) > 0.3 or abs(th - rh) > 0.3:
            continue
        if rw * rh > aire:
            a, b = sorted((rw, rh))
            meilleure, aire = f"{a}x{b}", rw * rh
    return meilleure


CONFIG_DEFAUT = {"ressemblance_min": 70.0}


def lire_config():
    conf = dict(CONFIG_DEFAUT)
    if CONFIG.exists():
        for ligne in CONFIG.read_text(encoding="utf-8").splitlines():
            if "=" in ligne and not ligne.strip().startswith("#"):
                k, v = ligne.split("=", 1)
                try:
                    conf[k.strip()] = float(v.strip())
                except ValueError:
                    pass
    return conf


def ecrire_config(conf):
    lignes = ["# ressemblance_min : % minimum pour afficher un resultat (0-100)",
              "# cellule : taille d'une case en pixels (auto, supprime la ligne pour refaire)"]
    lignes += [f"{k}={v:g}" for k, v in conf.items()]
    CONFIG.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def lire_cellule():
    return lire_config().get("cellule")


def objet_a_bouge(avant, apres):
    """Vrai si une zone de la taille d'un objet a change (pas tout l'ecran)."""
    if avant is None or apres is None:
        return False
    limite = 0.45 * min(avant.shape)
    return any(max(w, h) <= limite for w, h in zones_changees(avant, apres, cellule_min=25))


# ---------- Empreinte sonore ----------

def empreinte(son, sr=SR):
    y = librosa.resample(np.asarray(son, dtype=np.float32), orig_sr=sr, target_sr=22050)
    y, _ = librosa.effects.trim(y, top_db=30)
    if len(y) < 2048:
        y = np.pad(y, (0, 2048 - len(y)))
    m = librosa.feature.mfcc(y=y, sr=22050, n_mfcc=20, n_fft=1024, hop_length=256)[1:]
    d = librosa.feature.delta(m, width=3) if m.shape[1] >= 3 else np.zeros_like(m)
    c = librosa.feature.spectral_centroid(y=y, sr=22050, n_fft=1024, hop_length=256)
    return np.concatenate([m.mean(1), m.std(1), np.abs(d).mean(1),
                           [np.log(c.mean() + 1)], [np.log(len(y) / 22050)]])


def charger_biblio():
    X, y = [], []
    # sons/<nom>.wav  -> nom = nom du fichier
    # sons/<nom>/*.wav -> nom = nom du dossier
    fichiers = [(w, w.stem) for w in sorted(DOSSIER.glob("*.wav"))]
    fichiers += [(w, w.parent.name) for w in sorted(DOSSIER.glob("*/*.wav"))]
    for wav, nom in fichiers:
        son, sr = sf.read(wav, dtype="float32")
        if son.ndim > 1:
            son = son.mean(axis=1)
        X.append(empreinte(son, sr))
        y.append(nom)
    return np.array(X), np.array(y)


def classer(f, X, y, mu, sd, k=3, exclure=None):
    Z, z = (X - mu) / sd, (f - mu) / sd
    d = np.linalg.norm(Z - z, axis=1)
    if exclure is not None:
        d[exclure] = np.inf
    idx = np.argsort(d)[:k]
    votes = {}
    for i in idx:
        if np.isfinite(d[i]):
            votes[y[i]] = votes.get(y[i], 0) + 1 / (d[i] + 1e-6)
    meilleur = max(votes, key=votes.get)
    return meilleur, votes[meilleur] / sum(votes.values()), d[idx[0]]


def preparer():
    X, y = charger_biblio()
    if len(set(y)) < 2:
        sys.exit("Il faut au moins 2 objets enregistres (python abi_son.py enregistrer <nom>).")
    mu, sd = X.mean(0), X.std(0) + 1e-8
    return X, y, mu, sd


def charger_sons():
    """[(nom, signal)] : sons/<nom>.wav et sons/<nom>/*.wav"""
    fichiers = [(w, w.stem) for w in sorted(DOSSIER.glob("*.wav"))]
    fichiers += [(w, w.parent.name) for w in sorted(DOSSIER.glob("*/*.wav"))]
    sons = []
    for wav, nom in fichiers:
        x, sr = sf.read(wav, dtype="float32")
        if x.ndim > 1:
            x = x.mean(axis=1)
        if sr != SR:
            x = librosa.resample(x, orig_sr=sr, target_sr=SR)
        sons.append((nom, x.astype(np.float64)))
    return sons


def correlation(x, y):
    """Ressemblance 0-1 : le plus court glisse dans le plus long."""
    if len(x) > len(y):
        x, y = y, x
    ex = float((x ** 2).sum())
    if ex <= 0:
        return 0.0
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)[:len(y)]
    cs = np.concatenate([[0.0], np.cumsum(y ** 2)])
    k = np.arange(len(y))
    e = cs[np.minimum(k + len(x), len(y))] - cs[k]
    return float(np.max(c / np.sqrt(ex * np.maximum(e, 1e-12))))


def reconnaitre(son, biblio):
    """(nom, ressemblance 0-1) du son le plus proche."""
    x = son.astype(np.float64)
    meilleur = max(((nom, correlation(x, y)) for nom, y in biblio), key=lambda t: t[1])
    return meilleur


# ---------- Commandes ----------

def cmd_enregistrer(nom):
    dossier = DOSSIER / nom
    dossier.mkdir(parents=True, exist_ok=True)
    n = len(list(dossier.glob("*.wav")))
    print(f"Deplace l'objet '{nom}' plusieurs fois (10 a 20 fois ideal), dans un endroit calme.")
    for son in evenements():
        n += 1
        sf.write(dossier / f"{int(time.time() * 1000)}.wav", son, SR)
        print(f"  son {n} enregistre ({len(son) / SR:.2f} s)")


def cmd_video():
    dossier = Path(__file__).parent / "sons_video"
    dossier.mkdir(exist_ok=True)
    n = len(list(dossier.glob("*.wav")))
    print("Lance la video maintenant (coupe les autres sons du PC).")
    for son in evenements():
        n += 1
        sf.write(dossier / f"{n:03d}.wav", son, SR)
        print(f"  son {n:03d} capture ({len(son) / SR:.2f} s)")


def cmd_apprendre(par_objet=6):
    """Enregistre les sons d'objets connus (inventaire hors raid) et les
    range dans sons/<son N>/ grace a objets.txt."""
    import difflib
    table = charger_objets()
    objet_vers_son = {}
    for son_nom, tailles in table.items():
        for liste in tailles.values():
            for o in liste:
                objet_vers_son[o.lower()] = son_nom
    if not objet_vers_son:
        sys.exit("objets.txt est vide.")
    flux = evenements_t()
    print("Mode apprentissage. Laisse le jeu ouvert sur ton inventaire (hors raid).")
    while True:
        saisie = input("\nNom de l'objet (Entree vide pour finir) : ").strip().lower()
        if not saisie:
            break
        noms = list(objet_vers_son)
        propres = {n: n.replace("★", "").strip() for n in noms}
        trouves = [n for n in noms if saisie in propres[n]]
        if not trouves:
            trouves = difflib.get_close_matches(saisie, noms, n=3, cutoff=0.5)
            trouves = [n for n in noms if n in trouves or
                       difflib.get_close_matches(saisie, propres[n].split(), n=1, cutoff=0.75)]
        if not trouves:
            print("  Objet introuvable dans objets.txt, reessaie (nom anglais).")
            continue
        if len(trouves) > 1:
            for k, n in enumerate(trouves[:9], 1):
                print(f"   {k}. {propres[n]} ({objet_vers_son[n]})")
            choix = input("  Numero de l'objet : ").strip()
            if not choix.isdigit() or not 1 <= int(choix) <= min(9, len(trouves)):
                continue
            objet = trouves[int(choix) - 1]
        else:
            objet = trouves[0]
        if input(f"  C'est bien {propres[objet]} ? (o/n) ").strip().lower() not in ("o", "oui", "y", ""):
            continue
        son_nom = objet_vers_son[objet]
        print(f"  -> {propres[objet]} ({son_nom}). Glisse-le {par_objet // 2} fois "
              f"(prise + lacher = 2 sons).")
        dossier = DOSSIER / son_nom
        dossier.mkdir(parents=True, exist_ok=True)
        debut, n = time.time(), 0
        for son, t_fin in flux:
            if t_fin < debut:
                continue          # sons faits pendant la saisie : ignores
            n += 1
            propre = "".join(c for c in objet if c.isalnum() or c == " ").strip()
            nom_f = f"jeu_{propre.replace(' ', '_')}_{int(t_fin * 1000)}.wav"
            sf.write(dossier / nom_f, son, SR)
            print(f"  son {n}/{par_objet} enregistre ({len(son) / SR:.2f} s)")
            if n >= par_objet:
                break
    print("Termine.")


def cmd_tester():
    X, y, mu, sd = preparer()
    ok = {}
    for i in range(len(X)):
        pred, _, _ = classer(X[i], X, y, mu, sd, exclure=i)
        ok.setdefault(y[i], []).append(pred == y[i])
    print("Taux de reconnaissance par objet :")
    for nom, r in sorted(ok.items()):
        print(f"  {nom:25s} {100 * np.mean(r):5.1f} %  ({len(r)} sons)")
    print(f"\nGlobal : {100 * np.mean([v for r in ok.values() for v in r]):.1f} %")
    print("Proche de 100 % = sons distincts. Faible = le jeu utilise le meme son pour ces objets.")


def charger_objets():
    """objets.txt : 'son | objet | taille' -> {son: {taille: [objets]}}"""
    f = Path(__file__).parent / "objets.txt"
    table = {}
    if not f.exists():
        return table
    for ligne in f.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        parts = [p.strip() for p in ligne.split("|")]
        if len(parts) != 3:
            continue
        son, objet, taille = parts
        dims = sorted(int(v) for v in taille.lower().split("x"))
        cle = f"{dims[0]}x{dims[1]}"
        table.setdefault(son.lower(), {}).setdefault(cle, []).append(objet)
    return table


# ---------- Description de la cargaison (texte en haut de la case) ----------

def norm(nom):
    return nom.replace("★", "").replace('"', "").strip().lower()


def charger_cargaisons():
    """cargaisons.json : type -> {objet: % de chance} (source : abibuilder)."""
    import json
    f = Path(__file__).parent / "cargaisons.json"
    try:
        brut = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {t: {norm(o): p for o, p in d.items()} for t, d in brut.items()}


def infos_objets():
    """norm(nom) -> (nom affiche, son, taille, rouge) depuis objets.txt."""
    f = Path(__file__).parent / "objets.txt"
    infos = {}
    if not f.exists():
        return infos
    for ligne in f.read_text(encoding="utf-8").splitlines():
        parts = [p.strip() for p in ligne.split("|")]
        if len(parts) != 3 or ligne.lstrip().startswith("#"):
            continue
        son, objet, taille = parts
        a, b = sorted(int(v) for v in taille.lower().split("x"))
        infos[norm(objet)] = (objet.replace("★", "").strip(), son.lower(), f"{a}x{b}", "★" in objet)
    return infos


def type_cargaison(texte):
    """Texte francais de la case -> type de cargaison (nom anglais du site)."""
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFD", texte.lower())
                if unicodedata.category(c) != "Mn")
    t = " ".join(t.split())          # le texte est souvent coupe sur plusieurs lignes
    rare, peu = "rare" in t, "peu comm" in t
    if "myster" in t or "cargaison" in t:
        return "Rare Mystery Cargo" if rare else "Uncommon Mystery Cargo" if peu else "Mystery Cargo"
    if "collection" in t:
        return "Rare Collectibles" if rare else "Uncommon Collectibles" if peu else "Collectibles"
    if "medic" in t:
        return "Rare Medical Supplies" if rare else "Medical Supplies"
    if "milit" in t:
        return "Uncommon Military Items" if peu else "Military Items"
    for mot, typ in (("inflam", "Flammables"), ("construct", "Building Materials"),
                     ("informat", "Computer Parts"), ("ordinat", "Computer Parts"),
                     ("energ", "Energy Items"), ("outil", "Tools"), ("menag", "Household Items"),
                     ("papier", "Paper"), ("instrument", "Instruments"),
                     ("electron", "Electronics")):
        if mot in t:
            return typ
    return None


def lire_texte_case(rect, origine_ecran, cellule):
    """Capture le haut de la case de l'objet (pixels reels) et lit son texte
    avec la reconnaissance de texte de Windows. '' si impossible."""
    try:
        import mss
        from PIL import Image, ImageOps
        import winocr
    except Exception:
        return ""
    x, y, w, h = rect[:4]
    ox, oy = origine_ecran
    zone = {"left": int(ox + x * 2), "top": int(oy + y * 2),
            "width": int(w * 2), "height": int(min(h * 2, cellule * 2 * 0.8))}
    try:
        with mss.mss() as sct:
            brut = sct.grab(zone)
        img = Image.frombytes("RGB", brut.size, brut.rgb).convert("L")
        img = ImageOps.invert(img).resize((img.width * 3, img.height * 3))
        if hasattr(winocr, "recognize_pil_sync"):
            res = winocr.recognize_pil_sync(img, "fr")
            return res["text"] if isinstance(res, dict) else getattr(res, "text", "")
        import asyncio
        return asyncio.run(winocr.recognize_pil(img, "fr")).text
    except Exception as e:
        print(f"(lecture du texte impossible : {e})")
        return ""


def lire_texte_image(img_rgb):
    """Texte d'un morceau d'ecran (tableau RGB) par l'OCR de Windows."""
    try:
        from PIL import Image, ImageOps
        import winocr
        im = Image.fromarray(np.ascontiguousarray(img_rgb[:, :, ::-1]).astype(np.uint8)).convert("L")
        im = ImageOps.invert(im).resize((im.width * 3, im.height * 3))
        if hasattr(winocr, "recognize_pil_sync"):
            res = winocr.recognize_pil_sync(im, "fr")
            return res["text"] if isinstance(res, dict) else getattr(res, "text", "")
        import asyncio
        return asyncio.run(winocr.recognize_pil(im, "fr")).text
    except Exception:
        return ""


DOSSIER_ICONES = Path(__file__).parent / "icones"


def ids_icones():
    """norm(nom) -> id de l'image (icones.txt)."""
    f = Path(__file__).parent / "icones.txt"
    ids = {}
    if f.exists():
        for ligne in f.read_text(encoding="utf-8").splitlines():
            if "|" in ligne:
                nom, i = ligne.rsplit("|", 1)
                ids[norm(nom)] = i.strip()
    return ids


def telecharger_icones():
    """Recupere une fois pour toutes les images des objets (en arriere-plan)."""
    import urllib.request
    DOSSIER_ICONES.mkdir(exist_ok=True)
    for i in set(ids_icones().values()):
        cible = DOSSIER_ICONES / f"{i}.png"
        if cible.exists():
            continue
        for url in (f"https://hexaov91.github.io/abi-assets/image/Normal/{i}.png",
                    f"https://abibuilder.com/images/merchant/{i}.png"):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    cible.write_bytes(r.read())
                break
            except Exception:
                continue


def candidats(son, taille, typ, infos, cargaisons, sons_connus):
    """Objets possibles [(nom, %, rouge)] tries par probabilite.
    son = groupe reconnu ou None (alors : aucun des sons connus)."""
    if typ and typ in cargaisons:
        base = dict(cargaisons[typ])
    else:
        base = {n: 1.0 for n in infos}
    liste = []
    for n, p in base.items():
        if n not in infos:
            continue
        nom, groupe, t, rouge = infos[n]
        if son is not None and groupe != son:
            continue
        if son is None and groupe in sons_connus:
            p *= 0.1        # son non reconnu : peu probable que ce soit un de ces objets
        liste.append((nom, t, p, rouge))
    if taille and any(t == taille for _, t, _, _ in liste):
        liste = [l for l in liste if l[1] == taille]
    total = sum(p for _, _, p, _ in liste) or 1
    liste = [(nom, 100 * p / total, rouge) for nom, _, p, rouge in liste]
    return sorted(liste, key=lambda l: -l[1])


TYPES_FR = {"Flammables": "Objets inflammables", "Building Materials": "Materiaux de construction",
            "Computer Parts": "Pieces informatiques", "Energy Items": "Objets energetiques",
            "Tools": "Outils", "Household Items": "Articles menagers", "Paper": "Papier",
            "Medical Supplies": "Fournitures medicales", "Rare Medical Supplies": "Fournitures medicales rares",
            "Collectibles": "Objets de collection", "Uncommon Collectibles": "Collection peu commune",
            "Rare Collectibles": "Collection rare", "Instruments": "Instruments",
            "Military Items": "Objets militaires", "Uncommon Military Items": "Militaire peu commun",
            "Electronics": "Electronique", "Mystery Cargo": "Cargaison mystere",
            "Uncommon Mystery Cargo": "Cargaison mystere peu commune",
            "Rare Mystery Cargo": "Cargaison mystere rare"}


def resultat(nom, conf, objets, taille=None):
    """Texte du resultat (plusieurs lignes)."""
    entete = f"{nom}  ({100 * conf:.0f} %)"
    if taille:
        entete += f"  -  taille {taille}"
    lignes = [entete]
    tailles = objets.get(nom.lower())
    if not tailles:
        return "\n".join(lignes)
    if taille and taille in tailles:
        liste = tailles[taille]
        if len(liste) == 1:
            lignes.append(f"==> {liste[0]}")
        else:
            lignes.append("==> " + " / ".join(liste))
        return "\n".join(lignes)
    for cle in sorted(tailles, key=lambda t: [int(v) for v in t.split("x")]):
        lignes.append(f"{cle} : {', '.join(tailles[cle])}")
    return "\n".join(lignes)


def afficher(nom, conf, objets, taille=None):
    print(resultat(nom, conf, objets, taille))


def deviner_cellule(zones, tailles_possibles):
    """Calibration auto : taille d'une case deduite des zones qui ont change
    et des tailles possibles pour le son reconnu. None si ambigu."""
    tailles = [sorted(int(v) for v in t.split("x")) for t in tailles_possibles]
    if not zones or not tailles:
        return None
    valeurs = []
    for w, h in set(zones):
        pw, ph = sorted((w, h))
        cands = []
        for a, b in tailles:
            ca, cb = pw / a, ph / b
            if abs(ca - cb) <= 0.1 * (ca + cb) / 2 and 10 <= ca <= 200:
                cands.append((ca + cb) / 2)
        if cands and max(cands) - min(cands) <= 0.1 * min(cands):
            valeurs.append(float(np.mean(cands)))
    if not valeurs:
        return None
    m = float(np.median(valeurs))
    proches = [v for v in valeurs if abs(v - m) <= 0.1 * m]
    return float(np.mean(proches)) if len(proches) * 2 >= len(valeurs) else None


def nom_court(nom):
    return nom.replace("★", "").replace('"', "").strip()


class Carte:
    """Objets du marchand reperes, case par case, sur la grille du marchand.
    Coordonnees en demi-resolution, relatives a l'ecran capture."""

    def __init__(self, grille=None):
        self.lock = threading.Lock()
        self.objets = {}          # (col, ligne) -> (larg, haut, texte, rouge)
        self.grille = grille      # (x0, y0, colonnes, lignes) ou None
        self.version = 0
        self.dernier = 0.0
        self.defil = 0.0          # lignes defilees actuellement
        self.dispo = {}           # (col, ligne) -> (larg, haut, type, texte) vus a l'ecran
        self.details = {}         # (col, ligne) -> [(nom, %, rouge)] objets probables
        self.memo = {}            # (col, ligne) -> meilleure identification obtenue
        self.valide = False       # grille confirmee par le joueur
        self.a_confirmer = False  # une lecture stable attend la confirmation
        self.lignes_ok = set()    # lignes verrouillees
        self.ouvert = False       # marchand a l'ecran ?
        self.ferme_depuis = 0.0
        self._vu = self._pas_vu = 0

    def maj_ouvert(self, vu):
        """Marchand ouvert / ferme, avec un petit delai anti-clignotement."""
        if vu:
            self._vu, self._pas_vu = self._vu + 1, 0
        else:
            self._vu, self._pas_vu = 0, self._pas_vu + 1
        if not self.ouvert and self._vu >= 4:
            if time.time() - self.ferme_depuis > 120:    # autre marchand : carte neuve
                self.vider()
            self.ouvert = True
            with self.lock:
                self.version += 1
        elif self.ouvert and self._pas_vu >= 12:
            self.ouvert = False
            self.ferme_depuis = time.time()
            with self.lock:
                self.version += 1

    def maj_defilement(self, d):
        if abs(d - self.defil) >= 0.25:
            with self.lock:
                self.defil = d
                self.version += 1

    def vider(self):
        with self.lock:
            self.objets.clear()
            self.dispo.clear()
            self.memo.clear()
            self.lignes_ok.clear()
            self.valide = self.a_confirmer = False
            self.version += 1

    def confirmer(self, lig_haut, n_lignes):
        with self.lock:
            self.valide, self.a_confirmer = True, False
            self.lignes_ok |= set(range(lig_haut, lig_haut + n_lignes))
            self.version += 1

    def refaire(self):
        with self.lock:
            self.memo.clear()
            self.objets.clear()
            self.dispo.clear()
            self.lignes_ok.clear()
            self.valide = self.a_confirmer = False
            self.version += 1

    def maj_dispo(self, vus, lig_haut, n_lignes):
        """Ajoute les objets nouvellement lus. N'efface jamais rien : un glissement,
        une infobulle ou un faux defilement ne peuvent plus faire disparaitre d'objet
        (seuls 'Non, refaire' ou un nouveau marchand remettent a zero)."""
        with self.lock:
            ajout = False
            for (c, l), v in sorted(vus.items(), key=lambda kv: kv[0][1]):
                if any(c2 < c + v[0] and c < c2 + w2 and l2 < l + v[1] and l < l2 + h2
                       for (c2, l2), (w2, h2, _, _) in self.dispo.items()):
                    continue                      # chevauche un objet deja connu
                self.dispo[(c, l)] = v
                ajout = True
            if not self.valide and self.dispo:
                self.a_confirmer = True
            self.vue = (lig_haut, n_lignes)
            if ajout:
                self.version += 1

    def objet_en(self, col, lig):
        """Objet repere qui couvre la case (col, lig) -> ((c, l), (larg, haut, type, texte))."""
        with self.lock:
            for (c, l), v in self.dispo.items():
                if c <= col < c + v[0] and l <= lig < l + v[1]:
                    return (c, l), v
        return None

    def position(self, rects, cellule, taille=None):
        """Case (col, lig, larg, haut) de la zone rouge d'origine, ou None."""
        if not rects or not cellule or not self.grille:
            return None
        x0, y0, nc, nl = self.grille
        for x, y, w, h, defil in rects:
            lc, hc = round(w / cellule), round(h / cellule)
            if lc < 1 or hc < 1:
                continue
            if taille and f"{min(lc, hc)}x{max(lc, hc)}" != taille:
                continue
            if (y - y0) / cellule + hc > LIGNES_VISIBLES + 0.5:
                continue
            col, lig = round((x - x0) / cellule), round((y - y0) / cellule + defil)
            if col < 0 or lig < 0 or col + lc > nc or lig + hc > nl:
                continue
            return col, lig, lc, hc
        return None

    def placer(self, col, lig, lc, hc, texte, rouge, cands=None):
        self.dernier = time.time()
        with self.lock:
            self.details[(col, lig)] = list(cands or [])[:3]
            for (c, l), (lw, lh, _, _) in list(self.objets.items()):
                if c < col + lc and col < c + lw and l < lig + hc and lig < l + lh:
                    del self.objets[(c, l)]
            self.objets[(col, lig)] = (lc, hc, texte, rouge)
            self.version += 1

    def regler_grille(self, grille):
        with self.lock:
            self.grille = grille
            self.objets.clear()
            self.version += 1

    def ajouter(self, rects, cellule, taille, texte, rouge, cands=None):
        """Place l'objet a la premiere zone rouge complete apparue dans la
        grille du marchand (= sa case, avant que la souris ne bouge)."""
        if not rects or not cellule or not self.grille:
            return
        if time.time() - self.dernier > 300:      # 5 min sans glisser : nouveau marchand
            self.vider()
        self.dernier = time.time()
        x0, y0, nc, nl = self.grille
        for x, y, w, h, defil in rects:
            lc, hc = round(w / cellule), round(h / cellule)
            if lc < 1 or hc < 1:
                continue
            if taille and f"{min(lc, hc)}x{max(lc, hc)}" != taille:
                continue
            if (y - y0) / cellule + hc > LIGNES_VISIBLES + 0.5:
                continue                           # sous la partie visible
            col, lig = round((x - x0) / cellule), round((y - y0) / cellule + defil)
            if col < 0 or lig < 0 or col + lc > nc or lig + hc > nl:
                continue                           # hors de la grille du marchand
            break
        else:
            return
        with self.lock:
            for (c, l), (lw, lh, _, _) in list(self.objets.items()):   # meme objet re-glisse
                if c < col + lc and col < c + lw and l < lig + hc and lig < l + lh:
                    del self.objets[(c, l)]
            self.details[(col, lig)] = list(cands or [])[:3]
            self.objets[(col, lig)] = (lc, hc, texte, rouge)
            self.version += 1

    def copie(self):
        with self.lock:
            return (self.version, dict(self.objets), self.grille, self.defil, dict(self.dispo),
                    self.a_confirmer and not self.valide, dict(self.details))


def analyser_grille(gris, case=64, colonnes=9, seuil_occupe=12, seuil_bord=48):
    """gris : image (H, W) de la zone de la grille (W = colonnes*case), pixels reels.
    Renvoie (decalage_y, objets) ; objets = [(col, lig, larg, haut)] en cases,
    lig compte depuis la premiere ligne entiere visible (a decalage_y pixels du haut)."""
    H, W = gris.shape
    prof = np.median(gris, axis=1)     # la mediane ignore le texte des cases
    phase = max(range(case), key=lambda p: prof[p::case].mean())   # lignes horizontales
    if phase > case - 8:
        phase -= case          # ligne juste au-dessus du bord : decalage negatif
    y0 = max(phase, 0)
    nl = (H - y0 - 2) // case
    if nl <= 0:
        return phase, []
    occ = np.zeros((nl, colonnes), bool)
    for r in range(nl):
        for c in range(colonnes):
            cel = gris[y0 + r*case + 8:y0 + (r+1)*case - 8, c*case + 8:(c+1)*case - 8]
            occ[r, c] = cel.mean() > seuil_occupe
    def bord_v(r, c):   # luminosite de la ligne entre colonnes c et c+1 (ligne r)
        x = (c + 1) * case
        bande = gris[y0 + r*case + 6:y0 + r*case + 58, max(0, x-2):x+3].max(axis=1)
        return np.percentile(bande, 30)   # un vrai bord est clair sur toute sa hauteur
    def bord_h(r, c):   # luminosite de la ligne entre lignes r et r+1 (colonne c)
        y = y0 + (r + 1) * case
        bande = gris[y-2:y+3, c*case + 6:(c+1)*case - 6].max(axis=0)
        return np.percentile(bande, 30)
    parent = {}
    def trouve(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for r in range(nl):
        for c in range(colonnes):
            if occ[r, c]: parent[(r, c)] = (r, c)
    for r in range(nl):
        for c in range(colonnes):
            if not occ[r, c]: continue
            if c + 1 < colonnes and occ[r, c+1] and bord_v(r, c) < seuil_bord:
                parent[trouve((r, c+1))] = trouve((r, c))
            if r + 1 < nl and occ[r+1, c] and bord_h(r, c) < seuil_bord:
                parent[trouve((r+1, c))] = trouve((r, c))
    groupes = {}
    for k in parent:
        groupes.setdefault(trouve(k), []).append(k)
    objets = []
    for cel in groupes.values():
        rs = [r for r, _ in cel]; cs = [c for _, c in cel]
        objets.append((min(cs), min(rs), max(cs) - min(cs) + 1, max(rs) - min(rs) + 1))
    return phase, sorted(objets, key=lambda o: (o[1], o[0]))


def detecter_grille(gris, case=64, colonnes=9):
    """Cherche la grille du marchand sur tout l'ecran (pixels reels).
    Renvoie (x0, y0) du coin haut-gauche de la zone visible, ou None."""
    H, W = gris.shape
    if W < colonnes * case + 40 or H < 400:
        return None
    haut, bas = int(H * 0.15), int(H * 0.8)
    prof = np.median(gris[haut:bas], axis=0)
    prof2 = np.maximum(prof[:-1], prof[1:])          # lignes de 1 a 2 pixels
    larg = colonnes * case
    xs = np.arange(0, W - larg - 12)
    lignes = np.mean([prof2[xs + case * k] for k in range(colonnes + 1)], axis=0)
    milieux = np.mean([prof[xs + case * k + case // 2] for k in range(colonnes)], axis=0)
    score = lignes - milieux
    x0 = int(xs[np.argmax(score)])
    if score.max() < 15:
        return None
    # barre de defilement a droite de la grille : sa piste donne le haut de la zone visible
    sx = x0 + larg + 7
    col = gris[:, sx - 2:sx + 3].max(axis=1)
    clair = col > 14
    debut, meilleur = None, (0, 0)
    for y, v in enumerate(np.append(clair, False)):
        if v and debut is None:
            debut = y
        elif not v and debut is not None:
            if y - debut > meilleur[1] - meilleur[0]:
                meilleur = (debut, y)
            debut = None
    if not (case * 4 <= meilleur[1] - meilleur[0] <= case * 14):
        return None
    return x0, meilleur[0] - 1, meilleur[1] - meilleur[0]


def scanner_marchand(carte, ecran, conf, infos, cargaisons):
    """Tant que le marchand est ouvert : repere les objets de la grille
    (position, taille) et lit leur description, sans attendre qu'on les glisse."""
    import mss
    cache_textes = {}
    precedent = None
    dernier_cherche = 0.0
    with mss.mss() as sct:
        while True:
            time.sleep(0.8)
            try:
                # marchand ferme : chercher ou se trouve sa grille a l'ecran
                if not carte.ouvert and time.time() - dernier_cherche > 2:
                    dernier_cherche = time.time()
                    ecr = sct.monitors[1]
                    plein = np.asarray(sct.grab(ecr))[:, :, :3].mean(axis=2)
                    trouve = detecter_grille(plein)
                    if trouve:
                        x0, y0, haut = trouve
                        gx, gy = x0 / 2, y0 / 2
                        if (abs(gx - conf.get("grille_x", -99)) > 1 or
                                abs(gy - conf.get("grille_y", -99)) > 1):
                            # hauteur visible fixe (11 lignes moins le bord) : la piste
                            # de la barre peut etre mal vue si elle est sombre par endroits
                            conf.update(grille_x=gx, grille_y=gy, barre_x=round((x0 + 583) / 2),
                                        barre_haut=(y0 + 1) / 2, barre_bas=(y0 + 697) / 2,
                                        grille_visible=348.0)
                            ecrire_config(conf)
                            carte.regler_grille((gx, gy, COLONNES_MARCHAND, LIGNES_MARCHAND))
                            print(f"(grille du marchand trouvee en {x0},{y0})")
                if not carte.ouvert or not carte.grille or time.time() - carte.dernier < 1.5:
                    continue
                cellule = conf.get("cellule")
                if not cellule:
                    continue
                gx, gy = carte.grille[0], carte.grille[1]
                ox, oy = ecran.origine_ecran
                case = int(round(cellule * 2))
                zone = {"left": int(ox + gx * 2), "top": int(oy + gy * 2),
                        "width": case * COLONNES_MARCHAND, "height": case * LIGNES_VISIBLES + 4}
                img = np.asarray(sct.grab(zone))[:, :, :3]
                b, v, r = (img[:, :, k].astype(np.int16) for k in range(3))
                if ((r - np.maximum(v, b)) > SEUIL_ROUGE).sum() > 200:
                    precedent = None              # objet en cours de glissement : on attend
                    continue
                gris = img.mean(axis=2)
                phase, objets = analyser_grille(gris, case)
                defil = carte.defil
                y0 = max(phase, 0)
                nl_vis = (gris.shape[0] - y0 - 2) // case
                vus = {}
                for col, lig, larg, haut in objets:
                    if lig + haut >= nl_vis and not getattr(ecran, "defil_en_bas", False):
                        continue                  # touche le bas : peut continuer sous l'ecran
                    coupe = lig == 0 and (phase > 2 or defil > 0.1)   # haut peut-etre cache
                    lig_abs = int(round(defil + lig + phase / case))
                    cle = (col, lig_abs, larg, haut)
                    if cle not in cache_textes:
                        ytxt = y0 + lig * case
                        bandeau = img[ytxt + 2:ytxt + 40, col * case + 2:(col + larg) * case - 2]
                        texte = lire_texte_image(bandeau)
                        cache_textes[cle] = (texte, type_cargaison(texte) if texte else None)
                    texte, typ = cache_textes[cle]
                    if coupe and not typ:
                        continue
                    vus[(col, lig_abs)] = (larg, haut, typ, texte)
                premiere = int(round(defil + phase / case))    # 1re ligne entiere visible
                cle_scan = (sorted(vus.items()), premiere)
                if cle_scan == precedent:           # 2 lectures identiques : fiable
                    carte.maj_dispo(vus, premiere, nl_vis)
                precedent = cle_scan
            except Exception as e:
                print(f"(scan grille : {e})")


def choisir_rect(rects, cellule, taille):
    """Zone rouge de la case d'origine de l'objet (premiere zone complete)."""
    if not rects:
        return None
    if cellule and taille:
        for r in rects:
            lc, hc = round(r[2] / cellule), round(r[3] / cellule)
            if f"{min(lc, hc)}x{max(lc, hc)}" == taille:
                return r
    return rects[0]


def souris_windows():
    """Position de la souris (pixels reels), ou None hors Windows."""
    try:
        import ctypes
        from ctypes import wintypes
        p = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y
    except Exception:
        return None


def touche_appuyee(code):
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000)
    except Exception:
        return False


class ReglageGrille:
    """Reglage de la grille : bouton dans l'encadre, puis souris immobile
    2 s sur le coin haut-gauche, puis 2 s sur le coin bas-droite.
    (Le clavier n'est pas lisible quand le jeu a le focus.)"""

    def __init__(self, carte, ecran, sortie, conf):
        self.carte, self.ecran, self.sortie, self.conf = carte, ecran, sortie, conf
        self.actif = False
        self.zone_fenetre = None     # (x0, y0, x1, y1) de l'encadre, a eviter

    def demarrer(self):
        if self.actif:
            return
        if not self.conf.get("cellule"):
            self.sortie("Glisse d'abord un objet du marchand\n(reglage de la taille des cases).")
            return
        self.actif = True
        threading.Thread(target=self._tourner, daemon=True).start()

    def _attendre_coin(self, texte):
        self.sortie(texte)
        dernier, depuis = None, time.time()
        while True:
            time.sleep(0.1)
            pos = souris_windows()
            if pos is None:
                return None
            z = self.zone_fenetre
            if z and z[0] <= pos[0] <= z[2] and z[1] <= pos[1] <= z[3]:
                dernier, depuis = None, time.time()      # encore sur l'encadre
                continue
            if dernier is None or abs(pos[0] - dernier[0]) > 3 or abs(pos[1] - dernier[1]) > 3:
                dernier, depuis = pos, time.time()
            elif time.time() - depuis >= 2.0:
                return pos

    def _tourner(self):
        try:
            a = self._attendre_coin("REGLAGE : pose la souris sur le coin\nHAUT-GAUCHE de la grille du marchand\net ne bouge plus (2 s).")
            if a is None:
                self.sortie("Reglage impossible (souris illisible).")
                return
            self.sortie("Coin haut-gauche note !")
            time.sleep(1.0)
            b = self._attendre_coin("Maintenant le coin BAS-DROITE\nde la grille, sans bouger (2 s).")
            ox, oy = self.ecran.origine_ecran
            cellule = self.conf["cellule"]
            xa, ya = (a[0] - ox) / 2, (a[1] - oy) / 2          # demi-resolution
            xb, yb = (b[0] - ox) / 2, (b[1] - oy) / 2
            nc, nl = COLONNES_MARCHAND, LIGNES_MARCHAND
            self.carte.regler_grille((xa, ya, nc, nl))
            self.conf.update(grille_x=round(xa, 1), grille_y=round(ya, 1),
                             grille_colonnes=nc, grille_lignes=nl)
            ecrire_config(self.conf)
            self.sortie(f"Grille reglee : {nc} colonnes x {nl} lignes.\nGlisse les objets du marchand.")
        finally:
            self.actif = False


class Fenetre:
    """Petit encadre toujours au-dessus du jeu. Glisser pour deplacer,
    double-clic pour vider la carte, clic droit pour quitter."""

    CASE = 22   # taille d'une case sur la mini-carte

    def __init__(self, carte=None):
        import tkinter as tk
        self.tk = tk
        self.carte = carte
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.88)
        self.root.configure(bg="black")
        # position gardee en memoire (ne pas cacher la grille du marchand !)
        self._fichier_pos = Path(__file__).parent / "fenetre.txt"
        x, y = 20, 40
        try:
            x, y = (int(v) for v in self._fichier_pos.read_text().split())
        except Exception:
            pass
        self.root.geometry(f"+{x}+{y}")
        self.label = tk.Label(self.root, text="Demarrage...", fg="#7CFC00", bg="black",
                              font=("Consolas", 12, "bold"), justify="left",
                              anchor="nw", wraplength=420)
        self.label.pack(fill="x", padx=8, pady=(6, 2))
        self.apercu = tk.Canvas(self.root, bg="black", highlightthickness=0, width=10, height=1)
        self.apercu.pack(padx=8, pady=(0, 2))
        self._images = {}             # cache des images (sinon Tk les efface)
        self._ids = ids_icones()
        self._cands = None
        self.canvas = tk.Canvas(self.root, bg="black", highlightthickness=0,
                                width=10, height=1)
        self.canvas.pack(padx=8, pady=(2, 4))
        self.cadre_ok = tk.Frame(self.root, bg="black")
        tk.Button(self.cadre_ok, text="Oui, c'est bon", command=self._oui, bg="#1f5f1f",
                  fg="white", relief="flat", font=("Arial", 9, "bold")).pack(side="left", padx=4)
        tk.Button(self.cadre_ok, text="Non, refaire", command=self._non, bg="#6f1f1f",
                  fg="white", relief="flat", font=("Arial", 9, "bold")).pack(side="left", padx=4)
        self._boutons_visibles = False
        self.reglage = None
        self.bouton = tk.Button(self.root, text="Regler la grille", command=self._regler,
                                bg="#222", fg="#ccc", activebackground="#444",
                                relief="flat", font=("Arial", 8))
        self.bouton.pack(pady=(0, 6))
        for w in (self.root, self.label, self.canvas):
            w.bind("<Button-1>", self._debut)
            w.bind("<B1-Motion>", self._glisser)
            w.bind("<ButtonRelease-1>", self._memoriser)
            w.bind("<Double-Button-1>", lambda e: self.carte and self.carte.vider())
            w.bind("<Button-3>", lambda e: self.root.destroy())
        self._texte = None
        self._version = -1
        self._visible = True
        self._cacher_apres = time.time() + 5      # "Pret" visible 5 s au demarrage
        self._lock = threading.Lock()
        self.root.after(100, self._maj)

    def _debut(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _glisser(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def image(self, nom, larg, haut):
        """Image de l'objet ajustee a larg x haut pixels (None si absente)."""
        i = self._ids.get(norm(nom))
        if not i:
            return None
        cle = (i, int(larg), int(haut))
        if cle not in self._images:
            try:
                from PIL import Image, ImageTk
                im = Image.open(DOSSIER_ICONES / f"{i}.png").convert("RGBA")
                im.thumbnail((max(4, int(larg)), max(4, int(haut))))
                self._images[cle] = ImageTk.PhotoImage(im)
            except Exception:
                return None      # image pas encore telechargee : on reessaiera
        return self._images[cle]

    def montrer_candidats(self, cands):
        with self._lock:
            self._cands = list(cands)

    def _dessiner_apercu(self, cands):
        a = self.apercu
        a.delete("all")
        if not cands:
            a.config(width=10, height=1)
            return
        t = 64
        a.config(width=len(cands) * (t + 12), height=t + 30)
        for i, (nom, p, rouge) in enumerate(cands):
            x = i * (t + 12) + t / 2 + 4
            a.create_rectangle(x - t / 2, 2, x + t / 2, t + 2, outline="#ff5050" if rouge else "#555",
                               fill="#2a0c0c" if rouge else "#1a1a1a", width=2 if rouge else 1)
            img = self.image(nom, t - 6, t - 6)
            if img:
                a.create_image(x, t / 2 + 2, image=img)
            a.create_text(x, t + 10, text=f"{p:.0f} %", fill="#ffd0d0" if rouge else "#ddd",
                          font=("Arial", 9, "bold"))
            a.create_text(x, t + 22, text=nom_court(nom)[:14], fill="#aaa", font=("Arial", 6))

    def _oui(self):
        if self.carte:
            lh, n = getattr(self.carte, "vue", (0, LIGNES_VISIBLES))
            self.carte.confirmer(lh, n)
            self.ecrire("Grille validee. Glisse les objets\n(surtout les cases orange).")

    def _non(self):
        if self.carte:
            self.carte.refaire()
            self.ecrire("Je relis la grille...\nEloigne la souris de la grille du marchand.")

    def _regler(self):
        self._cacher_apres = time.time() + 30
        if self.reglage:
            r = self.root
            self.reglage.zone_fenetre = (r.winfo_rootx(), r.winfo_rooty(),
                                         r.winfo_rootx() + r.winfo_width(),
                                         r.winfo_rooty() + r.winfo_height())
            self.reglage.demarrer()

    def _memoriser(self, e=None):
        try:
            self._fichier_pos.write_text(f"{self.root.winfo_x()} {self.root.winfo_y()}")
        except Exception:
            pass

    COURT = {"Mystery Cargo": "Myst.", "Uncommon Mystery Cargo": "Myst. peu c.",
             "Rare Mystery Cargo": "MYST. RARE", "Rare Collectibles": "Collec. RARE",
             "Uncommon Collectibles": "Collec. peu c.", "Collectibles": "Collec.",
             "Rare Medical Supplies": "Medic. RARE", "Medical Supplies": "Medic.",
             "Uncommon Military Items": "Milit. peu c.", "Military Items": "Milit.",
             "Flammables": "Inflam.", "Building Materials": "Constr.", "Computer Parts": "Info.",
             "Energy Items": "Energ.", "Tools": "Outils", "Household Items": "Menag.",
             "Paper": "Papier", "Instruments": "Instr.", "Electronics": "Electr."}

    def _dessiner(self, objets, grille, defil=0.0, dispo=None, details=None):
        c = self.canvas
        c.delete("all")
        if not grille:
            c.config(width=10, height=1)
            return
        k = self.CASE
        c0, l0, c1, l1 = 0, 0, grille[2], grille[3]
        # cadre de la partie visible a l'ecran
        c.create_rectangle(0, defil * k, c1 * k, (defil + LIGNES_VISIBLES) * k,
                           fill="#101820", outline="")
        larg, haut = (c1 - c0) * k + 1, (l1 - l0) * k + 1
        c.config(width=larg, height=haut)
        for i in range(c1 - c0 + 1):                       # grille
            c.create_line(i * k, 0, i * k, haut, fill="#2a2a2a")
        for j in range(l1 - l0 + 1):
            c.create_line(0, j * k, larg, j * k, fill="#2a2a2a")
        chances = getattr(self.carte, "chance_rouge", {}) if self.carte else {}
        for (col, lig), (w, h, typ, _) in (dispo or {}).items():
            if (col, lig) in objets:
                continue
            x0, y0 = col * k + 1, lig * k + 1
            x1, y1 = x0 + w * k - 2, y0 + h * k - 2
            ch = chances.get(typ, 0)
            couleur = "#ff9a3c" if ch >= 1 else "#c8b040" if ch > 0.2 else "#777"
            c.create_rectangle(x0, y0, x1, y1, outline=couleur, fill="#262626", width=1)
            c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=self.COURT.get(typ, "?"),
                          width=w * k - 4, fill=couleur, font=("Arial", 6), justify="center")
        for (col, lig), (w, h, texte, rouge) in objets.items():
            x0, y0 = (col - c0) * k + 1, (lig - l0) * k + 1
            x1, y1 = x0 + w * k - 2, y0 + h * k - 2
            c.create_rectangle(x0, y0, x1, y1, outline="#ff5050" if rouge else "#9a9a9a",
                               fill="#4a0f0f" if rouge else "#3a3a3a", width=2)
            cands = (details or {}).get((col, lig))
            img = self.image(cands[0][0], x1 - x0 - 4, y1 - y0 - 12) if cands else None
            if img:
                c.create_image((x0 + x1) / 2, (y0 + y1) / 2 - 4, image=img)
                plus = f" +{len(cands) - 1}" if len(cands) > 1 else ""
                c.create_text((x0 + x1) / 2, y1 - 5, text=f"{cands[0][1]:.0f}%{plus}",
                              fill="#ffd0d0" if rouge else "#ddd", font=("Arial", 7, "bold"))
            elif texte:
                c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=texte, width=w * k - 4,
                              fill="#ffd0d0" if rouge else "#888", font=("Arial", 6, "bold"),
                              justify="center")

    def _maj(self):
        with self._lock:
            t, self._texte = self._texte, None
        if t is not None:
            self.label.config(text=t)
        if self.carte:
            v, objets, grille, defil, dispo, demander, details = self.carte.copie()
            if v != self._version:
                self._version = v
                self._dessiner(objets, grille, defil, dispo, details)
            with self._lock:
                cands, self._cands = self._cands, None
            if cands is not None:
                self._dessiner_apercu(cands)
            if demander != self._boutons_visibles:
                self._boutons_visibles = demander
                if demander:
                    self.cadre_ok.pack(after=self.canvas, pady=(0, 6))
                    self.label.config(text=f"Grille detectee : {len(dispo)} objets.\n"
                                           "Est-ce que c'est bon ?")
                else:
                    self.cadre_ok.pack_forget()
            reglage = self.reglage is not None and self.reglage.actif
            montrer = self.carte.ouvert or reglage or time.time() < self._cacher_apres
            if montrer != self._visible:
                self._visible = montrer
                if montrer:
                    self.root.deiconify()
                    self.root.attributes("-topmost", True)
                else:
                    self.root.withdraw()
        self.root.after(100, self._maj)

    def ecrire(self, texte):
        print(texte + "\n")
        with self._lock:
            self._texte = texte

    def lancer(self):
        self.root.mainloop()


def boucle(sortie, carte=None, fenetre=None):
    objets = charger_objets()
    biblio = charger_sons()
    infos = infos_objets()
    cargaisons = charger_cargaisons()
    sons_connus = {n.lower() for n, _ in biblio}
    conf = lire_config()
    if not CONFIG.exists():
        ecrire_config(conf)
    mini = conf["ressemblance_min"]
    cellule = conf.get("cellule")
    mesures = []
    ecran = Ecran(conf, carte)
    ecran.start()
    if carte is not None:
        if "grille_x" in conf:
            carte.regler_grille((conf["grille_x"], conf["grille_y"],
                                 COLONNES_MARCHAND, LIGNES_MARCHAND))
        if fenetre is not None:
            fenetre.reglage = ReglageGrille(carte, ecran, sortie, conf)
        carte.chance_rouge = {}
        for typ, d in cargaisons.items():
            tot = sum(d.values()) or 1
            carte.chance_rouge[typ] = 100 * sum(p for n, p in d.items()
                                                 if n in infos and infos[n][3]) / tot
        threading.Thread(target=scanner_marchand, args=(carte, ecran, conf, infos, cargaisons),
                         daemon=True).start()
    if carte is not None and not carte.grille:
        sortie("Pret. Clique sur 'Regler la grille'\n(a faire une seule fois).")
    else:
        sortie("Pret. Glisse les objets du marchand.")
    captures = Path(__file__).parent / "captures"
    captures.mkdir(exist_ok=True)
    journal = captures / "zones.txt"
    for son, t_fin in evenements_t():
        try:
            if carte is not None:
                carte.dernier = time.time()
            zones, rects = ecran.zones_glissement(len(son) / SR, t_fin)
            nom, r = reconnaitre(son, biblio)
            ressemblance = 100 * r
            # objet sous la souris au moment ou il a ete pris (debut du son)
            sous_souris = None
            if carte is not None and carte.ouvert and carte.grille and cellule:
                p = ecran.souris_a(t_fin - len(son) / SR + 0.05)
                if p:
                    ox, oy = ecran.origine_ecran
                    gx, gy = carte.grille[0], carte.grille[1]
                    cx, cy = ((p[0] - ox) / 2 - gx) / cellule, ((p[1] - oy) / 2 - gy) / cellule
                    if 0 <= cx < COLONNES_MARCHAND and 0 <= cy < LIGNES_VISIBLES:
                        sous_souris = carte.objet_en(int(cx), int(cy + carte.defil))
            bouge = bool(zones) or sous_souris is not None
            try:
                if ressemblance < 40 and not bouge:
                    raise StopIteration   # bruit du raid : pas besoin de le garder
                with open(journal, "a", encoding="utf-8") as f:
                    f.write(f"{int(t_fin * 1000)} {nom} {ressemblance:.0f}% "
                            f"zones={sorted(set(zones), key=lambda z: -z[0] * z[1])[:15]}\n")
                sf.write(captures / f"{int(t_fin * 1000)}_{nom}_{ressemblance:.0f}"
                         f"_{'rouge' if bouge else 'rien'}.wav", son, SR)
            except Exception:
                pass
            if not bouge:
                print(f"(ignore : {nom} {ressemblance:.0f} %, pas d'objet du marchand sous la souris)")
                continue
            taille = taille_objet(zones, cellule) if cellule else None
            # objet repere a l'ouverture du marchand (taille exacte + description)
            trouve = None
            if carte is not None:
                carte.dernier = time.time()
                trouve = sous_souris
                if trouve is None:
                    pos = carte.position(rects, cellule)
                    trouve = carte.objet_en(pos[0], pos[1]) if pos else None
                if trouve:
                    lw, lh = trouve[1][0], trouve[1][1]
                    taille = f"{min(lw, lh)}x{max(lw, lh)}"
            tailles_son = objets.get(nom.lower(), {})

            def tient(t, u):   # une vue partielle t peut tenir dans la taille u
                a, b = sorted(int(v) for v in t.split("x"))
                c, d = sorted(int(v) for v in u.split("x"))
                return a <= c and b <= d
            son_ok = ressemblance >= mini and not (
                taille and tailles_son and not any(tient(taille, u) for u in tailles_son))
            if not cellule and son_ok:
                c = deviner_cellule(zones, tailles_son.keys())
                if c:
                    mesures.append(c)
                if len(mesures) >= 2 and max(mesures) - min(mesures) <= 0.08 * min(mesures):
                    cellule = float(np.mean(mesures))
                    conf["cellule"] = round(cellule, 1)
                    ecrire_config(conf)
                    taille = taille_objet(zones, cellule)

            # description de la case (type de cargaison)
            if trouve and trouve[1][2]:
                typ, texte = trouve[1][2], trouve[1][3]
            else:
                rect = choisir_rect(rects, cellule, taille)
                texte = lire_texte_case(rect, ecran.origine_ecran, cellule) if rect and cellule else ""
                typ = type_cargaison(texte) if texte else None
            cands = candidats(nom.lower() if son_ok else None, taille, typ,
                              infos, cargaisons, sons_connus)
            rouge = son_ok and any(r for _, _, r in cands)
            # un meme objet glisse plusieurs fois : on garde la meilleure reconnaissance
            if trouve and carte is not None:
                score = ressemblance if son_ok else 0
                ancien = carte.memo.get(trouve[0])
                if ancien and ancien[0] >= score:
                    _, nom, ressemblance, son_ok, cands, rouge = ancien
                else:
                    carte.memo[trouve[0]] = (score, nom, ressemblance, son_ok, cands, rouge)
            print(f"(son {nom} {ressemblance:.0f}% ok={son_ok} taille={taille} "
                  f"texte={texte!r} type={typ})")

            lignes = [f"{TYPES_FR.get(typ) or (texte.splitlines()[0] if texte else 'Description ?')}"
                      f"  -  taille {taille or '?'}",
                      f"son : {nom} ({ressemblance:.0f} %)" if son_ok
                      else "son : inconnu -> pas un objet rouge"]
            for n, p, r in cands[:4]:
                lignes.append(f"{'★ ' if r else '   '}{n}  {p:.0f} %")
            if not cands:
                lignes.append("aucun objet connu ne correspond")
            sortie("\n".join(lignes))
            if carte:
                if cands and cands[0][1] >= 60:
                    court = nom_court(cands[0][0])
                else:
                    court = " / ".join(nom_court(n) for n, _, _ in cands[:2])
                court = court if (rouge or cands) else ""
                if trouve:
                    (kc, kl), v = trouve
                    carte.placer(kc, kl, v[0], v[1], court, rouge, cands)
                else:
                    carte.ajouter(rects, cellule, taille, court, rouge, cands)
            if fenetre is not None:
                fenetre.montrer_candidats(cands[:4])

        except Exception as e:   # une erreur sur un son ne coupe pas le logiciel
            print(f"(erreur ignoree : {e})")

def cmd_auto():
    threading.Thread(target=telecharger_icones, daemon=True).start()
    try:   # coordonnees souris = pixels reels (comme les captures d'ecran)
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    carte = Carte()
    fen = Fenetre(carte)

    def travail():
        try:
            boucle(fen.ecrire, carte, fen)
        except Exception as e:
            fen.ecrire(f"ERREUR : {e}")
            raise

    threading.Thread(target=travail, daemon=True).start()
    fen.lancer()


def cmd_ecouter():
    boucle(print)


if __name__ == "__main__":
    try:
        if len(sys.argv) >= 3 and sys.argv[1] == "enregistrer":
            cmd_enregistrer(" ".join(sys.argv[2:]))
        elif len(sys.argv) == 2 and sys.argv[1] == "video":
            cmd_video()
        elif len(sys.argv) == 2 and sys.argv[1] == "apprendre":
            cmd_apprendre()
        elif len(sys.argv) == 2 and sys.argv[1] == "tester":
            cmd_tester()
        elif len(sys.argv) == 2 and sys.argv[1] == "ecouter":
            cmd_ecouter()
        elif len(sys.argv) == 1:
            cmd_auto()
        else:
            print(__doc__)
    except KeyboardInterrupt:
        print("\nArrete.")
