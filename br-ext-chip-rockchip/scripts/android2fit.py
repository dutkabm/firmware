#!/usr/bin/env python3
"""
Convert an OpenIPC Rockchip Android boot image (ANDROID!) to a U-Boot FIT image.

The Luckfox SDK U-Boot (boot_fit command) expects a FIT image in the "boot" MTD
partition.  OpenIPC's kernel build produces an Android boot image instead.
boot_fit cannot find the "boot" partition on SPINAND via the rksfc block-device
interface (no GPT/MBR partition table) so it fails and the board enters rockusb.

This script:
  1. Extracts the ARM zImage from the Android image's kernel section.
  2. Extracts the DTB from the Rockchip RSCE resource section (second section).
  3. Generates a U-Boot FIT image (.its + mkimage) that boot_fit can load.

Usage:
  python3 android2fit.py <android_img> <fit_img> [--mkimage /path/to/mkimage]

Requires: mkimage (u-boot-tools).
"""

import argparse
import math
import os
import struct
import subprocess
import sys
import tempfile


# --------------------------------------------------------------------------- #
# Android boot image parsing
# --------------------------------------------------------------------------- #

def parse_android_header(data):
    """Return dict with key fields from Android v0 boot image header."""
    if data[:8] != b'ANDROID!':
        raise ValueError("Not an Android boot image (bad magic)")
    return {
        'kernel_size':   struct.unpack_from('<I', data, 8)[0],
        'kernel_addr':   struct.unpack_from('<I', data, 12)[0],
        'ramdisk_size':  struct.unpack_from('<I', data, 16)[0],
        'second_size':   struct.unpack_from('<I', data, 24)[0],
        'second_addr':   struct.unpack_from('<I', data, 28)[0],
        'page_size':     struct.unpack_from('<I', data, 36)[0],
        'cmdline':       data[64:64+512].split(b'\x00')[0].decode('ascii', 'replace'),
    }


def extract_sections(data, hdr):
    """Return (kernel_bytes, second_bytes)."""
    ps = hdr['page_size']
    kpages = math.ceil(hdr['kernel_size'] / ps)
    rpages = math.ceil(hdr['ramdisk_size'] / ps)

    koff = ps
    soff = (1 + kpages + rpages) * ps

    kernel = data[koff : koff + hdr['kernel_size']]
    second = data[soff : soff + hdr['second_size']] if hdr['second_size'] else b''
    return kernel, second


# --------------------------------------------------------------------------- #
# Rockchip RSCE resource image parsing
# --------------------------------------------------------------------------- #
#
# Format (all little-endian, 512-byte blocks):
#   Block 0: header
#     [0:4]   "RSCE"
#     [4:8]   version (u32)
#     [8]     block_size_in_512_units (u8) - typically 1
#     [9]     header_blocks (u8)          - typically 1
#     [10]    content_offset_blks (u8)    - typically 1
#     [11]    reserved (u8)
#     [12:16] entry_count (u32 LE)
#   Blocks 1..N: entries ("ENTR")
#     [0:4]   "ENTR"
#     [4:260] filename (null-terminated)
#     [260:264] block_addr (u32 LE) - block number of data within RSCE
#     [264:268] size_in_blocks (u32 LE)
#     [268:272] size_in_bytes (u32 LE)

RSCE_MAGIC = b'RSCE'
ENTR_MAGIC = b'ENTR'
RSCE_BLK   = 512


