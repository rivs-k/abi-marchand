<div align="center">

# ABI Marchand

**Devine ce que cache le marchand de terrain d'Arena Breakout: Infinite.**<br>
Il te dit où sont les chances d'objet rouge, et pourquoi.

<sub><i>Guess what the Field Merchant of Arena Breakout: Infinite is hiding. It tells you where the red item chances are, and why.</i></sub>

<br>

[![version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Frivs-k%2Fabi-marchand%2Fmain%2Fversion.json&query=%24.version&label=version&color=c5562f&style=flat-square)](version.json)
![plateforme](https://img.shields.io/badge/plateforme-Windows%2010%20%2F%2011-434445?style=flat-square)
![langues](https://img.shields.io/badge/langues-FR%20%7C%20EN-434445?style=flat-square)
![gratuit](https://img.shields.io/badge/prix-gratuit%20%2F%20free-7fb069?style=flat-square)

<br>

[![Télécharger](https://img.shields.io/badge/%E2%AC%87%20T%C3%A9l%C3%A9charger%20%2F%20Download-c5562f?style=for-the-badge)](https://github.com/rivs-k/abi-marchand/archive/refs/heads/main.zip)
&nbsp;
[![Donner mon avis](https://img.shields.io/badge/%F0%9F%92%AC%20Donner%20mon%20avis%20%2F%20Feedback-434445?style=for-the-badge)](https://github.com/rivs-k/abi-marchand/discussions)

<br>

<img src="docs/apercu.svg" width="860" alt="La fenêtre d'ABI Marchand à côté du jeu, avec ses 6 éléments expliqués">

</div>

## ✨ Ce qu'il fait <sub><i>/ What it does</i></sub>

<img src="docs/fonctions.svg" width="860" alt="Reconnaît le son, lit la grille, chance de rouge, lit le prix, carte et mode, apprend en jouant">

## 🚀 Installer <sub><i>/ Install</i></sub>

<img src="docs/installer.svg" width="860" alt="1. Installe Python. 2. Télécharge le ZIP. 3. Lance ABI.bat">

> [!WARNING]
> **Windows peut afficher « Windows a protégé votre ordinateur ».** C'est normal pour un fichier téléchargé.
> Clique sur **Informations complémentaires**, puis sur **Exécuter quand même**.
>
> <sub><i>Windows may say "Windows protected your PC". This is normal for a downloaded file. Click "More info", then "Run anyway".</i></sub>

<details>
<summary><b>❓ Questions fréquentes</b> <sub><i>/ FAQ</i></sub></summary>

<br>

**Comment mettre à jour ?** <sub><i>/ How do I update?</i></sub><br>
Retélécharge le ZIP et remplace les fichiers. Garde `config.txt`, et les dossiers `sons/` et `apprentissage/` : ils contiennent tes réglages et les sons déjà appris.<br>
<sub><i>Download the ZIP again and replace the files. Keep `config.txt`, `sons/` and `apprentissage/`: they hold your settings and learned sounds.</i></sub>

**Il affiche beaucoup de « ? » au début.** <sub><i>/ Lots of "?" at first.</i></sub><br>
Les sons enregistrés du jeu ne sont pas inclus dans le téléchargement. Le logiciel les apprend tout seul : glisse 2 ou 3 fois un objet « ? ». Tu peux aussi enregistrer un objet que tu possèdes avec `APPRENDRE.bat`, hors raid. Au démarrage, `APPRENDRE.bat` affiche les objets les plus utiles à enregistrer.<br>
<sub><i>Recorded game sounds are not included in the download. The tool learns them on its own: drag a "?" item 2 or 3 times. You can also record an item you own with `APPRENDRE.bat`, outside a raid.</i></sub>

**Problèmes fréquents** <sub><i>/ Common problems</i></sub>
- **« python n'est pas reconnu »** : réinstalle Python en cochant « Add to PATH ».<br><sub><i>"python is not recognized": reinstall Python and tick "Add to PATH".</i></sub>
- **La fenêtre ne voit pas le marchand** : mets le jeu en **plein écran fenêtré** (sans bordure).<br><sub><i>The window doesn't see the merchant: set the game to borderless windowed.</i></sub>
- **La grille est décalée** : clique sur « Nouvelle grille », souris en dehors de la grille du marchand.<br><sub><i>The grid is off: click "Nouvelle grille" with your mouse away from the merchant grid.</i></sub>
- **Aucun son détecté** : le son du jeu doit sortir par la sortie audio par défaut de Windows.<br><sub><i>No sound detected: the game audio must play on the default Windows output.</i></sub>
- **Le mode n'est pas le bon** : clique sur la ligne « PARTIE » pour le choisir.<br><sub><i>Wrong mode: click the "PARTIE" line to pick it.</i></sub>

**Réglages** <sub><i>/ Settings</i></sub><br>
Dans `config.txt` : `taille_fenetre` (taille de la fenêtre en %, ex. 85 ou 115) et `ressemblance_min` (sévérité de la reconnaissance du son, 70 par défaut).<br>
<sub><i>In `config.txt`: `taille_fenetre` (window size in %) and `ressemblance_min` (how strict sound matching is, 70 by default).</i></sub>

**Signaler un bug** <sub><i>/ Report a bug</i></sub><br>
Ouvre une [discussion](https://github.com/rivs-k/abi-marchand/discussions) ou une [issue](https://github.com/rivs-k/abi-marchand/issues). Joins le fichier `abi_log.txt` et une capture d'écran.<br>
<sub><i>Open a discussion or an issue. Attach `abi_log.txt` and a screenshot.</i></sub>

**Sécurité : ce qu'il lit, ce qu'il ne fait pas** <sub><i>/ Safety</i></sub>
- Il **lit** : le son qui sort de ton PC, des captures de ton écran et la position de ta souris.<br><sub><i>It reads: your PC's audio output, screenshots and your mouse position.</i></sub>
- Il **ne** lit **pas** la mémoire du jeu, ne modifie aucun fichier du jeu, ne clique et n'achète rien à ta place.<br><sub><i>It does not read game memory, change game files, click or buy anything for you.</i></sub>
- Internet sert seulement au premier lancement, pour installer les modules Python et les images des objets.<br><sub><i>Internet is only used on first launch, to install Python modules and item pictures.</i></sub>
- Outil externe : son usage peut être contraire aux conditions d'utilisation du jeu. À toi de juger.<br><sub><i>Third-party tool: using it may go against the game's terms of service. Your call.</i></sub>

**D'où viennent les pourcentages ?** <sub><i>/ Where do the odds come from?</i></sub><br>
Des tables de tirage du marchand publiées par [ABI Builder](https://abibuilder.com/merchant) (d'après abi-tracker) : 10 profils carte/mode, 310 tables, 189 objets.<br>
<sub><i>From the merchant drop tables published by ABI Builder (from abi-tracker): 10 map/mode profiles, 310 tables, 189 items.</i></sub>

</details>

<br>

<div align="center"><sub>
Non affilié à MoreFun Studios ni à Tencent. Arena Breakout: Infinite appartient à ses propriétaires.<br>
<i>Not affiliated with MoreFun Studios or Tencent. Arena Breakout: Infinite belongs to its owners.</i>
</sub></div>
