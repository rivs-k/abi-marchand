"""Boucle principale et commandes."""
import sys
import threading
import time
import numpy as np
import soundfile as sf

from .config import (SR, DOSSIER, RACINE, CONFIG, COLONNES_MARCHAND, LIGNES_MARCHAND,
                     lire_config, ecrire_config, cellule_px)
from .audio import evenements_t, charger_sons, reconnaitre, extrait, FOND
from .donnees import (charger_objets, infos_objets, charger_cargaisons, candidats,
                      telecharger_icones, nom_court, type_cargaison, TYPES_FR)
from .ecran import Ecran, taille_objet, choisir_rect
from .grille import Carte, scanner_marchand
from .ocr import lire_texte_case, lire_texte_image, lire_texte_ecran
from .interface import Fenetre
from .journal import log
from .apprentissage import Apprenti, SIM_GROUPE
from .profils import Donnees, Partie, lire_partie

# secondes de son gardees avant / apres le debut d'un glissement
AVANT_APRES_PRISE = (0.35, 0.7)


def sons_manquants():
    """Familles de sons pas encore enregistrees, de la plus utile a la moins
    utile : [(part en %, famille, [(objet, taille), ...])]."""
    import collections
    infos = infos_objets()
    cargaisons = charger_cargaisons()
    poids = collections.Counter()
    for d in cargaisons.values():
        tot = sum(d.values()) or 1
        for o, p in d.items():
            poids[o] += p / tot / max(1, len(cargaisons))
    DOSSIER.mkdir(exist_ok=True)
    enregistres = {d.name.lower() for d in DOSSIER.iterdir() if d.is_dir() and any(d.glob("*.wav"))}
    familles = collections.defaultdict(list)
    for cle, (nom, son, taille, _) in infos.items():
        if son not in enregistres:
            familles[son].append((poids.get(cle, 0.0), nom, taille))
    res = []
    for son, objs in familles.items():
        objs.sort(reverse=True)
        res.append((100 * sum(p for p, _, _ in objs), son, [(n, t) for _, n, t in objs]))
    return sorted(res, reverse=True)


def afficher_sons_manquants(n=15):
    manque = sons_manquants()
    if not manque:
        print("Tous les sons des objets du marchand sont enregistres.")
        return
    total = sum(p for p, _, _ in manque)
    print(f"Sons pas encore enregistres : {len(manque)} familles "
          f"({total:.0f} % des objets du marchand). Les plus utiles d'abord ;")
    print("un seul objet par famille suffit (meme son pour toute la famille) :\n")
    for p, son, objs in manque[:n]:
        ex = ", ".join(f"{o} ({t})" for o, t in objs[:4])
        print(f"  {son:6s} {p:4.1f} %   {ex}")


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
    afficher_sons_manquants()
    flux = evenements_t()
    print("\nMode apprentissage. Laisse le jeu ouvert sur ton inventaire (hors raid).")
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


class _Contexte:
    conf = None

    @property
    def cellule(self):
        """Taille d'une case (capture a mi-resolution), toujours a jour : le scan
        de la grille la re-mesure (autre resolution, bandeau...)."""
        return (self.conf or {}).get("cellule")


def _cellule_sous(ctx, x, y):
    """Objet connu de la carte du marchand sous le point (x, y) de l'ecran."""
    carte, ecran, cellule = ctx.carte, ctx.ecran, ctx.cellule
    if carte is None or not carte.ouvert or not carte.grille or not cellule:
        return None, False
    ox, oy = ecran.origine_ecran
    gx, gy = carte.grille[0], carte.grille[1]
    cx, cy = ((x - ox) / 2 - gx) / cellule, ((y - oy) / 2 - gy) / cellule
    dans = 0 <= cx < COLONNES_MARCHAND and 0 <= cy < carte.lignes_vis
    return (carte.objet_en(int(cx), int(cy + carte.defil)) if dans else None), dans


