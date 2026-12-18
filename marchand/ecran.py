"""Ecran : capture continue, cases rouges, defilement, position de la souris."""
import collections
import threading
import time

import numpy as np

from .config import FPS_ECRAN, SEUIL_ROUGE, FENETRE_AVANT, FENETRE_APRES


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


def bouton_gauche_windows():
    """Vrai si le bouton gauche de la souris est enfonce (None hors Windows)."""
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
    except Exception:
        return None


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


class Ecran(threading.Thread):
    """Capture l'ecran en continu et garde les ~2 dernieres secondes."""

    def __init__(self, conf=None, carte=None):
        super().__init__(daemon=True)
        self.conf = conf or {}
        self.carte = carte
        self.defil = collections.deque(maxlen=int(FPS_ECRAN * 5))
        self.souris = collections.deque(maxlen=400)      # (t, x, y) ~8 s a 50 Hz
        self._lectures = collections.deque(maxlen=4)     # dernieres lectures du defilement
        self._hauteurs = collections.deque(maxlen=15)    # hauteurs du curseur de defilement
        self._barre_vue = False
        # debuts de glissement vus a l'ecran : (heure, x, y, source)
        self.prises = collections.deque(maxlen=50)
        self.bouton_lisible = False           # Windows laisse-t-il lire le clic ?
        self._rouge_avant = False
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
                self._barre_vue = False
                # apparition de cases rouges dans la grille = debut d'un glissement
                # (utile si Windows ne laisse pas lire le clic pendant le jeu)
                glisse = self.carte is not None and self._glissement_en_cours(rouge)
                if glisse and not self._rouge_avant and not self.prise_proche(t - 1.0, t):
                    pos = self.souris_a(t - 0.25)
                    if pos:
                        self.prises.append((t - 0.25, pos[0], pos[1], "rouge"))
                self._rouge_avant = glisse
                defil = self._lire_defilement(img)
                # marchand ouvert = barre de defilement presente (meme si une info-bulle
                # la cache en partie et qu'on ne peut pas la lire) + lignes de la grille
                ouvert = (defil is not None or self._barre_vue) and self._grille_visible(img)
                if self.carte is not None:
                    self.carte.maj_ouvert(ouvert)
                    if not self.carte.ouvert and not ouvert:
                        self._hauteurs.clear()         # prochain marchand : autre hauteur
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

    def _glissement_en_cours(self, rouge):
        """Cases rouges dans la grille du marchand = un objet est en train d'etre glisse."""
        try:
            gx, gy = int(self.conf["grille_x"]), int(self.conf["grille_y"])
            c = float(self.conf.get("cellule", 32))
            haut = int(self.conf.get("grille_visible", c * 11))
            return rouge[gy:gy + haut + 4, gx:gx + int(c * 9) + 4].sum() > 30 * (c / 32) ** 2
        except Exception:
            return False

    def _suivre_souris(self):
        appuye = False
        while True:
            t = time.time()
            p = souris_windows()
            if p:
                self.souris.append((t, p[0], p[1]))
            # le clic n'est souvent PAS lisible quand le jeu a la main : on s'en sert
            # quand il l'est, et les cases rouges prennent le relais sinon
            b = bouton_gauche_windows()
            if b and not appuye and p:
                self.prises.append((t, p[0], p[1], "clic"))
            appuye = bool(b)
            time.sleep(0.01)

    def prise_proche(self, t0, t1):
        """Un debut de glissement a-t-il ete vu entre t0 et t1 ?"""
        return any(t0 <= t <= t1 for (t, _, _, _) in list(self.prises))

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
        self._barre_vue = 3 <= clair.sum() < len(col) * 0.98   # curseur la, meme cache en partie
        if not clair.any():
            return None
        # plus longue suite de pixels clairs = le curseur
        meilleur, debut = (0, 0), None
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
        # d'autres pixels clairs sur la piste : curseur coupe ou recouvert
        # (info-bulle du jeu, texte...) -> lecture refusee
        if clair.sum() - h > 3:
            return None
        if not self._hauteur_pouce_ok(h):
            return None
        self.defil_en_bas = meilleur[1] >= len(col) - 3     # tout en bas de la liste
        return meilleur[0] * (visible / h) / cellule

    def _hauteur_pouce_ok(self, h):
        """La hauteur du curseur ne depend que du nombre de lignes du marchand :
        elle ne change pas tant qu'on reste sur le meme marchand. Une lecture
        d'une autre hauteur est un curseur en partie cache. La reference est
        remise a zero quand le marchand se ferme."""
        hs = self._hauteurs
        if len(hs) >= 5:
            ref = float(np.median(hs))
            if abs(h - ref) > max(2.0, ref * 0.04):
                return False
        hs.append(h)
        return True

    def _grille_visible(self, img):
        """Vrai si les lignes verticales de la grille du marchand sont a
        l'ecran (beaucoup plus claires que le milieu des cases)."""
        try:
            x0 = float(self.conf.get("grille_x", 626.5))
            y0 = int(self.conf.get("grille_y", 95))
            c = float(self.conf.get("cellule", 32))            # case a mi-resolution
            zone = img[y0 + 5:y0 + int(c * 10.6)].mean(axis=2)
            milieux = zone[:, [int(round(x0 + c * k + c / 2)) for k in range(9)]].mean()
            lignes = max(zone[:, [int(round(x0 + c * k)) + dx for k in range(10)]].mean()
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
