"""Grille du marchand : detection, lecture des objets, carte en memoire."""
import threading
import time

import numpy as np

from .config import (COLONNES_MARCHAND, LIGNES_MARCHAND, LIGNES_VISIBLES, SEUIL_ROUGE,
                     ecrire_config, cellule_px)
from .donnees import type_cargaison
from .journal import log
from .ocr import lire_texte_image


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
        self.lignes_vis = float(LIGNES_VISIBLES)   # lignes visibles (moins s'il y a un bandeau)
        self.forcer = False       # bouton "Nouvelle grille" : tout remesurer et relire
        self.dispo = {}           # (col, ligne) -> (larg, haut, type, texte) vus a l'ecran
        self.details = {}         # (col, ligne) -> [(nom, %, rouge)] objets probables
        self.memo = {}            # (col, ligne) -> meilleure identification obtenue
        self.prix = {}            # (col, ligne) -> prix lu dans la bulle du jeu
        self.chance_rouge = {}    # type ou (type, prix) -> % de chance d'objet rouge
        self.partie = None        # carte + mode de la partie (profils.Partie)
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
                if self.dispo:
                    log.info("(marchand rouvert apres 2 min : carte remise a zero)")
                self.vider()
            else:
                log.info("(marchand rouvert : carte gardee)")
            self.ouvert = True
            with self.lock:
                self.version += 1
        elif self.ouvert and self._pas_vu >= 36:       # ~3 s sans le voir : ferme
            log.info("(marchand ferme)")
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
            self.prix.clear()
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
            self.prix.clear()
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


def masque_rouge(img_rgb):
    """Pixels surlignes en rouge (objet en cours de glissement). img_rgb : (H, W, 3) RGB."""
    r, g, b = (img_rgb[..., k].astype(np.int16) for k in range(3))
    return (r - np.maximum(g, b) > SEUIL_ROUGE) & (r > 40)


