"""Donnees du marchand : objets, cargaisons, images (source : abibuilder.com)."""
from .config import RACINE, DOSSIER_ICONES


def norm(nom):
    return nom.replace("★", "").replace('"', "").strip().lower()


def nom_court(nom):
    return nom.replace("★", "").replace('"', "").strip()


def charger_objets():
    """objets.txt : 'son | objet | taille' -> {son: {taille: [objets]}}"""
    f = RACINE / "objets.txt"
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


def infos_objets():
    """norm(nom) -> (nom affiche, son, taille, rouge) depuis objets.txt."""
    f = RACINE / "objets.txt"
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


def charger_cargaisons():
    """cargaisons.json : type -> {objet: % de chance} (source : abibuilder)."""
    import json
    f = RACINE / "cargaisons.json"
    try:
        brut = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {t: {norm(o): p for o, p in d.items()} for t, d in brut.items()}


def ids_icones():
    """norm(nom) -> id de l'image (icones.txt)."""
    f = RACINE / "icones.txt"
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


def candidats(son, taille, typ, infos, cargaisons, sons_connus, exacte=True):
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
        if son is not None:
            # son = une famille, ou plusieurs familles possibles (son appris en cours)
            if (groupe not in son) if isinstance(son, (set, frozenset, list, tuple)) else groupe != son:
                continue
        if son is None and groupe in sons_connus:
            p *= 0.1        # son non reconnu : peu probable que ce soit un de ces objets
        liste.append((nom, t, p, rouge))
    if taille:
        # un objet n'a qu'une seule forme : on ne garde que ceux de la bonne taille
        # (taille exacte si l'objet a ete lu sur la grille, sinon taille qui peut
        # contenir la partie vue)
        a, b = sorted(int(v) for v in taille.split("x"))
        def compatible(t):
            c, d = sorted(int(v) for v in t.split("x"))
            return (c, d) == (a, b) if exacte else (a <= c and b <= d)
        liste = [l for l in liste if compatible(l[1])]
    total = sum(p for _, _, p, _ in liste) or 1
    liste = [(nom, 100 * p / total, rouge) for nom, _, p, rouge in liste]
    return sorted(liste, key=lambda l: -l[1])
