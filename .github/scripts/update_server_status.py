#!/usr/bin/env python3
"""Publish a small public Eldorado status JSON. Never publish API credentials."""
from __future__ import annotations
import datetime as dt
import json
import os
import socket
import urllib.request
from pathlib import Path

SERVER_ID = "42426506"
HOST = "208.115.206.27"
GAME_PORT = 7022
QUERY_PORTS = (7030, 7022)
ROOT = Path(os.environ.get("GITHUB_WORKSPACE", Path(__file__).resolve().parents[2]))
PUBLIC_DIR = ROOT / "public"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def cstring(packet: bytes, pos: int):
    end = packet.find(b"\0", pos)
    if end < 0:
        raise ValueError("Malformed A2S_INFO string")
    return packet[pos:end].decode("utf-8", "replace"), end + 1


def a2s_info(host: str, port: int):
    request = b"\xff\xff\xff\xff\x54Source Engine Query\0"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(2.5)
        sock.sendto(request, (host, port))
        packet, _ = sock.recvfrom(8192)
        if len(packet) >= 9 and packet[:4] == b"\xff\xff\xff\xff" and packet[4] == 0x41:
            sock.sendto(request + packet[5:9], (host, port))
            packet, _ = sock.recvfrom(8192)
    if len(packet) < 6 or packet[:4] != b"\xff\xff\xff\xff" or packet[4] != 0x49:
        return None
    pos = 6
    name, pos = cstring(packet, pos)
    _map, pos = cstring(packet, pos)
    _folder, pos = cstring(packet, pos)
    _description, pos = cstring(packet, pos)
    if pos + 4 > len(packet):
        return None
    pos += 2
    players, maximum = packet[pos], packet[pos + 1]
    if maximum < players or maximum == 0:
        return None
    return {"name": name, "players": players, "maxPlayers": maximum, "queryPort": port}


def battlemetrics(token: str):
    url = f"https://api.battlemetrics.com/servers/{SERVER_ID}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "EldoradoLauncher-Status/1.0",
    })
    with urllib.request.urlopen(req, timeout=8) as response:
        doc = json.loads(response.read().decode("utf-8"))
    attr = doc.get("data", {}).get("attributes", {})
    players = attr.get("players")
    maximum = attr.get("maxPlayers")
    raw_status = str(attr.get("status", "")).lower()
    if raw_status not in ("online", "offline"):
        raw_status = "online" if players is not None else "unknown"
    return {
        "schemaVersion": 1, "serverId": SERVER_ID,
        "name": attr.get("name") or "Eldorado",
        "host": attr.get("ip") or HOST,
        "gamePort": int(attr.get("port") or GAME_PORT),
        "queryPort": None, "status": raw_status,
        "players": int(players) if players is not None else None,
        "maxPlayers": int(maximum) if maximum is not None else None,
        "source": "BattleMetrics API", "checkedAtUtc": now(), "error": None,
    }


def main():
    status = None
    token = os.environ.get("BATTLEMETRICS_API_TOKEN", "").strip()
    if token:
        try:
            status = battlemetrics(token)
        except Exception as exc:
            print(f"BattleMetrics unavailable ({type(exc).__name__}); trying public A2S query.")
    errors = []
    if status is None:
        for port in QUERY_PORTS:
            try:
                result = a2s_info(HOST, port)
                if result:
                    status = {
                        "schemaVersion": 1, "serverId": SERVER_ID,
                        "name": result["name"] or "Eldorado", "host": HOST,
                        "gamePort": GAME_PORT, "queryPort": result["queryPort"],
                        "status": "online", "players": result["players"],
                        "maxPlayers": result["maxPlayers"],
                        "source": "Steam A2S via GitHub Actions",
                        "checkedAtUtc": now(), "error": None,
                    }
                    break
                errors.append(f"UDP {port}: invalid A2S response")
            except (OSError, ValueError) as exc:
                errors.append(f"UDP {port}: {type(exc).__name__}")
    if status is None:
        status = {
            "schemaVersion": 1, "serverId": SERVER_ID, "name": "Eldorado",
            "host": HOST, "gamePort": GAME_PORT, "queryPort": None,
            "status": "unknown", "players": None, "maxPlayers": None,
            "source": "Steam A2S via GitHub Actions", "checkedAtUtc": now(),
            "error": "No response from A2S on UDP 7030 or 7022. " + "; ".join(errors),
        }

    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    (PUBLIC_DIR / "server-status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    players = "-- / --"
    if status["players"] is not None:
        players = f'{status["players"]} / {status["maxPlayers"] if status["maxPlayers"] is not None else "--"}'
    error = status.get("error") or ""
    html = f"""<!doctype html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Eldorado Status</title><style>body{{font:16px system-ui;background:#0b0c0f;color:#eee;margin:2rem}}main{{max-width:680px;margin:auto;border:1px solid #6f252b;border-radius:12px;padding:24px}}h1{{color:#ed3039}}.status{{font-weight:700;font-size:1.6rem}}small{{color:#aaa}}pre{{white-space:pre-wrap;color:#e6b6b9}}</style></head><body><main><h1>ELDORADO SCUM</h1><div class="status">Status: {status["status"].upper()}</div><h2>Gracze: {players}</h2><p>Źródło: {status["source"]}</p><small>Sprawdzono UTC: {status["checkedAtUtc"]}</small><pre>{error}</pre><p><a style="color:#ff737a" href="server-status.json">Otwórz JSON statusu</a></p></main></body></html>"""
    (PUBLIC_DIR / "index.html").write_text(html, encoding="utf-8")
    print(json.dumps({k: status.get(k) for k in ("status", "players", "maxPlayers", "source", "queryPort", "checkedAtUtc", "error")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
