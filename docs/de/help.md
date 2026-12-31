## Ein Gerät verbinden
1. Auf dem Computer Commander starten und **Bildschirm freigeben** anklicken.
2. Auf dem anderen Gerät den Code in der Host-App scannen oder die dort angezeigte Adresse für Gäste öffnen und die PIN eingeben.
3. **Annehmen** anklicken, im Fenster, das auf dem Computer erscheint, oder in der Host-App. Ein gekoppeltes Gerät verbindet sich danach ohne Nachfrage. **Einmal erlauben** in der Host-App gilt, bis es sich trennt.

## Steuerung per Berührung
Steht **Touch** auf **Touchscreen** (im **Menü**), wirken die Finger wie ein Touchscreen am Computer: bis zu zehn, also funktionieren Zoomen mit zwei Fingern und die Gesten des Desktops.

Mit **Maus** oder **Trackpad**: Ziehen bewegt den Zeiger, Tippen klickt, Halten und Loslassen ist ein Rechtsklick, Halten und Ziehen zieht, zwei Finger scrollen, ein Zwei-Finger-Tipp öffnet die Tastatur.

Bei geöffneter Bildschirmtastatur zeigt eine Leiste am oberen Rand Esc, Tab, Strg, Alt, Win, die Pfeile und F1 bis F12. Strg, Alt und Win bleiben bis zur nächsten Taste gedrückt: Strg, dann `c` kopiert.

`Alt+Umschalt` gibt Tastatur und Maus an das Gerät zurück und dann wieder an den Computer.

Im **Menü** gibt es außerdem: **Drehen, um den Bildschirm zu füllen**, für ein breites Bild auf einem hochkant gehaltenen Telefon. **Tasten zum Beenden der Steuerung**, um die Tasten zu wählen. **Maus wirkt als**, um eine echte Maus als Finger zu senden. **Stift**, wo **Stift mit Druck** Druck und Neigung an Zeichenprogramme sendet.

## Das Gerät verbindet sich nicht
- Beide müssen im selben Netzwerk sein. Für ein Kabel siehe **Ein USB-Kabel verwenden**.
- Kein gemeinsames Netzwerk: in der Host-App **WLAN-Hotspot** anklicken, den Hotspot einschalten und das Gerät damit verbinden.
- Mit **Verschlüsselt** über die Adresse koppeln, die auf `.local` endet: Sie bleibt über WLAN, Kabel und Hotspot gleich, also genügt eine Kopplung. Manche ältere Geräte finden solche Namen nicht.
- In der Firewall des Computers TCP-Port 8080 und UDP-Port 47811 freigeben.
- Nach mehreren falschen PINs in der Host-App **Neue PIN** drücken.
- **Verbindungen zulassen** ist in der Host-App ausgeschaltet: Bis zum Einschalten kann sich kein Gerät verbinden.

## Ein USB-Kabel verwenden
- **Android:** in den Entwickleroptionen des Handys **USB-Debugging** einschalten. In der Host-App **USB-Kabel (Android)** einschalten, das Handy anschließen und diesen Computer dort erlauben. Die Commander-App öffnet sich von selbst, oder der Browser, wenn sie nicht installiert ist.
- Der Computer braucht `adb`: `sudo apt install adb` unter Debian und Ubuntu, sonst Googles Android Platform Tools.
- WLAN oder mobile Daten am Handy eingeschaltet lassen und den Computer in irgendeinem Netzwerk. Es muss nicht dasselbe sein, und das Bild läuft trotzdem über das Kabel. Ganz ohne Netzwerk USB-Tethering verwenden.
- Ein Handy mit aktivem USB-Debugging gehorcht den Computern, die du erlaubt hast. Schalte es aus, wenn du es nicht mehr brauchst.
- **iPhone und iPad:** **Persönlicher Hotspot** einschalten und das Kabel anschließen.

## Berührung, Maus oder Tippen tun nichts
- In der Host-App **Maus und Touch erlauben** und **Tippen erlauben** für das Gerät prüfen.
- Zum Tippen braucht es **Verschlüsselt** (`--encrypt`).
- Unter Linux in der Host-App **Fernsteuerung erlauben** anklicken und das Administratorpasswort eingeben. Einmal genügt. Ab dann kann jedes von dir gestartete Programm Eingaben vortäuschen. Zum Rückgängigmachen `/etc/udev/rules.d/60-commander-uinput.rules` löschen und neu starten.
- Mit mehreren Monitoren unter KDE landet die Berührung auf dem geteilten. Sind zwei gleich groß, wähle ihn unter **Berührung wirkt auf**, nach **Bildschirme auflisten**.
- Auf anderen Wayland-Desktops mit mehreren Monitoren in den Anzeigeeinstellungen wählen, welchen Monitor der Touchscreen abdeckt, oder **Maus** nehmen.