def parse_rsce(rsce_data):
    """Return list of (name, data_bytes) for each entry in the RSCE image."""
    if rsce_data[:4] != RSCE_MAGIC:
        raise ValueError(f"Not an RSCE resource image (magic={rsce_data[:4]!r})")

    entry_count = struct.unpack_from('<I', rsce_data, 12)[0]
    hdr_blocks  = rsce_data[9]

    entries = []
    for i in range(entry_count):
        entry_start = (hdr_blocks + i) * RSCE_BLK
        entry = rsce_data[entry_start : entry_start + RSCE_BLK]
        if entry[:4] != ENTR_MAGIC:
            # Entry might be at a fixed location without ENTR magic in older versions
            # Fall back: scan first 4 entries after header
            pass

        # Name starts at byte 4 (after ENTR magic)
        name_end = entry.find(b'\x00', 4)
        if name_end < 0:
            name_end = 260
        name = entry[4:name_end].decode('ascii', 'replace')

        # Entry layout (within 512-byte block):
        #   [0:4]    "ENTR" magic
        #   [4:260]  filename (null-padded, 256 bytes)
        #   [260:264] blk_addr - block number of data within RSCE file
        #   [264:268] size_bytes - size of data in bytes
        blk_addr   = struct.unpack_from('<I', entry, 260)[0]
        size_bytes = struct.unpack_from('<I', entry, 264)[0]

        data_off = blk_addr * RSCE_BLK
        file_data = rsce_data[data_off : data_off + size_bytes]
        entries.append((name, file_data))

    return entries


def extract_dtb_from_rsce(rsce_data):
    """Return the first .dtb entry from the RSCE image, or None."""
    try:
        entries = parse_rsce(rsce_data)
    except Exception as e:
        print(f"  [warn] RSCE parse failed: {e}", file=sys.stderr)
        return None

    for name, data in entries:
        if name.endswith('.dtb'):
            print(f"  Found DTB in RSCE: {name!r} ({len(data)} bytes)")
            return data
    return None


# --------------------------------------------------------------------------- #
# FIT image generation
# --------------------------------------------------------------------------- #

# Rockchip U-Boot (boot_fit) requires an EXTERNAL FIT image.
# fit_is_ext_type() in mach-rockchip/fit.c checks: fdt_totalsize(fit) < 4096.
# For internal FIT the FDT contains all image data (MBs) → check fails → "No fit blob".
# With -E -p 0x1000:  mkimage writes a tiny FIT FDT header (~1.5KB) and stores the
# kernel/DTB data AFTER the header (external), so fdt_totalsize < 4096 → check passes.
#
# Load addresses 0xffffff00 / 0xffffff01 are Rockchip "placeholder" addresses.
# fit_image_pre_process() replaces them at runtime from fdt_addr_r / kernel_addr_r.
FIT_ITS_TEMPLATE = """\
/dts-v1/;
/ {{
    description = "OpenIPC Linux kernel + FDT for {board}";
    #address-cells = <1>;

    images {{
        kernel {{
            description = "Linux kernel";
            data = /incbin/("{kernel_file}");
            type = "kernel";
            arch = "arm";
            os = "linux";
            compression = "none";
            load = <0xffffff01>;
            entry = <0xffffff01>;
            hash-1 {{ algo = "sha256"; }};
        }};

        fdt-1 {{
            description = "RV1103G Luckfox Pico Plus FDT";
            data = /incbin/("{dtb_file}");
            type = "flat_dt";
            arch = "arm";
            compression = "none";
            load = <0xffffff00>;
            hash-1 {{ algo = "sha256"; }};
        }};
    }};

    configurations {{
        default = "conf-1";
        conf-1 {{
            description = "OpenIPC boot configuration";
            kernel = "kernel";
            fdt = "fdt-1";
        }};
    }};
}};
"""