def _garder_capture(ctx, son, nom, ressemblance, etiquette):
    """Garde le son dans captures/ (pour ameliorer la bibliotheque) ; 400 max."""
    try:
        sf.write(ctx.captures / f"{int(time.time() * 1000)}_{nom}_{ressemblance:.0f}_{etiquette}.wav",
                 son, SR)
        vieux = sorted(ctx.captures.glob("*.wav"))
        for f in vieux[:-400]:
            try:
                f.rename(ctx.vieux / f.name)
            except Exception:
                pass
    except Exception:
        pass


def _identifier(ctx, sortie, fenetre, son, nom, ressemblance, trouve, zones=(), rects=()):
    """Identifie l'objet glisse et met a jour la fenetre et la carte.
    son peut etre None (aucun bruit de prise entendu) : l'objet devient « ? »."""
    carte, cellule, infos, cargaisons = ctx.carte, ctx.cellule, ctx.infos, ctx.cargaisons
    taille = taille_objet(list(zones), cellule) if (cellule and zones) else None
    if carte is not None:
        carte.dernier = time.time()
        if trouve is None and rects:
            pos = carte.position(list(rects), cellule)
            trouve = carte.objet_en(pos[0], pos[1]) if pos else None
    if trouve:
        lw, lh = trouve[1][0], trouve[1][1]
        taille = f"{min(lw, lh)}x{max(lw, lh)}"
    tailles_son = ctx.objets.get(nom.lower(), {}) if nom else {}

    def tient(t, u):   # une vue partielle t peut tenir dans la taille u
        a, b = sorted(int(v) for v in t.split("x"))
        c, d = sorted(int(v) for v in u.split("x"))
        return a <= c and b <= d
    son_ok = bool(nom) and ressemblance >= ctx.mini and not (
        taille and tailles_son and not any(tient(taille, u) for u in tailles_son))

    # description de la case (type de cargaison)
    if trouve and trouve[1][2]:
        typ, texte = trouve[1][2], trouve[1][3]
    else:
        rect = choisir_rect(list(rects), cellule, taille)
        texte = lire_texte_case(rect, ctx.ecran.origine_ecran, cellule) if rect and cellule else ""
        typ = type_cargaison(texte) if texte else None
    famille = nom.lower() if son_ok else None
    # son inconnu de la bibliotheque : est-ce un son deja entendu (appris en cours) ?
    son_audible = son is not None and bool(nom)
    apprenti = getattr(ctx, "apprenti", None)
    appris_info = None
    if not son_ok and son_audible and apprenti is not None and trouve:
        g, r = apprenti.reconnaitre(son)
        if g is not None and r >= SIM_GROUPE:
            fams = apprenti.familles(g)
            if fams:
                famille = fams if len(fams) > 1 else next(iter(fams))
                son_ok, nom, ressemblance = True, "appris", 100 * r
                appris_info = sorted(fams)
    # prix lu dans la bulle du jeu : tables de tirage de ce prix seulement
    prix = carte.prix.get(trouve[0]) if (carte is not None and trouve) else None
    if prix and typ and ctx.donnees is not None:
        cargaisons = {typ: ctx.donnees.distribution(ctx.partie.profils(), typ, prix)}
    cands = candidats(famille, taille, typ,
                      infos, cargaisons, ctx.sons_connus, exacte=bool(trouve))
    if not cands and prix:     # prix mal lu ? on refait sans le prix
        cands = candidats(famille, taille, typ,
                          infos, ctx.cargaisons, ctx.sons_connus, exacte=bool(trouve))
    # case entouree de rouge seulement si c'est PROBABLEMENT un objet rouge
    chance_rouge = sum(p for _, p, r in cands if r)
    rouge = son_ok and chance_rouge >= 50
    # un meme objet glisse plusieurs fois : on garde la meilleure reconnaissance
    if trouve and carte is not None:
        score = ressemblance if son_ok else 0
        ancien = carte.memo.get(trouve[0])
        if ancien and ancien[0] >= score:
            _, nom, ressemblance, son_ok, cands, rouge = ancien[:6]
            appris_info = ancien[6] if len(ancien) > 6 else None
        else:
            carte.memo[trouve[0]] = (score, nom, ressemblance, son_ok, cands, rouge, appris_info)
    log.info(f"(son {nom} {ressemblance:.0f}% ok={son_ok} taille={taille} "
             f"texte={texte!r} type={typ})")

    cands = [x for x in cands if x[1] >= 1]     # 0 % : inutile de l'afficher
    identifie = son_ok and bool(cands)
    if not identifie:          # on ne sait pas ce que c'est : pas de faux nom
        cands, rouge = [], False
    lignes = [f"{TYPES_FR.get(typ) or (texte.splitlines()[0] if texte else 'Description ?')}"
              f"  -  taille {taille or '?'}" + (f"  -  {prix:,} koens".replace(",", " ") if prix else "")]
    if identifie:
        if appris_info:
            lignes.append(f"son appris en jouant ({ressemblance:.0f} %) : "
                          + ("famille " if len(appris_info) == 1 else "familles ")
                          + ", ".join(appris_info))
        else:
            lignes.append(f"son : {nom} ({ressemblance:.0f} %)")
        if fenetre is None:          # sans fenetre : la liste va dans le texte
            for n, p, r in cands[:4]:
                lignes.append(f"{'★ ' if r else '   '}{n}  {p:.0f} %")
        else:
            log.info("   " + " | ".join(f"{'★ ' if r else ''}{n} {p:.0f} %" for n, p, r in cands[:4]))
    else:
        lignes.append("?  Non identifie")
        if not nom:
            lignes.append("bruit de prise pas entendu (son du jeu trop faible ?)")
        elif not son_ok:
            lignes.append("son inconnu -> sans doute pas un objet rouge")
        else:
            lignes.append("aucun objet connu ne correspond")
    # son inconnu de la bibliotheque, sur une case bien reperee : on le garde
    # pour apprendre (seul ou avec les memes sons entendus ailleurs)
    if (apprenti is not None and son_audible and trouve and taille
            and (appris_info or not son_ok)):
        nouveau = apprenti.ajouter(son, typ, taille)
        if nouveau:
            ctx.biblio.extend(apprenti.echantillons(nouveau))
            lignes.append(f"NOUVEAU son appris : famille {nouveau}")
    sortie("\n".join(lignes))
    if carte:
        if not identifie:
            court = "?"
        elif cands[0][1] >= 60:
            court = nom_court(cands[0][0])
        else:
            court = " / ".join(nom_court(n) for n, _, _ in cands[:2])
        if trouve:
            (kc, kl), v = trouve
            carte.placer(kc, kl, v[0], v[1], court, rouge, cands)
        elif identifie:          # position devinee : seulement si l'objet est reconnu
            carte.ajouter(list(rects), cellule, taille, court, rouge, cands)
    if fenetre is not None:
        fenetre.montrer_candidats(cands[:4])