## Das Bild ist langsam oder unscharf
- USB-Kabel oder 5-GHz-WLAN in Routernähe verwenden.
- Im **Menü** **Auflösung** oder **Bildrate** senken oder **Qualität** erhöhen, wenn das Netzwerk es erlaubt.
- **Auflösung** steht normalerweise auf **wie dieser Bildschirm**: Das sendet nicht mehr Pixel, als das Gerät zeigen kann.
- **Bildrate** geht von 5 bis 240. **Wie dieser Bildschirm** folgt dem Gerät. In der Host-App legt **Bildrate** unter **Bildschirm** den Höchstwert für alle fest, und jedes Gerät hat zusätzlich eine eigene höchste Bildrate und Qualität. Ruckelt das Bild, 60 oder weniger wählen.

## Auf dem Grafikchip komprimieren
Unter Linux mit KDE, GNOME oder einem anderen Wayland-Desktop kann der Grafikchip das Bild komprimieren. Der Prozessor hat dann viel weniger zu tun, und das Bild ist schärfer. Die Verzögerung bleibt etwa gleich.

Nötig ist ein Chip, der VP8, VP9 oder AV1 kodiert:

- **Intel:** Prozessoren ab der 7. Generation und Arc.
- **AMD:** Radeon RX 7000 und neuer sowie Prozessoren mit solcher Grafik.
- **NVIDIA und alle anderen:** nicht von selbst, siehe **Woher du H.264, H.265 und NVENC bekommst**. Dort komprimiert der Prozessor, und alles andere geht genauso.

Unter Ubuntu 26.04 auf jedem Computer installieren. Nur Intel braucht das letzte Paket:
`sudo apt install python3-gi gstreamer1.0-pipewire gstreamer1.0-nice gstreamer1.0-plugins-bad gir1.2-gst-plugins-bad-1.0 intel-media-va-driver-non-free`

Commander neu starten. Wenn es klappt, steht **Encoder** unter **Bildschirm** auf **Automatisch**, und der Chip arbeitet ab der nächsten Freigabe. Eine Vorschau gibt es dann nicht. Commanders eigene Encoder erzeugen nur VP8, VP9 und AV1, deren Hersteller keine Lizenzgebühren verlangen. Der Intel-Treiber kostet nichts, aber Teile davon sind nicht quelloffen. Fehlt etwas, komprimiert wie bisher der Browser.

## Einen eigenen Encoder verwenden
Auf denselben Linux-Desktops lässt sich unter **Bildschirm**, **Encoder** wählen, was das Bild komprimiert, und Eigenes hinzufügen. **Eigenen hinzufügen…** öffnet den Ordner `~/.commander/encoders`. Jede Datei darin, die auf `.json` endet, beschreibt einen Encoder aus GStreamer:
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

- `codec`: `VP8`, `VP9`, `AV1`, `H264` oder `H265`.
- `encoder`: die GStreamer-Elemente, so wie `gst-launch-1.0` sie nimmt. Das Element, das komprimiert, braucht `name=encoder`. Auf konstante Bitrate und ohne Verzögerung einstellen, mit möglichst wenigen ganzen Bildern.
- `format`: die Art Bild, die er annimmt. Ohne Angabe `NV12`.
- `bitrate`: die Einstellung, die Commander an das Netz anpasst. Ohne Angabe `bitrate`. `unit` sagt, in wie vielen Bit pro Sekunde sie zählt. Ohne Angabe 1000.
- `max_mbps`: nie mehr als das von ihm verlangen. `buffer`: eine Einstellung, die eine Achtelsekunde der Bitrate fassen soll.
- `graphics_memory`: `true`, wenn er Bilder im VA-API-Grafikspeicher annimmt. `plain_format`: was statt `format` für Bilder gilt, die nicht im Grafikspeicher liegen.

