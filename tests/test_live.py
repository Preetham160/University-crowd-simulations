"""Stage 10 part B: WebSocket framing and live frames from a streamed run."""
import json
import socket
import threading

from campustwin import runner, websocket as ws


def test_accept_key_rfc_example():
    assert ws.accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="     # RFC 6455 section 1.3


def test_frames_roundtrip():
    a, b = socket.socketpair()
    big = json.dumps({"xy": list(range(20000))})                 # > 65535 bytes: 8-byte length header
    threading.Thread(target=ws.send, args=(a, big), daemon=True).start()    # bigger than the socket buffer
    b0, b1 = ws._read(b, 2)
    assert b0 == 0x81 and b1 & 0x7F == 127
    assert ws._read(b, int.from_bytes(ws._read(b, 8), "big")).decode() == big
    mask, data = b"\x01\x02\x03\x04", b"pause"                    # a masked client frame
    a.sendall(bytes([0x81, 0x80 | len(data)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))
    assert ws.recv(b, 1.0) == (1, "pause")
    assert ws.recv(b, 0.05) is None                               # nothing waiting


def test_streamed_run_sends_live_frames():
    q = runner.Queue(1)
    req = runner.request("evacuation", {"agents": 400, "trigger": "Science Block", "time": "10:20"}, {}, "preview",
                         seed=77, frames=False)
    job = q.submit(req, stream=True)
    q.wait([job], poll=0.2)
    assert job.state in ("done", "cached")
    if job.state == "done":                                       # a cached run has nothing to stream
        assert job.stream and job.live_n > 0
        f = json.loads(job.live)
        assert {"t", "xy", "m"} <= set(f) and len(f["xy"]) % 2 == 0 and "safe" in f["m"]
