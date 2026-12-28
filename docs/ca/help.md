## Connectar un dispositiu
1. A l’ordinador, inicia Commander i prem **Comparteix la pantalla**.
2. A l’altre dispositiu, escaneja el codi de l’aplicació amfitriona, o obre l’adreça per a convidats que mostra i escriu el PIN.
3. Prem **Accepta** a l’aplicació amfitriona. Un dispositiu emparellat es connecta la pròxima vegada sense preguntar. **Permet un cop** el deixa entrar fins que es desconnecti.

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
- A Wayland amb diversos monitors, tria a la configuració de pantalla quin monitor cobreix la pantalla tàctil, o fes servir **ratolí**.

## La imatge va lenta o borrosa
- Fes servir un cable USB o Wi-Fi de 5 GHz a prop de l’encaminador.
- Abaixa **Resolució** o **Fotogrames** al **Menú**, o puja **Qualitat** si la xarxa ho permet.
- **com aquesta pantalla** a **Resolució** no envia més píxels dels que el dispositiu pot mostrar.
- **Fotogrames** arriba a 120, fins on ho permetin el navegador i les dues pantalles. L’aplicació amfitriona pot fixar els fotogrames i la qualitat màxims de cada dispositiu.

## Ampliar en lloc de duplicar
Prem **Afegeix un monitor virtual** a l’aplicació amfitriona i comparteix aquell monitor.
- **KDE:** instal·la abans `krfb`.
- **GNOME, Sway i Hyprland:** a la majoria de sistemes no cal instal·lar res.
- **Windows:** la primera vegada, prem **Configura monitors virtuals**. Baixa de GitHub l’instal·lador del projecte Virtual Display Driver i l’obre. Instal·la-hi el controlador i torna a l’aplicació amfitriona.
- **Mac i altres escriptoris:** afegeix un monitor amb el sistema o amb un programa de pantalles virtuals.

## On són les teves dades
L’ordinador desa els dispositius emparellats i la configuració a la carpeta `.commander` de la teva carpeta personal. Cada navegador o aplicació desa el seu emparellament. A **Configuració** els pots esborrar, i exportar i importar la configuració. Els emparellaments no s’exporten mai.
