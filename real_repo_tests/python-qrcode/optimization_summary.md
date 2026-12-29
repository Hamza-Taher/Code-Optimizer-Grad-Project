# Optimization summary

1 of 13 hotspots improved. All 2160 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `qrcode/image/pure.py`: `_palette` | 1.11x (1.05 to 1.19) | collect the items in a list instead of a generator |

## Warnings

- could not install: zest-releaser[recommended]>=9.2.0
- 112 test(s) are skipped on this machine, so they check nothing
- 15 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `qrcode/image/styles/colormasks.py:QRColorMask.interp_color` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/pure.py:PngImage._gradient_lines` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/_png_images.py:paint_rows` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/pure.py:_smooth_rows` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/pure.py:PngImage._styled_lines` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/_png_images.py:scanlines` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/pure.py:PngImage._gradient_ramp` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/_png_images.py:resize` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/pil.py:PilImage.draw_eye` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/_png_images.py:_opaque_resize.<locals>.horizontal` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/_png_images.py:_opaque_resize` | collect the items in a list instead of a generator | no measurable speedup |
| `qrcode/image/_png_images.py:decode` | build the constant `depths` once instead of on every call; build the constant `decode_table` once instead of on every call; collect the items in a list instead of a generator | no measurable speedup |

8 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `qrcode/image/styles/colormasks.py:QRColorMask.interp_color` | 10.4% | 1260264 | tried |
| `qrcode/main.py:_place_data` | 5.9% | 14110 | no known slow pattern |
| `qrcode/image/styles/colormasks.py:QRColorMask.extrap_color` | 5.1% | 816040 | no known slow pattern |
| `qrcode/image/styles/colormasks.py:QRColorMask.apply_mask` | 3.4% | 44 | no known slow pattern |
| `qrcode/image/styles/colormasks.py:QRColorMask.interp_num` | 2.2% | 3877192 | no known slow pattern |
| `qrcode/util.py:BitBuffer.put` | 2.0% | 514313 | no known slow pattern |
| `qrcode/image/pure.py:PngImage._gradient_lines` | 1.3% | 10532 | tried |
| `qrcode/util.py:_dark_bits` | 1.0% | 24915 | no known slow pattern |
| `qrcode/image/_png_images.py:paint_rows` | 1.0% | 10697 | tried |
| `qrcode/util.py:QRData.write` | 1.0% | 133524 | no known slow pattern |
| `qrcode/image/styles/colormasks.py:QRColorMask.extrap_num` | 0.9% | 2544520 | no known slow pattern |
| `qrcode/util.py:chunk_data_bits` | 0.8% | 492164 | no known slow pattern |
| `qrcode/image/pure.py:_palette` | 0.7% | 122434 | improved |
| `qrcode/util.py:fewest_bits` | 0.7% | 8449 | no known slow pattern |
| `qrcode/main.py:QRCode._split_items` | 0.7% | 3117 | no known slow pattern |

## Patch

```diff
--- a/qrcode/image/pure.py
+++ b/qrcode/image/pure.py
@@ -94,7 +94,7 @@
     for i in range(1, 15):
         a, b = (15 - i) * back[3], i * fill[3]
         if a + b:
-            rgb = tuple(round((a * back[c] + b * fill[c]) / (a + b)) for c in range(3))
+            rgb = tuple([round((a * back[c] + b * fill[c]) / (a + b)) for c in range(3)])
         else:
             rgb = back[:3]
         yield (*rgb, round((a + b) / 15))
```
