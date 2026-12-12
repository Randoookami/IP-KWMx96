"""Laboratory web UI. Loopback only; SSH access required. Not production-ready."""
import asyncio
import json
import os
from pathlib import Path
import struct
import time
import urllib.request

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from starlette.websockets import WebSocketDisconnect

ROOT = Path(__file__).resolve().parent
UDC = Path("/sys/class/udc/c9100000.usb")
G = Path("/sys/kernel/config/usb_gadget/x96kvm/functions")
HOSTS = {"localhost:8081", "127.0.0.1:8081"}
ORIGINS = {"http://" + host for host in HOSTS}
NODES = ("/dev/hidg0", "/dev/hidg1", "/dev/hidg2")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
active = False

def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return "unavailable"

def ready():
    return (read(UDC / "state") == "configured"
            and all(Path(n).exists() for n in NODES)
            and all(read(G / name / "report_length") == str(size)
                    for name, size in (("hid.usb0", 8), ("hid.rel", 4), ("hid.abs", 6))))

def status():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/state", timeout=1) as response:
            video = json.load(response).get("result", {})
    except (OSError, ValueError):
        video = {}
    temp = read(Path("/sys/class/thermal/thermal_zone0/temp"))
    mem = {}
    for line in read(Path("/proc/meminfo")).splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:"):
            mem[parts[0][:-1]] = int(parts[1])
    return {"udc": read(UDC / "state"), "speed": read(UDC / "current_speed"),
            "ready": ready(), "active": active, "video": video,
            "temperature": int(temp) / 1000 if temp.isdigit() else None,
            "memory_kib": mem, "load": read(Path("/proc/loadavg")).split()[:3]}

@app.middleware("http")
async def local_host(request: Request, call_next):
    if request.headers.get("host") not in HOSTS:
        return JSONResponse({"error": "Use the local SSH tunnel"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response

@app.get("/")
async def index():
    return FileResponse(ROOT / "index.html")

@app.get("/app.js")
async def js():
    return FileResponse(ROOT / "app.js", media_type="application/javascript")

@app.get("/style.css")
async def css():
    return FileResponse(ROOT / "style.css", media_type="text/css")

@app.get("/status")
async def get_status():
    return await asyncio.to_thread(status)

def ints(values, ranges):
    if not isinstance(values, list) or len(values) != len(ranges):
        raise ValueError("Invalid report length")
    if any(type(v) is not int or not lo <= v <= hi
           for v, (lo, hi) in zip(values, ranges)):
        raise ValueError("Invalid report value")
    return values

async def send(fd, data):
    deadline = time.monotonic() + 0.3
    while True:
        try:
            if os.write(fd, data) != len(data):
                raise OSError("Short HID write")
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError("HID endpoint busy")
            await asyncio.sleep(0.002)

@app.websocket("/hid")
async def hid(ws: WebSocket):
    global active
    if ws.headers.get("host") not in HOSTS or ws.headers.get("origin") not in ORIGINS:
        await ws.close(code=1008)
        return
    if active or not ready():
        await ws.close(code=1008)
        return
    active = True
    fds = []
    xy = (16384, 16384)
    async def release():
        reports = (bytes(8), bytes(4), struct.pack("<BHHb", 0, *xy, 0))
        failed = False
        for fd, report in zip(fds, reports):
            try:
                await send(fd, report)
            except (OSError, TimeoutError):
                failed = True
        return not failed
    try:
        await ws.accept()
        for node in NODES:
            fds.append(os.open(node, os.O_WRONLY | os.O_NONBLOCK))
        # No absolute position change until the first deliberate absolute event.
        await send(fds[0], bytes(8))
        await send(fds[1], bytes(4))
        await ws.send_json({"type": "ready"})
        while True:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=3)
            if len(raw) > 512:
                raise ValueError("Oversized message")
            msg = json.loads(raw)
            if not isinstance(msg, dict):
                raise ValueError("Invalid message")
            kind = msg.get("type")
            if kind == "ping":
                continue
            if not ready():
                raise OSError("USB gadget disconnected")
            if kind == "release":
                if not await release():
                    raise OSError("HID release failed")
                continue
            values = msg.get("data")
            if kind == "keyboard":
                report = ints(values, [(0,255), (0,0)] + [(0,101)] * 6)
                await send(fds[0], bytes(report))
            elif kind == "relative":
                report = ints(values, [(0,7)] + [(-127,127)] * 3)
                await send(fds[1], struct.pack("<Bbbb", *report))
            elif kind == "absolute":
                report = ints(values, [(0,7),(0,32767),(0,32767),(-127,127)])
                xy = tuple(report[1:3])
                await send(fds[2], struct.pack("<BHHb", *report))
            else:
                raise ValueError("Unknown report")
    except (WebSocketDisconnect, TimeoutError, OSError, ValueError, RuntimeError):
        pass
    finally:
        # Best effort release on disconnect / heartbeat timeout.
        if fds:
            await release()
        for fd in fds:
            os.close(fd)
        active = False
        try:
            await ws.close()
        except (RuntimeError, WebSocketDisconnect, OSError):
            pass
