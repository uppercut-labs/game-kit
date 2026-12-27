# uppercut-retro-pixels

The pixel arithmetic that console ports keep retyping, as pure functions on bytes, integers and tuples: 16-bit colour formats, red/blue swap, the PSP block swizzle, the GameCube `RGBA8` tile layout the original Xbox texture swizzle and the PlayStation 2's texture memory (each with its inverse), run-length coding, palette ramps and padded palettes, and a glyph-atlas packer that writes the metrics as a C header. Standard library only; no Pillow, no numpy. Turning a PNG into RGBA bytes (and running ImageMagick or a texture converter) stays with the caller.

```sh
pip install uppercut-retro-pixels
```

Requires Python 3.10 or newer.

## Example

```python
from uppercut_retro_pixels import ARGB4444, RGB565, encode, nv2a_swizzle, pack, pack_gx_rgba8, swap_rb, swizzle

# One pixel, or a whole RGBA image, into a console format
value = encode(RGB565, 255, 128, 0)                       # 0xFC00
data = pack(ARGB4444, rgba_bytes, endian="little")        # two bytes a pixel

# PSP wants BGR565, laid out in 16-byte by 8-row blocks
psp = swizzle(pack(RGB565, rgba_bytes), row_bytes=64 * 2, height=64)
bgr = swap_rb(RGB565, value)                              # the same pixel as BGR565

# GameCube GX_TF_RGBA8 tiles, and an original Xbox A8R8G8B8 texture (pixels already in BGRA order)
gx = pack_gx_rgba8(rgba_bytes, 128, 128)
xbox = nv2a_swizzle(bgra_bytes, 128, 128)
```

## Formats

`RGB565`, `BGR565`, `ARGB4444`, `ABGR4444`, `ARGB1555`, `ABGR1555`, `RGBA5551` and `BGR555` are `PixelFormat` values; `FORMATS` maps names to them. A format lists where each channel sits in the 16-bit value, so other layouts are a one-line `PixelFormat(name, {"r": (shift, bits), ...})`.

| Function | What it does |
| --- | --- |
| `encode(fmt, r, g, b, a=255, *, rounding="truncate")` | Packs 8-bit channels into a 16-bit integer. `"truncate"` is a right shift; `"nearest"` picks the closest level. A 1-bit alpha is on from 128 in both modes. |
| `encode_unit(fmt, r, g, b, a=1.0)` | The same for channels given as floats in 0..1: clamped, scaled, rounded with Python's `round` and masked. |
| `decode(fmt, value, *, expand="replicate")` | Unpacks to `(r, g, b, a)`. `"replicate"` repeats the high bits into the low ones (`v << 3 \| v >> 2` for 5 bits); `"scale"` is `v * 255 // max`. A format with no alpha gives 255. |
| `swap_rb(fmt, value)` | Exchanges the red and blue fields. `swap_rb(RGB565, v)` is `v` read as `BGR565`, and `swap_rb(ARGB4444, v)` is `v` read as `ABGR4444`. |
| `pack(fmt, rgba, *, endian="little", rounding="truncate")` | RGBA bytes to packed pixels, two bytes each. |
| `unpack(fmt, data, *, endian="little", expand="replicate")` | Packed pixels to RGBA bytes. |

## Block layouts

| Function | What it does |
| --- | --- |
| `swizzle(data, row_bytes, height)` | Reorders a linear image into 16-byte by 8-row blocks, the PSP texture layout. `row_bytes` is a multiple of 16 and `height` a multiple of 8. Works for any pixel size, 4-bit included, because it counts bytes. |
| `unswizzle(data, row_bytes, height)` | The inverse. |
| `swizzle_items(items, width, height, *, block_width=8, block_height=8)` | The same reordering for a list of whole pixels. The default block fits 16-bit pixels; use `block_width=16` for 8-bit ones. |
| `pack_nibbles(indices)` / `unpack_nibbles(data)` | 4-bit indices, two to a byte, the first in the low nibble. |
| `morton_index(x, y, bits)` | The interleaved (twiddled) index Dreamcast textures use. |
| `pack_gx_rgba8(rgba, width, height)` | RGBA bytes to GameCube and Wii `GX_TF_RGBA8` texture data. Width and height are multiples of 4. |
| `unpack_gx_rgba8(data, width, height)` | The inverse, back to RGBA bytes. |
| `nv2a_swizzle(data, width, height, *, bytes_per_pixel=4)` | Reorders a linear image into the original Xbox (NV2A) swizzled texture layout. Width and height are powers of two, not necessarily equal. |
| `nv2a_unswizzle(data, width, height, *, bytes_per_pixel=4)` | The inverse. |
| `nv2a_index(x, y, width, height)` | The pixel position of `(x, y)` in that layout. |

In the PSP layout a byte at `(x, y)` lands at `((y // 8) * (row_bytes // 16) + x // 16) * 128 + (y % 8) * 16 + x % 16`.

`GX_TF_RGBA8` cuts the image into 4x4 tiles, left to right, then top to bottom. Each tile takes 64 bytes: the alpha and red of its 16 pixels in row order (`A R A R ...`), then their green and blue (`G B G B ...`). For a mipmapped texture, pack each level with its own call and write them one after another.

The NV2A layout interleaves the bits of x and y, x in the lowest bit, so a square texture is in Morton order (`nv2a_index(x, y, n, n) == morton_index(y, x, bits)`). When one side is longer, its extra high bits go on top: in an 8 by 2 texture the bits are x0, y0, x1, x2 from the lowest. Pixels are copied whole and their bytes are not reordered, so convert an `A8R8G8B8` texture to `BGRA` byte order before swizzling.

## PlayStation 2 textures