def analyser_grille(gris, case=64, colonnes=9, seuil_occupe=12, seuil_bord=48, rouge=None):
    """gris : image (H, W) de la zone de la grille (W = colonnes*case), pixels reels.
    case : taille d'une case en pixels (peut etre fractionnaire, ex. 85.3 en 1440p).
    rouge : masque optionnel (H, W) des pixels rouges ; un objet glisse est surligne
    en rouge mais garde les lignes de la grille, ses cases rouges voisines sont reunies.
    Renvoie (decalage_y, objets) ; objets = [(col, lig, larg, haut)] en cases,
    lig compte depuis la premiere ligne entiere visible (a decalage_y pixels du haut)."""
    H, W = gris.shape
    k = case / 64.0                    # marges et seuils pris a 64 px puis mis a l'echelle
    m = max(2, int(round(8 * k)))
    prof = np.median(gris, axis=1)     # la mediane ignore le texte des cases
    def ligne_moy(p):
        idx = np.round(p + case * np.arange(int((H - p) // case) + 1)).astype(int)
        idx = idx[(idx >= 0) & (idx < H)]
        return prof[idx].mean() if len(idx) else 0
    phase = max(range(int(case)), key=ligne_moy)                   # lignes horizontales
    if phase > case - 8 * k:
        phase -= int(round(case))      # ligne juste au-dessus du bord : decalage negatif
    y0 = max(phase, 0)
    nl = int((H - y0 - 2) // case)
    if nl <= 0:
        return phase, []
    Y = lambda r: int(round(y0 + r * case))          # haut de la ligne r
    X = lambda c: int(round(c * case))               # gauche de la colonne c
    occ = np.zeros((nl, colonnes), bool)
    rge = np.zeros((nl, colonnes), bool)
    for r in range(nl):
        for c in range(colonnes):
            cel = gris[Y(r) + m:Y(r + 1) - m, X(c) + m:X(c + 1) - m]
            occ[r, c] = cel.size > 0 and cel.mean() > seuil_occupe
            if rouge is not None:
                cr = rouge[Y(r) + m:Y(r + 1) - m, X(c) + m:X(c + 1) - m]
                rge[r, c] = cr.size > 0 and cr.mean() > 0.6
    occ |= rge
    e = max(1, int(round(6 * k)))
    def bord_v(r, c):   # luminosite de la ligne entre colonnes c et c+1 (ligne r)
        x = X(c + 1)
        bande = gris[Y(r) + e:Y(r + 1) - e, max(0, x-2):x+3].max(axis=1)
        return np.percentile(bande, 30)   # un vrai bord est clair sur toute sa hauteur
    def bord_h(r, c):   # luminosite de la ligne entre lignes r et r+1 (colonne c)
        y = Y(r + 1)
        bande = gris[y-2:y+3, X(c) + e:X(c + 1) - e].max(axis=0)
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
            if c + 1 < colonnes and occ[r, c+1] and (
                    (rge[r, c] and rge[r, c+1]) or bord_v(r, c) < seuil_bord):
                parent[trouve((r, c+1))] = trouve((r, c))
            if r + 1 < nl and occ[r+1, c] and (
                    (rge[r, c] and rge[r+1, c]) or bord_h(r, c) < seuil_bord):
                parent[trouve((r+1, c))] = trouve((r, c))
    groupes = {}
    for k_ in parent:
        groupes.setdefault(trouve(k_), []).append(k_)
    objets = []
    for cel in groupes.values():
        rs = [r for r, _ in cel]; cs = [c for _, c in cel]
        objets.append((min(cs), min(rs), max(cs) - min(cs) + 1, max(rs) - min(rs) + 1))
    return phase, sorted(objets, key=lambda o: (o[1], o[0]))


def _score_grille(prof, prof2, case, colonnes):
    """Pour chaque x : clarte des colonnes+1 lignes verticales moins celle des milieux."""
    W = len(prof)
    larg = colonnes * case
    xs = np.arange(0, int(W - larg - 12))
    if len(xs) == 0:
        return xs, np.zeros(0)
    lignes = np.mean([prof2[np.round(xs + case * k).astype(int)] for k in range(colonnes + 1)], axis=0)
    milieux = np.mean([prof[np.round(xs + case * k + case / 2).astype(int)] for k in range(colonnes)],
                      axis=0)
    return xs, lignes - milieux


def detecter_grille(gris, colonnes=9, case=None):
    """Cherche la grille du marchand sur tout l'ecran (pixels reels), quelle que
    soit la resolution. Renvoie (x0, y0, hauteur_visible, case) ou None ;
    case = taille d'une case en pixels (64 en 1920x1080)."""
    H, W = gris.shape
    if H < 400:
        return None
    haut, bas = int(H * 0.15), int(H * 0.8)
    prof = np.median(gris[haut:bas], axis=0)
    prof2 = np.maximum(prof, np.append(prof[1:], prof[-1]))   # lignes de 1 a 2 pixels
    base = 64 * H / 1080
    if case is not None:
        essais = [float(case)]
    else:
        # case ~ 64 px pour 1080 lignes ; on balaie large (echelle d'interface reglable)
        essais = [base * f for f in np.arange(0.6, 1.61, 0.02)]
    meilleur = None
    for c in essais:
        if W < colonnes * c + 40:
            continue
        xs, sc = _score_grille(prof, prof2, c, colonnes)
        if len(sc) and (meilleur is None or sc.max() > meilleur[0]):
            meilleur = (sc.max(), c, int(xs[np.argmax(sc)]))
    if meilleur is None:
        return None
    if case is None:      # affiner la taille de case au 1/20 de pixel
        c0 = meilleur[1]
        fins = []
        for c in np.arange(c0 - 0.03 * base - 1, c0 + 0.03 * base + 1.01, 0.05):
            xs, sc = _score_grille(prof, prof2, c, colonnes)
            if len(sc):
                fins.append((sc.max(), c, int(xs[np.argmax(sc)])))
        top = max(f[0] for f in fins)
        # plusieurs tailles donnent le meme score (arrondi des pixels) : on garde
        # celle du plateau la plus proche de la taille standard pour cet ecran
        plateau = [f for f in fins if f[0] >= top - 0.01]
        meilleur = min(plateau, key=lambda f: abs(f[1] - base))
    score, case, x0 = meilleur
    if score < 15:
        return None
    case = round(float(case), 2)
    # barre de defilement a droite de la grille : sa piste donne le haut de la zone visible
    sx = int(round(x0 + colonnes * case + 7 * case / 64))
    col = gris[:, max(0, sx - 2):sx + 3].max(axis=1)
    clair = col > 14
    morceaux, debut = [], None
    for y, v in enumerate(np.append(clair, False)):
        if v and debut is None:
            debut = y
        elif not v and debut is not None:
            morceaux.append([debut, y])
            debut = None
    # une info-bulle du jeu peut couper la piste : on recolle les morceaux proches
    joints = []
    for m_ in morceaux:
        if joints and m_[0] - joints[-1][1] < case * 1.5 and m_[1] - m_[0] > 4:
            joints[-1][1] = m_[1]
        elif m_[1] - m_[0] > 4:
            joints.append(m_)
    piste = max(joints, key=lambda m_: m_[1] - m_[0], default=(0, 0))
    if not (case * 4 <= piste[1] - piste[0] <= case * 14):
        return None
    return x0, piste[0] - 1, piste[1] - piste[0], case


def onglet_acheter(img_bgr, x0, y0, case=64):
    """Vrai si l'onglet orange-brun 'Acheter' du marchand est au-dessus de la grille
    (parfois separe de la grille par un bandeau d'information)."""
    k = case / 64.0
    zone = img_bgr[max(0, int(y0 - 140 * k)):max(0, int(y0 - 30 * k)),
                   int(x0 + 40 * k):int(x0 + 280 * k)]
    if zone.size == 0:
        return False
    b, g, r = (zone[..., k].mean(axis=1) for k in range(3))     # moyenne par ligne
    ok = (r - b > 20) & (r > 1.5 * g)
    # au moins 12 lignes de pixels consecutives de la couleur de l'onglet
    suite = meilleur = 0
    for v in ok:
        suite = suite + 1 if v else 0
        meilleur = max(meilleur, suite)
    return meilleur >= 12 * k


def zone_info_bulle(ecran, zone, case):
    """Rectangle (x1, y1, x2, y2), dans la zone capturee, que l'info-bulle du jeu
    peut couvrir : elle s'affiche a cote du curseur quand il survole un objet."""
    pos = ecran.souris[-1] if getattr(ecran, "souris", None) else None
    if not pos:
        return None
    x, y = pos[1] - zone["left"], pos[2] - zone["top"]
    if not (-case <= x <= zone["width"] + case and -case <= y <= zone["height"] + case):
        return None                   # souris loin de la grille : pas d'info-bulle dessus
    k = case / 64.0
    # l'info-bulle (~250 x 90 px en 1080p) s'ouvre en bas a droite du curseur,
    # ou a gauche / au-dessus pres du bord de l'ecran
    return (x - 290 * k, y - 110 * k, x + 290 * k, y + 110 * k)


def _recouvre(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def decalage_coherent(connus, vus, portee=40):
    """Compare les objets lus (vus) a la carte deja connue (connus), tous deux
    {(col, lig): (larg, haut, type, ...)}. Si la position de defilement est
    fausse, les objets lus ne tombent pas sur les objets connus mais s'y
    superposent avec quelques lignes de decalage.
    Renvoie (meilleur_decalage, ok) ; ok = False si la lecture contredit la carte."""
    if not connus or not vus:
        return 0, True
    def pareil(a, b):
        return a[:2] == b[:2] and (a[2] is None or b[2] is None or a[2] == b[2])
    def evalue(d):
        accords = conflits = 0
        for (c, l), v in vus.items():
            k = connus.get((c, l + d))
            if k is not None and pareil(k, v):
                accords += 1
            elif any(c2 < c + v[0] and c < c2 + k2[0] and l2 < l + d + v[1] and l + d < l2 + k2[1]
                     for (c2, l2), k2 in connus.items()):
                conflits += 1
        return accords, conflits
    a0, c0 = evalue(0)
    meilleur = (a0 - 2 * c0, 0, a0, c0)
    for d in range(-portee, portee + 1):
        if d:
            a, c = evalue(d)
            if a - 2 * c > meilleur[0]:
                meilleur = (a - 2 * c, d, a, c)
    _, d, a, c = meilleur
    if c0 > 0:
        return d, False                    # se superpose a des objets differents
    if d != 0 and a >= 3 and a >= a0 + 2 and c == 0:
        return d, False                    # colle bien mieux a la carte decalee
    return 0, True


def scanner_marchand(carte, ecran, conf, infos, cargaisons):
    """Tant que le marchand est ouvert : repere les objets de la grille
    (position, taille) et lit leur description, sans attendre qu'on les glisse."""
    import mss
    cache_textes = {}
    dernier_avertissement = 0.0
    precedent = None
    dernier_cherche = 0.0
    etait_ouvert = False
    with mss.mss() as sct:
        while True:
            time.sleep(0.8)
            try:
                # chercher ou se trouve la grille : marchand ferme (toutes les 2 s)
                # et a chaque ouverture (un bandeau peut decaler la grille)
                vient_ouvrir = carte.ouvert and not etait_ouvert
                etait_ouvert = carte.ouvert
                force, carte.forcer = carte.forcer, False
                if force or vient_ouvrir:
                    cache_textes.clear()      # autre marchand : textes a relire
                    precedent = None
                if force or vient_ouvrir or (not carte.ouvert and time.time() - dernier_cherche > 2):
                    dernier_cherche = time.time()
                    ecr = sct.monitors[1]
                    couleur = np.asarray(sct.grab(ecr))[:, :, :3].astype(np.int16)
                    trouve = detecter_grille(couleur.mean(axis=2))
                    if trouve and not onglet_acheter(couleur, trouve[0], trouve[1], trouve[3]):
                        trouve = None     # grille d'inventaire ou de coffre : pas le marchand
                    if trouve:
                        x0, y0, haut, cpx = trouve
                        gx, gy = x0 / 2, y0 / 2
                        if (force or abs(gx - conf.get("grille_x", -99)) > 1 or
                                abs(cpx / 2 - conf.get("cellule", 0)) > 0.2 or
                                abs(gy - conf.get("grille_y", -99)) > 1 or
                                abs(haut / 2 - conf.get("grille_visible", 0)) > 4):
                            ancienne_case = conf.get("cellule", 0) * 2
                            conf.update(cellule=cpx / 2, grille_x=gx, grille_y=gy,
                                        barre_x=round((x0 + COLONNES_MARCHAND * cpx + 7 * cpx / 64) / 2),
                                        barre_haut=(y0 + 1) / 2, barre_bas=(y0 + haut) / 2,
                                        grille_visible=haut / 2)
                            ecrire_config(conf)
                            carte.regler_grille((gx, gy, COLONNES_MARCHAND, LIGNES_MARCHAND))
                            # la carte est rangee par LIGNE de la liste, pas par pixel : une
                            # grille un peu decalee (bandeau, mesure a 1-2 px pres) ne change
                            # rien aux objets deja reperes. On ne repart de zero que si la
                            # taille des cases change (autre resolution) ou sur demande.
                            if force or not ancienne_case or abs(cpx - ancienne_case) > 0.05 * cpx:
                                carte.refaire()
                                log.info("(carte remise a zero : nouvelle grille)")
                            log.info(f"(grille du marchand : {x0},{y0}, case {cpx} px, hauteur visible {haut})")
                    if force and not trouve:
                        log.info("(nouvelle grille : marchand introuvable a l'ecran)")
                        carte.lignes_vis = conf.get("grille_visible", 348) * 2 / (cellule_px(conf))
                if not carte.ouvert or not carte.grille or time.time() - carte.dernier < 1.5:
                    continue
                cellule = conf.get("cellule")
                if not cellule:
                    continue
                gx, gy = carte.grille[0], carte.grille[1]
                ox, oy = ecran.origine_ecran
                case = cellule * 2
                visible_px = int(conf.get("grille_visible", 348) * 2)
                zone = {"left": int(ox + gx * 2), "top": int(oy + gy * 2),
                        "width": int(round(case * COLONNES_MARCHAND)), "height": visible_px + 4}
                img = np.asarray(sct.grab(zone))[:, :, :3]
                b, v, r = (img[:, :, k].astype(np.int16) for k in range(3))
                if ((r - np.maximum(v, b)) > SEUIL_ROUGE).sum() > 200:
                    precedent = None              # objet en cours de glissement : on attend
                    continue
                gris = img.mean(axis=2)
                phase, objets = analyser_grille(gris, case)
                defil = carte.defil
                y0 = max(phase, 0)
                nl_vis = int((gris.shape[0] - y0 - 2) // case)
                cache = zone_info_bulle(ecran, zone, case)
                vus = {}
                for col, lig, larg, haut in objets:
                    if cache and _recouvre(cache, (col * case, y0 + lig * case,
                                                   (col + larg) * case, y0 + (lig + haut) * case)):
                        continue                  # sous l'info-bulle du jeu : relu plus tard
                    if lig + haut >= nl_vis and not getattr(ecran, "defil_en_bas", False):
                        continue                  # touche le bas : peut continuer sous l'ecran
                    coupe = lig == 0 and (phase > 2 or defil > 0.1)   # haut peut-etre cache
                    lig_abs = int(round(defil + lig + phase / case))
                    cle = (col, lig_abs, larg, haut)
                    if cle not in cache_textes:
                        ytxt = int(round(y0 + lig * case))
                        xg, xd = int(round(col * case)), int(round((col + larg) * case))
                        bandeau = img[ytxt + 2:ytxt + int(40 * case / 64), xg + 2:xd - 2]
                        texte = lire_texte_image(bandeau)
                        cache_textes[cle] = (texte, type_cargaison(texte) if texte else None)
                    texte, typ = cache_textes[cle]
                    if coupe and not typ:
                        continue
                    vus[(col, lig_abs)] = (larg, haut, typ, texte)
                premiere = int(round(defil + phase / case))    # 1re ligne entiere visible
                # un objet lu a l'identique sur 2 lectures de suite est fiable
                # (par objet : la zone de l'info-bulle change quand la souris bouge)
                if precedent is not None and precedent[1] == premiere:
                    surs = {k: v for k, v in vus.items() if precedent[0].get(k) == v}
                    if surs:
                        with carte.lock:
                            connus = dict(carte.dispo)
                        d, ok = decalage_coherent(connus, surs)
                        if ok:
                            carte.maj_dispo(surs, premiere, nl_vis)
                        elif time.time() - dernier_avertissement > 5:
                            dernier_avertissement = time.time()
                            log.info(f"(defilement incoherent avec la carte, decalage {d:+d} "
                                     f"ligne(s) : lecture ignoree)")
                precedent = (vus, premiere)
            except Exception as e:
                log.info(f"(scan grille : {e})")
