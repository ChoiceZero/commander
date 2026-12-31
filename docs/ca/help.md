## Connectar un dispositiu
1. A l’ordinador, inicia Commander i prem **Comparteix la pantalla**.
2. A l’altre dispositiu, escaneja el codi de l’aplicació amfitriona, o obre l’adreça per a convidats que mostra i escriu el PIN.
3. Prem **Accepta** a la finestra que apareix a l’ordinador, o a l’aplicació amfitriona. Un dispositiu emparellat es connecta la pròxima vegada sense preguntar. **Permet un cop**, a l’aplicació amfitriona, el deixa entrar fins que es desconnecti.

## Control tàctil
Amb **Toc** en **pantalla tàctil** (al **Menú**), els dits actuen com una pantalla tàctil de l’ordinador: fins a deu, de manera que funcionen el pessic i els gestos de l’escriptori.

Amb **ratolí** o **ratolí tàctil**: arrossegar mou el punter, tocar fa clic, mantenir i deixar anar fa clic dret, mantenir i arrossegar arrossega, dos dits desplacen i un toc amb dos dits obre el teclat.

Amb el teclat en pantalla obert, una barra a la part superior té Esc, Tab, Ctrl, Alt, Win, les fletxes i F1 a F12. Ctrl, Alt i Win queden premudes fins a la tecla següent: Ctrl i després `c` copia.

`Alt+Maj` torna el teclat i el ratolí al teu dispositiu, i un altre cop a l’ordinador.

**Menú** també té: **Gira per omplir la pantalla**, per a una imatge ampla en un mòbil en vertical. **Tecles per deixar el control**, per triar les tecles. **El ratolí actua com**, per enviar un ratolí real com un dit. **Llapis**, on **llapis amb pressió** envia pressió i inclinació als programes de dibuix.

## El dispositiu no es connecta
- Tots dos han de ser a la mateixa xarxa. Per fer servir un cable, mira **Fer servir un cable USB**.
- Sense xarxa comuna: prem **Punt d’accés Wi-Fi** a l’aplicació amfitriona, activa el punt d’accés i connecta-hi el dispositiu.
- Amb **Xifrat**, emparella amb l’adreça que acaba en `.local`: és la mateixa per Wi-Fi, cable i punt d’accés, així que només emparelles una vegada. Alguns dispositius antics no troben aquests noms.
- Permet el port TCP 8080 i el port UDP 47811 al tallafoc de l’ordinador.
- Després d’uns quants PIN incorrectes, prem **PIN nou** a l’aplicació amfitriona.
- **Permet que es connectin dispositius** està desactivat a l’aplicació amfitriona: cap dispositiu es pot connectar fins que s’activi.

## Fer servir un cable USB
- **Android:** activa la **depuració USB** a les opcions de desenvolupador del telèfon. A l’aplicació amfitriona activa **Cable USB (Android)**, connecta el telèfon i permet-hi aquest ordinador. L’aplicació Commander s’obre sola, o el navegador si no està instal·lada.
- L’ordinador necessita `adb`: `sudo apt install adb` a Debian i Ubuntu; als altres, les Android platform tools de Google.
- Deixa activats el Wi-Fi o les dades mòbils del telèfon i l’ordinador en alguna xarxa. No cal que sigui la mateixa, i la imatge va igualment pel cable. Sense cap xarxa, fes servir la compartició de connexió per USB.
- Un telèfon amb la depuració USB activada obeeix els ordinadors que has permès. Desactiva-la quan ja no la necessitis.
- **iPhone i iPad:** activa **Compartir Internet** i connecta el cable.

