#!/usr/bin/env python3
"""
Generate a U-Boot env.img from a plain-text env file.

Usage: gen-env-img.py <input.env> <output.img> [env_size_hex]

Format of input.env:
  - Lines starting with '#' are comments and are ignored.
  - Empty lines are ignored.
  - Each non-comment line must be "key=value" (no spaces around '=').

Output env.img binary format (standard U-Boot single-copy env):
  [4 bytes] CRC32 (little-endian) of the data area
  [env_size - 4 bytes] data: NUL-separated "key=value" pairs,
                              double-NUL terminated, 0xFF-padded.
"""

import sys
import struct
import binascii


def parse_env(path):
    """Return list of (key, value) from a plain-text env file."""
    pairs = []
    with open(path) as f:
        for line in f:
            line = line.rstrip('\n')
            if not line or line.startswith('#'):
                continue
            if '=' not in line:
                raise ValueError(f'bad line (no =): {line!r}')
            k, v = line.split('=', 1)
            pairs.append((k, v))
    return pairs


def build_img(pairs, env_size):
    data = b''.join(f'{k}={v}\x00'.encode('ascii') for k, v in pairs)
    data += b'\x00'                         # double-NUL terminator
    data_capacity = env_size - 4            # 4 bytes reserved for CRC
    if len(data) > data_capacity:
        raise ValueError(
            f'env data too large: {len(data)} bytes > capacity {data_capacity}')
    data = data + b'\xff' * (data_capacity - len(data))
    crc = binascii.crc32(data) & 0xFFFFFFFF
    return struct.pack('<I', crc) + data


def main():
    if len(sys.argv) < 3:
        sys.exit(f'Usage: {sys.argv[0]} <input.env> <output.img> [env_size_hex]')
    src, dst = sys.argv[1], sys.argv[2]
    env_size = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x20000

    pairs = parse_env(src)
    img = build_img(pairs, env_size)

    with open(dst, 'wb') as f:
        f.write(img)

    print(f'wrote {len(img)} bytes to {dst}  '
          f'({len(pairs)} variables, CRC=0x{struct.unpack("<I", img[:4])[0]:08x})')


if __name__ == '__main__':
    main()
