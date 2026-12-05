"""Convert fixed-size browser pixel data to a PNG without source metadata."""
import base64
import struct
import zlib


SIZE = 256
ROW_BYTES = SIZE * 4
PIXEL_BYTES = ROW_BYTES * SIZE
ENCODED_BYTES = 4 * ((PIXEL_BYTES + 2) // 3)


def png_chunk(kind, data):
    content = kind + data
    return struct.pack('>I', len(data)) + content + struct.pack('>I', zlib.crc32(content))


def encode(pixels):
    message = 'Choose a valid headshot image and try again.'
    if not isinstance(pixels, str) or len(pixels) != ENCODED_BYTES:
        raise ValueError(message)
    try:
        rgba = base64.b64decode(pixels, validate=True)
    except ValueError:
        raise ValueError(message) from None
    if len(rgba) != PIXEL_BYTES:
        raise ValueError(message)

    # PNG rows start with a filter byte. Use filter 0 for these small images.
    scanlines = b''.join(b'\0' + rgba[start:start + ROW_BYTES] for start in range(0, PIXEL_BYTES, ROW_BYTES))
    header = struct.pack('>IIBBBBB', SIZE, SIZE, 8, 6, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + png_chunk(b'IHDR', header)
            + png_chunk(b'IDAT', zlib.compress(scanlines)) + png_chunk(b'IEND', b''))
