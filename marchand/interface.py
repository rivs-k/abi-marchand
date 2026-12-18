"""Encadre toujours au-dessus du jeu : texte, vignettes, mini-carte."""
import threading
import time

import numpy as np

from .config import LIGNES_VISIBLES, DOSSIER_ICONES, RACINE, lire_config
from .donnees import ids_icones, norm, nom_court
from .journal import log

# --- couleurs d'Arena Breakout: Infinite (mesurees sur l'ecran du marchand) ---
FOND = "#0e0f0f"          # fond general (noir legerement vert)
PANNEAU = "#151716"       # panneaux
CASE_FOND = "#1b1d1c"     # cases de la grille
LIGNE = "#222423"         # quadrillage discret
BORD = "#434445"          # cadres (meme gris que les lignes de la grille du jeu)
BANDEAU = "#202221"       # bandeaux de section (« Materiel mysterieux »)
TEXTE = "#d6d9d6"
TEXTE_DOUX = "#98a498"    # gris-vert des textes secondaires du jeu
TEXTE_PALE = "#5f665f"
ORANGE = "#c5562f"        # bouton « Acheter »
ORANGE_TXT = "#dd7a52"    # texte de l'onglet actif
ONGLET = "#2c1710"        # fond brun de l'onglet actif
OR = "#e0b01f"            # valeur du butin
ROUGE = "#c8372d"         # objets rouges
ROUGE_FOND = "#3a1512"
ROUGE_TXT = "#ff8f80"
FAIBLE = "#8a6a2e"        # petite chance de rouge
GRIS_BOUTON = "#a2a3a2"   # bouton « Retour »
NOIR_TXT = "#0b0c0c"      # texte sur les boutons clairs
VERT = "#7fb069"          # peu commun
BLEU_RARE = "#5b9bd5"     # rare
INCONNU = "#6b726b"
# anciens noms (compatibilite)
JAUNE, GRIS, BLEU = FAIBLE, TEXTE_PALE, TEXTE_DOUX

POLICE = "Segoe UI"       # remplacee au lancement par Bahnschrift (proche de celle du jeu)

ZOOM = 1.45          # taille de base de la fenetre pour un ecran de 1080 pixels de haut
ECH = ZOOM           # echelle reelle : ZOOM x (hauteur de l'ecran / 1080) x taille_fenetre


def _couper(texte, n):
    return texte if len(texte) <= n else texte[:n - 1].rstrip() + "…"


def rarete(typ):
    """Couleur du type de cargaison selon sa rarete (comme dans le jeu)."""
    if not typ:
        return TEXTE_DOUX
    return BLEU_RARE if "Rare" in typ else VERT if "Uncommon" in typ else TEXTE


def P(n):
    """Taille de police n (points a 100 %) en pixels, a l'echelle de la fenetre.
    En pixels (valeur negative pour Tk) pour que le texte suive la taille des
    cases quel que soit le zoom de Windows."""
    return -max(9, round(n * 4 / 3 * ECH))


