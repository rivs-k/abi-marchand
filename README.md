<div align="center">

# ABI Marchand

**Devine ce que cache le marchand de terrain d'Arena Breakout: Infinite, avant d'acheter.**<br>
Ses cargaisons sont fermées. ABI Marchand lit sa grille à l'écran, écoute le bruit de chaque objet quand tu le glisses, et te montre ce qu'il y a sans doute dedans.<br>
Les cases qui peuvent cacher un objet rouge sont mises en avant, avec leur pourcentage, selon la carte, le mode et le prix.

<sub><i>Guess what the Field Merchant of Arena Breakout: Infinite is hiding, before you buy. Its cargo is sealed. ABI Marchand reads its grid on screen, listens to each item's sound when you drag it, and shows what is most likely inside. Cells that may hide a red item are highlighted, with their odds for your map, mode and price.</i></sub>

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

<img src="docs/en_jeu.jpg" width="860" alt="ABI Marchand ouvert à côté du marchand de terrain, en Confinement à l'Arsenal">

<sub>Capture à l'Arsenal, en Confinement : à gauche ABI Marchand, à droite le stock du marchand.<br><i>Screenshot at the Armory, Lockdown: ABI Marchand on the left, the merchant's stock on the right.</i></sub>

</div>

## 🧳 Le marchand de terrain <sub><i>/ The Field Merchant</i></sub>

<img src="docs/marchand_en_jeu.jpg" width="860" alt="Le marchand de terrain en raid, avec sa grille de cargaisons et la bulle de prix">

En raid, le marchand vend des cargaisons fermées : tu vois leur type, leur taille et leur prix, jamais leur contenu.<br>
<sub><i>In a raid, the merchant sells sealed cargo: you see its type, size and price, never what is inside.</i></sub>

## ✨ Ce qu'il fait <sub><i>/ What it does</i></sub>

<table>
<tr>
<td width="50%" valign="top"><img src="docs/appli_glisse.png" alt="Après un glissement : Hydraulic Rebar Cutter 91 %, et trois objets rouges possibles"></td>
<td width="50%" valign="top"><img src="docs/appli_case.png" alt="Clic sur une case pas encore glissée : objets possibles et 4 % de chance de rouge"></td>
</tr>
<tr>
<td valign="top"><b>Tu glisses un objet, il te dit ce que c'est.</b> Ici, une cargaison peu commune 2x3 à 270 000 : Hydraulic Rebar Cutter à 91 %.<br><sub><i>Drag an item and it tells you what it is.</i></sub></td>
<td valign="top"><b>Tu cliques sur une case, il te dit ce qu'elle peut contenir.</b> Ici, une cargaison mystère 1x2 à 250 000 : 4 % de chance de rouge.<br><sub><i>Click a cell to see what it may hold.</i></sub></td>
</tr>
</table>

- 🔊 **Reconnaît le son** de l'objet quand tu le glisses. <sub><i>Recognises the item's sound when you drag it.</i></sub>
- 🗺️ **Lit la grille** du marchand et la recopie à côté, même quand tu fais défiler. <sub><i>Reads the merchant grid and mirrors it, even when you scroll.</i></sub>
- ★ **Montre la chance de rouge** de chaque case. <sub><i>Shows each cell's red item odds.</i></sub>
- 💰 **Lit le prix** dans la bulle du jeu quand tu survoles une case. <sub><i>Reads the price from the game's tooltip.</i></sub>
- 📍 **Détecte la carte et le mode** (Normal, Confinement, Interdit) tout seul. <sub><i>Detects the map and mode on its own.</i></sub>
- 🧠 **Apprend en jouant** les sons qu'il ne connaît pas encore. <sub><i>Learns unknown sounds as you play.</i></sub>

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