Zurück in der Host-App werden neue Dateien sofort ausprobiert, und sie sagt, was nicht stimmt, wenn eine nicht funktioniert. Encoder lassen sich während der Freigabe wechseln. Ein Gerät, das das Format nicht zeigen kann, bekommt VP8. Eine Datei mit demselben Namen wie eine von Commander, etwa `intel-vp8.json`, ersetzt diese.

**VP8 (Commander, experimental)** in derselben Liste ist ein Encoder, der für Commander und für Desktops geschrieben wurde: Was stillsteht, kostet fast nichts, und was gescrollt oder gezogen wird, bleibt bei niedriger Bitrate scharf. Er arbeitet auf dem Prozessor, braucht also keinen besonderen Chip, belastet den Prozessor aber mehr als ein Grafikchip. Für Filme und Spiele ist der Chip die bessere Wahl. Automatisch wählt ihn nie.

Eine Encoder-Datei kann alles, was GStreamer kann, auch deine Dateien lesen und schreiben. Verwende daher nur Dateien, denen du vertraust. H.264 und H.265 können Lizenzgebühren kosten. Commander bringt dafür keinen Encoder mit: Ob du deinen verwenden darfst, musst du selbst prüfen.

## Woher du H.264, H.265 und NVENC bekommst
Commander enthält nichts davon. Die Seite **Einrichtung** hat für jeden einen Knopf **Hinzufügen**: Er schreibt eine kleine Datei in den Ordner von oben und wählt sie aus, denn Automatisch tut das nie. Das brauchst du dafür:

- **NVENC (H.264 und H.265 auf NVIDIA, allein oder neben einem anderen Grafikchip):** Er ist Teil von NVIDIAs eigenem Treiber. Unter Ubuntu ist das `libnvidia-encode-` und die Nummer des Treibers, unter Fedora `xorg-x11-drv-nvidia-cuda` von [RPM Fusion](https://rpmfusion.org/Howto/NVIDIA), unter Arch `nvidia-utils`. [NVIDIAs Liste](https://developer.nvidia.com/video-encode-decode-support-matrix) sagt, welche Karten ihn haben.
- **H.264 und H.265 auf Grafik von Intel und AMD:** unter Ubuntu `intel-media-va-driver-non-free` für Intel und `mesa-va-drivers` für AMD, unter Fedora `intel-media-driver` und `mesa-va-drivers-freeworld` von [RPM Fusion](https://rpmfusion.org/Howto/Multimedia).
- **H.264 auf dem Prozessor (x264):** `gstreamer1.0-plugins-ugly` unter Ubuntu, `gst-plugins-ugly` unter Arch.

Alle brauchen auch die Pakete unter **Auf dem Grafikchip komprimieren**. Starte Commander neu, wenn du etwas installiert hast. Wenige Browser zeigen H.265, und die anderen bekommen VP8, wenn dieser Computer einen funktionierenden Encoder dafür hat.

## Erweitern statt spiegeln
Beim Gerät **Eigener Monitor** einschalten. Der Computer erhält einen Monitor in der Größe dieses Geräts, der beim Verbinden erscheint und beim Trennen verschwindet. Ausgeschaltet wird wieder gespiegelt. Unter KDE das Häkchen zum Wiederherstellen setzen, dann fragt der Desktop nur einmal. Wenn der Browser den Bildschirm filmt, fragt er jedes Mal, welchen Monitor er zeigen soll: **Monitor starten** anklicken. Dieser Monitor wartet fünf Minuten auf ein Gerät, das weg ist.

Selbst einen Monitor hinzufügen: in der Host-App **Virtuellen Monitor hinzufügen** anklicken und diesen Monitor freigeben.
- **KDE:** vorher `krfb` installieren.
- **GNOME, Sway und Hyprland:** auf den meisten Systemen ist nichts zu installieren.
- **Windows:** beim ersten Mal **Virtuelle Monitore einrichten** anklicken. Das lädt das Setup-Programm des Projekts Virtual Display Driver von GitHub und öffnet es. Dort den Treiber installieren, dann zur Host-App zurückkehren.
- **Mac und andere Desktops:** einen Monitor mit dem System oder einem Programm für virtuelle Anzeigen anlegen.

## Wo deine Daten liegen
Der Computer speichert gekoppelte Geräte und Einstellungen im Ordner `.commander` im persönlichen Ordner. Jeder Browser und jede App speichert die eigene Kopplung. Unter **Einstellungen** lassen sie sich löschen, und die Einstellungen exportieren und importieren. Kopplungen werden nie exportiert.