def _son_de_prise(ctx, t):
    """Cherche le bruit de prise d'objet autour de l'instant t (clic / rouge)
    dans la memoire du son. Renvoie (son, nom, ressemblance %) ; son = None
    si rien d'audible."""
    attente = t + AVANT_APRES_PRISE[1] - time.time()
    if attente > 0:
        time.sleep(attente)
    son = extrait(t - AVANT_APRES_PRISE[0], t + AVANT_APRES_PRISE[1])
    if son is None or len(son) < SR * 0.1:
        return None, None, 0.0
    # bruit audible ? (bien au-dessus du fond, mesure sur des morceaux de 20 ms)
    n = int(0.02 * SR)
    niveaux = np.sqrt(np.convolve(son.astype(np.float64) ** 2, np.ones(n) / n, mode="valid"))
    fond = FOND["rms"] or float(np.median(niveaux))
    if niveaux.max() < max(fond * 1.8, 4e-4):
        return son, None, 0.0
    # on garde 0,6 s autour du moment le plus fort (evite le bruit du raid avant/apres)
    i = int(np.argmax(niveaux)) + n // 2
    morceau = son[max(0, i - int(0.2 * SR)):i + int(0.4 * SR)]
    nom, r = reconnaitre(morceau, ctx.biblio)
    return morceau, nom, 100 * r


