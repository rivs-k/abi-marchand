"""Reglages, constantes et fichier config.txt."""
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CONFIG = RACINE / "config.txt"
DOSSIER = RACINE / "sons"            # bibliotheque de sons de reference
DOSSIER_ICONES = RACINE / "icones"   # images des objets (telechargees)

# audio
SR = 48000
BLOC = 1024
SEUIL_FACTEUR = 4.0   # seuil = bruit de fond x ce facteur
SILENCE_FIN = 0.15    # secondes de silence pour terminer un son
DUREE_MAX = 1.5
DUREE_MIN = 0.05

# ecran
FPS_ECRAN = 12
SEUIL_ROUGE = 22      # rougeur minimale (R - max(G,B)) des cases surlignees
COLONNES_MARCHAND = 9  # la grille du marchand fait toujours 9 cases de large
LIGNES_MARCHAND = 30   # hauteur totale (il faut defiler pour voir le bas)
LIGNES_VISIBLES = 11   # lignes visibles sans defiler (moins avec un bandeau)
FENETRE_AVANT = 1.0   # s : images analysees avant le debut du son
FENETRE_APRES = 0.8   # s : images analysees apres la fin du son

CONFIG_DEFAUT = {"ressemblance_min": 70.0, "taille_fenetre": 100.0, "cellule": 32.0}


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
              "# taille_fenetre : taille de la fenetre en % (100 = adaptee a l'ecran ; 80 = plus petite...)",
              "# cellule : taille d'une case en pixels (auto, supprime la ligne pour refaire)"]
    lignes += [f"{k}={v:g}" for k, v in conf.items()]
    CONFIG.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def cellule_px(conf):
    return float(conf.get("cellule", 32)) * 2
