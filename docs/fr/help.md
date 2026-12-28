## Connecter un appareil
1. Sur l’ordinateur, démarrez Commander et cliquez sur **Partager un écran**.
2. Sur l’autre appareil, scannez le code de l’application hôte, ou ouvrez l’adresse pour les invités qu’elle affiche et saisissez le PIN.
3. Cliquez sur **Accepter** dans l’application hôte. Un appareil appairé se connecte ensuite sans demander. **Autoriser une fois** le laisse entrer jusqu’à sa déconnexion.

## Contrôle tactile
Avec **Tactile** réglé sur **écran tactile** (dans **Menu**), vos doigts agissent comme un écran tactile sur l’ordinateur : jusqu’à dix, le pincement et les gestes du bureau fonctionnent donc.

Avec **souris** ou **pavé tactile** : glisser déplace le pointeur, toucher clique, maintenir puis lever fait un clic droit, maintenir puis glisser fait un glisser-déposer, deux doigts font défiler et un toucher à deux doigts ouvre le clavier.

Quand le clavier à l’écran est ouvert, une barre en haut propose Esc, Tab, Ctrl, Alt, Win, les flèches et F1 à F12. Ctrl, Alt et Win restent enfoncées jusqu’à la touche suivante : Ctrl puis `c` copie.

`Alt+Maj` rend le clavier et la souris à votre appareil, puis de nouveau à l’ordinateur.

**Menu** propose aussi : **Pivoter pour remplir l’écran**, pour une image large sur un téléphone à la verticale. **Touches pour rendre le contrôle**, pour choisir les touches. **La souris agit comme**, pour envoyer une vraie souris comme un doigt. **Stylet**, où **stylet avec pression** envoie pression et inclinaison aux logiciels de dessin.

## L’appareil ne se connecte pas
- Les deux doivent être sur le même réseau. Pour un câble, voir **Utiliser un câble USB**.
- Sans réseau commun : cliquez sur **Point d’accès Wi-Fi** dans l’application hôte, activez le point d’accès et connectez-y l’appareil.
- Avec **Chiffré**, associez l’appareil avec l’adresse qui finit par `.local` : elle reste la même en Wi-Fi, par câble et par point d’accès, donc une seule association suffit. Certains anciens appareils ne trouvent pas ces noms.
- Autorisez le port TCP 8080 et le port UDP 47811 dans le pare-feu de l’ordinateur.
- Après plusieurs PIN incorrects, appuyez sur **Nouveau PIN** dans l’application hôte.
- **Autoriser les connexions** est désactivé dans l’application hôte : aucun appareil ne peut se connecter tant qu’il l’est.

## Utiliser un câble USB
- **Android :** activez le **débogage USB** dans les options pour les développeurs du téléphone. Dans l’application hôte, activez **Câble USB (Android)**, branchez le téléphone et autorisez-y cet ordinateur. L’application Commander s’ouvre d’elle-même, ou le navigateur si elle n’est pas installée.
- L’ordinateur a besoin d’`adb` : `sudo apt install adb` sous Debian et Ubuntu ; ailleurs, les Android platform tools de Google.
- Laissez le Wi-Fi ou les données mobiles activés sur le téléphone, et l’ordinateur sur un réseau. Ce n’est pas forcément le même, et l’image passe quand même par le câble. Sans aucun réseau, utilisez le partage de connexion USB.
- Un téléphone dont le débogage USB est activé obéit aux ordinateurs que vous avez autorisés. Désactivez-le quand vous n’en avez plus besoin.
- **iPhone et iPad :** activez le **Partage de connexion** et branchez le câble.

## Le tactile, la souris ou la saisie ne font rien
- Vérifiez **Autoriser souris et tactile** et **Autoriser la saisie** pour l’appareil dans l’application hôte.
- La saisie exige **Chiffré** (`--encrypt`).
- Sous Linux, cliquez sur **Autoriser le contrôle à distance** dans l’application hôte et saisissez le mot de passe administrateur. Une seule fois suffit. Dès lors, tout programme que vous lancez peut simuler des saisies. Pour annuler, supprimez `/etc/udev/rules.d/60-commander-uinput.rules` et redémarrez l’ordinateur.
- Sous Wayland avec plusieurs écrans, choisissez dans les paramètres d’affichage l’écran couvert par l’écran tactile, ou prenez **souris**.

## L’image est lente ou floue
- Utilisez un câble USB ou le Wi-Fi 5 GHz près du routeur.
- Réduisez **Résolution** ou **Images/s** dans **Menu**, ou augmentez **Qualité** si le réseau le permet.
- **comme cet écran** sous **Résolution** n’envoie pas plus de pixels que l’appareil ne peut en afficher.
- **Images/s** monte jusqu’à 120, selon ce que permettent le navigateur et les deux écrans. L’application hôte peut fixer un maximum d’images/s et de qualité pour chaque appareil.

## Étendre au lieu de dupliquer
Cliquez sur **Ajouter un écran virtuel** dans l’application hôte, puis partagez cet écran.
- **KDE :** installez d’abord `krfb`.
- **GNOME, Sway et Hyprland :** rien à installer sur la plupart des systèmes.
- **Windows :** la première fois, cliquez sur **Configurer les écrans virtuels**. Le programme d’installation du projet Virtual Display Driver est téléchargé depuis GitHub puis ouvert. Installez-y le pilote, puis revenez à l’application hôte.
- **Mac et autres bureaux :** ajoutez un écran avec le système ou un logiciel d’écrans virtuels.

## Où sont vos données
L’ordinateur garde les appareils appairés et les réglages dans le dossier `.commander` de votre dossier personnel. Chaque navigateur ou application garde son propre appairage. **Réglages** permet de les supprimer, et d’exporter et importer les réglages. Les appairages ne sont jamais exportés.
