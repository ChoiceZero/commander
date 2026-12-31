## Conectar un dispositivo
1. En el ordenador, inicia Commander y pulsa **Compartir pantalla**.
2. En el otro dispositivo, escanea el código de la aplicación anfitriona, o abre la dirección para invitados que muestra y escribe el PIN.
3. Pulsa **Aceptar** en la ventana que aparece en el ordenador, o en la aplicación anfitriona. Un dispositivo vinculado se conecta la próxima vez sin preguntar. **Permitir una vez**, en la aplicación anfitriona, lo deja entrar hasta que se desconecte.

## Control táctil
Con **Tacto** en **pantalla táctil** (en **Menú**), tus dedos actúan como una pantalla táctil del ordenador: hasta diez, así que funcionan el pellizco y los gestos del escritorio.

Con **ratón** o **panel táctil**: arrastrar mueve el puntero, tocar hace clic, mantener y soltar hace clic derecho, mantener y arrastrar arrastra, dos dedos desplazan y un toque con dos dedos abre el teclado.

Con el teclado en pantalla abierto, una barra en la parte superior tiene Esc, Tab, Ctrl, Alt, Win, las flechas y F1 a F12. Ctrl, Alt y Win quedan pulsadas hasta la tecla siguiente: Ctrl y luego `c` copia.

`Alt+Mayús` devuelve el teclado y el ratón a tu dispositivo, y otra vez al ordenador.

**Menú** tiene además: **Girar para llenar la pantalla**, para una imagen ancha en un móvil en vertical. **Teclas para dejar el control**, para elegir las teclas. **El ratón actúa como**, para enviar un ratón real como un dedo. **Lápiz**, donde **lápiz con presión** envía presión e inclinación a los programas de dibujo.

## El dispositivo no se conecta
- Los dos deben estar en la misma red. Para usar un cable, mira **Usar un cable USB**.
- Sin red común: pulsa **Punto de acceso Wi-Fi** en la aplicación anfitriona, activa el punto de acceso y conecta el dispositivo a él.
- Con **Cifrado**, empareja con la dirección que acaba en `.local`: es la misma por Wi-Fi, cable y punto de acceso, así que solo emparejas una vez. Algunos dispositivos antiguos no encuentran esos nombres.
- Permite el puerto TCP 8080 y el puerto UDP 47811 en el cortafuegos del ordenador.
- Tras varios PIN incorrectos, pulsa **Nuevo PIN** en la aplicación anfitriona.
- **Permitir que se conecten dispositivos** está desactivado en la aplicación anfitriona: ningún dispositivo puede conectarse hasta activarlo.

## Usar un cable USB
- **Android:** activa la **depuración USB** en las opciones de desarrollador del teléfono. En la aplicación anfitriona activa **Cable USB (Android)**, conecta el teléfono y permite en él este ordenador. La aplicación Commander se abre sola, o el navegador si no está instalada.
- El ordenador necesita `adb`: `sudo apt install adb` en Debian y Ubuntu; en los demás, las Android platform tools de Google.
- Deja activados el Wi-Fi o los datos móviles del teléfono y el ordenador en alguna red. No tiene que ser la misma, y la imagen va igualmente por el cable. Sin ninguna red, usa la conexión compartida por USB.
- Un teléfono con la depuración USB activada obedece a los ordenadores que has permitido. Desactívala cuando ya no la necesites.
- **iPhone y iPad:** activa **Compartir Internet** y conecta el cable.

## El tacto, el ratón o el teclado no hacen nada
- Comprueba **Permitir ratón y tacto** y **Permitir escribir** para el dispositivo en la aplicación anfitriona.
- Para escribir hace falta **Cifrado** (`--encrypt`).
- En Linux, pulsa **Permitir el control remoto** en la aplicación anfitriona y escribe la contraseña de administrador. Basta con una vez. Desde entonces, cualquier programa que ejecutes puede simular entradas. Para deshacerlo, borra `/etc/udev/rules.d/60-commander-uinput.rules` y reinicia.
- Con varios monitores en KDE, el toque va al que compartes. Si dos tienen el mismo tamaño, elígelo en **El tacto actúa sobre**, después de **Listar pantallas**.
- En otros escritorios Wayland con varios monitores, elige en los ajustes de pantalla qué monitor cubre la pantalla táctil, o usa **ratón**.

## La imagen va lenta o borrosa
- Usa un cable USB o Wi-Fi de 5 GHz cerca del router.
- Baja **Resolución** o **Fotogramas** en **Menú**, o sube **Calidad** si la red lo permite.
- **Resolución** es normalmente **como esta pantalla**: no envía más píxeles de los que el dispositivo puede mostrar.
- **Fotogramas** va de 5 a 240. **Como esta pantalla** sigue al dispositivo. En la aplicación anfitriona, **Fotogramas**, en **Pantalla**, fija el máximo para todos, y cada dispositivo tiene además sus propios máximos de fotogramas y calidad. Si la imagen va a tirones, elige 60 o menos.

## Comprimir en el chip gráfico
En Linux con KDE, GNOME u otro escritorio Wayland, el chip gráfico puede comprimir la imagen. Así el procesador trabaja mucho menos y la imagen es más nítida. El retardo queda más o menos igual.

Hace falta un chip que codifique VP8, VP9 o AV1:

- **Intel:** procesadores desde la 7.ª generación, y Arc.
- **AMD:** Radeon RX 7000 y posteriores, y procesadores con esos gráficos.
- **NVIDIA y los demás:** no por sí solos, mira **Dónde conseguir H.264, H.265 y NVENC**. Comprime el procesador, y todo lo demás funciona igual.

