"""Linux (Wayland): films a screen and streams it to guests with GStreamer. What compresses the picture can be swapped:
each file in the folder "encoders" describes one encoder, and the user's own go in ~/.commander/encoders.
Started by server.py with the system's Python, because it needs PyGObject and GStreamer, which the standalone app does
not contain. The host page is in charge: it sends one JSON message per line and gets the same back."""
import ctypes
import json
import os
import platform
import re
import shutil
import sys
import threading
import time
from pathlib import Path


def computer(system=Path("/sys")):
    """What this computer has to compress with, for the advice in the host app. This works without GStreamer."""
    makers = {"0x8086": "Intel", "0x1002": "AMD", "0x10de": "NVIDIA"}
    found = {makers.get(file.read_text().strip()) for file in system.glob("class/drm/card*/device/vendor")}
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        release = {}
    install = ""
    if "ubuntu" in f"{release.get('ID')} {release.get('ID_LIKE')}".split():  # others name the packages differently
        install = ("sudo apt install python3-gi gstreamer1.0-pipewire gstreamer1.0-nice gstreamer1.0-plugins-bad"
                   " gir1.2-gst-plugins-bad-1.0" + " intel-media-va-driver-non-free" * ("Intel" in found))
    return {"graphics": sorted(found - {None}), "threads": os.cpu_count(), "install": install}


if __name__ == "__main__":
    print(json.dumps({"computer": computer()}), flush=True)
try:
    import gi
    for name in ("Gst", "GstRtp", "GstSdp", "GstVideo", "GstWebRTC"):
        gi.require_version(name, "1.0")
    from gi.repository import Gio, GLib, GObject, Gst, GstRtp, GstSdp, GstVideo, GstWebRTC
    Gst.init(None)
except (ImportError, ValueError) as error:  # not installed
    if __name__ != "__main__":
        raise
    print('{"encoders": []}', flush=True)
    print(f"Only the browser can compress the picture: {error}", file=sys.stderr)
    try:
        import portal
    except ImportError:  # not even PyGObject
        sys.exit()
    sys.exit(portal.monitors_only(sys.stdin))

from portal import Monitor, Portal, monitors_only, places, tell  # noqa: E402

# How each format is cut into packets, and what the guest must know about it besides its name. The encoders that come
# with Commander only make VP8, VP9 and AV1, whose makers ask no royalties. Never add one for H.264 or H.265, as
# distributing those can cost license fees. They are here for people who bring an encoder that they may use, and the
# files in encoders/optional only say how to call one: they do nothing until the user adds them.
CODECS = {
    "VP8": ("rtpvp8pay picture-id-mode=15-bit", ""),
    "VP9": ("rtpvp9pay picture-id-mode=15-bit", ""),
    "AV1": ("av1parse ! commanderav1pay", ""),
    # without a profile, as the encoder decides that: guests then assume the simplest, but show others too
    "H264": ("h264parse config-interval=-1 ! rtph264pay aggregate-mode=zero-latency", ",packetization-mode=(string)1"),
    "H265": ("h265parse config-interval=-1 ! rtph265pay aggregate-mode=zero-latency", ""),
}
TWCC = "http://www.ietf.org/id/draft-holmer-rmcat-transport-wide-cc-extensions-01"
PLAYOUT = "http://www.webrtc.org/experiments/rtp-hdrext/playout-delay"
PLAIN = "video/x-raw,format={BGRx,BGRA,RGBx,RGBA}"
SHIPPED = Path(__file__).resolve().parent / "encoders"
OPTIONAL = SHIPPED / "optional"

# Commander's own encoder, beside this file in the standalone app
OWN = [Path(__file__).resolve().parent / folder / "libcommander_vp8.so" for folder in ("", "rust/target/release")]

turn = threading.Lock()


def obus(picture):
    """The parts of an AV1 picture, without their sizes and without those that must not be sent."""
    at = 0
    while at < len(picture):
        head, at = picture[at:at + 1 + (picture[at] >> 2 & 1)], at + 1 + (picture[at] >> 2 & 1)
        size, shift = 0, 0
        while head[0] & 2:
            size |= (picture[at] & 127) << shift
            at, shift = at + 1, shift + 7
            if picture[at - 1] < 128:
                break
        else:  # no size: it is the last one
            size = len(picture) - at
        if head[0] >> 3 & 15 not in (2, 8, 15):  # where a picture starts, lists of tiles, padding
            yield bytes([head[0] & ~2]) + head[1:] + picture[at:at + size]
        at += size


def av1_packets(picture, room):
    """What goes into each packet, see https://aomediacodec.github.io/av1-rtp-spec/. Each part has its size before it."""
    packets, now, goes_on, framed = [], bytearray(1), 0, False
    parts = list(obus(picture))
    for part in parts:
        if part[0] >> 3 & 15 in (3, 6):  # a frame starts, and may not share a packet with the one before
            if framed and len(now) > 1:
                packets.append(now)
                now = bytearray(1)
            framed = True
        while part:
            if room - len(now) < 8:
                packets.append(now)
                now = bytearray([goes_on])
            piece, part = part[:room - len(now) - 2], part[room - len(now) - 2:]
            now += bytes([len(piece) & 127 | 128, len(piece) >> 7]) if len(piece) > 127 else bytes([len(piece)])
            now += piece
            goes_on = 128 if part else 0
            if part:  # it goes on in the next one
                now[0] |= 64
                packets.append(now)
                now = bytearray([goes_on])
    packets.append(now)
    if parts and parts[0][0] >> 3 & 15 == 1:  # nothing before this is needed
        packets[0][0] |= 8
    return packets


