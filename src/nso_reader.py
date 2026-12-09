"""
A minimal reader for NSO files (the Switch executable format, e.g. exefs/subsdk1).

Only used when the build kit's own reader (recomp/nso.py) is not available, such as `scan` run outside a build kit.
"""
import struct
from pathlib import Path


class MiniNso:
    """Provides the three things the anchor search needs: image, text and build_id."""

    def __init__(self, path):
        """Read the header, decompress the three segments and lay them out as they would be in memory."""
        import lz4.block   # imported here so the other commands work without lz4

        raw = Path(path).read_bytes()
        assert raw[:4] == b'NSO0', path
        flags = struct.unpack_from('<I', raw, 0xC)[0]
        self.build_id = raw[0x40:0x60].rstrip(b'\0').hex()

        segments = []   # (memory offset, bytes) for text, rodata, data
        for index in range(3):
            file_offset, memory_offset, size = struct.unpack_from('<III', raw, 0x10 + index * 16)
            compressed_size = struct.unpack_from('<I', raw, 0x60 + index * 4)[0]
            data = raw[file_offset:file_offset + compressed_size]
            if flags & (1 << index):   # this segment is LZ4 compressed
                data = lz4.block.decompress(data, uncompressed_size=size)
            segments.append((memory_offset, data))

        bss_size = struct.unpack_from('<I', raw, 0x3C)[0]
        self.text = (segments[0][0], len(segments[0][1]))
        end = segments[2][0] + len(segments[2][1]) + bss_size
        image = bytearray((end + 0xFFF) & ~0xFFF)   # rounded up to a whole page
        for memory_offset, data in segments:
            image[memory_offset:memory_offset + len(data)] = data
        self.image = image
