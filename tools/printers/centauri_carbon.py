"""Elegoo Centauri Carbon (CC1) over SDCP v3: LAN WebSocket, no cloud. Used through tools/printer.py.

Tested on firmware V1.1.29 only. Newer firmware (1.4.x) may differ: try the read-only commands first.
start options: --no-level (skip bed levelling), --timelapse
- config.json needs only printer.address; the mainboard id comes from UDP discovery (port 3000).
- `light` is refused during a print on V1.1.29.
- A `stop` sent while the printer prepares waits until bed levelling ends (~10 min); use the screen if it's urgent.
- The printer's clock isn't trusted (it reported 2025-05), so history shows durations, not dates.
- Unknown commands can crash the printer's control program, so send only codes known to work.
Upload and start follow pycentauri (Apache-2.0, github.com/bjan/pycentauri), which tested them on V1.1.46.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

IP = ""          # set by Printer()
CHUNK = 1024 * 1024
STATUS = {0: "idle", 1: "printing", 2: "file transferring", 3: "exposure testing", 4: "device testing"}
TASK = {0: "other", 1: "completed", 2: "exception", 3: "stopped"}
# PrintInfo.Status values seen live on V1.1.29; others print raw
JOB = {0: "idle", 1: "preparing", 6: "paused", 7: "stopping", 8: "stopped", 13: "printing",
       16: "heating", 20: "bed leveling", 21: "finishing"}


def discover(timeout=4):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    s.sendto(b"M99999", (IP, 3000))  # unicast: broadcast leaves via the wrong adapter (VPNs)
    try:
        return json.loads(s.recvfrom(65535)[0])["Data"]
    except socket.timeout:
        raise SystemExit(f"no SDCP reply from {IP}:3000 (printer off or IP changed?)")


class SDCP:
    def __init__(self):
        self.mb = discover()["MainboardID"]
        self.s = socket.create_connection((IP, 3030), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /websocket HTTP/1.1\r\nHost: {IP}:3030\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.s.recv(4096)
        if b" 101 " not in resp.split(b"\r\n")[0]:
            raise SystemExit(f"WebSocket handshake failed: {resp[:120]!r}")
        self.s.settimeout(2)

    def _exact(self, n):
        b = b""
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c:
                raise ConnectionError("printer closed the connection")
            b += c
        return b

    def _recv(self):
        h = self._exact(2)
        n = h[1] & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._exact(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._exact(8))[0]
        return h[0] & 0x0F, self._exact(n)

    def send(self, cmd, data=None):
        p = json.dumps({"Id": "", "Topic": f"sdcp/request/{self.mb}", "Data": {
            "Cmd": cmd, "Data": data or {}, "RequestID": uuid.uuid4().hex,
            "MainboardID": self.mb, "TimeStamp": int(time.time()), "From": 1}}).encode()
        mask = os.urandom(4)
        ln = bytes([0x80 | len(p)]) if len(p) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(p))
        self.s.sendall(b"\x81" + ln + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(p)))

    def wait(self, pred, timeout=10):
        """Return the first JSON message matching pred."""
        end = time.time() + timeout
        while time.time() < end:
            try:
                op, p = self._recv()
            except socket.timeout:
                continue
            if op == 1:
                m = json.loads(p)
                if pred(m):
                    return m
        raise SystemExit("timed out waiting for the printer")

    def call(self, cmd, data=None):
        self.send(cmd, data)
        return self.wait(lambda m: (m.get("Data") or {}).get("Cmd") == cmd)["Data"]["Data"]


def status(c):
    c.send(0)
    st = c.wait(lambda m: "Status" in m)["Status"]
    pi = st["PrintInfo"]
    out = {"state": [STATUS.get(x, x) for x in st["CurrentStatus"]],
           "nozzle_c": round(st["TempOfNozzle"], 1), "bed_c": round(st["TempOfHotbed"], 1),
           "chamber_c": round(st["TempOfBox"], 1),
           "light": "on" if (st.get("LightStatus") or {}).get("SecondLight") else "off"}
    if pi.get("Filename"):
        out["job"] = {"file": pi["Filename"], "status": JOB.get(pi.get("Status"), pi.get("Status")),
                      "layer": f"{pi['CurrentLayer']}/{pi['TotalLayer']}",
                      "progress_pct": pi.get("Progress"),
                      "remaining_min": round((pi["TotalTicks"] - pi["CurrentTicks"]) / 60) if pi.get("TotalTicks") else None}
    return out


def files(c):
    fl = c.call(258, {"Url": "/local"}).get("FileList", [])
    return [{"name": f["name"].removeprefix("/local/"), "mb": round(f["FileSize"] / 1e6, 1),
             "layers": f.get("TotalLayers")} for f in fl if f.get("type") == 1]


def history(c):
    ids = c.call(320).get("HistoryData", [])
    det = c.call(321, {"Id": ids}).get("HistoryDetailList", []) if ids else []
    return [{"file": t["TaskName"].removeprefix("/local/"), "result": TASK.get(t["TaskStatus"], t["TaskStatus"]),
             "duration": f"{(t['EndTime'] - t['BeginTime']) // 3600}h{(t['EndTime'] - t['BeginTime']) % 3600 // 60:02d}m",
             "layers": f"{t['AlreadyPrintLayer']}/{t['SliceInformation']['total_layer_numbers']}",
             "timelapse": t.get("TimeLapseVideoUrl") if t.get("TimeLapseVideoStatus") == 1 else None}
            for t in det]


def light(c, on):
    """Cmd 403 with only the documented key (pycentauri: verified, safe mid-print)."""
    _ack(c.call(403, {"LightStatus": {"SecondLight": int(on)}}), "light")
    return {"light": "on" if on else "off"}


def snapshot(c, dest):
    """One JPEG from the MJPEG stream at :3031/video (640x360).
    On stock V1.1.29 the stream sends headers but no frames until Cmd 386 {"Enable": 1}
    (Elegoo's SDCP v3 spec; returns VideoUrl). The camera has few connection slots and
    leaks them, so keep snapshots occasional."""
    _ack(c.call(386, {"Enable": 1}), "camera enable")
    s = socket.create_connection((IP, 3031), timeout=10)
    try:
        s.sendall(f"GET /video HTTP/1.1\r\nHost: {IP}:3031\r\nConnection: close\r\n\r\n".encode())
        buf, end = b"", time.time() + 10
        while time.time() < end and len(buf) < 8 * 1024 * 1024:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            a = buf.find(b"\xff\xd8")
            b = buf.find(b"\xff\xd9", a + 2) if a >= 0 else -1
            if b > 0:
                Path(dest).write_bytes(buf[a:b + 2])
                return {"saved": str(dest), "bytes": b + 2 - a}
    finally:
        s.close()
    raise SystemExit("no JPEG frame from the camera within 10 s (slots exhausted? try again later)")


def download(name, dest_dir):
    """Plain HTTP GET on port 80 (no SDCP needed). A Range request failed, so it fetches the whole file."""
    dest = Path(dest_dir) / name
    url = f"http://{IP}/local/" + urllib.parse.quote(name)
    with urllib.request.urlopen(url, timeout=120) as r:
        dest.write_bytes(r.read())
    return {"saved": str(dest), "bytes": dest.stat().st_size}


def info(c):
    c.send(1)
    return c.wait(lambda m: "Attributes" in m)["Attributes"]


# ---------- control (each run changes the printer) ----------

def _require_idle(c):
    st = status(c)
    if st["state"] != ["idle"]:
        raise SystemExit(f"printer not idle: {st['state']} {st.get('job', '')}")


def _ack(data, what):
    if data.get("Ack") != 0:
        raise SystemExit(f"{what} refused by printer: {data}")


def upload(c, path, name=None):
    """HTTP POST to port 80 in 1 MiB chunks (pycentauri's upload_cc1), then confirm via the file list."""
    p = Path(path)
    name = name or p.name
    if p.suffix.lower() != ".gcode":
        raise SystemExit("printer only accepts .gcode")
    _require_idle(c)
    blob = p.read_bytes()
    md5, uid = hashlib.md5(blob).hexdigest(), uuid.uuid4().hex
    for off in range(0, len(blob), CHUNK):
        fields = {"Check": "1", "S-File-MD5": md5, "Offset": str(off), "Uuid": uid, "TotalSize": str(len(blob))}
        bnd = uuid.uuid4().hex
        body = b"".join(f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
                        for k, v in fields.items())
        body += (f"--{bnd}\r\nContent-Disposition: form-data; name=\"File\"; filename=\"{name}\"\r\n"
                 f"Content-Type: application/octet-stream\r\n\r\n").encode() + blob[off:off + CHUNK] + f"\r\n--{bnd}--\r\n".encode()
        req = urllib.request.Request(f"http://{IP}/uploadFile/upload", data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            res = json.loads(r.read() or b"{}")
        if res.get("code") != "000000":
            raise SystemExit(f"upload failed at offset {off}: {res}")
    c.s.close()
    c = SDCP()  # the printer drops the WebSocket while a large upload runs (seen at 39 MB); reconnect
    for _ in range(10):  # the file list lags the upload by a few seconds
        if name in {f["name"] for f in files(c)}:
            break
        time.sleep(2)
    else:
        raise SystemExit(f"upload reported OK but {name} isn't in the printer's file list after 20 s")
    return {"uploaded": name, "bytes": len(blob), "md5": md5}


def start(c, name, level=True, timelapse=False):
    """Cmd 128 as pycentauri sends it, then poll until the printer reports this job running."""
    _require_idle(c)
    if name not in {f["name"] for f in files(c)}:
        raise SystemExit(f"{name} is not on the printer (upload it first)")
    _ack(c.call(128, {"Filename": name, "StartLayer": 0, "Calibration_switch": int(level),
                      "PrintPlatformType": 0, "Tlp_Switch": int(timelapse), "slot_map": [],
                      "path_prefix": "/local"}), "start")
    end = time.time() + 60  # Ack 0 isn't proof; some firmware silently drops the start
    while time.time() < end:
        st = status(c)
        if "printing" in st["state"] or st.get("job"):
            return {"started": name, **st}
        time.sleep(3)
    raise SystemExit("start was acknowledged but the printer never reported printing; check the screen")


def control(c, cmd, word):
    _ack(c.call(cmd), word)
    time.sleep(2)
    return {word: "acknowledged", **status(c)}


def answering(timeout=2):
    try:
        discover(timeout)
        return True
    except SystemExit:
        return False


class Printer:
    """What tools/printer.py calls; docs/extending.md describes each method."""

    def __init__(self, settings):
        global IP
        IP = settings.get("address") or ""
        if not IP:
            raise SystemExit("config.json needs printer.address, the printer's IP address")

    def answering(self): return answering()
    def status(self): return status(SDCP())
    def files(self): return files(SDCP())
    def history(self): return history(SDCP())
    def info(self): return info(SDCP())
    def light(self, on): return light(SDCP(), on)
    def snapshot(self, dest): return snapshot(SDCP(), dest)
    def download(self, name, folder): return download(name, folder)
    def upload(self, path, name=None): return upload(SDCP(), path, name)
    def pause(self): return control(SDCP(), 129, "pause")
    def stop(self): return control(SDCP(), 130, "stop")
    def resume(self): return control(SDCP(), 131, "resume")

    def start(self, name, *options):
        unknown = set(options) - {"--no-level", "--timelapse"}
        if unknown:
            raise SystemExit(f"unknown start option {', '.join(sorted(unknown))}; this printer has --no-level and --timelapse")
        return start(SDCP(), name, level="--no-level" not in options, timelapse="--timelapse" in options)
