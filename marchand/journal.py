"""Journal des evenements (ecrit dans la console, redirigee vers abi_log.txt)."""
import logging
import sys

for _flux in (sys.stdout, sys.stderr):      # la console Windows ne sait pas ecrire le ★
    try:
        _flux.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

log = logging.getLogger("abi")
if not log.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
