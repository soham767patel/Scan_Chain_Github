"""Minimal client for the Saleae Logic 2 MCP endpoint (JSON-RPC over HTTP),
for scripts that need many captures.  Logic 2 must be running with its MCP
server on (http://127.0.0.1:10530 on this bench).

    import logic2_mcp as L
    mhz = L.chip_clock_mhz()          # CH7 = slow_clk_o (chip clock / 1024)
"""
import csv
import json
import os
import tempfile
import urllib.request

URL = os.environ.get("LOGIC2_MCP_URL", "http://127.0.0.1:10530")
_id = 0


def call(tool: str, args: dict | None = None, timeout: float = 120):
    global _id
    _id += 1
    body = json.dumps({"jsonrpc": "2.0", "id": _id, "method": "tools/call",
                       "params": {"name": tool, "arguments": args or {}}}).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        msg = json.loads(r.read())
    if "error" in msg:
        raise RuntimeError(f"{tool}: {msg['error']}")
    res = msg["result"]
    if res.get("isError"):
        raise RuntimeError(f"{tool}: {res.get('content')}")
    text = "".join(c.get("text", "") for c in res.get("content", []))
    return json.loads(text) if text.strip().startswith(("{", "[")) else text


def capture_csv(channels, seconds, rate=10_000_000):
    """Timed capture of digital channels; returns (header, rows) of the CSV export."""
    cap = call("start_capture", {
        "logicDeviceConfiguration": {"digitalSampleRate": rate,
                                     "logicChannels": {"digitalChannels": list(channels)}},
        "captureConfiguration": {"timedCaptureMode": {"durationSeconds": seconds}}})
    cid = cap["captureId"]
    try:
        call("wait_capture", {"captureId": cid})
        with tempfile.TemporaryDirectory() as d:
            call("export_raw_data_csv", {"captureId": cid, "directory": d, "analogDownsampleRatio": 1})
            with open(os.path.join(d, "digital.csv")) as f:
                rows = list(csv.reader(f))
    finally:
        try:
            call("close_capture", {"captureId": cid})
        except Exception:
            pass
    return rows[0], rows[1:]


def chip_clock_mhz(seconds=0.05, channel=7, divide=1024):
    """Chip clock from slow_clk_o: mean rising-edge period over the capture."""
    head, rows = capture_csv([channel], seconds)
    rises, prev = [], None
    for r in rows:
        v = int(r[1])
        if prev == 0 and v == 1:
            rises.append(float(r[0]))
        prev = v
    if len(rises) < 3:
        return None
    period = (rises[-1] - rises[0]) / (len(rises) - 1)
    return divide / period / 1e6
