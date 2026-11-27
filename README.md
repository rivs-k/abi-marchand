# ABI Marchand

Aide pour le **Field Merchant** d'Arena Breakout: Infinite (Windows).

Le marchand cache ses objets. Ce logiciel les devine en combinant :
- le **son** de l'objet quand on le prend (10 sons d'objets rouges enregistrés en jeu) ;
- sa **taille** et sa **position**, lues sur la grille du marchand ;
- la **description** de la case (type de cargaison), lue par l'OCR de Windows ;
- les **probabilités** de chaque type de cargaison (données abibuilder.com).

Un encadré au-dessus du jeu affiche une mini-carte du marchand avec l'objet le plus probable dans chaque case.

## Installation
1. Installer Python 3.10+ (cocher « Add to PATH »).
2. Double-cliquer sur `ABI.bat` : il installe les dépendances (`requirements.txt`) au premier lancement.

## Utilisation
- Jeu en **fenêtré sans bordure**, 1920x1080.
- Lancer `ABI.bat`, ouvrir un marchand, valider la grille (« Oui, c'est bon »), puis glisser les objets.
- `APPRENDRE.bat` : enregistrer le son d'un objet connu (depuis l'inventaire, hors raid).

## Fichiers
| Fichier | Rôle |
|---|---|
| `abi_son.py` | le programme |
| `objets.txt` | objets, taille et groupe de son |
| `cargaisons.json` | probabilités par type de cargaison |
| `icones.txt` | identifiants des images (téléchargées dans `icones/`) |
| `sons/` | sons de référence enregistrés en jeu (non inclus dans le dépôt) |

## Avertissement
Outil externe, sans lecture de la mémoire du jeu ni automatisation. Son usage peut néanmoins être contraire aux conditions d'utilisation du jeu : à utiliser à vos risques.
