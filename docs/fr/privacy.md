# Confidentialité

Commander n’a ni compte, ni publicité, ni télémétrie. Les développeurs ne reçoivent rien de l’application.

## Ce qui circule sur votre réseau
L’image, le son, les touchers et la saisie vont directement entre votre ordinateur et vos appareils. Aucun serveur extérieur à votre ordinateur n’est utilisé.

Quand un appareil cherche des hôtes, l’ordinateur répond avec son nom, son port et l’usage ou non du chiffrement. L’ordinateur voit le nom et l’adresse réseau de l’appareil.

Sans chiffrement (`--encrypt`), le PIN et le jeton d’appairage traversent le réseau en clair.

## Ce qui est enregistré
- **Ordinateur :** les appareils appairés (nom et empreinte de chaque jeton), le certificat et la clé de chiffrement et les réglages des fenêtres, dans le dossier `.commander` de votre dossier personnel. L’application hôte garde les réglages d’affichage dans son navigateur.
- **Navigateur invité :** le jeton d’appairage, le nom de l’appareil et vos réglages.
- **Applications Android :** la dernière adresse, les empreintes des certificats approuvés, vos réglages et l’appairage. Rien n’est sauvegardé dans le cloud.

## Connexions à internet
Elles n’ont lieu que si vous les demandez :
- La **recherche de mises à jour** (désactivée tant que vous ne l’activez pas ou n’appuyez pas sur le bouton) et la page **Nouveautés** demandent à GitHub la liste des versions. GitHub voit votre adresse réseau.
- **Configurer les écrans virtuels** (Windows) télécharge depuis GitHub le programme d’installation de Virtual Display Driver. GitHub voit votre adresse réseau.
- **Signaler un bug** ouvre un ticket GitHub prérempli avec la version, le type de système et le type d’erreur. Rien n’est envoyé tant que vous ne le validez pas.
- Les liens vers le dépôt, les développeurs et les pages de soutien ouvrent ces sites.

## Autorisations
- **Capture d’écran** (ordinateur) : le navigateur la demande à chaque partage.
- **Microphone** (Linux, seulement avec **Envoyer le son**) : sert à capturer ce que jouent les haut-parleurs, pas votre micro. Pour trouver cette source, le navigateur ouvre un instant le micro par défaut et le referme sans l’utiliser.
- **Appareil photo** (Android) : seulement pendant le scan d’un code d’appairage.
- **Notifications** (Android) : indiquent qu’une connexion reste ouverte en arrière-plan.
- Android permet aussi aux applications d’utiliser le réseau, de garder le processeur éveillé et de maintenir cette connexion en arrière-plan.

## Suppression
**Réglages**, puis **Effacer les données**, supprime ce que garde un navigateur ou une application. Arrêtez d’abord le serveur. Supprimer le dossier `.commander` efface ce que garde l’ordinateur. **Oublier** dans l’application hôte met fin à l’appairage d’un appareil.
