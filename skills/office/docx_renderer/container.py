"""The package container: CRC-32, a ZIP writer with stored entries, and base64."""

from typing import List, Optional, Tuple

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
LETTERS = frozenset(ALPHABET)
# Two alphabet characters for each 12-bit value, so that 3 bytes take two lookups.
PAIRS = [first + second for first in ALPHABET for second in ALPHABET]
# Each ASCII code of the alphabet mapped to its 6-bit value.
VALUES = bytes(
    ALPHABET.index(chr(code)) if chr(code) in LETTERS else 0 for code in range(256)
)
# The fixed time and date of every entry: 1980-01-01 00:00:00.
TIME, DATE = 0x0000, 0x0021


def _table() -> List[int]:
    table = []
    for byte in range(256):
        value = byte
        for _ in range(8):
            value = (value >> 1) ^ 0xEDB88320 if value & 1 else value >> 1
        table.append(value)
    return table


CRC_TABLE = _table()


def crc32(data: bytes) -> int:
    """CRC-32: the reflected polynomial 0xEDB88320, initial and final XOR 0xFFFFFFFF."""
    value, table = 0xFFFFFFFF, CRC_TABLE
    for byte in data:
        value = table[(value ^ byte) & 0xFF] ^ (value >> 8)
    return value ^ 0xFFFFFFFF


def _le(value: int, size: int) -> bytes:
    return value.to_bytes(size, "little")


def zip_length(entries: List[Tuple[str, bytes]]) -> int:
    """The length of the ZIP file that zip_package writes for these entries."""
    return sum(76 + 2 * len(name) + len(data) for name, data in entries) + 22


def zip_package(entries: List[Tuple[str, bytes]]) -> bytes:
    """Stored entries in the given order, then the central directory and its end record."""
    local: List[bytes] = []
    central: List[bytes] = []
    offset = 0
    for name, data in entries:
        raw = name.encode("ascii")
        fields = _le(20, 2) + _le(0, 2) + _le(0, 2) + _le(TIME, 2) + _le(DATE, 2)
        fields += (
            _le(crc32(data), 4) + _le(len(data), 4) * 2 + _le(len(raw), 2) + _le(0, 2)
        )
        header = b"PK\x03\x04" + fields + raw
        local += [header, data]
        tail = _le(0, 2) * 3 + _le(0, 4) + _le(offset, 4)
        central.append(b"PK\x01\x02" + _le(20, 2) + fields + tail + raw)
        offset += len(header) + len(data)
    directory = b"".join(central)
    count = _le(len(entries), 2)
    end = (
        b"PK\x05\x06"
        + _le(0, 4)
        + count * 2
        + _le(len(directory), 4)
        + _le(offset, 4)
        + _le(0, 2)
    )
    return b"".join(local) + directory + end


def b64encode(data: bytes) -> str:
    """Base64 with the alphabet of RFC 4648 section 4, = padding and no line breaks."""
    full = len(data) - len(data) % 3
    pairs = PAIRS
    groups = zip(data[0:full:3], data[1:full:3], data[2:full:3])
    text = "".join(
        [pairs[(a << 4) | (b >> 4)] + pairs[((b & 15) << 8) | c] for a, b, c in groups]
    )
    rest = data[full:]
    if len(rest) == 1:
        text += pairs[rest[0] << 4][0:2] + "=="
    elif len(rest) == 2:
        value = (rest[0] << 16) | (rest[1] << 8)
        text += pairs[value >> 12] + ALPHABET[(value >> 6) & 63] + "="
    return text


def b64decode(text: str) -> Optional[bytes]:
    """The bytes of canonical base64 text, or None when the text is not canonical."""
    if len(text) % 4:
        return None
    body = text.rstrip("=")
    padding = len(text) - len(body)
    if padding > 2 or not LETTERS.issuperset(body):
        return None
    values = body.encode("ascii").translate(VALUES)
    full = len(values) - len(values) % 4
    out = bytearray()
    for a, b, c, d in zip(
        values[0:full:4], values[1:full:4], values[2:full:4], values[3:full:4]
    ):
        value = (a << 18) | (b << 12) | (c << 6) | d
        out += bytes((value >> 16, (value >> 8) & 255, value & 255))
    rest = values[full:]
    if len(rest) == 2:
        if rest[1] & 15:
            return None
        out.append((rest[0] << 2) | (rest[1] >> 4))
    elif len(rest) == 3:
        if rest[2] & 3:
            return None
        value = (rest[0] << 12) | (rest[1] << 6) | rest[2]
        out += bytes((value >> 10, (value >> 2) & 255))
    return bytes(out)
