"""Lecture du texte des cases avec la reconnaissance de texte de Windows."""
import numpy as np

from .journal import log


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
        log.info(f"(lecture du texte impossible : {e})")
        return ""


def lire_texte_image(img_bgr, agrandir=3):
    """Texte d'un morceau d'ecran (tableau BGR de mss) par l'OCR de Windows."""
    try:
        from PIL import Image, ImageOps
        import winocr
        im = Image.fromarray(np.ascontiguousarray(img_bgr[:, :, ::-1]).astype(np.uint8)).convert("L")
        im = ImageOps.invert(im)
        if agrandir != 1:
            im = im.resize((int(im.width * agrandir), int(im.height * agrandir)))
        if hasattr(winocr, "recognize_pil_sync"):
            res = winocr.recognize_pil_sync(im, "fr")
            return res["text"] if isinstance(res, dict) else getattr(res, "text", "")
        import asyncio
        return asyncio.run(winocr.recognize_pil(im, "fr")).text
    except Exception:
        return ""


def lire_texte_ecran(img_bgr):
    """Texte de tout l'ecran (carte et mode avant le raid), sans agrandir."""
    return lire_texte_image(img_bgr, agrandir=1)
