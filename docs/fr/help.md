## Connecter un appareil
1. Sur l’ordinateur, démarrez Commander et cliquez sur **Partager un écran**.
2. Sur l’autre appareil, scannez le code de l’application hôte, ou ouvrez l’adresse pour les invités qu’elle affiche et saisissez le PIN.
3. Cliquez sur **Accepter** dans la fenêtre qui apparaît sur l’ordinateur, ou dans l’application hôte. Un appareil appairé se connecte ensuite sans demander. **Autoriser une fois**, dans l’application hôte, le laisse entrer jusqu’à sa déconnexion.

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
- Avec plusieurs écrans sous KDE, le toucher va à celui que vous partagez. Si deux ont la même taille, choisissez-le sous **Le tactile agit sur**, après **Lister les écrans**.
- Sous un autre bureau Wayland avec plusieurs écrans, choisissez dans les paramètres d’affichage l’écran couvert par l’écran tactile, ou prenez **souris**.

## L’image est lente ou floue
- Utilisez un câble USB ou le Wi-Fi 5 GHz près du routeur.
- Réduisez **Résolution** ou **Images/s** dans **Menu**, ou augmentez **Qualité** si le réseau le permet.
- **Résolution** est normalement **comme cet écran** : cela n’envoie pas plus de pixels que l’appareil ne peut en afficher.
- **Images/s** va de 5 à 240. **Comme cet écran** suit l’appareil. Dans l’application hôte, **Images/s**, sous **Écran**, fixe le maximum pour tous, et chaque appareil a aussi ses propres maximums d’images/s et de qualité. Si l’image saccade, choisissez 60 ou moins.

## Compresser avec la puce graphique
Sous Linux avec KDE, GNOME ou un autre bureau Wayland, la puce graphique peut compresser l’image. Le processeur a alors bien moins de travail et l’image est plus nette. Le délai reste à peu près le même.

Il faut une puce qui encode en VP8, VP9 ou AV1 :

- **Intel :** processeurs à partir de la 7e génération, et Arc.
- **AMD :** Radeon RX 7000 et plus récentes, et processeurs dotés de ces graphismes.
- **NVIDIA et les autres :** pas par elles-mêmes, voir **Où trouver H.264, H.265 et NVENC**. Le processeur compresse, et tout le reste fonctionne de la même façon.

Sous Ubuntu 26.04, installez ceci sur n’importe quel ordinateur. Seul Intel a besoin du dernier paquet :
`sudo apt install python3-gi gstreamer1.0-pipewire gstreamer1.0-nice gstreamer1.0-plugins-bad gir1.2-gst-plugins-bad-1.0 intel-media-va-driver-non-free`

Relancez Commander. Si tout fonctionne, **Encodeur**, sous **Écran**, est sur **Automatique** et la puce sert dès le prochain partage. Il n’y a alors pas d’aperçu. Les encodeurs de Commander ne produisent que du VP8, du VP9 et de l’AV1, dont les créateurs ne demandent pas de redevances. Le pilote Intel est gratuit, mais certaines de ses parties ne sont pas open source. S’il manque quelque chose, le navigateur compresse comme avant.

## Utiliser votre propre encodeur
Sur les mêmes bureaux Linux, vous pouvez choisir ce qui compresse l’image sous **Écran**, **Encodeur**, et ajouter vos propres encodeurs. **Ajouter le vôtre…** ouvre le dossier `~/.commander/encoders`. Chaque fichier qui se termine par `.json` y décrit un encodeur de GStreamer :
```
{
 "name": "VP9 (libvpx)",
 "codec": "VP9",
 "encoder": "vp9enc name=encoder deadline=1 cpu-used=9 row-mt=true lag-in-frames=0 end-usage=cbr keyframe-max-dist=1024",
 "format": "I420",
 "bitrate": "target-bitrate",
 "unit": 1
}
```

- `codec` : `VP8`, `VP9`, `AV1`, `H264` ou `H265`.
- `encoder` : les éléments GStreamer, comme `gst-launch-1.0` les reçoit. Celui qui compresse a besoin de `name=encoder`. Réglez-le sur un débit constant et sans délai, avec aussi peu d’images complètes que possible.
- `format` : le type d’image qu’il accepte. Sinon, `NV12`.
- `bitrate` : le réglage que Commander adapte au réseau. Sinon, `bitrate`. `unit` indique en combien de bits par seconde il compte. Sinon, 1000.
- `max_mbps` : ne jamais lui demander plus. `buffer` : un réglage qui doit contenir un huitième de seconde du débit.
- `graphics_memory` : `true` s’il accepte des images en mémoire graphique VA-API. `plain_format` : ce qui remplace `format` pour les images qui ne sont pas en mémoire graphique.