## El toc, el ratolí o el teclat no fan res
- Comprova **Permet el ratolí i el toc** i **Permet escriure** per al dispositiu a l’aplicació amfitriona.
- Per escriure cal **Xifrat** (`--encrypt`).
- A Linux, prem **Permet el control remot** a l’aplicació amfitriona i escriu la contrasenya d’administrador. Amb una vegada n’hi ha prou. Des d’aleshores, qualsevol programa que executis pot simular entrades. Per desfer-ho, esborra `/etc/udev/rules.d/60-commander-uinput.rules` i reinicia.
- Amb diversos monitors a KDE, el toc va al que comparteixes. Si dos tenen la mateixa mida, tria’l a **El toc actua sobre**, després de **Llista les pantalles**.
- En altres escriptoris Wayland amb diversos monitors, tria a la configuració de pantalla quin monitor cobreix la pantalla tàctil, o fes servir **ratolí**.

## La imatge va lenta o borrosa
- Fes servir un cable USB o Wi-Fi de 5 GHz a prop de l’encaminador.
- Abaixa **Resolució** o **Fotogrames** al **Menú**, o puja **Qualitat** si la xarxa ho permet.
- **Resolució** és normalment **com aquesta pantalla**: no envia més píxels dels que el dispositiu pot mostrar.
- **Fotogrames** va de 5 a 240. **Com aquesta pantalla** segueix el dispositiu. A l’aplicació amfitriona, **Fotogrames**, a **Pantalla**, fixa el màxim per a tots, i cada dispositiu té a més els seus propis màxims de fotogrames i qualitat. Si la imatge va a batzegades, tria 60 o menys.

## Comprimir al xip gràfic
A Linux amb KDE, GNOME o un altre escriptori Wayland, el xip gràfic pot comprimir la imatge. Així el processador treballa molt menys i la imatge és més nítida. El retard queda més o menys igual.

Cal un xip que codifiqui VP8, VP9 o AV1:

- **Intel:** processadors des de la 7a generació, i Arc.
- **AMD:** Radeon RX 7000 i posteriors, i processadors amb aquests gràfics.
- **NVIDIA i els altres:** no per si sols, mira **On aconseguir H.264, H.265 i NVENC**. Comprimeix el processador, i tota la resta funciona igual.

A Ubuntu 26.04, instal·la això en qualsevol ordinador. Només Intel necessita l’últim paquet:
`sudo apt install python3-gi gstreamer1.0-pipewire gstreamer1.0-nice gstreamer1.0-plugins-bad gir1.2-gst-plugins-bad-1.0 intel-media-va-driver-non-free`

Torna a iniciar Commander. Si funciona, **Codificador**, a **Pantalla**, està en **Automàtic** i el xip s’usa des de la propera vegada que comparteixis. Aleshores no hi ha previsualització. Els codificadors de Commander només usen VP8, VP9 i AV1, i els seus creadors no demanen drets. El controlador d’Intel és gratuït, però algunes parts no són de codi obert. Si falta alguna cosa, comprimeix el navegador, com abans.

## Fer servir el teu codificador
Als mateixos escriptoris Linux pots triar què comprimeix la imatge a **Pantalla**, **Codificador**, i afegir-hi codificadors propis. **Afegeix el teu…** obre la carpeta `~/.commander/encoders`. Cada fitxer que acaba en `.json` descriu un codificador de GStreamer:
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

- `codec`: `VP8`, `VP9`, `AV1`, `H264` o `H265`.
- `encoder`: els elements de GStreamer, tal com els rep `gst-launch-1.0`. El que comprimeix necessita `name=encoder`. Posa’l amb taxa constant i sense retard, amb tan poques imatges completes com es pugui.
- `format`: el tipus d’imatge que accepta. Si falta, `NV12`.
- `bitrate`: l’ajust que Commander canvia segons la xarxa. Si falta, `bitrate`. `unit` diu en quants bits per segon compta. Si falta, 1000.
- `max_mbps`: no demanar-li mai més que això. `buffer`: un ajust que ha de contenir un vuitè de segon de la taxa.
- `graphics_memory`: `true` si accepta imatges en memòria gràfica VA-API. `plain_format`: el que s’usa en lloc de `format` per a imatges que no són a la memòria gràfica.

