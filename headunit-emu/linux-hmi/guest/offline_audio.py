"""Offline tuner status and PCM WAV playback through the US v14 HMI service bus."""
import ctypes as C
import os
import random
import signal
import subprocess
import threading
import time
import wave
from collections import deque
from contextlib import contextmanager


class StationStatus(C.Structure):
    _fields_ = [("state", C.c_int), ("percent", C.c_uint8)]


class OfflineRadio:
    def __init__(self, service, listeners):
        self.service = service
        self.events = deque()
        self.pending = {}
        self.frequency = None
        for band, start, cancel in (("FM", 0x638, 0x698), ("AM", 0x578, 0x5d8)):
            listeners.listen(service, start, lambda source, key=band: self.events.append((key, True)))
            listeners.listen(service, cancel, lambda source, key=band: self.events.append((key, False)))

    def publish(self, band, state):
        offset = 0x1118 if band == "FM" else 0x10e8
        symbol = "20_" + band + "StationListStatusclERKNS0_18_StationListStatusE"
        self.service.operation(offset, symbol, StationStatus(state, 0))

    def tune(self, forward):
        # The US FM dial uses 200 kHz spacing. Frequency is published in kHz.
        first, last, step = 87900, 107900, 200
        if self.frequency is None:
            self.frequency = first if forward else last
        else:
            stations = last - first + step
            self.frequency = first + (self.frequency - first + (step if forward else -step)) % stations
        self.service.operation(0xf80, "12_FMFrequencyclERKjRKh", C.c_uint32(self.frequency), C.c_uint8(0))

    def dispatch(self):
        now = time.monotonic()
        while self.events:
            band, start = self.events.popleft()
            if start:
                # Director subscribes to the terminal result after opening its scan dialog.
                self.publish(band, 2)
                self.pending[band] = now + 0.8
            else:
                self.pending.pop(band, None)
                self.publish(band, 1)
        for band, deadline in list(self.pending.items()):
            if now >= deadline:
                del self.pending[band]
                self.publish(band, 4)  # The VM has no RF receiver.


# libstdc++ string and vector storage in the pinned x86-64 SolidMV interface.
String = C.c_uint64 * 4


class Device(C.Structure):
    _fields_ = [("status", C.c_int), ("device_id", String), ("name", String)]


class Selection(C.Structure):
    _fields_ = [("playmode", C.c_int), ("path", C.c_void_p * 3)]


class Category(C.Structure):
    _fields_ = [("kind", C.c_int), ("index", C.c_int), ("name", String), ("count", C.c_uint32)]


class ListItem(C.Structure):
    _fields_ = [("index", C.c_uint32), ("name", String)]


class ListRequest(C.Structure):
    _fields_ = [("conditions", C.c_void_p * 3), ("kind", C.c_int), ("start", C.c_uint32),
                ("count", C.c_uint32), ("list_type", C.c_int)]


def items_vector(items):
    begin = C.addressof(items)
    end = begin + C.sizeof(items)
    return (C.c_void_p * 3)(begin, end, end)


class FileInfo(C.Structure):
    _fields_ = [(name + "_valid", C.c_bool) for name in ("folder", "file", "track", "artist", "album")]
    _fields_ += [(name, String) for name in ("folder", "file", "track", "artist", "album")]
    _fields_ += [(name, C.c_uint32) for name in ("kind", "number", "title", "chapter")]
    _fields_ += [("root", C.c_bool), ("total", C.c_uint32), ("folder_number", C.c_uint32)]


class PlayTime(C.Structure):
    _fields_ = [("valid", C.c_bool), ("hours", C.c_uint16), ("minutes", C.c_uint8), ("seconds", C.c_uint8),
                ("total_hours", C.c_uint16), ("total_minutes", C.c_uint8), ("total_seconds", C.c_uint8)]


def mounted_media():
    # A newly attached disk can reuse both the device name and the mountpoint.
    with open("/proc/self/mountinfo") as mounts:
        return tuple(sorted((fields[0], fields[4].replace("\\040", " "))
                            for fields in map(str.split, mounts) if fields[4].startswith("/media/usb-")))


def index_wav(mounts):
    tracks = []
    for device, root in mounts:
        for directory, _, files in os.walk(root):
            for name in files:
                path = os.path.join(directory, name)
                if not name.lower().endswith(".wav") or os.path.islink(path) or not os.path.isfile(path):
                    continue
                try:
                    with wave.open(path, "rb") as wav:
                        seconds = wav.getnframes() / wav.getframerate()
                        if wav.getcomptype() == "NONE" and seconds > 0:
                            tracks.append((path, seconds))
                except (EOFError, OSError, ValueError, ZeroDivisionError, wave.Error):
                    continue
    return sorted(tracks)