Revenez à l’app de l’hôte : elle essaie aussitôt les nouveaux fichiers et dit ce qui ne va pas si l’un d’eux échoue. Vous pouvez changer d’encodeur pendant le partage. Un appareil qui ne peut pas afficher le format reçoit du VP8. Un fichier du même nom qu’un de ceux de Commander, comme `intel-vp8.json`, le remplace.

**VP8 (Commander, experimental)**, dans la même liste, est un encodeur écrit pour Commander et pensé pour les bureaux : ce qui ne bouge pas ne coûte presque rien, et ce qui défile ou qu’on déplace reste net avec un faible débit. Il travaille sur le processeur : il n’a donc pas besoin d’une puce particulière, mais il l’occupe plus qu’une puce graphique. Pour les films et les jeux, la puce est le meilleur choix. Automatique ne le choisit jamais.

Un fichier d’encodeur peut faire tout ce que peut GStreamer, y compris lire et écrire vos fichiers : n’utilisez que ceux de confiance. H.264 et H.265 peuvent coûter des licences. Commander n’apporte aucun encodeur pour ces formats : à vous de vérifier si vous pouvez utiliser le vôtre.

## Où trouver H.264, H.265 et NVENC
Commander n’en fournit aucun. La page **Configuration** a un bouton **Ajouter** pour chacun : il écrit un petit fichier dans le dossier ci-dessus et le choisit, car Automatique ne le fait jamais. Ce qu’il faut :

- **NVENC (H.264 et H.265 sur NVIDIA, seule ou à côté d’une autre puce graphique) :** il fait partie du pilote de NVIDIA. Sous Ubuntu, c’est `libnvidia-encode-` suivi du numéro de votre pilote, sous Fedora `xorg-x11-drv-nvidia-cuda` de [RPM Fusion](https://rpmfusion.org/Howto/NVIDIA), sous Arch `nvidia-utils`. La [liste de NVIDIA](https://developer.nvidia.com/video-encode-decode-support-matrix) indique quelles cartes l’ont.
- **H.264 et H.265 sur puces Intel et AMD :** sous Ubuntu `intel-media-va-driver-non-free` pour Intel et `mesa-va-drivers` pour AMD, sous Fedora `intel-media-driver` et `mesa-va-drivers-freeworld` de [RPM Fusion](https://rpmfusion.org/Howto/Multimedia).
- **H.264 sur le processeur (x264) :** `gstreamer1.0-plugins-ugly` sous Ubuntu, `gst-plugins-ugly` sous Arch.

Tous demandent aussi les paquets de la section **Compresser avec la puce graphique**. Redémarrez Commander après une installation. Peu de navigateurs affichent H.265, et les autres reçoivent VP8 si cet ordinateur a un encodeur VP8 qui fonctionne.

## Étendre au lieu de dupliquer
Activez **Écran indépendant** à côté de l’appareil. L’ordinateur gagne un écran de la taille de cet appareil, qui apparaît quand il se connecte et disparaît quand il part. Désactivez pour dupliquer à nouveau. Sous KDE, cochez l’option de restauration quand le bureau pose la question, et il ne la pose qu’une fois. Si c’est le navigateur qui filme l’écran, il demande à chaque fois quel écran montrer : cliquez sur **Démarrer son écran**. Cet écran attend cinq minutes un appareil parti.

Pour ajouter un écran vous-même : cliquez sur **Ajouter un écran virtuel** dans l’application hôte, puis partagez cet écran.
- **KDE :** installez d’abord `krfb`.
- **GNOME, Sway et Hyprland :** rien à installer sur la plupart des systèmes.
- **Windows :** la première fois, cliquez sur **Configurer les écrans virtuels**. Le programme d’installation du projet Virtual Display Driver est téléchargé depuis GitHub puis ouvert. Installez-y le pilote, puis revenez à l’application hôte.
- **Mac et autres bureaux :** ajoutez un écran avec le système ou un logiciel d’écrans virtuels.

## Où sont vos données
L’ordinateur garde les appareils appairés et les réglages dans le dossier `.commander` de votre dossier personnel. Chaque navigateur ou application garde son propre appairage. **Réglages** permet de les supprimer, et d’exporter et importer les réglages. Les appairages ne sont jamais exportés.
