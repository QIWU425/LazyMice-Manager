"""Bound uploaded image dimensions without decoding scientific image content."""
from binascii import crc32

from fastapi import HTTPException


PNG = b'\x89PNG\r\n\x1a\n'
MALFORMED = '图片无法读取或文件不完整，请重新导出为单帧 PNG、JPEG 或 WebP'


def dimensions(w, h):
    if min(w, h) < 1 or max(w, h) > 16384 or w * h > 32_000_000:
        raise HTTPException(422, '图片最长边不能超过16384像素，总像素不能超过3200万')
    return w, h


def check_png(data):
    if (not data.startswith(PNG) or data[8:16] != b'\x00\x00\x00\rIHDR'
            or len(data) < 57):
        raise HTTPException(422, '请使用完整的 PNG 图片')
    size = dimensions(int.from_bytes(data[16:20]), int.from_bytes(data[20:24]))
    pos, pixels, view = 8, False, memoryview(data)
    while pos + 12 <= len(data):
        end = pos + 8 + int.from_bytes(data[pos:pos+4])
        tag = data[pos+4:pos+8]
        if end + 4 > len(data) or crc32(view[pos+4:end]) != int.from_bytes(data[end:end+4]):
            break
        if tag == b'acTL' or (tag == b'IHDR' and pos != 8):
            break
        if tag == b'IDAT' and end > pos + 8:
            pixels = True
        if tag == b'IEND':
            if pixels and end == pos + 8 and end + 4 == len(data):
                return size
            break
        pos = end + 4
    raise HTTPException(422, MALFORMED)


def check_jpeg(data):
    pos, size = 2, None
    while pos + 4 <= len(data) and data[pos] == 255:
        tag = data[pos+1]
        if tag == 255:
            pos += 1
            continue
        length = int.from_bytes(data[pos+2:pos+4])
        if length < 2 or pos + 2 + length > len(data):
            break
        if tag == 0xda:
            if size and data.rfind(b'\xff\xd9') > pos + 2 + length:
                return size
            break
        if tag in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf):
            if length < 8:
                break
            size = dimensions(int.from_bytes(data[pos+7:pos+9]), int.from_bytes(data[pos+5:pos+7]))
        pos += length + 2
    raise HTTPException(422, MALFORMED)


def check_webp(data):
    if int.from_bytes(data[4:8], 'little') + 8 != len(data):
        raise HTTPException(422, MALFORMED)
    # Check the actual frame as well as the optional extended canvas.
    pos, canvas = 12, None
    while pos + 8 <= len(data):
        kind = data[pos:pos+4]
        n = int.from_bytes(data[pos+4:pos+8], 'little')
        offset = pos + 8
        if offset + n > len(data):
            break
        block = data[offset:offset+min(10,n)]
        if kind == b'VP8X' and n == 10:
            if block[0] & 2:
                break
            canvas = dimensions(1 + int.from_bytes(block[4:7], 'little'),
                                1 + int.from_bytes(block[7:10], 'little'))
        elif kind in (b'VP8 ', b'VP8L'):
            if kind == b'VP8 ' and n > 10 and block[3:6] == b'\x9d\x01\x2a':
                size = dimensions(int.from_bytes(block[6:8], 'little') & 16383,
                                  int.from_bytes(block[8:10], 'little') & 16383)
            elif kind == b'VP8L' and n > 5 and block[0] == 47:
                header = int.from_bytes(block[1:5], 'little')
                size = dimensions(1 + (header & 16383), 1 + ((header >> 14) & 16383))
            else:
                break
            if canvas and canvas != size:
                break
            return size
        pos = offset + n + (n & 1)
    raise HTTPException(422, MALFORMED)


def original_type(data):
    if data.startswith(PNG):
        check_png(data)
        return 'png', 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        check_jpeg(data)
        return 'jpg', 'image/jpeg'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        check_webp(data)
        return 'webp', 'image/webp'
    raise HTTPException(422, '请上传 PNG、JPEG 或 WebP 图片')