class UsbMedia:
    def __init__(self, service, listeners, std, bind, string_symbol):
        self.service = service
        self.construct = bind(std, string_symbol + "C1Ev", None, C.c_void_p)
        self.assign = bind(std, string_symbol + "6assignEPKc", C.c_void_p, C.c_void_p, C.c_char_p)
        self.destroy = bind(std, string_symbol + "D1Ev", None, C.c_void_p)
        self.free_vector = bind(std, "_ZdlPv", None, C.c_void_p)
        self.events = deque()
        for offset, action in ((0x2d8, "play"), (0x308, "pause"), (0x398, "next"), (0x3c8, "previous")):
            listeners.listen(service, offset, lambda source, key=action: self.events.append((key, ())))
        self.listen_request(listeners, bind, 0x518, "16_RequestListData7GetinfoERNS0_16_ListRequestInfoE", "browse")
        self.listen_request(listeners, bind, 0x548, "11_DirectPlay15Getrequest_infoERNS0_20_SelectionConditionsE",
                            "select")
        for offset, operation, mode in ((0x4b8, "14_SetRepeatMode", "Repeat"), (0x4e8, "14_SetRandomMode", "Random")):
            symbol = operation + "7GetmodeERNS0_10" + mode + "ModeE"
            self.listen_setting(listeners, bind, offset, symbol, mode)
        self.worker = self.mounts = self.process = None
        self.generation = 0
        self.scan_needed = False
        self.results = deque()
        self.tracks = []
        self.order = []
        self.repeat = self.shuffle = 0
        self.index = 0
        self.elapsed = self.next_mount_check = 0
        self.started = self.last_time = None

    def listen_setting(self, listeners, bind, offset, symbol, name):
        get = bind(self.service.lib, self.service.name + symbol, C.c_bool, C.c_void_p, C.c_void_p)
        operation = C.byref(self.service.storage, offset)

        def receive(source):
            mode = C.c_int()
            if get(operation, C.byref(mode)):
                self.events.append((name, (mode.value,)))

        listeners.listen(self.service, offset, receive)

    def listen_request(self, listeners, bind, offset, symbol, action):
        get = bind(self.service.lib, self.service.name + symbol, C.c_bool, C.c_void_p, C.c_void_p)
        operation = C.byref(self.service.storage, offset)

        def receive(source):
            # Both request types begin with a vector of pairs of 32-bit integers.
            record = ListRequest()
            try:
                if not get(operation, C.byref(record)):
                    return
                if action == "browse":
                    self.events.append((action, (record.kind, record.start, record.count, record.list_type)))
                else:
                    begin, end, _ = record.conditions
                    if begin and end and end - begin >= 8:
                        kind, index = (C.c_int32 * 2).from_address(end - 8)
                        self.events.append((action, (kind, index)))
            finally:
                # Getinfo copies its vector into caller-owned libstdc++ storage.
                self.free_vector(record.conditions[0])

        listeners.listen(self.service, offset, receive)

    @contextmanager
    def text_fields(self, fields):
        initialized = []
        try:
            for field, text in fields:
                self.construct(field)
                initialized.append(field)
                self.assign(field, text.encode("utf-8", errors="replace"))
            yield
        finally:
            for field in reversed(initialized):
                self.destroy(field)

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.terminate()
                self.process.send_signal(signal.SIGCONT)  # A paused aplay must run to handle TERM.
            except ProcessLookupError:
                pass
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = self.started = self.last_time = None
        self.elapsed = 0

    def check_mounts(self):
        mounts = mounted_media()
        if mounts == self.mounts:
            return
        self.stop()
        self.tracks, self.index, self.mounts = [], 0, mounts
        self.generation += 1
        self.scan_needed = bool(mounts)
        device = Device(2 if mounts else 1)
        with self.text_fields([(device.device_id, mounts[0][0] if mounts else ""),
                               (device.name, "USB" if mounts else "")]):
            self.service.operation(0x6c8, "24_NotifyDeviceConnectInfoclERKNS0_18_DeviceConnectInfoE", device)
        self.loading(1 if mounts else 0)

    def loading(self, state):
        self.service.operation(0x8d8, "20_NotifyLoadingStatusclERKi", C.c_int(state))

    def set_state(self, state):
        self.service.operation(0x7a0, "21_NotifyAudioPlayStateclERKNS0_9PlayStateE", C.c_int(state))

    def publish_track(self):
        path = self.tracks[self.index][0]
        info = FileInfo()
        info.file_valid, info.number, info.total = True, self.index + 1, len(self.tracks)
        fields = [(info.folder, os.path.basename(os.path.dirname(path))), (info.file, os.path.basename(path)),
                  (info.track, ""), (info.artist, ""), (info.album, "")]
        with self.text_fields(fields):
            self.service.operation(0x788, "20_NotifyAudioFileInfoclERKNS0_9_FileInfoE", info)
        with self.selection() as (playing, requester):
            self.service.operation(0x6f8, "23_NotifyPlayingSelectionclERKNS0_11_SelectionsERKNSt7__cxx1112"
                                   "basic_stringIcSt11char_traitsIcESaIcEEERKNS0_6ScreenE",
                                   playing, requester, C.c_int(0))
        self.publish_time(0)

    @contextmanager
    def selection(self):
        songs = 5
        current = Category(songs, self.index + 1)
        current.count = len(self.tracks)
        requester = String()
        with self.text_fields([(current.name, os.path.basename(self.tracks[self.index][0])),
                               (requester, "AUDIOHMI")]):
            yield Selection(songs, items_vector(current)), requester

    def browse(self, kind, start, count, list_type):
        paths = self.tracks[start - 1:start - 1 + count] if kind == 5 and start > 0 else []
        items = (ListItem * len(paths))()
        for n, item in enumerate(items, start):
            item.index = n
        fields = [(item.name, os.path.basename(path)) for item, (path, _) in zip(items, paths)]
        with self.text_fields(fields), self.selection() as (playing, requester):
            self.service.operation(0x830, "24_NotifyListDataExpansionclERKNS0_12ResponseCodeERKNS0_11_SelectionsE"
                                   "RKNS0_9_ListDataERKNS0_8ListTypeERKjRKNSt7__cxx1112basic_stringIcSt11"
                                   "char_traitsIcESaIcEEE", C.c_int(0 if paths else 4), playing,
                                   Selection(kind, items_vector(items)), C.c_int(list_type),
                                   C.c_uint32(len(self.tracks) if kind == 5 else 0), requester)

    def select(self, kind, index, now):
        valid = kind == 5 and 0 < index <= len(self.tracks)
        if valid:
            self.change_track(index - 1, now, True)
        requester = String()
        with self.text_fields([(requester, "AUDIOHMI")]):
            self.service.operation(0x848, "23_NotifyDirectPlayResultclERKNS0_12ResponseCodeERKNSt7__cxx1112"
                                   "basic_stringIcSt11char_traitsIcESaIcEEE", C.c_int(0 if valid else 4), requester)

    def publish_time(self, elapsed):
        seconds = min(int(elapsed), int(self.tracks[self.index][1]))
        if seconds == self.last_time:
            return
        self.last_time = seconds
        total = int(self.tracks[self.index][1])
        value = PlayTime(True, seconds // 3600, seconds // 60 % 60, seconds % 60,
                         total // 3600, total // 60 % 60, total % 60)
        self.service.operation(0x770, "24_NotifyAudioPlayTimeInfoclERKNS0_13_PlayTimeInfoE", value)

    def index_media(self, generation, mounts):
        self.results.append((generation, index_wav(mounts)))

    def indexed(self, tracks):
        self.tracks = tracks
        self.service.operation(0x8a8, "19_NotifyDeviceStatusclERKi", C.c_int(1 if self.tracks else 3))
        if self.tracks:
            self.set_order()
            self.publish_settings()
            self.publish_track()
            self.set_state(3)  # Ready to play.
        self.loading(3)

    def set_order(self):
        self.order = list(range(len(self.tracks)))
        if self.shuffle and self.order:
            self.order.remove(self.index)
            random.shuffle(self.order)
            self.order.insert(0, self.index)

    def publish_settings(self):
        self.service.operation(0x7b8, "17_NotifyRepeatModeclERKNS0_10RepeatModeE", C.c_int(self.repeat))
        self.service.operation(0x7d0, "17_NotifyRandomModeclERKNS0_10RandomModeE", C.c_int(self.shuffle))

    def change_track(self, index, now, play):
        self.stop()
        self.index = index
        self.publish_track()
        self.set_state(3)
        if play:
            self.play(now)

    def finished(self, now):
        succeeded = self.process.returncode == 0
        position = self.order.index(self.index)
        next_track = position + 1
        if succeeded and self.repeat == 1:
            self.change_track(self.index, now, True)
        elif succeeded and (next_track < len(self.order) or self.repeat == 2):
            self.change_track(self.order[next_track % len(self.order)], now, True)
        else:
            self.stop()
            self.set_state(3)
            self.publish_time(0)

    def play(self, now):
        if self.process is None:
            path = self.tracks[self.index][0]
            command = ["/usr/bin/aplay", "-q", "-D", "plughw:CARD=Audio,DEV=0"]
            if self.elapsed:
                # Feed only the remainder of the PCM data chunk, including for WAVs with trailing metadata.
                try:
                    self.start_pcm(path, command)
                except (OSError, EOFError, wave.Error) as error:
                    self.stop()
                    self.set_state(3)
                    print("Could not position USB audio: " + str(error), flush=True)
                    return
            else:
                self.process = subprocess.Popen(command + [path], stdin=subprocess.DEVNULL)
        elif self.started is None:
            self.process.send_signal(signal.SIGCONT)
        else:
            return
        self.started = now
        self.set_state(2)

    def pause(self, now):
        if self.started is None:
            return
        self.process.send_signal(signal.SIGSTOP)
        self.elapsed += now - self.started
        self.started = None
        self.set_state(3)
        self.publish_time(self.elapsed)

    def release_output(self, now):
        if self.process is None:
            return
        self.pause(now)
        position = self.elapsed
        self.stop()
        self.elapsed = position

    def start_pcm(self, path, command):
        wav = wave.open(path, "rb")
        try:
            wav.setpos(min(wav.getnframes(), int(self.elapsed * wav.getframerate())))
            fmt = {1: "U8", 2: "S16_LE", 3: "S24_3LE", 4: "S32_LE"}.get(wav.getsampwidth())
            if fmt is None:
                raise wave.Error("unsupported PCM sample width")
            command += ["-t", "raw", "-f", fmt, "-c", str(wav.getnchannels()), "-r", str(wav.getframerate())]
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE)
            threading.Thread(target=self.feed_pcm, args=(wav, self.process.stdin), daemon=True).start()
        except Exception:
            wav.close()
            raise

    @staticmethod
    def feed_pcm(wav, pipe):
        try:
            with wav, pipe:
                while True:
                    chunk = wav.readframes(4096)
                    if not chunk:
                        return
                    pipe.write(chunk)
        except BrokenPipeError:
            pass  # Playback was stopped or repositioned while the decoder was streaming.
        except (OSError, EOFError) as error:
            print("USB audio read ended: " + str(error), flush=True)

    def seek(self, seconds, now):
        if not self.tracks:
            return
        playing = self.started is not None
        position = self.elapsed + (now - self.started if playing else 0) + seconds
        self.stop()
        self.elapsed = max(0, min(position, self.tracks[self.index][1]))
        self.publish_time(self.elapsed)
        if playing:
            self.play(now)

    def dispatch(self):
        now = time.monotonic()
        if now >= self.next_mount_check:
            self.check_mounts()
            self.next_mount_check = now + 1
        if self.scan_needed and (self.worker is None or not self.worker.is_alive()):
            self.worker = threading.Thread(target=self.index_media, args=(self.generation, self.mounts), daemon=True)
            self.worker.start()
            self.scan_needed = False
        while self.results:
            generation, tracks = self.results.popleft()
            if generation == self.generation:
                self.indexed(tracks)
        if self.process is not None and self.process.poll() is not None:
            self.finished(now)
        while self.events:
            action, args = self.events.popleft()
            if not self.tracks:
                continue
            if action == "browse":
                self.browse(*args)
            elif action == "select":
                self.select(args[0], args[1], now)
            elif action == "play":
                self.play(now)
            elif action == "pause":
                self.pause(now)
            elif action in ("next", "previous"):
                position = self.order.index(self.index) + (1 if action == "next" else -1)
                self.change_track(self.order[position % len(self.order)], now, self.started is not None)
            elif action == "Repeat" and args[0] in (0, 1, 2):
                self.repeat = args[0]
                self.publish_settings()
            elif action == "Random" and args[0] in (0, 1):
                self.shuffle = args[0]
                self.set_order()
                self.publish_settings()
        if self.started is not None:
            self.publish_time(self.elapsed + now - self.started)