The arithmetic between an ordinary image and a texture on the console's Graphics Synthesizer (GS): alpha where 128 is opaque, palettes in the CSM1 order the hardware reads, and the layout of its memory, for uploads and for reading dumps.

```python
from uppercut_retro_pixels import GS_PAGE_BYTES, PSMCT32, PSMT8, GsRect, gs_read, gs_write, pack_gs_clut

# An 8-bit texture: its indices go up in reading order, and the GS swizzles them as they arrive.
clut = pack_gs_clut([(level, level, 255, 255) for level in range(256)])   # 1,024 bytes, CSM1 order, alpha 128

# The same kind of texture rearranged to upload as 32-bit color at half its size, which is faster on the console
index = bytes(range(256)) * 32                       # 128 by 64 pixels, one page
memory = bytearray(GS_PAGE_BYTES)
gs_write(memory, PSMT8, GsRect(128, 64, buffer_width=128), index)
colors = gs_read(memory, PSMCT32, GsRect(64, 32, buffer_width=64))
upload = b"".join(color.to_bytes(4, "little") for color in colors)
```

| Name | What it does |
| --- | --- |
| `gs_alpha(a)`, `alpha_from_gs(a)` | Alpha between 0..255 and the GS's 0..128. Halves round up, so nothing that shows becomes 0. |
| `csm1_index(i)`, `csm1_order(entries)` | Where a palette entry is stored, and a whole palette reordered. Both are their own inverse. |
| `pack_gs_clut(colors, *, size=256, depth=32)`, `unpack_gs_clut(data, *, depth=32)` | A palette of `(r, g, b, a)` colors to and from the bytes of a CLUT, at 32 or 16 bits an entry. |
| `pack_gs_rgba32(rgba)`, `unpack_gs_rgba32(data)` | True color: only the alpha changes. |
| `gs_address(gs_format, x, y, *, buffer_width, base_block=0)` | Where the GS keeps a pixel, in pixels of the format. |
| `gs_write(memory, gs_format, rect, pixels)`, `gs_read(memory, gs_format, rect)` | A rectangle of pixels into and out of the GS's memory, whole pages of 8,192 bytes. |
| `GsRect(width, height, buffer_width, base_block=0, x=0, y=0)` | The rectangle. `buffer_width` is in pixels and `base_block` in blocks of 256 bytes, as in the registers. |
| `PSMCT32`, `PSMCT16`, `PSMCT16S`, `PSMT8`, `PSMT4`, `GS_FORMATS` | The formats, each with its register code, size and page. |

`pack(ABGR1555, rgba)` makes PSMCT16 pixels, and `pack_nibbles` has the PSMT4 index order. The formats that share memory with another (PSMCT24, PSMT8H, PSMT4HL, PSMT4HH), the depth formats and CSM2 palettes are not covered. The layouts are checked against the published tables and against the formula texture tools use for the 32-bit upload; the tests draw nothing on a console or an emulator.

`gs_write` and `gs_read` go one pixel at a time. A program that reads thousands of rectangles from a dump should build its own table from `gs_address`.

## Run-length coding

A record is a one-byte count and a value of one or two bytes.

| Function | What it does |
| --- | --- |
| `rle_runs(values, *, max_run=255)` | `(count, value)` runs. |
| `rle_pack(values, *, value_bytes=1, endian="big", max_run=255)` | Bytes of `count, value` records. |
| `rle_unpack(data, *, value_bytes=1, endian="big", limit=None)` | The values back. A record cut off at the end is dropped; `limit` stops at that many values, so a dump with spare runs past the end of the image is trimmed. |
| `rle_unpack_hex(text, *, value_bytes=2, limit=None)` | The same for records logged as hexadecimal text (two digits of count, then the value), whitespace ignored. |
| `flatten(runs)` | Expands `(count, value)` runs. |

## Palettes

| Function | What it does |
| --- | --- |
| `ramp(stops, steps)` | `steps` colours evenly spaced through a list of `(r, g, b)` stops, ends included, rounded to the nearest integer. |
| `pad_palette(colors, size=256, fill=None)` | Exactly `size` colours; missing ones come from `fill(index)`, or black. |
| `palette_bytes(colors, size=256)` | Flat `r, g, b` bytes, zero-padded to `size` entries. |

## Glyph atlases

| Name | What it does |
| --- | --- |
| `Glyph(char, width, height, y_offset, advance, pixels)` | One glyph bitmap, RGBA bytes. A blank glyph has width and height 0. |
| `pack_glyphs(sets, atlas_width, atlas_height, *, margin=1)` | Shelf-packs the glyphs of one or more sets into an RGBA atlas and returns it with a `GlyphRect` (x, y, width, height, y_offset, advance) for each glyph. The sets share a cursor. Raises `ValueError` when the atlas is full. |
| `metrics_header(tables, *, atlas_width, atlas_height, first_char, last_char, ...)` | The C header: atlas size and character range as `#define`s, a glyph struct and one `static const` rectangle table per `(name, rects)`. Names, guard, integer types and include line are parameters. |
| `outlined_cell_atlas(rows_for, *, first=32, last=126, columns=16, cell_width=8, cell_height=12, ...)` | A texture of equal cells holding 1-bit glyph rows with a one-pixel outline, as pixel values the caller has already packed (`ink`, `outline`, `blank`). |

Fonts render from outside: the caller draws glyphs with ImageMagick, Pillow or a bitmap table and hands the RGBA bytes to `pack_glyphs`; a 5x7 table for `outlined_cell_atlas` comes from `bitmap-font` or `uppercut-pixel-art-sheets`.

## Errors

Every function raises `ValueError` for input it cannot use: a channel outside 0..255, an odd byte count, a size that is not a whole number of blocks, a palette over its size, an atlas that is full.

## Licence

MIT