def create_fit(kernel_data, dtb_data, fit_path, mkimage, board="rv1103g-luckfox-pico-plus"):
    """Write external FIT image to fit_path using mkimage -E -p 0x1000."""
    with tempfile.TemporaryDirectory() as tmpdir:
        kernel_file = os.path.join(tmpdir, 'zImage')
        dtb_file    = os.path.join(tmpdir, 'board.dtb')
        its_file    = os.path.join(tmpdir, 'image.its')

        with open(kernel_file, 'wb') as f:
            f.write(kernel_data)
        with open(dtb_file, 'wb') as f:
            f.write(dtb_data)
        with open(its_file, 'w') as f:
            f.write(FIT_ITS_TEMPLATE.format(
                board=board,
                kernel_file=kernel_file,
                dtb_file=dtb_file,
            ))

        # -E: external data (FDT header only, data appended after)
        # -p 0x1000: pad FDT header to 4 KiB page before data
        # This keeps fdt_totalsize < 4096, satisfying Rockchip's fit_is_ext_type() check.
        cmd = [mkimage, '-f', its_file, '-E', '-p', '0x1000', fit_path]
        print(f"  Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(result.stdout)
            print(result.stderr, file=sys.stderr)
            raise RuntimeError(f"mkimage failed (exit {result.returncode})")
        print(result.stdout.strip())


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('android_img', help='Input Android boot image')
    ap.add_argument('fit_img',     help='Output FIT image path')
    ap.add_argument('--mkimage',   default='mkimage',
                    help='Path to mkimage (default: find in PATH)')
    args = ap.parse_args()

    print(f"android2fit: {args.android_img} → {args.fit_img}")

    with open(args.android_img, 'rb') as f:
        android_data = f.read()

    hdr = parse_android_header(android_data)
    print(f"  Android image: kernel={hdr['kernel_size']:#x}B  "
          f"second={hdr['second_size']:#x}B  page={hdr['page_size']}")

    kernel_bytes, second_bytes = extract_sections(android_data, hdr)
    print(f"  Extracted kernel: {len(kernel_bytes)} bytes")

    # Verify ARM zImage magic at offset 0x24
    if len(kernel_bytes) > 0x28:
        magic = struct.unpack_from('<I', kernel_bytes, 0x24)[0]
        if magic == 0x016f2818:
            print("  Kernel: ARM zImage (magic OK)")
        else:
            print(f"  Kernel: magic at 0x24 = {magic:#010x} (not standard zImage)")

    if not second_bytes:
        sys.exit("ERROR: Android image has no second section (expected RSCE resource with DTB)")

    dtb_bytes = extract_dtb_from_rsce(second_bytes)
    if dtb_bytes is None:
        sys.exit("ERROR: No .dtb file found in RSCE resource section")

    # Verify DTB magic
    if dtb_bytes[:4] == b'\xd0\r\xfe\xed':
        print(f"  DTB: FDT magic OK, {len(dtb_bytes)} bytes")
    else:
        print(f"  DTB: unexpected magic {dtb_bytes[:4].hex()}")

    # Locate mkimage
    mkimage = args.mkimage
    if mkimage == 'mkimage':
        import shutil, subprocess as _sp

        def _is_native(path):
            """Return True if the binary is a native (x86_64) ELF."""
            try:
                r = _sp.run(['file', path], capture_output=True, text=True)
                return 'x86-64' in r.stdout or 'x86_64' in r.stdout
            except Exception:
                return False

        # Prefer system mkimage, then Luckfox SDK, then Buildroot (ARM – won't run)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        br_out = os.path.join(script_dir, '..', '..', '..', 'output')
        lf_root = os.path.expanduser('~/Documents/projects/luckfox-pico')
        candidates = [
            shutil.which('mkimage') or '',
            os.path.join(lf_root, 'sysdrv/source/uboot/u-boot/tools/mkimage'),
            os.path.join(lf_root, 'sysdrv/source/uboot/rkbin/tools/mkimage'),
            os.path.join(br_out, 'host', 'bin', 'mkimage'),
        ]
        for candidate in candidates:
            candidate = os.path.normpath(candidate)
            if candidate and os.path.isfile(candidate) and _is_native(candidate):
                mkimage = candidate
                print(f"  Using mkimage: {mkimage}")
                break
        else:
            print("  WARNING: no native mkimage found in PATH or known locations")
            print("  Install with: sudo apt install u-boot-tools")
            sys.exit("ERROR: mkimage not found")

    print(f"  Generating FIT image (external, -E -p 0x1000) → {args.fit_img}")
    create_fit(
        kernel_data=kernel_bytes,
        dtb_data=dtb_bytes,
        fit_path=args.fit_img,
        mkimage=mkimage,
    )

    fit_size = os.path.getsize(args.fit_img)
    print(f"  FIT image: {fit_size} bytes ({fit_size//1024} KB)")
    print("android2fit: done")


if __name__ == '__main__':
    main()
