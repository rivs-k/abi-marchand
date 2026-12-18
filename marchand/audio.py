"""Son : ecoute de la sortie audio du PC et reconnaissance des sons d'objets."""
import collections
import threading
import time

import numpy as np
import soundcard as sc
import soundfile as sf

from .config import SR, BLOC, SEUIL_FACTEUR, SILENCE_FIN, DUREE_MAX, DUREE_MIN, DOSSIER
from .journal import log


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
    log.info(f"Son capte depuis : {hp.name}")
    return m


SEUIL_MIN = 0.0015      # le bruit de prise d'un objet est vers 0,003 - 0,01

# memoire des dernieres secondes de son : on y cherche le bruit de prise
# d'un objet apres coup, quand l'ecran a vu qu'on le glissait
_TAMPON = collections.deque(maxlen=int(8 * SR / BLOC))   # (heure de fin du bloc, bloc)
_TAMPON_LOCK = threading.Lock()
FOND = {"rms": None}                                       # bruit de fond mesure


def extrait(t0, t1):
    """Son capte entre les heures t0 et t1 (None si rien en memoire)."""
    duree_bloc = BLOC / SR
    with _TAMPON_LOCK:
        blocs = [b for (t, b) in _TAMPON if t0 <= t and t - duree_bloc <= t1]
    return np.concatenate(blocs) if blocs else None


def _capture_audio(sortie_q):
    """Thread : ecoute en continu (sans jamais bloquer) et met chaque son
    detecte dans la file, avec l'heure de fin."""
    import warnings
    warnings.filterwarnings("ignore", message="data discontinuity")
    mic = micro_loopback()
    n_sil = int(SILENCE_FIN * SR / BLOC)
    n_max = int(DUREE_MAX * SR / BLOC)
    with mic.recorder(samplerate=SR, channels=2, blocksize=BLOC) as rec:
        log.info("Calibrage du bruit de fond (1 s), ne touche a rien...")
        fond = [np.sqrt(np.mean(rec.record(BLOC).mean(axis=1) ** 2))
                for _ in range(int(SR / BLOC))]
        # calibre dans un menu silencieux, le seuil peut etre minuscule et le moindre
        # bruit du jeu deviendrait un « son » : on garde un minimum raisonnable
        seuil = max(float(np.median(fond)) * SEUIL_FACTEUR, SEUIL_MIN)
        FOND["rms"] = float(np.median(fond))
        log.info(f"Pret (seuil {seuil:.4f}).\n")
        actif, tampon, pre, silence = False, [], [], 0
        while True:
            bloc = rec.record(BLOC).mean(axis=1).astype(np.float32)
            with _TAMPON_LOCK:
                _TAMPON.append((time.time(), bloc))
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


def charger_sons():
    """[(nom, signal)] : sons/<nom>.wav et sons/<nom>/*.wav"""
    DOSSIER.mkdir(exist_ok=True)          # nouveau telechargement : pas encore de sons
    fichiers = [(w, w.stem) for w in sorted(DOSSIER.glob("*.wav"))]
    fichiers += [(w, w.parent.name) for w in sorted(DOSSIER.glob("*/*.wav"))]
    sons = []
    for wav, nom in fichiers:
        x, sr = sf.read(wav, dtype="float32")
        if x.ndim > 1:
            x = x.mean(axis=1)
        if sr != SR:
            from math import gcd
            from scipy.signal import resample_poly
            k = gcd(SR, sr)
            x = resample_poly(x, SR // k, sr // k)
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
    if not biblio:                     # aucun son encore enregistre ni appris :
        return "inconnu", 0.0          # le son existe, il est juste inconnu
    x = np.asarray(son).astype(np.float64)
    meilleur = max(((nom, correlation(x, y)) for nom, y in biblio), key=lambda t: t[1])
    return meilleur
