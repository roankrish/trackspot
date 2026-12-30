"""Validate browser-made JPEG photos and strip their metadata."""
import base64


MAX_BYTES = 1_500_000
MAX_EDGE = 1600
MIN_EDGE = 200
ENCODED_BYTES = 4 * ((MAX_BYTES + 2) // 3)
FRAMES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}
# Decoders need these. Everything else, including EXIF, XMP, and comments, is dropped.
KEPT = {0xC4, 0xDB, 0xDD, *FRAMES}


def scan_end(data, start):
    """Return the position of the marker that ends compressed image data."""
    position = start
    while (position := data.find(b'\xff', position)) != -1 and position + 1 < len(data):
        code = data[position + 1]
        if code == 0xFF:
            position += 1
        elif code == 0 or 0xD0 <= code <= 0xD7:
            position += 2
        else:
            return position
    raise ValueError


def strip_metadata(data):
    if data[:2] != b'\xff\xd8':
        raise ValueError
    output, position, size, scanned = bytearray(b'\xff\xd8'), 2, None, False
    while True:
        if position + 2 > len(data) or data[position] != 0xFF:
            raise ValueError
        code = data[position + 1]
        if code == 0xFF:
            position += 1
            continue
        if code == 0xD9:
            if size is None or not scanned:
                raise ValueError
            # Anything after the end marker is dropped too.
            return bytes(output + b'\xff\xd9'), size
        end = position + 2 + int.from_bytes(data[position + 2:position + 4])
        if end < position + 4 or end > len(data):
            raise ValueError
        segment = data[position:end]
        if code in FRAMES:
            if size is not None or len(segment) < 9:
                raise ValueError
            size = int.from_bytes(segment[7:9]), int.from_bytes(segment[5:7])
        if code == 0xDA:
            if size is None:
                raise ValueError
            end = scan_end(data, end)
            output += data[position:end]
            scanned = True
        elif code in KEPT:
            output += segment
        position = end


def clean(encoded):
    message = 'Choose a valid action photo and try again.'
    if not isinstance(encoded, str) or len(encoded) > ENCODED_BYTES:
        raise ValueError(message)
    try:
        image, size = strip_metadata(base64.b64decode(encoded, validate=True))
    except ValueError:
        raise ValueError(message) from None
    if not all(MIN_EDGE <= edge <= MAX_EDGE for edge in size):
        raise ValueError(message)
    return image