def _details_case(ctx, cle):
    """Clic sur une case dans la fenetre : (texte, objets possibles) a afficher.
    Case deja glissee : le resultat obtenu avec le son. Sinon : tous les objets
    possibles pour ce type, cette taille et ce prix (sans le son)."""
    carte = ctx.carte
    with carte.lock:
        v = carte.dispo.get(cle)
        memo = carte.memo.get(cle)
        prix = carte.prix.get(cle)
    if v is None:
        return None
    w, h, typ, texte = v
    taille = f"{min(w, h)}x{max(w, h)}"
    entete = (f"{TYPES_FR.get(typ) or (texte.splitlines()[0] if texte else 'Type inconnu')}"
              f"  -  taille {taille}" + (f"  -  {prix:,} koens".replace(",", " ") if prix else ""))
    if memo and memo[3]:                          # glissee et reconnue
        _, nom, ressemblance, _, cands, _, *reste = memo
        appris = reste[0] if reste else None
        source = (f"son appris en jouant ({ressemblance:.0f} %)" if appris
                  else f"son : {nom} ({ressemblance:.0f} %)")
        cands = [x for x in cands if x[1] >= 1]
        return f"{entete}\n{source}", cands
    # pas encore glissee (ou son non reconnu) : on part de la cargaison seule
    cargaisons = ctx.cargaisons
    if prix and typ and ctx.donnees is not None:
        cargaisons = {typ: ctx.donnees.distribution(ctx.partie.profils(), typ, prix)}
    tous = candidats(None, taille, typ, ctx.infos, cargaisons, set(), exacte=True)
    note = ""
    if not tous and prix:      # prix mal lu ? (aucun objet de cette taille a ce prix)
        tous = candidats(None, taille, typ, ctx.infos, ctx.cargaisons, set(), exacte=True)
        note = "\n(prix incoherent avec la taille : ignore)"
    cands = [x for x in tous if x[1] >= 1]
    chance = sum(p for _, p, r in tous if r)
    etat = ("glissee : son inconnu" if memo else "pas encore glissee")
    return (f"{entete}\n{etat}  -  chance de rouge {chance:.1f} %" + note
            + ("" if prix else "\n(survole la case en jeu pour lire son prix)")), cands[:6]


def _maj_chances(ctx):
    """Chance d'objet rouge par type de cargaison (et par prix) pour la partie."""
    carte = ctx.carte
    if carte is None:
        return
    chances = {}
    if ctx.donnees is not None:
        profils = ctx.partie.profils()
        rouges = ctx.donnees.rouges
        for typ in set(ctx.donnees.types.values()):
            chances[typ] = ctx.donnees.chance_rouge(profils, typ)
            for prix in [None] + ctx.donnees.prix_possibles(typ):
                if prix is not None:
                    chances[(typ, prix)] = ctx.donnees.chance_rouge(profils, typ, prix)
                # avec la taille de la case : une seule forme par objet
                par_taille = {}
                for cle, p in ctx.donnees.distribution(profils, typ, prix).items():
                    if cle in ctx.infos:
                        t = ctx.infos[cle][2]
                        tot, rge = par_taille.get(t, (0.0, 0.0))
                        par_taille[t] = (tot + p, rge + (p if cle in rouges else 0.0))
                for t, (tot, rge) in par_taille.items():
                    if tot > 0:
                        chances[(typ, prix, t)] = 100 * rge / tot
    else:
        for typ, d in ctx.cargaisons.items():
            tot = sum(d.values()) or 1
            chances[typ] = 100 * sum(p for n, p in d.items()
                                     if n in ctx.infos and ctx.infos[n][3]) / tot
    with carte.lock:
        carte.chance_rouge = chances
        carte.version += 1