class Fenetre:
    """Petit encadre toujours au-dessus du jeu. Glisser la barre de titre pour
    deplacer, double-clic pour vider la carte, croix ou clic droit pour quitter."""

    CASE = 24   # taille d'une case sur la mini-carte (recalculee au lancement)

    def __init__(self, carte=None):
        import tkinter as tk
        self.tk = tk
        self.carte = carte
        self.root = tk.Tk()
        global ECH
        # la fenetre s'adapte a la resolution : meme proportion de l'ecran en
        # 1920x1080, 2560x1440, 2560x1600, 4K... (+ reglage taille_fenetre)
        conf = lire_config()
        try:
            haut_ecran = self.root.winfo_screenheight()
        except Exception:
            haut_ecran = 1080
        ECH = ZOOM * haut_ecran / 1080 * max(0.5, conf.get("taille_fenetre", 100) / 100)
        # jamais assez large pour recouvrir la grille du marchand
        if conf.get("grille_x"):
            place = conf["grille_x"] * 2 - 60
            largeur = (200 + 9 * 24) * ECH + 60
            if largeur > place > 200:
                ECH *= place / largeur
        self.CASE = round(24 * ECH)
        global POLICE
        try:     # police du style du jeu (condensee) si Windows l'a
            import tkinter.font as tkfont
            familles = set(tkfont.families(self.root))
            POLICE = next((f for f in ("Bahnschrift", "Bahnschrift SemiCondensed",
                                       "DejaVu Sans Condensed", "Segoe UI") if f in familles),
                          "Segoe UI")
        except Exception:
            pass
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.95)
        self.root.configure(bg=BORD)
        # position gardee en memoire (ne pas cacher la grille du marchand !)
        self._fichier_pos = RACINE / "fenetre.txt"
        x, y = 20, 40
        try:
            x, y = (int(v) for v in self._fichier_pos.read_text().split())
        except Exception:
            pass
        self.root.geometry(f"+{x}+{y}")
        cadre = tk.Frame(self.root, bg=FOND)
        cadre.pack(padx=1, pady=1)          # bord fin tout autour (gris du jeu)
        self.cadre = cadre
        e = lambda n: max(1, round(n * ECH))  # noqa: E731  (marges a l'echelle)

        # barre de titre : trait orange + titre en capitales, comme les menus du jeu
        titre = tk.Frame(cadre, bg=PANNEAU)
        titre.pack(fill="x")
        tk.Frame(titre, bg=ORANGE, width=e(3)).pack(side="left", fill="y")
        tk.Label(titre, text="MARCHAND DE TERRAIN", fg=TEXTE, bg=PANNEAU,
                 font=(POLICE, P(10), "bold"), padx=e(7), pady=e(4)).pack(side="left")
        tk.Label(titre, text="ABI \u00b7 assistant", fg=TEXTE_PALE, bg=PANNEAU,
                 font=(POLICE, P(7))).pack(side="left")
        fermer = tk.Label(titre, text="\u2715", fg=TEXTE_DOUX, bg=PANNEAU,
                          font=(POLICE, P(10)), padx=e(8), cursor="hand2")
        fermer.pack(side="right")
        fermer.bind("<Button-1>", lambda ev: self.root.destroy())
        fermer.bind("<Enter>", lambda ev: fermer.config(fg=ORANGE_TXT))
        fermer.bind("<Leave>", lambda ev: fermer.config(fg=TEXTE_DOUX))
        tk.Frame(cadre, bg=BORD, height=1).pack(fill="x")
        self.titre = titre

        # deux colonnes : a gauche les infos, a droite la carte du marchand
        self.GL = round(200 * ECH)                 # largeur de la colonne de gauche
        corps = tk.Frame(cadre, bg=FOND)
        corps.pack(fill="both")
        gauche = tk.Frame(corps, bg=FOND, width=self.GL + 20)
        gauche.pack(side="left", fill="y", anchor="n")
        tk.Frame(corps, bg=BORD, width=1).pack(side="left", fill="y")
        droite = tk.Frame(corps, bg=FOND)
        droite.pack(side="left", fill="y", anchor="n")

        # etapes, en onglets comme « Acheter / Vendre »
        self.etapes = tk.Canvas(gauche, bg=FOND, highlightthickness=0,
                                width=self.GL, height=e(26))
        self.etapes.pack(padx=10, pady=(e(8), 0), anchor="w")
        self._etape = None
        self.sec_carte = None

        # bandeau de la partie (carte + mode ; clic = changer a la main)
        self.mode_cv = tk.Canvas(gauche, bg=FOND, highlightthickness=0, width=self.GL,
                                 height=e(22), cursor="hand2")
        self.mode_cv.pack(padx=10, pady=(e(8), 0), anchor="w")
        self.mode_cv.bind("<Button-1>", self._changer_mode)
        self._mode_txt = None

        # objet glisse ou case cliquee : bandeau de section + texte
        self.sec_objet = self._bandeau(gauche, "DETAIL DE LA CASE")
        self.label = tk.Label(gauche, text="Demarrage...", fg=TEXTE, bg=FOND,
                              font=(POLICE, P(9)), justify="left", anchor="nw",
                              wraplength=self.GL)
        self.label.pack(fill="x", padx=10, pady=(e(4), e(4)))

        # apercu des objets probables (tuiles : image, nom, %)
        self.apercu = tk.Canvas(gauche, bg=FOND, highlightthickness=0, width=self.GL, height=1)
        self.apercu.pack(padx=10, pady=(e(2), e(4)), anchor="w")
        self._images = {}             # cache des images (sinon Tk les efface)
        self._mesures, self._polices = {}, {}
        self._ids = ids_icones()
        self._cands = None

        # boutons de validation : orange (comme « Acheter ») et gris (comme « Retour »)
        self.cadre_ok = tk.Frame(gauche, bg=FOND)
        self._bouton(self.cadre_ok, "OUI, C'EST BON", self._oui, ORANGE, NOIR_TXT
                     ).pack(side="left", expand=True, fill="x", padx=(0, e(3)))
        self._bouton(self.cadre_ok, "NON, REFAIRE", self._non, GRIS_BOUTON, NOIR_TXT
                     ).pack(side="left", expand=True, fill="x", padx=(e(3), 0))
        self._boutons_visibles = False

        # bas de colonne : aide en « touches » comme « ESC Mettre fin au dialogue »
        bas = tk.Frame(gauche, bg=FOND)
        bas.pack(side="bottom", fill="x", padx=10, pady=(e(4), e(8)))
        aide = tk.Canvas(bas, bg=FOND, highlightthickness=0, width=self.GL, height=e(16))
        aide.pack(side="bottom", anchor="w", pady=(e(6), 0))
        self._aide(aide, (("Clic case", "details"), ("Clic droit", "quitter")))
        self.bouton = self._bouton(bas, "\u21bb  NOUVELLE GRILLE", self._nouvelle, BANDEAU,
                                   TEXTE_DOUX, petit=True)
        self.bouton.pack(side="bottom", fill="x")

        # mini-carte du marchand
        self.sec_carte = self._bandeau(droite, "STOCK DU MARCHAND", largeur=None)
        self.canvas = tk.Canvas(droite, bg=FOND, highlightthickness=0, width=10, height=1)
        self.canvas.pack(padx=10, pady=(e(4), e(2)))
        self.legende = tk.Canvas(droite, bg=FOND, highlightthickness=0, height=e(31),
                                 width=9 * self.CASE)
        self.legende.pack(padx=10, pady=(e(2), e(8)))
        self._dessiner_legende()

        for w in (self.root, titre, self.label, self.canvas) + tuple(titre.winfo_children()[:3]):
            w.bind("<Button-1>", self._debut)
            w.bind("<B1-Motion>", self._glisser)
            w.bind("<ButtonRelease-1>", self._memoriser)
            w.bind("<Button-3>", lambda e: self.root.destroy())
            if w is not self.canvas:      # sur la carte, le clic sert a voir une case
                w.bind("<Double-Button-1>", lambda e: self.carte and self.carte.vider())
        self.canvas.bind("<ButtonRelease-1>", self._relache_carte)
        self._selection = None            # case cliquee dans la carte (col, lig)
        self._texte = None
        self._version = -1
        self._visible = True
        self._cacher_apres = time.time() + 5      # "Pret" visible 5 s au demarrage
        self._lock = threading.Lock()
        self._glisse_fenetre = False
        self.root.after(100, self._maj)

    # --- elements de style du jeu -------------------------------------------
    def _bandeau(self, parent, texte, largeur=True):
        """Bandeau de section gris, texte en capitales (comme « Materiel mysterieux »)."""
        tk = self.tk
        b = tk.Frame(parent, bg=BANDEAU)
        b.pack(fill="x", padx=10, pady=(max(1, round(10 * ECH)), 0))
        tk.Frame(b, bg=TEXTE_PALE, width=max(1, round(2 * ECH))).pack(side="left", fill="y")
        lbl = tk.Label(b, text=texte, fg=TEXTE_DOUX, bg=BANDEAU, font=(POLICE, P(7), "bold"),
                       padx=max(1, round(6 * ECH)), pady=max(1, round(2 * ECH)), anchor="w")
        lbl.pack(side="left")
        b.droite = tk.Label(b, text="", fg=TEXTE_PALE, bg=BANDEAU, font=(POLICE, P(7)),
                            padx=max(1, round(6 * ECH)))
        b.droite.pack(side="right")
        return b

    def _bouton(self, parent, texte, cmd, fond, coul, petit=False):
        """Bouton plat du jeu : orange (« Acheter ») ou gris clair (« Retour »)."""
        tk = self.tk
        clair = {ORANGE: "#d9673d", GRIS_BOUTON: "#b8b9b8", BANDEAU: "#2a2c2b"}.get(fond, fond)
        b = tk.Label(parent, text=texte, bg=fond, fg=coul, cursor="hand2",
                     font=(POLICE, P(8) if petit else P(9), "bold"),
                     padx=max(1, round(4 * ECH)), pady=max(1, round((3 if petit else 5) * ECH)))
        b.bind("<Button-1>", lambda ev: cmd())
        b.bind("<Enter>", lambda ev: b.config(bg=clair))
        b.bind("<Leave>", lambda ev: b.config(bg=fond))
        return b

    def _touche(self, c, x, y, touche, texte):
        """Petite touche encadree + texte (comme « ESC  Mettre fin au dialogue »)."""
        pol_t, pol = (POLICE, P(6), "bold"), (POLICE, P(7))
        lt = self._largeur(touche, pol_t)
        h = -P(6) + 4
        c.create_rectangle(x, y - h / 2, x + lt + 8, y + h / 2, outline=TEXTE_DOUX, fill=FOND)
        c.create_text(x + 4 + lt / 2, y, text=touche, fill=TEXTE_DOUX, font=pol_t)
        t = c.create_text(x + lt + 13, y, text=texte, anchor="w", fill=TEXTE_PALE, font=pol)
        return c.bbox(t)[2] + 12

    def _aide(self, c, paires):
        x = 1
        for touche, texte in paires:
            x = self._touche(c, x, c.winfo_reqheight() / 2, touche, texte)

    def _debut(self, e):
        self._glisse_fenetre = True
        self._appui = (e.x_root, e.y_root)
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _relache_carte(self, e):
        """Relache sur la carte : un vrai clic (sans deplacer la fenetre) montre
        le detail de la case a gauche ; sinon c'etait un deplacement de fenetre."""
        ax, ay = getattr(self, "_appui", (e.x_root, e.y_root))
        self._memoriser()
        if abs(e.x_root - ax) > 4 or abs(e.y_root - ay) > 4:
            return
        k = self.CASE
        col = int(self.canvas.canvasx(e.x) // k)
        lig = int(self.canvas.canvasy(e.y) // k)
        if not self.carte:
            return
        trouve = self.carte.objet_en(col, lig)
        if trouve is None:
            self._selection = None
            self._version = -1                   # redessiner sans la selection
            return
        self._selection = trouve[0]
        self._version = -1
        fn = getattr(self.carte, "details_case", None)
        res = fn(trouve[0]) if fn else None
        if res:
            texte, cands = res
            self.label.config(text=texte)
            self._dessiner_apercu(cands)

    def _glisser(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _dessiner_legende(self):
        l = self.legende
        z = ECH
        police = (POLICE, P(7))

        def item(x, y, txt, bord=None, texte_coul=None, pointille=False, symbole=None,
                 fond=CASE_FOND, epais=2):
            if bord:
                l.create_rectangle(x, y - 4.5 * z, x + 9 * z, y + 4.5 * z, outline=bord,
                                   fill=fond, width=1 if pointille else epais,
                                   dash=(2, 2) if pointille else None)
                if symbole:
                    l.create_text(x + 4.5 * z, y, text=symbole, fill=TEXTE_DOUX,
                                  font=(POLICE, P(6), "bold"))
                x += 13 * z
            t = l.create_text(x, y, text=txt, anchor="w", fill=texte_coul or TEXTE_DOUX, font=police)
            return l.bbox(t)[2] + 10 * z

        x = 0
        x = item(x, 8.5 * z, "rouge", bord=ROUGE, fond=ROUGE_FOND)
        x = item(x, 8.5 * z, "chance rouge \u2605", bord=ORANGE)
        item(x, 8.5 * z, "faible", bord=FAIBLE, epais=1)
        x = item(0, 22.5 * z, "inconnu", bord=INCONNU, pointille=True, symbole="?")
        for coul, txt in ((TEXTE, "commun"), (VERT, "peu commun"), (BLEU_RARE, "rare")):
            x = item(x, 22.5 * z, txt, texte_coul=coul)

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
        self._selection = None

    def _dessiner_apercu(self, cands):
        cands = [x for x in cands if x[1] >= 1]
        a = self.apercu
        a.delete("all")
        if not cands:
            a.config(width=10, height=1)
            return
        t, ecart = round(40 * ECH), round(5 * ECH)
        a.config(width=self.GL, height=len(cands) * (t + ecart))
        pol_p = (POLICE, P(11), "bold")
        pol_n = (POLICE, P(8))
        for i, (nom, p, rouge) in enumerate(cands):
            y0 = i * (t + ecart)
            # tuile complete, comme une ligne d'inventaire du jeu
            a.create_rectangle(0, y0, self.GL - 1, y0 + t, outline=BORD,
                               fill=ROUGE_FOND if rouge else PANNEAU)
            a.create_rectangle(0, y0, t, y0 + t, outline=ROUGE if rouge else BORD,
                               fill="#2a100d" if rouge else CASE_FOND)
            img = self.image(nom, t - 8, t - 10)
            if img:
                a.create_image(t / 2, y0 + t / 2 - 1, image=img)
            # barre de rarete sous l'image (rouge = objet rouge)
            a.create_rectangle(1, y0 + t - max(2, round(2 * ECH)), t - 1, y0 + t - 1,
                               fill=ROUGE if rouge else TEXTE_PALE, outline="")
            a.create_text(self.GL - 8, y0 + t / 2, text=f"{p:.0f} %", anchor="e",
                          fill=ROUGE_TXT if rouge else OR if p >= 50 else TEXTE, font=pol_p)
            place = self.GL - t - 22 - self._largeur("100 %", pol_p)
            a.create_text(t + 8, y0 + t / 2, text=("\u2605 " if rouge else "") + nom,
                          anchor="w", width=place, fill=ROUGE_TXT if rouge else TEXTE,
                          font=pol_n)

    def _oui(self):
        if self.carte:
            lh, n = getattr(self.carte, "vue", (0, LIGNES_VISIBLES))
            self.carte.confirmer(lh, n)
            self.ecrire("Grille validee.\nGlisse les objets (surtout les cases orange).")

    def _non(self):
        if self.carte:
            self.carte.refaire()
            self.ecrire("Je relis la grille...\nEloigne la souris de la grille du marchand.")

    def _nouvelle(self):
        """Repart de zero : remesure la grille du marchand et relit tous les objets."""
        if self.carte:
            self.carte.refaire()
            self.carte.forcer = True
            self.ecrire("Nouvelle grille...\nEloigne la souris de la grille du marchand.")

    def _memoriser(self, e=None):
        self._glisse_fenetre = False
        try:
            self._fichier_pos.write_text(f"{self.root.winfo_x()} {self.root.winfo_y()}")
        except Exception:
            pass

    COURT = {"Mystery Cargo": "Myst.", "Uncommon Mystery Cargo": "Myst.",
             "Rare Mystery Cargo": "Myst.", "Rare Collectibles": "Collec.",
             "Uncommon Collectibles": "Collec.", "Collectibles": "Collec.",
             "Rare Medical Supplies": "Medic.", "Medical Supplies": "Medic.",
             "Uncommon Military Items": "Milit.", "Military Items": "Milit.",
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
        nc = grille[2]
        # hauteur : jusqu'au dernier objet connu ou au bas de la partie visible
        vis = getattr(self.carte, "lignes_vis", LIGNES_VISIBLES) if self.carte else LIGNES_VISIBLES
        bas = defil + vis
        for (col, lig), v in list((dispo or {}).items()) + list(objets.items()):
            bas = max(bas, lig + v[1])
        nl = min(grille[3], int(np.ceil(bas)))
        larg, haut = nc * k + 1, nl * k + 1
        # trop haute pour l'ecran : on ne montre que les lignes autour de la partie
        # visible en jeu (la mini-carte suit le defilement)
        try:
            # hauteur de l'ecran moins titre, legende et marges
            place = self.root.winfo_screenheight() - round(90 * ECH) - 120
        except Exception:
            place = 650
        max_l = max(8, int(place // k))
        haut_vue = min(haut, max_l * k + 1)
        debut = 0
        if nl > max_l:
            debut = int(min(max(0, defil - 2), nl - max_l))
        c.config(width=larg, height=haut_vue, scrollregion=(0, 0, larg, haut))
        c.yview_moveto(debut * k / haut)
        c.create_rectangle(0, 0, larg - 1, haut - 1, fill=PANNEAU, outline=BORD)
        for i in range(1, nc):                                   # quadrillage discret
            c.create_line(i * k, 1, i * k, haut - 1, fill=LIGNE)
        for j in range(1, nl):
            c.create_line(1, j * k, larg - 1, j * k, fill=LIGNE)
        # partie de la grille visible a l'ecran : coins dores
        ya, yb = defil * k + 1, (defil + vis) * k - 1
        c.create_rectangle(1, ya, larg - 2, yb, outline=TEXTE_PALE, dash=(2, 4), width=1)
        lc = max(6, round(9 * ECH))
        for (xa, sx) in ((1, 1), (larg - 2, -1)):
            for (yy, sy) in ((ya, 1), (yb, -1)):
                c.create_line(xa, yy + sy * lc, xa, yy, xa + sx * lc, yy, fill=OR, width=2)
        if self.sec_carte is not None:
            self.sec_carte.droite.config(text=f"{len(dispo or {})} cargaisons")
        chances = getattr(self.carte, "chance_rouge", {}) if self.carte else {}
        prix_cases = dict(getattr(self.carte, "prix", {}) or {}) if self.carte else {}
        m = 2   # marge interieure des cases
        petit = (POLICE, P(6), "bold")
        # cases reperees, pas encore glissees : type (couleur de rarete) + chance d'objet rouge
        for (col, lig), (w, h, typ, _) in (dispo or {}).items():
            if (col, lig) in objets:
                continue
            x0, y0 = col * k + m, lig * k + m
            x1, y1 = (col + w) * k - m, (lig + h) * k - m
            prix = prix_cases.get((col, lig))
            taille = f"{min(w, h)}x{max(w, h)}"
            # chance de rouge : type + prix + taille de la case (le plus precis connu)
            ch = chances.get((typ, prix, taille))
            if ch is None:
                ch = chances.get((typ, prix), chances.get(typ, 0)) if prix else chances.get(typ, 0)
            bord = ORANGE if ch >= 1 else FAIBLE if ch > 0.2 else "#333534"
            c.create_rectangle(x0, y0, x1, y1, outline=bord,
                               fill="#211915" if ch >= 1 else CASE_FOND,
                               width=2 if ch >= 1 else 1)
            place = x1 - x0 - 5
            etiquette = self._tenir(self.COURT.get(typ, "?"), place, petit)
            c.create_text(x0 + 3, y0 + 2, text=etiquette, anchor="nw",
                          fill=rarete(typ), font=petit)
            pol = (POLICE, P(6))
            haut_ok = (y1 - y0) >= 2.4 * -P(6)
            reste = place
            if ch > 0.2:
                chance = f"\u2605{ch:.1f}%"
                # seulement s'il y a la place (sinon les textes se chevauchent)
                if self._largeur(chance, pol) <= place and haut_ok:
                    c.create_text(x1 - 3, y1 - 2, text=chance, anchor="se",
                                  fill=ORANGE_TXT if ch >= 1 else OR, font=pol)
                    reste = place - self._largeur(chance, pol) - 4
            if prix:                                   # prix lu dans la bulle du jeu
                etiq = f"{prix // 1000}k"
                larg_p = self._largeur(etiq, pol)
                ligne = 1.25 * -P(6)
                if (y1 - y0) >= 3.4 * -P(6) and larg_p <= place:
                    # case assez haute : sous le type, en haut a gauche
                    c.create_text(x0 + 3, y0 + 2 + ligne, text=etiq, anchor="nw",
                                  fill=TEXTE_DOUX, font=pol)
                elif haut_ok and larg_p <= reste:
                    c.create_text(x0 + 3, y1 - 2, text=etiq, anchor="sw", fill=TEXTE_DOUX,
                                  font=pol)
                elif larg_p + self._largeur(etiquette, petit) + 6 <= place:
                    c.create_text(x1 - 3, y0 + 2, text=etiq, anchor="ne", fill=TEXTE_DOUX,
                                  font=pol)
        # objets glisses : images des objets probables, comme des vignettes
        for (col, lig), (w, h, texte, rouge) in objets.items():
            x0, y0 = col * k + m, lig * k + m
            x1, y1 = (col + w) * k - m, (lig + h) * k - m
            if texte == "?":               # glisse mais non identifie
                c.create_rectangle(x0, y0, x1, y1, outline=INCONNU, fill=CASE_FOND,
                                   width=1, dash=(2, 2))
                c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text="?", fill=TEXTE_DOUX,
                              font=(POLICE, -min(-P(14), int(min(x1 - x0, y1 - y0) * 0.6)), "bold"))
                continue
            c.create_rectangle(x0, y0, x1, y1, outline=ROUGE if rouge else TEXTE_DOUX,
                               fill=ROUGE_FOND if rouge else "#232624", width=2)
            cands = list((details or {}).get((col, lig)) or [])[:4]
            if not cands:
                if texte:
                    c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=texte, width=w * k - 4,
                                  fill=ROUGE_TXT if rouge else TEXTE_DOUX, font=petit,
                                  justify="center")
                continue
            self._vignettes(c, cands, x0 + 2, y0 + 2, x1 - 2, y1 - 2)
        sel = getattr(self, "_selection", None)
        if sel is not None:
            tout = dict(dispo or {})
            tout.update({kk: (v[0], v[1]) + tuple(v[2:]) for kk, v in objets.items()})
            if sel in tout:
                w, h = tout[sel][0], tout[sel][1]
                sx0, sy0 = sel[0] * k, sel[1] * k
                c.create_rectangle(sx0, sy0, sx0 + w * k, sy0 + h * k, outline=OR, width=3)
        if nl > max_l:
            self._fleches(debut, max_l, nl, larg)

    def _largeur(self, texte, police):
        """Largeur en pixels d'un texte dans une police (memorisee)."""
        cle = (texte, police)
        if cle not in self._mesures:
            import tkinter.font as tkfont
            f = self._polices.get(police)
            if f is None:
                f = self._polices[police] = tkfont.Font(root=self.root, family=police[0],
                                                        size=police[1],
                                                        weight="bold" if "bold" in police else "normal")
            self._mesures[cle] = f.measure(texte)
        return self._mesures[cle]

    def _tenir(self, texte, place, police):
        """Raccourcit le texte pour qu'il tienne dans la place donnee."""
        if self._largeur(texte, police) <= place:
            return texte
        t = texte.rstrip(".")
        while len(t) > 2 and self._largeur(t + ".", police) > place:
            t = t[:-1]
        return t + "."

    def _vignettes(self, c, cands, x0, y0, x1, y1):
        """1 a 4 objets probables dans une case : image + % (barre rouge = objet rouge).
        Les objets a moins de 1 % ne sont pas montres ; une petite case en montre moins."""
        cands = [x for x in cands if x[1] >= 1]
        if not cands:
            return
        larg, haut = x1 - x0, y1 - y0
        k = self.CASE
        surface = max(1, round(larg / k) * round(haut / k))
        cands = cands[:1 if surface == 1 else 2 if surface == 2 else 4]
        n = len(cands)
        larg, haut = x1 - x0, y1 - y0
        if n == 1:
            cases = [(x0, y0, x1, y1)]
        elif n == 2:
            if larg >= haut:
                cases = [(x0, y0, x0 + larg / 2, y1), (x0 + larg / 2, y0, x1, y1)]
            else:
                cases = [(x0, y0, x1, y0 + haut / 2), (x0, y0 + haut / 2, x1, y1)]
        else:
            mx, my = x0 + larg / 2, y0 + haut / 2
            cases = [(x0, y0, mx, my), (mx, y0, x1, my), (x0, my, mx, y1), (mx, my, x1, y1)][:n]
        police = (POLICE, P(6) if n > 1 else P(7), "bold")
        for (nom, p, r), (a, b, cc, d) in zip(cands, cases):
            bas = -P(7) + 2 if (d - b) > 2.2 * -P(7) else 0   # place pour le % sous l'image
            img = self.image(nom, cc - a - 2, d - b - 2 - bas)
            if img:
                c.create_image((a + cc) / 2, (b + d - bas) / 2, image=img)
            else:
                c.create_text((a + cc) / 2, (b + d) / 2, text=nom_court(nom), width=cc - a - 2,
                              fill=TEXTE_DOUX, font=(POLICE, P(5)), justify="center")
            if r:                                     # objet rouge : trait rouge en bas
                c.create_line(a + 2, d - 1, cc - 2, d - 1, fill=ROUGE, width=2)
            t = c.create_text(cc - 2, d - 3, text=f"{p:.0f}%", anchor="se",
                              fill=ROUGE_TXT if r else OR if p >= 50 else TEXTE, font=police)
            bx = c.bbox(t)
            if bx:                                    # petit fond sombre sous le %
                fond = c.create_rectangle(bx[0] - 1, bx[1], bx[2] + 1, bx[3], fill=FOND,
                                          outline="")
                c.tag_lower(fond, t)

    def _fleches(self, debut, max_l, nl, larg):
        """Petites fleches : il reste des lignes au-dessus / en dessous."""
        c, k = self.canvas, self.CASE
        if debut > 0:
            c.create_text(larg - 6, debut * k + 2, text=f"▲ {debut}", anchor="ne",
                          fill=OR, font=(POLICE, P(7), "bold"))
        reste = nl - debut - max_l
        if reste > 0:
            c.create_text(larg - 6, (debut + max_l) * k - 2, text=f"▼ {reste}", anchor="se",
                          fill=OR, font=(POLICE, P(7), "bold"))

    def _changer_mode(self, e=None):
        partie = getattr(self.carte, "partie", None) if self.carte else None
        if partie is not None:
            partie.suivant()

    def _maj_mode(self):
        partie = getattr(self.carte, "partie", None) if self.carte else None
        txt = partie.texte() if partie is not None else "Mode : moyenne de toutes les cartes"
        if txt == self._mode_txt:
            return
        self._mode_txt = txt
        mode = getattr(partie, "mode", None)
        coul = {"Forbidden": ROUGE_TXT, "Lockdown": ORANGE_TXT, "Normal": VERT}.get(mode, TEXTE_DOUX)
        c = self.mode_cv
        c.delete("all")
        larg, haut = self.GL, int(c.cget("height"))
        c.create_rectangle(0, 0, larg - 1, haut - 1, fill=PANNEAU, outline=BORD)
        c.create_rectangle(0, 0, max(2, round(3 * ECH)), haut, fill=coul, outline="")
        valeur = txt.replace("Mode : ", "")
        auto = ""
        if valeur.endswith(")") and "(" in valeur:
            valeur, auto = valeur.rsplit("(", 1)
            auto = auto.rstrip(")")
        t = c.create_text(round(10 * ECH), haut / 2, text="PARTIE", anchor="w",
                          fill=TEXTE_PALE, font=(POLICE, P(7), "bold"))
        x = c.bbox(t)[2] + round(8 * ECH)
        v = c.create_text(x, haut / 2, text=valeur.strip().upper(), anchor="w", fill=coul,
                          font=(POLICE, P(8), "bold"))
        fin_valeur = c.bbox(v)[2]
        if auto:
            x_touche = (larg - self._largeur(auto, (POLICE, P(7)))
                        - self._largeur("clic", (POLICE, P(6), "bold")) - 30)
            if x_touche > fin_valeur + 8:          # seulement s'il y a la place
                self._touche(c, x_touche, haut / 2, "clic", auto)

    def _eviter_grille(self, grille):
        """La fenetre ne doit jamais cacher la grille du marchand (sinon le scan
        la voit mal) : si elle deborde dessus, elle se decale a gauche."""
        if not grille or self._glisse_fenetre:
            return
        try:
            gauche_grille = int(grille[0] * 2)          # vrais pixels
            x, larg = self.root.winfo_x(), self.root.winfo_width()
            if larg > 50 and x < gauche_grille and x + larg > gauche_grille - 10:
                nx = max(0, gauche_grille - larg - 30)
                self.root.geometry(f"+{nx}+{self.root.winfo_y()}")
        except Exception:
            pass

    def _dessiner_etapes(self, etape):
        """Trois onglets, comme « Acheter / Vendre » : l'etape en cours est l'onglet
        brun a texte orange, les etapes faites sont cochees."""
        e = self.etapes
        e.delete("all")
        larg, haut = self.GL, int(e.cget("height"))
        noms = ("GRILLE", "VALIDER", "GLISSER")
        ecart = max(2, round(3 * ECH))
        w = (larg - 2 * ecart) / 3
        for i, nom in enumerate(noms, 1):
            x0 = (i - 1) * (w + ecart)
            fait, actuel = i < etape, i == etape
            fond = ONGLET if actuel else PANNEAU
            e.create_rectangle(x0, 0, x0 + w, haut - 1, fill=fond,
                               outline=ORANGE if actuel else BORD)
            if actuel:      # trait orange sous l'onglet actif
                e.create_rectangle(x0, haut - max(2, round(2 * ECH)), x0 + w, haut,
                                   fill=ORANGE, outline="")
            texte = ("\u2713 " if fait else f"{i}  ") + nom
            e.create_text(x0 + w / 2, haut / 2, text=texte,
                          fill=ORANGE_TXT if actuel else TEXTE_DOUX if fait else TEXTE_PALE,
                          font=(POLICE, P(8), "bold"))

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
            self._eviter_grille(grille)
            self._maj_mode()
            etape = 3 if self.carte.valide else 2 if dispo else 1
            if etape != self._etape:
                self._etape = etape
                self._dessiner_etapes(etape)
            with self._lock:
                cands, self._cands = self._cands, None
            if cands is not None:
                self._dessiner_apercu(cands)
            if demander != self._boutons_visibles:
                self._boutons_visibles = demander
                if demander:
                    self.cadre_ok.pack(after=self.apercu, pady=(6, 6), fill="x", padx=10)
                    self.label.config(text=f"Grille detectee : {len(dispo)} objets.\n"
                                           "Est-ce que c'est bon ?")
                else:
                    self.cadre_ok.pack_forget()
            montrer = self.carte.ouvert or time.time() < self._cacher_apres
            if montrer != self._visible:
                self._visible = montrer
                if montrer:
                    self.root.deiconify()
                    self.root.attributes("-topmost", True)
                else:
                    self.root.withdraw()
        self.root.after(100, self._maj)

    def ecrire(self, texte):
        log.info(texte.replace("\n", " | "))
        with self._lock:
            self._texte = texte

    def lancer(self):
        self.root.mainloop()