En Ubuntu 26.04, instala esto en cualquier equipo. Solo Intel necesita el último paquete:
`sudo apt install python3-gi gstreamer1.0-pipewire gstreamer1.0-nice gstreamer1.0-plugins-bad gir1.2-gst-plugins-bad-1.0 intel-media-va-driver-non-free`

Vuelve a iniciar Commander. Si funciona, **Codificador**, en **Pantalla**, está en **Automático** y el chip se usa desde la próxima vez que compartas. Entonces no hay vista previa. Los codificadores de Commander solo usan VP8, VP9 y AV1, cuyos creadores no piden regalías. El controlador de Intel es gratuito, pero algunas de sus partes no son de código abierto. Si falta algo, comprime el navegador, como antes.

## Usar tu propio codificador
En los mismos escritorios Linux puedes elegir qué comprime la imagen en **Pantalla**, **Codificador**, y añadir codificadores propios. **Añadir el tuyo…** abre la carpeta `~/.commander/encoders`. Cada archivo que termina en `.json` describe un codificador de GStreamer:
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
- `encoder`: los elementos de GStreamer, como los recibe `gst-launch-1.0`. El que comprime necesita `name=encoder`. Ponlo con tasa constante y sin retardo, con el menor número posible de imágenes completas.
- `format`: el tipo de imagen que acepta. Si falta, `NV12`.
- `bitrate`: el ajuste que Commander cambia según la red. Si falta, `bitrate`. `unit` dice en cuántos bits por segundo cuenta. Si falta, 1000.
- `max_mbps`: no pedirle nunca más que esto. `buffer`: un ajuste que debe contener un octavo de segundo de la tasa.
- `graphics_memory`: `true` si acepta imágenes en memoria gráfica VA-API. `plain_format`: lo que se usa en lugar de `format` para imágenes que no están en memoria gráfica.

Vuelve a la app del host: prueba enseguida los archivos nuevos y dice qué falla si uno no funciona. Puedes cambiar de codificador mientras compartes. Un dispositivo que no puede mostrar el formato recibe VP8. Un archivo con el mismo nombre que uno de Commander, como `intel-vp8.json`, lo sustituye.

**VP8 (Commander, experimental)**, en la misma lista, es un codificador escrito para Commander y pensado para escritorios: lo que está quieto casi no cuesta nada, y lo que se desplaza o se arrastra sigue nítido con una tasa baja. Trabaja en el procesador, así que no necesita un chip especial, pero lo usa más que un chip gráfico. Para películas y juegos, el chip es mejor opción. Automático nunca lo elige.

Un archivo de codificador puede hacer todo lo que puede GStreamer, también leer y escribir tus archivos, así que usa solo los que sean de confianza. H.264 y H.265 pueden costar licencias. Commander no trae ningún codificador para ellos: te toca a ti comprobar si puedes usar el tuyo.

## Dónde conseguir H.264, H.265 y NVENC
Commander no trae ninguno. La página **Configuración inicial** tiene un botón **Añadir** para cada uno: escribe un pequeño archivo en la carpeta de arriba y lo elige, porque Automático nunca lo hace. Lo que hace falta:

- **NVENC (H.264 y H.265 en NVIDIA, sola o junto a otro chip gráfico):** es parte del controlador propio de NVIDIA. En Ubuntu es `libnvidia-encode-` y el número de tu controlador, en Fedora `xorg-x11-drv-nvidia-cuda` de [RPM Fusion](https://rpmfusion.org/Howto/NVIDIA), en Arch `nvidia-utils`. La [lista de NVIDIA](https://developer.nvidia.com/video-encode-decode-support-matrix) dice qué tarjetas lo tienen.
- **H.264 y H.265 en gráficos Intel y AMD:** en Ubuntu `intel-media-va-driver-non-free` para Intel y `mesa-va-drivers` para AMD, en Fedora `intel-media-driver` y `mesa-va-drivers-freeworld` de [RPM Fusion](https://rpmfusion.org/Howto/Multimedia).
- **H.264 en el procesador (x264):** `gstreamer1.0-plugins-ugly` en Ubuntu, `gst-plugins-ugly` en Arch.

Todos necesitan también los paquetes de la sección sobre comprimir en el chip gráfico. Vuelve a abrir Commander después de instalar algo. Pocos navegadores muestran H.265, y los que no pueden reciben VP8 si este equipo tiene un codificador de VP8 que funcione.

## Ampliar en vez de duplicar
Activa **Monitor propio** junto al dispositivo. El ordenador gana un monitor del tamaño de ese dispositivo, que aparece cuando se conecta y desaparece cuando se va. Desactívalo para volver a duplicar. En KDE, marca la opción de restaurar cuando el escritorio pregunte y solo lo hará una vez. Si es el navegador el que captura la pantalla, pregunta cada vez qué monitor mostrar: pulsa **Iniciar su monitor**. Ese monitor espera cinco minutos a un dispositivo que se ha ido.

Para añadir tú un monitor: pulsa **Añadir monitor virtual** en la aplicación anfitriona y comparte ese monitor.
- **KDE:** instala antes `krfb`.
- **GNOME, Sway y Hyprland:** en la mayoría de los sistemas no hay que instalar nada.
- **Windows:** la primera vez, pulsa **Configurar monitores virtuales**. Descarga de GitHub el instalador del proyecto Virtual Display Driver y lo abre. Instala allí el controlador y vuelve a la aplicación anfitriona.
- **Mac y otros escritorios:** añade un monitor con el sistema o con un programa de pantallas virtuales.

## Dónde están tus datos
El ordenador guarda los dispositivos vinculados y los ajustes en la carpeta `.commander` de tu carpeta personal. Cada navegador o aplicación guarda su propia vinculación. En **Ajustes** puedes borrarlos, y exportar e importar los ajustes. Las vinculaciones nunca se exportan.
