"""ABI Marchand - point d'entree (lance par ABI.bat et APPRENDRE.bat).

  python abi_son.py              # mode normal : encadre au-dessus du jeu
  python abi_son.py apprendre    # enregistre les sons d'objets connus (inventaire)
  python abi_son.py ecouter      # meme analyse, dans la console seulement

Le code est dans le dossier marchand/ :
  config.py    reglages et constantes       audio.py      son du PC et reconnaissance
  ecran.py     capture d'ecran, souris      grille.py     grille du marchand, carte
  ocr.py       lecture des descriptions     donnees.py    objets, cargaisons, images
  interface.py encadre au-dessus du jeu     app.py        boucle principale
"""
from marchand.app import main

if __name__ == "__main__":
    main()
