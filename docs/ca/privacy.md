# Privadesa

Commander no té comptes, anuncis ni telemetria. Els desenvolupadors no reben res de l’aplicació.

## Què viatja per la teva xarxa
La imatge, el so, els tocs i el text van directament entre el teu ordinador i els teus dispositius. No es fa servir cap servidor fora del teu ordinador.

Quan un dispositiu cerca amfitrions, l’ordinador respon amb el seu nom, el port i si fa servir xifratge. L’ordinador veu el nom i l’adreça de xarxa del dispositiu.

Sense xifratge (`--encrypt`), el PIN i la clau d’emparellament travessen la xarxa sense xifrar.

## Què es desa
- **Ordinador:** els dispositius emparellats (nom i un resum de cada clau), el certificat i la clau de xifratge i la configuració de les finestres, a la carpeta `.commander` de la teva carpeta personal. L’aplicació amfitriona desa la configuració de pantalla al seu navegador.
- **Navegador convidat:** la clau d’emparellament, el nom del dispositiu i la teva configuració.
- **Aplicacions Android:** l’última adreça, les empremtes de certificats de confiança, la teva configuració i l’emparellament. No se’n fa còpia al núvol.

## Connexions a internet
Només passen si tu les demanes:
- La **cerca d’actualitzacions** (desactivada fins que l’activis o premis el botó) i la pàgina de **Novetats** demanen a GitHub la llista de versions. GitHub veu la teva adreça de xarxa.
- **Configura monitors virtuals** (Windows) baixa de GitHub l’instal·lador de Virtual Display Driver. GitHub veu la teva adreça de xarxa.
- **Informa d’un error** obre una incidència de GitHub ja emplenada amb la versió, el tipus de sistema i el tipus d’error. No s’envia res fins que l’enviïs.
- Els enllaços al repositori, als desenvolupadors i a les pàgines de suport obren aquells llocs.

## Permisos
- **Captura de pantalla** (ordinador): el navegador la demana cada vegada que comparteixes.
- **Micròfon** (Linux, només amb **Envia el so**): es fa servir per capturar el que sona pels altaveus, no el teu micròfon. Per trobar aquesta font, el navegador obre un moment el micròfon predeterminat i el tanca sense fer-lo servir.
- **Càmera** (Android): només mentre escaneges un codi d’emparellament.
- **Notificacions** (Android): mostren que una connexió continua oberta en segon pla.
- Android també permet a les aplicacions fer servir la xarxa, mantenir actiu el processador i mantenir aquella connexió en segon pla.

## Com esborrar-ho
**Configuració** i **Esborra les dades** elimina el que desa un navegador o una aplicació. Atura abans el servidor. Esborrar la carpeta `.commander` elimina el que desa l’ordinador. **Oblida** a l’aplicació amfitriona anul·la l’emparellament d’un dispositiu.