def _suivre_partie(ctx):
    """Carte / mode changes (detection ou clic) : on recalcule les chances."""
    vue = ctx.partie.version
    while True:
        time.sleep(0.5)
        if ctx.partie.version != vue:
            vue = ctx.partie.version
            ctx.cargaisons = (ctx.donnees.cargaisons(ctx.partie.profils())
                              or ctx.cargaisons_tout)
            _maj_chances(ctx)
            log.info(f"({ctx.partie.texte()})")


def _detecter_partie(ctx):
    """Avant le raid, le jeu ecrit la carte et le mode (ecran de deploiement,
    chargement). On lit l'ecran toutes les 5 s quand le marchand est ferme."""
    try:
        import mss
    except Exception:
        return
    deja_note = set()
    with mss.mss() as sct:
        while True:
            time.sleep(5)
            if ctx.carte is not None and ctx.carte.ouvert:
                continue
            try:
                ecr = sct.monitors[1]
                img = np.asarray(sct.grab(ecr))[:, :, :3]
                pas = max(1, img.shape[1] // 1600)        # inutile de lire en 4K
                texte = lire_texte_ecran(img[::pas, ::pas])
                carte, mode = lire_partie(texte)
                if carte and mode:
                    ctx.partie.detecte(carte, mode)
                else:   # pour regler les mots-cles : un mot de carte sans mode lisible
                    c2, _ = lire_partie(texte + " normal")
                    if c2 and c2 not in deja_note:
                        deja_note.add(c2)
                        log.info(f"(carte {c2} vue a l'ecran, mode pas reconnu : "
                                 f"{' '.join(texte.split())[:160]!r})")
            except Exception as e:
                log.info(f"(detection de la partie : {e})")
                time.sleep(30)


def _prix_dans_texte(texte, prix_connus):
    """Prix de la cargaison dans le texte de la bulle du jeu (« 216 000  270 000 » :
    le 2e nombre est le prix). On ne garde qu'un prix qui existe pour ce type."""
    chiffres = "".join(c for c in texte if c.isdigit())
    if len(chiffres) < 4:
        return None
    fins = [p for p in prix_connus if chiffres.endswith(str(p))]
    if fins:
        return max(fins, key=lambda p: len(str(p)))
    dedans = [p for p in prix_connus if str(p) in chiffres]
    return max(dedans) if dedans else None


def _lire_prix(ctx):
    """Souris immobile sur une case du marchand : le jeu affiche une bulle avec
    le type et le prix. On la lit une fois par case."""
    carte, ecran = ctx.carte, ctx.ecran
    try:
        import mss
    except Exception:
        return
    essais = {}
    with mss.mss() as sct:
        while True:
            time.sleep(0.15)
            try:
                if not carte.ouvert or not carte.valide or not ctx.cellule:
                    if not carte.prix:
                        essais.clear()                 # nouveau marchand
                    continue
                pos = list(ecran.souris)[-8:]
                if len(pos) < 8 or time.time() - pos[0][0] > 0.5:
                    continue
                xs, ys = [p[1] for p in pos], [p[2] for p in pos]
                if max(xs) - min(xs) > 4 or max(ys) - min(ys) > 4:
                    continue                           # la souris bouge encore
                x, y = xs[-1], ys[-1]
                trouve, _ = _cellule_sous(ctx, x, y)
                if not trouve or trouve[0] in carte.prix or essais.get(trouve[0], 0) >= 3:
                    continue
                if time.time() - carte.dernier < 1.0:
                    continue                           # glissement en cours
                time.sleep(0.25)                       # laisser la bulle s'afficher
                k = ctx.cellule * 2 / 64
                ox, oy = ecran.origine_ecran
                mon = sct.monitors[1]
                g = max(mon["left"], int(x - 420 * k))
                h = max(mon["top"], int(y - 60 * k))
                zone = {"left": g, "top": h,
                        "width": int(min(mon["left"] + mon["width"], x + 420 * k) - g),
                        "height": int(min(mon["top"] + mon["height"], y + 200 * k) - h)}
                img = np.asarray(sct.grab(zone))[:, :, :3]
                texte = lire_texte_image(img, agrandir=2)
                typ = trouve[1][2]
                connus = ctx.donnees.prix_possibles(typ) if typ else sorted(
                    {p for t in set(ctx.donnees.types.values()) for p in ctx.donnees.prix_possibles(t)})
                prix = _prix_dans_texte(texte, connus)
                essais[trouve[0]] = essais.get(trouve[0], 0) + 1
                if prix:
                    with carte.lock:
                        carte.prix[trouve[0]] = prix
                        carte.version += 1
                    log.info(f"(prix lu : case {trouve[0]} {typ} = {prix})")
            except Exception as e:
                log.info(f"(lecture du prix : {e})")
                time.sleep(2)


def boucle(sortie, carte=None, fenetre=None):
    ctx = _Contexte()
    ctx.carte = carte
    ctx.objets = charger_objets()
    ctx.biblio = charger_sons()
    ctx.infos = infos = infos_objets()
    ctx.cargaisons = cargaisons = charger_cargaisons()
    ctx.sons_connus = {n.lower() for n, _ in ctx.biblio}
    # probabilites selon la carte, le mode et le prix (donnees completes du jeu)
    ctx.donnees = ctx.partie = None
    ctx.cargaisons_tout = cargaisons
    try:
        ctx.donnees = Donnees()
        ctx.partie = Partie(ctx.donnees)
        ctx.cargaisons_tout = ctx.donnees.cargaisons(ctx.donnees.profils_pour())
        ctx.cargaisons = cargaisons = (ctx.donnees.cargaisons(ctx.partie.profils())
                                       or ctx.cargaisons_tout)
        log.info(f"(donnees du marchand {ctx.donnees.version} ; {ctx.partie.texte()})")
    except Exception as e:
        log.info(f"(donnees par carte/mode indisponibles, tables moyennes utilisees : {e})")
    try:
        ctx.apprenti = Apprenti(ctx.infos, ctx.cargaisons_tout, ctx.sons_connus)
        n_app = sum(1 for g in ctx.apprenti.groupes if g.get("appris"))
        if ctx.apprenti.groupes:
            log.info(f"(apprentissage : {len(ctx.apprenti.groupes)} groupe(s) de sons inconnus, "
                     f"{n_app} appris)")
    except Exception as e:
        ctx.apprenti = None
        log.info(f"(apprentissage desactive : {e})")
    conf = lire_config()
    if not CONFIG.exists():
        ecrire_config(conf)
    ctx.mini = conf["ressemblance_min"]
    ctx.conf = conf          # le meme dictionnaire que le scan met a jour
    ecran = ctx.ecran = Ecran(conf, carte)
    ecran.start()
    if carte is not None:
        if "grille_x" in conf:
            carte.regler_grille((conf["grille_x"], conf["grille_y"],
                                 COLONNES_MARCHAND, LIGNES_MARCHAND))
            carte.lignes_vis = conf.get("grille_visible", 348) * 2 / cellule_px(conf)
        carte.partie = ctx.partie
        carte.details_case = lambda cle: _details_case(ctx, cle)   # clic dans la fenetre
        _maj_chances(ctx)
        threading.Thread(target=scanner_marchand, args=(carte, ecran, conf, infos, cargaisons),
                         daemon=True).start()
        if ctx.partie is not None:
            threading.Thread(target=_suivre_partie, args=(ctx,), daemon=True).start()
            threading.Thread(target=_detecter_partie, args=(ctx,), daemon=True).start()
            threading.Thread(target=_lire_prix, args=(ctx,), daemon=True).start()
    sortie("Pret. Ouvre un marchand.")
    ctx.captures = RACINE / "captures"
    ctx.captures.mkdir(exist_ok=True)
    ctx.vieux = RACINE / "A_SUPPRIMER" / "vieilles_captures"
    ctx.vieux.mkdir(parents=True, exist_ok=True)

    # deux sources d'evenements dans une meme file :
    #  - un debut de glissement vu a l'ecran (clic ou cases rouges) -> toujours traite
    #  - un son fort detecte -> traite seulement si l'ecran n'a rien vu (secours)
    import queue
    file = queue.Queue()

    def ecouter_sons():
        for son, t_fin in evenements_t():
            file.put(("son", t_fin, son))
    threading.Thread(target=ecouter_sons, daemon=True).start()

    def surveiller_prises():
        vues = 0.0
        while True:
            for (t, x, y, source) in list(ecran.prises):
                if t > vues:
                    vues = t
                    file.put(("prise", t, (x, y, source)))
            time.sleep(0.03)
    threading.Thread(target=surveiller_prises, daemon=True).start()

    derniere = {}          # objet -> heure de sa derniere analyse (anti-doublon)
    while True:
        genre, t, donnee = file.get()
        try:
            if genre == "prise":
                x, y, source = donnee
                trouve, dans = _cellule_sous(ctx, x, y)
                if trouve is None:
                    if dans:
                        log.info("(clic dans la grille, mais pas sur un objet repere)")
                    continue
                if time.time() - derniere.get(trouve[0], 0) < 0.4:
                    continue
                derniere[trouve[0]] = time.time()
                if carte is not None:
                    carte.dernier = time.time()
                son, nom, ressemblance = _son_de_prise(ctx, t)
                if son is not None:
                    _garder_capture(ctx, son, nom or "rien", ressemblance, f"prise_{source}")
                _identifier(ctx, sortie, fenetre, son, nom, ressemblance, trouve)
            else:
                son = donnee
                # (un simple bruit ne compte pas comme un glissement : il ne doit pas
                # bloquer la lecture du defilement ni le scan de la grille)
                t_debut = t - len(son) / SR
                # laisser a l'ecran le temps de signaler le glissement
                time.sleep(max(0.0, t + 0.5 - time.time()))
                if ecran.prise_proche(t_debut - 1.0, t + 0.5):
                    continue                              # deja traite par le glissement
                zones, rects = ecran.zones_glissement(len(son) / SR, t)
                nom, r = reconnaitre(son, ctx.biblio)
                ressemblance = 100 * r
                trouve = None
                p = ecran.souris_a(t_debut + 0.05)
                if p:
                    trouve, _ = _cellule_sous(ctx, p[0], p[1])
                if trouve is None and not (zones and ressemblance >= ctx.mini):
                    if ressemblance >= 40:
                        log.info(f"(ignore : {nom} {ressemblance:.0f} %, "
                                 f"pas d'objet du marchand sous la souris)")
                    continue
                _garder_capture(ctx, son, nom, ressemblance, "son")
                _identifier(ctx, sortie, fenetre, son, nom, ressemblance, trouve, zones, rects)
        except Exception as e:   # une erreur sur un son ne coupe pas le logiciel
            log.info(f"(erreur ignoree : {e})")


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


def _pixels_reels():
    """Windows avec zoom d'affichage (125 %, 150 %...) : on demande les vrais
    pixels partout (souris, captures, fenetre), sinon tout est decale."""
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def main(args=None):
    _pixels_reels()
    args = sys.argv[1:] if args is None else args
    try:
        if args == ["apprendre"]:
            cmd_apprendre()
        elif args == ["ecouter"]:
            cmd_ecouter()
        elif not args:
            cmd_auto()
        else:
            print("Usage : python abi_son.py [apprendre | ecouter]")
    except KeyboardInterrupt:
        log.info("Arrete.")
