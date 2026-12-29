"""Home Assistant as a sensor and as the printer's power switch. Needs HA_URL and HA_TOKEN in .env.

Usage (these are the commands to put in config.json):
  python tools/examples/home_assistant.py state sensor.office_humidity      # prints "54 %"
  python tools/examples/home_assistant.py switch switch.printer_plug on     # or off; waits until it has switched

  "sensors": {"Printer room humidity": "python tools/examples/home_assistant.py state sensor.office_humidity"},
  "power": {"status": "python tools/examples/home_assistant.py state switch.printer_plug",
            "on": "python tools/examples/home_assistant.py switch switch.printer_plug on",
            "off": "python tools/examples/home_assistant.py switch switch.printer_plug off"}
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import secret  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def ask(method, path, body=None):
    url, token = secret("HA_URL"), secret("HA_TOKEN")
    if not url or not token:
        raise SystemExit("HA_URL and HA_TOKEN must be set in .env")
    req = urllib.request.Request(url.rstrip("/") + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"null")


def main(a):
    if len(a) == 2 and a[0] == "state":
        s = ask("GET", f"/api/states/{a[1]}")
        print(s["state"], s["attributes"].get("unit_of_measurement", ""))
    elif len(a) == 3 and a[0] == "switch" and a[2] in ("on", "off"):
        ask("POST", f"/api/services/switch/turn_{a[2]}", {"entity_id": a[1]})
        for _ in range(10):
            if ask("GET", f"/api/states/{a[1]}")["state"] == a[2]:
                print(a[2])
                return
            time.sleep(1)
        raise SystemExit(f"{a[1]} didn't report {a[2]} within 10 s (offline?)")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
