"""Stage 10 part B: the few WebSocket pieces the live view needs (RFC 6455, text frames only, no extensions).
Used by scripts/serve.py for /ws/live; small enough not to need a dependency."""
import base64
import hashlib
import select

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def accept_key(key: str) -> str:
    """Sec-WebSocket-Accept for the client's Sec-WebSocket-Key (handshake)."""
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


def send(sock, text: str, opcode: int = 1):
    """One unmasked frame from the server (opcode 1 = text, 8 = close)."""
    data = text.encode()
    n = len(data)
    head = bytes([0x80 | opcode]) + (bytes([n]) if n < 126 else bytes([126]) + n.to_bytes(2, "big") if n < 65536
                                     else bytes([127]) + n.to_bytes(8, "big"))
    sock.sendall(head + data)


def _read(sock, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf


def recv(sock, timeout: float):
    """Next client frame as (opcode, text), or None if nothing arrived within `timeout` seconds.
    Client frames are always masked; messages here are tiny ('pause', 'resume', 'cancel')."""
    if not select.select([sock], [], [], timeout)[0]:
        return None
    b0, b1 = _read(sock, 2)
    n = b1 & 0x7F
    if n == 126:
        n = int.from_bytes(_read(sock, 2), "big")
    elif n == 127:
        n = int.from_bytes(_read(sock, 8), "big")
    if n > 4096:
        raise ConnectionError("frame too large")
    mask = _read(sock, 4) if b1 & 0x80 else b"\0\0\0\0"
    data = bytes(c ^ mask[i % 4] for i, c in enumerate(_read(sock, n)))
    return b0 & 0x0F, data.decode(errors="replace")