Torna a l’app de l’amfitrió: prova de seguida els fitxers nous i diu què falla si un no funciona. Pots canviar de codificador mentre comparteixes. Un dispositiu que no pot mostrar el format rep VP8. Un fitxer amb el mateix nom que un de Commander, com ara `intel-vp8.json`, el substitueix.

**VP8 (Commander, experimental)**, a la mateixa llista, és un codificador escrit per a Commander i pensat per a escriptoris: el que està quiet gairebé no costa res, i el que es desplaça o s’arrossega continua nítid amb una taxa baixa. Treballa al processador, així que no necessita cap xip especial, però l’usa més que un xip gràfic. Per a pel·lícules i jocs, el xip és millor opció. Automàtic no el tria mai.

Un fitxer de codificador pot fer tot el que pot GStreamer, també llegir i escriure els teus fitxers, així que fes servir només els de confiança. H.264 i H.265 poden costar llicències. Commander no porta cap codificador per a aquests formats: et toca a tu comprovar si pots usar el teu.

## On aconseguir H.264, H.265 i NVENC
Commander no en porta cap. La pàgina **Configuració inicial** té un botó **Afegeix** per a cadascun: escriu un petit fitxer a la carpeta de dalt i el tria, perquè Automàtic no ho fa mai. El que cal:

- **NVENC (H.264 i H.265 amb NVIDIA, sola o al costat d’un altre xip gràfic):** és part del controlador propi de NVIDIA. A Ubuntu és `libnvidia-encode-` i el número del teu controlador, a Fedora `xorg-x11-drv-nvidia-cuda` de [RPM Fusion](https://rpmfusion.org/Howto/NVIDIA), a Arch `nvidia-utils`. La [llista de NVIDIA](https://developer.nvidia.com/video-encode-decode-support-matrix) diu quines targetes el tenen.
- **H.264 i H.265 amb gràfics Intel i AMD:** a Ubuntu `intel-media-va-driver-non-free` per a Intel i `mesa-va-drivers` per a AMD, a Fedora `intel-media-driver` i `mesa-va-drivers-freeworld` de [RPM Fusion](https://rpmfusion.org/Howto/Multimedia).
- **H.264 al processador (x264):** `gstreamer1.0-plugins-ugly` a Ubuntu, `gst-plugins-ugly` a Arch.

Tots necessiten també els paquets de la secció sobre comprimir al xip gràfic. Torna a obrir Commander després d’instal·lar alguna cosa. Pocs navegadors mostren H.265, i els que no poden reben VP8 si aquest equip té un codificador de VP8 que funcioni.

## Ampliar en lloc de duplicar
Activa **Monitor propi** al costat del dispositiu. L’ordinador guanya un monitor de la mida d’aquell dispositiu, que apareix quan es connecta i desapareix quan se’n va. Desactiva-ho per tornar a duplicar. A KDE, marca l’opció de restaurar quan l’escriptori ho pregunti i només ho farà una vegada. Si és el navegador qui captura la pantalla, pregunta cada vegada quin monitor cal mostrar: prem **Inicia el seu monitor**. Aquest monitor espera cinc minuts un dispositiu que ha marxat.

Per afegir tu un monitor: prem **Afegeix un monitor virtual** a l’aplicació amfitriona i comparteix aquell monitor.
- **KDE:** instal·la abans `krfb`.
- **GNOME, Sway i Hyprland:** a la majoria de sistemes no cal instal·lar res.
- **Windows:** la primera vegada, prem **Configura monitors virtuals**. Baixa de GitHub l’instal·lador del projecte Virtual Display Driver i l’obre. Instal·la-hi el controlador i torna a l’aplicació amfitriona.
- **Mac i altres escriptoris:** afegeix un monitor amb el sistema o amb un programa de pantalles virtuals.

## On són les teves dades
L’ordinador desa els dispositius emparellats i la configuració a la carpeta `.commander` de la teva carpeta personal. Cada navegador o aplicació desa el seu emparellament. A **Configuració** els pots esborrar, i exportar i importar la configuració. Els emparellaments no s’exporten mai.