class AV1(GstRtp.RTPBasePayload):
    """Cuts AV1 into packets. GStreamer's own element for that, rtpav1pay, is not in most Linux distributions."""
    templates = (
        Gst.PadTemplate.new("sink", Gst.PadDirection.SINK, Gst.PadPresence.ALWAYS, Gst.Caps.from_string(
            "video/x-av1,stream-format=(string)obu-stream,alignment=(string)tu")),
        Gst.PadTemplate.new("src", Gst.PadDirection.SRC, Gst.PadPresence.ALWAYS, Gst.Caps.from_string(
            "application/x-rtp,media=(string)video,payload=(int)[96,127],clock-rate=(int)90000,encoding-name=(string)AV1")))

    @classmethod
    def register_(cls):
        if not Gst.ElementFactory.find("commanderav1pay"):
            pointer, size, number = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int
            gst, rtp = cls.gst, cls.rtp = ctypes.CDLL("libgstreamer-1.0.so.0"), ctypes.CDLL("libgstrtp-1.0.so.0")
            gst.gst_buffer_list_new_sized.restype = gst.gst_buffer_new_memdup.restype = pointer
            gst.gst_buffer_new_memdup.argtypes = [ctypes.c_char_p, size]
            gst.gst_buffer_copy_into.argtypes = [pointer, pointer, number, size, size]
            gst.gst_buffer_list_insert.argtypes = [pointer, number, pointer]
            gst.gst_buffer_list_insert.restype = None
            rtp.gst_rtp_base_payload_push_list.argtypes = [pointer] * 2
            ctypes.pythonapi.PyCapsule_GetPointer.restype = pointer
            ctypes.pythonapi.PyCapsule_GetPointer.argtypes = [ctypes.py_object, ctypes.c_char_p]
            cls.set_metadata("Commander AV1 packets", "Codec/Payloader/Network/RTP", "Cuts AV1 into RTP packets", "Commander")
            for template in cls.templates:
                cls.add_pad_template(template)
            Gst.Element.register(None, "commanderav1pay", Gst.Rank.NONE, cls)

    def do_set_caps(self, _caps):
        self.set_options("video", True, "AV1", 90000)
        return self.set_outcaps_structure(None)

    def do_handle_buffer(self, picture):
        """Made without PyGObject: it would keep a hold on the packets, and then the base class cannot fill in their heads."""
        packets, out = av1_packets(picture.extract_dup(0, picture.get_size()), self.get_property("mtu") - 12), self.gst.gst_buffer_list_new_sized(8)
        for packet in packets:
            data = bytes([128, 128 * (packet is packets[-1])]) + bytes(10) + packet
            buffer = self.gst.gst_buffer_new_memdup(data, len(data))
            self.gst.gst_buffer_copy_into(buffer, hash(picture), int(Gst.BufferCopyFlags.TIMESTAMPS), 0, -1)
            self.gst.gst_buffer_list_insert(out, -1, buffer)
        me = ctypes.pythonapi.PyCapsule_GetPointer(self.__gpointer__, None)
        return Gst.FlowReturn(self.rtp.gst_rtp_base_payload_push_list(me, out))


def chips():
    """The converter of each graphics chip with a video driver. The first chip's has the plain name."""
    names = [f.get_name() for f in Gst.Registry.get().get_feature_list(Gst.ElementFactory)]
    found = [name for name in names if re.fullmatch(r"va(renderD\d+)?postproc", name)]
    # GStreamer remembers what it found once, so the chip may be gone, or its driver.
    return {name: device(part) for name in sorted(found, key=lambda name: (len(name), name))
            if (part := Gst.ElementFactory.make(name))}


def device(element):
    return element.get_property("device-path") if element.find_property("device-path") else None


class Map(ctypes.Structure):
    """GstMapInfo"""
    _fields_ = [("memory", ctypes.c_void_p), ("flags", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t),
                ("maxsize", ctypes.c_size_t), ("more", ctypes.c_void_p * 8)]


class Own(Gst.Element):
    """Commander's own encoder as an element for GStreamer. The work is done in rust/src/vp8."""
    templates = (
        Gst.PadTemplate.new("sink", Gst.PadDirection.SINK, Gst.PadPresence.ALWAYS, Gst.Caps.from_string(
            "video/x-raw,format={BGRx,NV12},width=[1,16383],height=[1,16383];"
            "video/x-raw(memory:VAMemory),format=NV12,width=[1,16383],height=[1,16383]")),
        Gst.PadTemplate.new("src", Gst.PadDirection.SRC, Gst.PadPresence.ALWAYS, Gst.Caps.from_string("video/x-vp8,profile=(string)0")))
    bitrate = GObject.Property(type=int, minimum=1, maximum=2_000_000, default=20_000, nick="kbit/s")
    library = gst = None

    def __init__(self):
        super().__init__()
        self.pads_ = [Gst.Pad.new_from_template(template, template.name_template) for template in self.templates]
        for pad in self.pads_:
            self.add_pad(pad)
        self.pads_[0].set_chain_function_full(self.chain)
        self.pads_[0].set_event_function_full(self.incoming)
        self.pads_[1].set_event_function_full(self.outgoing)
        self.encoder = self.info = None
        self.whole = False

    @classmethod
    def register_(cls):
        """Without the library, choosing this encoder says that there is no such element."""
        path = next((path for path in OWN if path.exists()), None)
        if not path or cls.library:
            return
        library, pointer, size = ctypes.CDLL(str(path)), ctypes.c_void_p, ctypes.c_size_t
        library.vp8_new.restype, library.vp8_new.argtypes = pointer, [ctypes.c_uint32] * 3
        library.vp8_free.restype, library.vp8_free.argtypes = None, [pointer]
        library.vp8_encode.restype = ctypes.c_ssize_t
        library.vp8_encode.argtypes = [pointer, pointer, size, size, pointer, size, size, ctypes.c_uint32, ctypes.c_double, pointer, pointer]
        cls.gst = ctypes.CDLL("libgstreamer-1.0.so.0")
        cls.gst.gst_buffer_map.argtypes = [pointer, pointer, ctypes.c_int]
        cls.gst.gst_buffer_unmap.argtypes = [pointer, pointer]
        cls.gst.gst_buffer_unmap.restype = None
        cls.library = library
        cls.set_metadata("Commander VP8 encoder", "Codec/Encoder/Video", "Compresses pictures of desktops", "Commander")
        for template in cls.templates:
            cls.add_pad_template(template)
        Gst.Element.register(None, "commandervp8enc", Gst.Rank.NONE, cls)

    def do_change_state(self, change):
        result = Gst.Element.do_change_state(self, change)
        if change == Gst.StateChange.PAUSED_TO_READY:  # no picture comes any more
            self.free()
        return result

    def free(self):
        encoder, self.encoder = self.encoder, None
        if encoder:
            self.library.vp8_free(encoder)

    def outgoing(self, pad, parent, event):
        if GstVideo.video_event_is_force_key_unit(event):
            self.whole = True
            return True
        return Gst.Pad.event_default(pad, parent, event)

    def incoming(self, pad, parent, event):
        if event.type != Gst.EventType.CAPS:
            return Gst.Pad.event_default(pad, parent, event)
        info = GstVideo.VideoInfo.new_from_caps(event.parse_caps())
        if not self.encoder or (info.width, info.height) != (self.info.width, self.info.height):
            self.free()
            # At most three threads at 1080p, six at 4K: more hardly help. It uses fewer when little changes. Never over half of the processor, which draws the desktop too.
            threads = min((os.cpu_count() or 2) // 2, 2 + info.width * info.height // 2_000_000, 8)
            self.encoder = self.library.vp8_new(info.width, info.height, max(1, threads))
        self.info = info
        caps = Gst.Caps.from_string(f"video/x-vp8,profile=(string)0,width={info.width},height={info.height}")
        return bool(self.encoder) and self.pads_[1].push_event(Gst.Event.new_caps(caps))

    def chain(self, _pad, _parent, picture):
        """Reads the pixels where they are, without a copy."""
        info, meta, data = self.info, GstVideo.buffer_get_video_meta(picture), Map()
        if not self.encoder:
            return Gst.FlowReturn.NOT_NEGOTIATED
        strides, offsets = (meta.stride, meta.offset) if meta else (info.stride, info.offset)
        if min(strides[:2]) < 0 or not self.gst.gst_buffer_map(hash(picture), ctypes.byref(data), 1):
            return self.broken("cannot read the picture")
        try:
            parts = [(None, 0, 0), (None, 0, 0)]
            planes = 2 if info.finfo.format == GstVideo.VideoFormat.NV12 else 1
            for i in range(planes):
                end = offsets[1] if planes == 2 and i == 0 else data.size
                parts[i] = (data.data + offsets[i], max(0, end - offsets[i]), strides[i])
            whole, out = ctypes.c_int32(self.whole), ctypes.c_void_p()
            self.whole = False
            size = self.library.vp8_encode(self.encoder, *parts[0], *parts[1], self.bitrate, time.monotonic(), ctypes.byref(whole),
                                           ctypes.byref(out))
        finally:
            self.gst.gst_buffer_unmap(hash(picture), ctypes.byref(data))
        if size < 0:
            return self.broken("the encoder failed")
        result = Gst.Buffer.new_wrapped(ctypes.string_at(out, size))
        result.pts, result.dts, result.duration = picture.pts, picture.pts, picture.duration
        if not whole.value:
            result.set_flags(Gst.BufferFlags.DELTA_UNIT)
        return self.pads_[1].push(result)

    def broken(self, text):
        self.post_message(Gst.Message.new_error(self, GLib.Error(text), None))
        return Gst.FlowReturn.ERROR


def choices(encoder):
    """The encoders that a file names. The elements of a second graphics chip have its name in theirs: those too."""
    named = encoder if isinstance(encoder, list) else [encoder]
    others = [chip.removesuffix("postproc") for chip in chips() if chip != "vapostproc"]
    return named + [other + one[2:] for other in others for one in named if re.match("va(?!renderD)", str(one))]


class Encoder:
    """What one of the files says. The help page explains them."""

    def __init__(self, path, text):
        self.text, self.own, self.error = text, path.parent != SHIPPED, None
        self.chip = None  # the converter of the chip that it runs on
        self.hardware = False
        self.about = {"name": path.stem, "format": "NV12", "graphics_memory": False, "bitrate": "bitrate", "unit": 1000,
                      "buffer": None, "max_mbps": 100}
        # And "plain_format", if another one is better from normal memory. "graphics_memory" can also be "if there": then
        # the encoder reads pictures that are there anyway without one more copy, but does not need the chip.
        try:
            self.about.update(json.loads(text))
            if self.about.get("codec") not in CODECS:
                raise ValueError(f'"codec" must be one of {", ".join(CODECS)}')
            for self.about["encoder"] in choices(self.about.get("encoder")):  # the first that works
                try:
                    self.test()
                    break
                except Exception as error:
                    failure = error
            else:
                raise failure
        except Exception as error:  # anything can be in a file that somebody wrote by hand
            self.error = getattr(error, "message", None) or f"{type(error).__name__}: {error}"

    def line(self, chip):
        """From a picture to a compressed one. In graphics memory, the picture never leaves the chip if the encoder can read it
        there. From normal memory, the processor converts faster than the chip, as the picture would have to go there.
        `chip`: the converter of the chip that has the picture."""
        convert = f"{chip} name=convert" if chip else "videoconvertscale n-threads=2"
        return f"{convert} ! capsfilter name=size ! {self.about['encoder']}"

    def packets(self):
        return f"{CODECS[self.about['codec']][0]} name=pay pt=96"

    def size(self, chip, width, height):
        there = chip and self.about["graphics_memory"] and self.chip in (None, chip)  # one chip cannot read another's
        memory = "(memory:VAMemory)" if there else ""
        kind = self.about["format"] if chip else self.about.get("plain_format", self.about["format"])
        return Gst.Caps.from_string(f"video/x-raw{memory},format={kind},width={width},height={height}")

    def limit(self, element, kbps):
        bits, unit = int(min(kbps, self.about["max_mbps"] * 1000) * 1000), self.about["unit"]
        if self.about["buffer"]:  # no picture much bigger than the others: it would take long
            element.set_property(self.about["buffer"], bits // 8 // unit)
        element.set_property(self.about["bitrate"], bits // unit)

    def test(self):
        """Really compress something: that the plugin is there says nothing about the chip or its driver."""
        element = Gst.parse_bin_from_description(self.about["encoder"], False).get_by_name("encoder")
        where = element and device(element)
        self.hardware = bool(element) and is_hardware(element.get_factory())
        self.chip = next((name for name, chip in chips().items() if where and chip == where), None)
        test = Gst.parse_launch(f"videotestsrc num-buffers=3 ! {self.line(self.chip)} ! {self.packets()} !"
                                " fakesink name=out sync=false")
        element = test.get_by_name("encoder")
        if not element:
            raise ValueError('"encoder" needs an element with name=encoder')
        test.get_by_name("size").set_property("caps", self.size(self.chip, 640, 480))
        self.limit(element, 5000)
        test.set_state(Gst.State.PLAYING)
        end = test.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        packet = test.get_by_name("out").get_property("last-sample")
        test.set_state(Gst.State.NULL)
        if end and end.type == Gst.MessageType.ERROR:
            raise end.parse_error()[0]
        if not end or not packet:
            raise ValueError("no picture came out of it")


def is_hardware(factory):
    return "Hardware" in factory.get_metadata("klass")


def optional():
    """The files that the user can add with one click. An element is only there if its driver is too."""
    for path in sorted(OPTIONAL.glob("*.json")):
        about = json.loads(path.read_text(encoding="utf-8"))
        factory = next(filter(None, (Gst.ElementFactory.find(one.split()[0]) for one in choices(about["encoder"]))), None)
        yield {"id": path.name, "name": about["name"], "needs": about["needs"], "there": bool(factory),
               "hardware": bool(factory) and is_hardware(factory)}


def add(name, folder):
    """One that is there already stays, as the user may have changed it."""
    try:
        if name in [path.name for path in OPTIONAL.glob("*.json")] and not (folder / name).exists():
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(OPTIONAL / name, folder / name)
    except OSError as error:
        tell(problem=str(error))


def load(folders):
    """Of two files with the same name, the user's counts. Only new and changed ones are tested, as this also runs while
    a screen is shared."""
    Own.register_()
    AV1.register_()
    files = {path.name: path for folder in folders for path in sorted(folder.glob("*.json"))}
    for name, path in files.items():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            text = ""
        if name not in encoders or encoders[name].text != text:
            encoders[name] = Encoder(path, text)
    for name in encoders.keys() - files.keys():
        del encoders[name]
    tell(encoders=[{"id": name, "name": str(encoders[name].about["name"]), "codec": encoders[name].about.get("codec"),
                    "chip": encoders[name].about["graphics_memory"] is True, "own": encoders[name].own,
                    "experimental": bool(encoders[name].about.get("experimental")), "hardware": encoders[name].hardware,
                    "error": encoders[name].error} for name in files], optional=list(optional()))


def chip_formats(chip):
    """The pictures in graphics memory that the chip can convert. "X" and "A" only differ in a byte it ignores, but it
    lists one and desktops send the other."""
    formats = []
    for template in Gst.ElementFactory.find(chip).get_static_pad_templates():
        caps = template.get_caps()
        for i in range(caps.get_size() if template.direction == Gst.PadDirection.SINK else 0):
            if caps.get_features(i).contains("memory:DMABuf"):
                formats += re.findall(r"[AX]([RB]24:0x\w+)", caps.get_structure(i).to_string())
    return [kind + name for name in dict.fromkeys(formats) for kind in "XA"]


def convertible(chip, sample):
    """Whether the chip really can read this picture. Another one may have drawn it."""
    test = Gst.parse_launch(f"appsrc name=in format=time ! {chip} ! video/x-raw,format=NV12 ! fakesink sync=false")
    share_chip(test, chip)
    test.get_by_name("in").set_property("caps", sample.get_caps())
    test.set_state(Gst.State.PLAYING)
    test.get_by_name("in").emit("push-buffer", sample.get_buffer().copy())
    test.get_by_name("in").emit("end-of-stream")
    end = test.get_bus().timed_pop_filtered(2 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    test.set_state(Gst.State.NULL)
    return bool(end) and end.type == Gst.MessageType.EOS


def at_once(packet):
    """An RTP packet with the extension 2 added to those it has: a playout delay of 0 to 0."""
    start = 12 + 4 * (packet[0] & 15)
    words = int.from_bytes(packet[start + 2:start + 4], "big")
    end = start + 4 + 4 * words
    return packet[:start + 2] + (words + 1).to_bytes(2, "big") + packet[start + 4:end] + b"\x22\0\0\0" + packet[end:]


class Media:
    """One shared screen. It hands every new picture to the encoders that work for its guests."""

    def __init__(self, number, monitor=None, held=False):
        """`monitor`: make this one, see portal.Monitor. `held`: only that, as the browser films it."""
        self.number, self.peers, self.pipeline = number, set(), None
        self.monitor, self.held = monitor, held
        self.feeds = {}  # see Peer.wish -> Feed
        self.sample = self.size = self.chip = None
        self.portal = self.choose()

    def choose(self):
        return Monitor(self.chosen, film=not self.held, **self.monitor) if self.monitor else Portal(self.chosen)

    def chosen(self, source, error):
        if error:
            tell(media=self.number, ended=error)
            return self.stop()
        if self.monitor:
            tell(media=self.number, monitor=self.portal.name, token=self.portal.token)
        if self.held:
            return
        self.source = source
        # Through the chip only if it compresses too: reading a picture back from there can take long. Several chips:
        # first the one that compresses. Normal memory always works.
        working = [encoder.chip for encoder in encoders.values() if encoder.chip and not encoder.error]
        self.ways = [*dict.fromkeys([*working, *chips()] if working else ()), None]
        self.film()

    def film(self):
        self.chip = self.ways[0]
        formats = self.chip and ",".join(chip_formats(self.chip))
        caps = f"video/x-raw(memory:DMABuf),format=DMA_DRM,drm-format={{{formats}}}" if self.chip else PLAIN
        self.pipeline = Gst.parse_launch(self.source + f' ! capsfilter caps="{caps}" ! appsink name=out'
                                         " emit-signals=true sync=false max-buffers=1 drop=true")
        self.pipeline.get_by_name("out").connect("new-sample", self.picture)
        watch(self.pipeline, self.failed)
        self.pipeline.set_state(Gst.State.PLAYING)

    def failed(self, text):
        if self.sample or not self.ways[1:]:
            return self.chosen(None, text)
        if self.pipeline:  # this desktop keeps its pictures in another form, or on another chip
            end(self.pipeline)
            self.ways.pop(0)
            self.film()

    def resize(self, size):
        """KDE sends no more pictures once their size has changed, so film again from the start."""
        try:
            self.portal.resize(**size)
        except Exception as error:  # the size may have changed all the same
            print(f"Could not change the monitor: {error}", file=sys.stderr)
        if self.pipeline:
            end(self.pipeline)
            self.film()

    def picture(self, sink):
        sample = sink.emit("pull-sample")
        caps = sample.get_caps().get_structure(0)
        if self.chip:  # see chip_formats
            named = re.sub("X([RB]24:)", r"A\1", sample.get_caps().to_string())
            sample = Gst.Sample.new(sample.get_buffer(), Gst.Caps.from_string(named), None, None)
            if not self.sample and not convertible(self.chip, sample):
                GLib.idle_add(lambda pipeline=self.pipeline: pipeline is self.pipeline and self.failed("unreadable") and False)
                return Gst.FlowReturn.EOS
        self.sample = sample
        size = caps.get_value("width"), caps.get_value("height")
        if size != self.size:
            self.size = size
            tell(media=self.number, width=size[0], height=size[1])
            for peer in tuple(self.peers):
                GLib.idle_add(peer.find)
        for feed in tuple(self.feeds.values()):
            feed.show(sample)
        return Gst.FlowReturn.OK

    def stop(self):
        medias.pop(self.number, None)
        for peer in tuple(self.peers):
            peer.close()
        if self.pipeline:
            end(self.pipeline)
            self.pipeline = None
        if self.portal:
            self.portal.close()


class Feed:
    """One encoder. Guests that want the same size and rate share it, as a chip only manages so many pictures a second."""

    def __init__(self, media, kind, wish):
        self.media, self.kind, self.peers = media, kind, set()
        self.fresh = self.due = self.last = 0  # points in time
        self.backlog = self.drained = 0  # bytes that wait to be sent, and when that was counted
        self.bitrate, self.encoded = 20_000_000, 0  # bit/s now, and what the encoder aims for in kbit/s
        self.lock, self.turn = threading.Lock(), False
        self.pipeline = Gst.parse_launch("appsrc name=frames is-live=true format=time max-buffers=1 leaky-type=downstream ! "
                                         + kind.line(media.chip) + " ! appsink name=out emit-signals=true sync=false")
        self.encoder, self.frames = self.pipeline.get_by_name("encoder"), self.pipeline.get_by_name("frames")
        self.pipeline.get_by_name("out").connect("new-sample", self.compressed)
        watch(self.pipeline, self.failed)
        share_chip(self.pipeline, media.chip)
        convert = self.pipeline.get_by_name("convert")
        if convert:
            convert.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, self.enter)
            convert.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, self.leave)
        self.change(wish)
        self.compress()
        self.pipeline.set_state(Gst.State.PLAYING)
        self.timer = GLib.timeout_add(50, self.refine)

    def change(self, wish):
        self.wish = wish
        _, width, height, self.fps, _ = wish
        self.media.feeds[wish] = self
        if width:
            self.pipeline.get_by_name("size").set_property("caps", self.kind.size(self.media.chip, width, height))

    def failed(self, text):
        for peer in tuple(self.peers):
            peer.failed(text)

    def show(self, sample, again=False):
        now = time.monotonic()
        with self.lock:
            if not self.pipeline:
                return
            if not again:
                self.fresh = now
                self.due = max(self.due, now - 1 / self.fps)
            # Fewer pictures rather than late ones, if they come out bigger than the network takes.
            # A big one now and then may go out faster than the average, as long as nothing queues up on the way.
            watching = [peer.queue for peer in tuple(self.peers) if peer.active]
            speed = self.bitrate / 8 * (1 if max(watching, default=0) > 8 else 4)
            self.backlog = max(0, self.backlog - (now - self.drained) * speed)
            self.drained = now
            if not watching or self.backlog > .04 * speed or (not again and now < self.due - .25 / self.fps):
                return  # a little early is on time: pictures do not come at even intervals
            self.due += .99 / self.fps
            self.last = now
            if sample.get_caps() != self.frames.get_property("caps"):
                self.frames.set_property("caps", sample.get_caps())
            picture = sample.get_buffer()  # the copy shares the pixels, and gets a time of its own
            picture = picture.copy_region(Gst.BufferCopyFlags.META | Gst.BufferCopyFlags.MEMORY, 0, picture.get_size())
            picture.pts = self.time()
            self.frames.emit("push-buffer", picture)

    def time(self):
        return self.pipeline.get_clock().get_time() - self.pipeline.get_base_time()

    # Intel's driver crashes if two encoders convert the same picture at the same moment, so they take turns.
    def enter(self, *_):
        self.turn = turn.acquire(timeout=.1)
        return Gst.PadProbeReturn.OK

    def leave(self, *_):
        if self.turn:
            self.turn = False
            turn.release()
        return Gst.PadProbeReturn.OK

    def compressed(self, sink):
        sample = sink.emit("pull-sample")
        picture = sample.get_buffer()
        with self.lock:
            if not self.pipeline:
                return Gst.FlowReturn.EOS
            self.backlog += picture.get_size()
            # Some encoders, such as NVIDIA's, count from 1000 hours on. The segment says so.
            age = self.time() - sample.get_segment().to_running_time(Gst.Format.TIME, picture.pts)
        whole = not picture.has_flags(Gst.BufferFlags.DELTA_UNIT)
        for peer in tuple(self.peers):
            peer.take(sample, picture, age, whole)
        return Gst.FlowReturn.OK

    def whole(self):
        """Somebody needs a whole picture. On a still screen no new one would come, so send the last one again."""
        if self.pipeline and self.media.sample:
            self.encoder.send_event(GstVideo.video_event_new_upstream_force_key_unit(Gst.CLOCK_TIME_NONE, True, 0))
            self.show(self.media.sample, True)

    def refine(self):
        """A still screen brings no new pictures. A few more of the last one make it sharp."""
        now = time.monotonic()
        if self.media.sample and now - self.last > max(.045, 1 / self.fps) and (now - self.fresh < .6 or now - self.last > 1):
            self.show(self.media.sample, True)
        return True

    def pace(self):
        """As fast as the slowest of its guests takes it. Much slower ones get an encoder of their own, see Peer.find."""
        self.bitrate = min((peer.bitrate() for peer in tuple(self.peers) if peer.active), default=self.bitrate / 1000) * 1000
        if not .6 < self.bitrate / 1000 / self.encoded < 1.5:
            self.compress()

    def compress(self):
        """Encoders may make a big, whole picture whenever its bitrate changes, so this must stay rare."""
        kbps = int(self.bitrate // 1000)
        if kbps != self.encoded:
            self.encoded = kbps
            self.kind.limit(self.encoder, kbps)

    def drop(self, peer):
        self.peers.discard(peer)
        if self.peers:
            return self.pace()
        if self.media.feeds.get(self.wish) is self:
            del self.media.feeds[self.wish]
        GLib.source_remove(self.timer)
        with self.lock:
            pipeline, self.pipeline = self.pipeline, None
        end(pipeline)
        self.leave()  # if it stopped halfway


class Peer:
    """The connection to one guest."""

    def __init__(self, number, media, sound, encoder):
        self.number, self.media, self.kind = number, media, encoder
        self.fps, self.active, self.limit, self.shrink = 60, True, 100000, 1  # see tune()
        self.rate = 20000  # kbit/s, what the network seems to carry
        self.queue = 0  # ms that packets seem to wait on the way
        self.changed = self.clear = 0  # points in time
        self.rising, self.marking = True, False
        self.alone = False  # its network is much slower than those of the others
        self.live = self.started = False  # connected, and got a whole picture
        self.feed, self.channels, self.closed = None, {}, False
        self.pipeline = Gst.Pipeline.new(None)
        self.pipeline.connect("deep-element-added", no_router)
        self.web = Gst.ElementFactory.make("webrtcbin")
        self.web.set_property("bundle-policy", GstWebRTC.WebRTCBundlePolicy.MAX_BUNDLE)
        self.pipeline.add(self.web)
        watch(self.pipeline, self.failed, self.web)
        peers[number] = self  # from here on, failed() can clean up
        codec = encoder.about["codec"]
        self.add("appsrc name=pictures is-live=true format=time ! " + encoder.packets(),
                 "application/x-rtp,media=video,clock-rate=90000,payload=96,rtcp-fb-nack=true,rtcp-fb-nack-pli=true,"
                 f"rtcp-fb-transport-cc=true,extmap-1=(string){TWCC},extmap-2=(string){PLAYOUT},"
                 f"encoding-name={codec}{CODECS[codec][1]}", "video")
        if sound:
            self.add("pulsesrc device=@DEFAULT_MONITOR@ buffer-time=40000 latency-time=10000 ! audioconvert ! audioresample !"
                     " audio/x-raw,rate=48000,channels=2 ! opusenc bitrate=128000 frame-size=10 ! rtpopuspay pt=97",
                     "application/x-rtp,media=audio,encoding-name=OPUS,clock-rate=48000,payload=97,"
                     "encoding-params=(string)2", "sound")
        self.pictures = self.pipeline.get_by_name("pictures")
        self.pictures.get_static_pad("src").add_probe(Gst.PadProbeType.EVENT_UPSTREAM, self.asked)
        self.web.connect("notify::connection-state", self.state)
        self.web.connect("notify::ice-gathering-state", self.gathered)
        self.pipeline.set_state(Gst.State.READY)
        for label, options in (("input", "o"), ("moves", "o,ordered=(boolean)false,max-retransmits=(int)0")):
            channel = self.web.emit("create-data-channel", label, Gst.Structure.from_string(options)[0])
            channel.connect("on-open", lambda _c, label=label: tell(peer=number, channel=label, open=True))
            channel.connect("on-close", lambda _c, label=label: tell(peer=number, channel=label, open=False))
            channel.connect("on-message-string", lambda _c, data, label=label: tell(peer=number, channel=label, data=data))
            self.channels[label] = channel
        self.pipeline.set_state(Gst.State.PLAYING)
        media.peers.add(self)
        self.find()  # the encoder starts now, so that it is ready when the guest is
        self.web.emit("create-offer", None, Gst.Promise.new_with_change_func(self.offered))

    def add(self, line, caps, stream):
        part = Gst.parse_bin_from_description(line, True)
        self.pipeline.add(part)
        pad = self.web.request_pad_simple("sink_%u")
        way = pad.get_property("transceiver")
        way.set_property("direction", GstWebRTC.WebRTCRTPTransceiverDirection.SENDONLY)
        way.set_property("codec-preferences", Gst.Caps.from_string(caps))
        way.get_property("sender").set_priority(GstWebRTC.WebRTCPriorityType.HIGH)  # marks the packets, so Wi-Fi sends them first
        way.set_property("do-nack", stream == "video")  # late sound is of no use
        pad.set_property("msid", stream)  # streams of their own: together, the guest would delay video to lip-sync it
        part.get_static_pad("src").link(pad)

    def failed(self, text):
        tell(peer=self.number, state="failed", **({"error": text} if text else {}))
        self.close()

    # ---- connecting ----

    def offered(self, promise):
        reply = promise.get_reply()  # keeps the offer in memory
        offer = reply.get_value("offer")
        self.web.emit("set-local-description", offer, Gst.Promise.new())

    def gathered(self, *_):
        if self.web.get_property("ice-gathering-state") == GstWebRTC.WebRTCICEGatheringState.COMPLETE:
            tell(peer=self.number, sdp=self.web.get_property("local-description").sdp.as_text())

    def answer(self, text):
        _, sdp = GstSdp.SDPMessage.new_from_text(text)
        self.web.emit("set-remote-description",
                      GstWebRTC.WebRTCSessionDescription.new(GstWebRTC.WebRTCSDPType.ANSWER, sdp), Gst.Promise.new())

    def state(self, *_):
        state = self.web.get_property("connection-state").value_nick
        tell(peer=self.number, state=state)
        if state == "connected":
            self.marks = 60
            self.pipeline.get_by_name("pay").get_static_pad("src").add_probe(
                Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST, self.mark)
            session = self.session = self.web.get_by_name("rtpbin").emit("get-session", 0)
            session.connect("notify::twcc-stats", self.measure)
            self.live = True
            GLib.idle_add(self.begin)

    # ---- pictures ----

    def wish(self):
        """What its encoder has to make. Guests with the same wish share one."""
        width, height = (max(64, round(n / self.shrink / 2) * 2) for n in self.media.size) if self.media.size else (0, 0)
        return self.kind, width, height, self.fps, self.alone and self.number

    def find(self):
        """Get the encoder for its wish."""
        wish, old = self.wish(), self.feed
        if self.closed or (old and old.wish == wish):
            return
        if old and old.peers == {self} and wish not in self.media.feeds:  # nobody else would notice
            del self.media.feeds[old.wish]
            old.change(wish)
        else:
            self.feed = self.media.feeds.get(wish) or Feed(self.media, self.kind, wish)
            self.feed.peers.add(self)
            if old:
                old.drop(self)
        self.begin()

    def begin(self):
        """Its next picture has to be a whole one, as the others only say what changed."""
        self.started = False
        if not self.closed:
            self.feed.pace()
            self.feed.whole()

    def take(self, sample, picture, age, whole):
        if not self.live or not self.active or not (self.started or whole):
            return
        self.started = True
        if sample.get_caps() != self.pictures.get_property("caps"):
            self.pictures.set_property("caps", sample.get_caps())
        picture = picture.copy_region(Gst.BufferCopyFlags.FLAGS | Gst.BufferCopyFlags.META | Gst.BufferCopyFlags.MEMORY, 0,
                                      picture.get_size())
        # Every connection has a clock of its own, which may be the sound's.
        picture.pts = max(0, self.pipeline.get_clock().get_time() - self.pipeline.get_base_time() - age)
        self.pictures.emit("push-buffer", picture)

    def asked(self, _pad, info):
        """The guest lost something that it cannot do without."""
        if GstVideo.video_event_is_force_key_unit(info.get_event()):
            GLib.idle_add(lambda: None if self.closed else self.feed.whole())
        return Gst.PadProbeReturn.OK

    def mark(self, pad, info):
        """Tell the guest to show each picture as it comes instead of smoothing: a playout delay of 0 to 0. It remembers
        that, so the first few pictures are enough. The list is not ours to change, so a changed one goes instead."""
        if self.marking:  # that one
            return Gst.PadProbeReturn.OK
        new = Gst.BufferList.new()
        if info.type & Gst.PadProbeType.BUFFER:
            old = [info.get_buffer()]
        else:
            old = [info.get_buffer_list().get(i) for i in range(info.get_buffer_list().length())]
        first = old[0]
        packet = Gst.Buffer.new_wrapped(at_once(first.extract_dup(0, first.get_size())))
        packet.pts, packet.dts = first.pts, first.dts
        packet.set_flags(first.get_flags())
        for part in (packet, *old[1:]):
            new.insert(-1, part)
        self.marking = True
        pad.push_list(new)
        self.marking = False
        self.marks -= 1
        if not self.marks:
            pad.remove_probe(info.id)
        return Gst.PadProbeReturn.DROP

    # ---- how much, how fast ----

    def tune(self, fps, kbps, scale, active):
        back = active and not self.active
        self.fps, self.limit, self.active, self.shrink = fps, kbps, active, scale
        if self.closed:
            return
        self.find()
        self.separate()
        self.feed.pace()
        self.feed.compress()
        if back:
            self.begin()

    def separate(self):
        """A guest with a much slower network would slow down the others that share its encoder."""
        best = max((peer.bitrate() for peer in self.media.peers if peer.active and peer is not self), default=0)
        alone = self.bitrate() < (.8 if self.alone else .5) * best
        if alone != self.alone:
            self.alone = alone
            self.find()

    def bitrate(self):
        return min(self.rate, self.limit, self.kind.about["max_mbps"] * 1000)

    def measure(self, session, _):
        """The guest reports when packets arrived. Growing delay or loss means that the network is full."""
        stats = session.get_property("twcc-stats")
        lost, now = stats.get_value("packet-loss-pct"), time.monotonic()
        self.queue = max(0, .95 * self.queue + stats.get_value("avg-delta-of-delta") * stats.get_value("packets-recv") / 1e6)
        since, before = now - self.changed, self.rate
        if self.queue < 25:
            self.clear = now
        if (now - self.clear > .1 or lost > 10) and since > .2:
            # What arrives now is all that fits. Not much less at once: after a pause, little arrives in any case.
            self.rate = max(300, .85 * stats.get_value("bitrate-recv") / 1000, .7 * self.rate)
        elif self.queue < 8 and lost < 2 and since > (.1 if self.rising else 1):
            if self.rate < self.limit and stats.get_value("bitrate-sent") / 1000 > .6 * self.rate:
                self.rate = min(self.limit, 1.05 * self.rate)
        if self.rate != before:
            self.changed, self.rising = now, self.rate > before
            self.feed.pace()  # until the encoder follows, fewer pictures get through
        GLib.idle_add(self.separate)

    def close(self):
        self.media.peers.discard(self)
        if peers.pop(self.number, None):
            self.closed = True
            if self.feed:
                self.feed.drop(self)
            for channel in self.channels.values():
                channel.emit("close")  # this is how the guest learns it, so give it time to arrive
            GLib.timeout_add(GOODBYE, lambda: end(self.pipeline))


GOODBYE = 200  # ms
encoders, medias, peers, shared = {}, {}, {}, {}
sharing = threading.Lock()  # for `shared`: each screen's first picture comes on a thread of its own


def watch(pipeline, failed, web=None):
    bus = pipeline.get_bus()
    bus.add_signal_watch()

    def error(_bus, message):
        gone = web and message.src.has_as_ancestor(web)  # nobody at the other end, so not the encoder's fault
        failed(None if gone else message.parse_error()[0].message)
    bus.connect("message::error", error)


def no_router(_pipeline, _part, element):
    """The network library asks the router to open a port, and connecting waits 0.2 s for that. The local network needs
    none. Its "agent" is taken from here, as the property "ice-agent" of webrtcbin frees it too early."""
    if element.get_factory() and element.get_factory().get_name() == "nicesrc":
        element.get_property("agent").set_property("upnp", False)


def share_chip(pipeline, chip):
    """All guests get the same picture, and GStreamer remembers with it where the chip has it. That is only true for one
    connection to the chip, so there must be only one: another one would use memory that is not its own."""
    if not chip:
        return
    with sharing:
        if chip not in shared:
            shared[chip] = Gst.Pipeline.new(None)
            shared[chip].add(Gst.ElementFactory.make(chip))
            shared[chip].set_state(Gst.State.READY)
        for context in shared[chip].get_contexts():
            pipeline.set_context(context)


def end(pipeline):
    pipeline.get_bus().remove_signal_watch()
    pipeline.set_state(Gst.State.NULL)


def handle(message):
    media, peer = medias.get(message.get("media")), peers.get(message.get("peer"))
    match message["do"]:
        case "share":
            try:
                medias[message["media"]] = Media(message["media"], message.get("monitor"), message.get("held"))
            except Exception as error:  # the page waits for an answer, whatever it is
                tell(media=message["media"], ended=str(error))
        case "size" if media:
            media.resize(message["size"])
        case "stop" if media:
            media.stop()
        case "offer" if media:
            number = message["peer"]
            try:
                Peer(number, media, message["sound"], encoders[message["encoder"]])
            except Exception as error:
                if number in peers:
                    peers[number].failed(str(error))
                else:
                    tell(peer=number, state="failed", error=str(error))
        case "answer" if peer:
            peer.answer(message["sdp"])
        case "tune" if peer:
            peer.tune(message["fps"], message["kbps"], message["scale"], message["active"])
        case "send" if peer:
            peer.channels[message["channel"]].emit("send-string", message["data"])
        case "close" if peer:
            peer.close()


def read(lines, folders, loop):
    load(folders)
    for line in lines:
        message = json.loads(line)
        if message["do"] in ("list", "add"):
            if message["do"] == "add":
                add(message["name"], folders[-1])
            load(folders)
        elif message["do"] == "places":
            tell(places=places())
        else:
            GLib.idle_add(lambda message=message: handle(message) and False)
    GLib.idle_add(lambda: [media.stop() for media in tuple(medias.values())] and False)
    GLib.timeout_add(2 * GOODBYE, loop.quit)


def main():

    if not Gst.ElementFactory.find("webrtcbin") or not Gst.ElementFactory.find("nicesrc"):
        tell(encoders=[])
        return monitors_only(sys.stdin)
    loop = GLib.MainLoop()
    threading.Thread(target=read, args=(sys.stdin, [SHIPPED, *map(Path, sys.argv[1:])], loop), daemon=True).start()
    loop.run()


if __name__ == "__main__":
    main()
