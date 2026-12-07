#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["numpy", "pillow"]
# ///
"""Measure a UI screenshot. All coordinates and results are in points (pixels / scale).

Scale is detected from the image width (iPhone 3x and 2x captures) or passed with --scale.
Web screenshots are usually --scale 1 (or 2 on a retina capture).

  measure.py shot.png info                          size in px and pt, detected scale
  measure.py shot.png palette --top 12              most common colors with their share of the image
  measure.py shot.png color 24 80 215 400           hex color at (24,80) and (215,400)
  measure.py shot.png frame "button:20,800,390,52"  fill color and ink (text/icon) color inside a frame
  measure.py shot.png text "pill:150,820,120,36"   cap height of the text in a frame, and the font size it implies
  measure.py shot.png profile --row 300 [--x 0 430] runs of color along a line: edges, insets, separators, surfaces
  measure.py shot.png profile --col 215 [--y 0 932]
  measure.py shot.png radius "group:20,160,390,220" corner radius (CSS, and continuous for iOS) of a shape framed exactly
  measure.py shot.png bands [--x 0 430] [--y 100 300]  content bands inside a slice (background = the slice's edges)
  measure.py shot.png columns --y 120 300 [--x a b]    horizontal segments inside a row band
  measure.py shot.png crop 20 800 390 52 out.png    save a region (pt) as a reference crop (creates the folder)
  measure.py - contrast "#F9F9F7" "#151515"         WCAG contrast ratio of two colors

Captures that were downscaled (e.g. a 3x screenshot saved at 2x) blur hairlines to ~1.5 pt:
read separator colors from them, not separator widths.
"""
import os
import argparse
import json
from collections import Counter

try:
    import numpy as np
    from PIL import Image
except ImportError as missing:
    raise SystemExit(f"measure.py needs numpy and Pillow ({missing.name} is missing). "
                     "Install them with `python3 -m pip install numpy pillow`, "
                     "or run the script with `uv run scripts/measure.py ...`, which installs them on the fly.")

SCALE_BY_PIXEL_WIDTH = {
    1290: 3, 1320: 3, 1206: 3, 1179: 3, 1284: 3, 1170: 3, 1125: 3, 1242: 3, 1080: 3,
    860: 2, 828: 2, 750: 2, 780: 2, 786: 2, 806: 2,
}


def load_pixels(path, scale_override):
    image = Image.open(path).convert("RGB")
    pixels = np.asarray(image).astype(np.float64)
    scale = scale_override or SCALE_BY_PIXEL_WIDTH.get(pixels.shape[1], 1)
    return image, pixels, scale


def to_hex(rgb):
    return "#{:02X}{:02X}{:02X}".format(*(int(round(channel)) for channel in rgb))


def to_px(values, scale):
    return [int(round(value * scale)) for value in values]


def runs(mask):
    padded = np.concatenate([[False], mask, [False]])
    changes = np.flatnonzero(padded[1:] != padded[:-1])
    return list(zip(changes[::2], changes[1::2]))


def content_mask(strip, axis, tolerance):
    edges = np.concatenate([strip[:, :2].reshape(-1, 3), strip[:, -2:].reshape(-1, 3)])
    background = np.median(edges, axis=0)
    return (np.abs(strip - background).max(axis=2) > tolerance).any(axis=axis)


def describe_runs(mask, scale, min_points):
    segments = [(start, end) for start, end in runs(mask) if (end - start) / scale >= min_points]
    described = []
    for index, (start, end) in enumerate(segments):
        entry = {"start": round(start / scale, 1), "end": round(end / scale, 1), "size": round((end - start) / scale, 1)}
        if index:
            entry["gap_before"] = round((start - segments[index - 1][1]) / scale, 1)
        described.append(entry)
    return described


def common_colors(pixels, top):
    """Dominant colors: near-identical pixels are grouped so noise doesn't split a surface, but each group
    reports its most frequent exact color, so the hex is one you can copy."""
    flat = pixels.reshape(-1, 3).astype(int)
    exact = Counter(map(tuple, flat))
    buckets = {}
    for color, count in exact.items():
        key = tuple(channel // 4 for channel in color)
        share, best, best_count = buckets.get(key, (0, color, 0))
        buckets[key] = (share + count, color if count > best_count else best, max(count, best_count))
    total = flat.shape[0]
    ranked = sorted(buckets.values(), key=lambda bucket: -bucket[0])[:top]
    return [{"hex": to_hex(np.array(best)), "share": round(share / total, 4)} for share, best, _ in ranked]


def sample_colors(pixels, scale, coordinates):
    samples = []
    for x_pt, y_pt in zip(coordinates[::2], coordinates[1::2]):
        x, y = to_px([x_pt, y_pt], scale)
        patch = pixels[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2].reshape(-1, 3)
        samples.append({"x": x_pt, "y": y_pt, "hex": to_hex(np.median(patch, axis=0))})
    return samples


def parse_frame(spec, scale):
    label, frame = spec.split(":", 1) if ":" in spec else ("frame", spec)
    return label, to_px([float(value) for value in frame.split(",")], scale)


def most_common_exact(flat):
    """The most frequent exact color inside the most frequent 2-level bucket. Bucketing keeps a gradient or
    JPEG noise from splitting the fill into many rare colors; returning a real pixel keeps #FFFFFF exact."""
    packed = (flat[:, 0].astype(np.int64) << 16) | (flat[:, 1].astype(np.int64) << 8) | flat[:, 2].astype(np.int64)
    colors, counts = np.unique(packed, return_counts=True)
    buckets = ((colors >> 17) << 14) | (((colors >> 9) & 0x7F) << 7) | ((colors >> 1) & 0x7F)
    bucket_ids, bucket_index = np.unique(buckets, return_inverse=True)
    bucket_totals = np.bincount(bucket_index, weights=counts)
    in_top_bucket = bucket_index == np.argmax(bucket_totals)
    best = colors[in_top_bucket][np.argmax(counts[in_top_bucket])]
    return np.array([(best >> 16) & 0xFF, (best >> 8) & 0xFF, best & 0xFF], dtype=np.float64)


def fill_and_ink(patch):
    """Fill = most common color. Ink = the pixels farthest from the fill (the cores of strokes),
    not the anti-aliased edges, which blend toward the fill and read too light or too dark."""
    flat = patch.reshape(-1, 3)
    fill = most_common_exact(flat)
    distance = np.abs(flat - fill).sum(axis=1)
    if distance.max() < 8:
        return fill, fill, distance
    ink = np.median(flat[distance >= 0.85 * distance.max()], axis=0)
    return fill, ink, distance


def frame_colors(pixels, scale, spec):
    label, (x, y, w, h) = parse_frame(spec, scale)
    patch = pixels[y:y + h, x:x + w]
    if patch.size == 0:
        raise SystemExit(f"Frame {spec} is outside the image.")
    fill, ink, _ = fill_and_ink(patch)
    return {"label": label, "fill": to_hex(fill), "ink": to_hex(ink), "contrast": contrast(to_hex(fill), to_hex(ink))}


def text_metrics(pixels, scale, spec):
    """Rows and columns where a pixel is closer to the ink than to the fill (midpoint threshold)."""
    label, (x, y, w, h) = parse_frame(spec, scale)
    patch = pixels[y:y + h, x:x + w]
    fill, ink, _ = fill_and_ink(patch)
    span = np.abs(ink - fill).sum()
    if span < 8:
        return {"label": label, "error": "no text found: the frame is one flat color"}
    inked = np.abs(patch - fill).sum(axis=2) > span / 2
    rows, cols = np.flatnonzero(inked.any(axis=1)), np.flatnonzero(inked.any(axis=0))
    height = (rows[-1] - rows[0] + 1) / scale
    return {"label": label, "ink_box_pt": [round((x + cols[0]) / scale, 1), round((y + rows[0]) / scale, 1),
                                           round((cols[-1] - cols[0] + 1) / scale, 1), round(height, 1)],
            "fill": to_hex(fill), "ink": to_hex(ink),
            "note": "Frame one line of capitals or digits (no descenders) for cap height; font size ~ cap height / 0.70 for SF, Inter and most UI sans.",
            "font_size_if_caps_pt": round(height / 0.70, 1)}


def color_profile(pixels, scale, axis, at, span, tolerance):
    position = int(round(at * scale))
    line = pixels[position] if axis == "row" else pixels[:, position]
    start_px, end_px = to_px(span, scale) if span else (0, len(line))
    line = line[start_px:end_px]
    segments, run_start = [], 0
    for index in range(1, len(line) + 1):
        if index == len(line) or np.abs(line[index] - line[run_start]).max() > tolerance:
            segments.append((run_start, index))
            run_start = index
    result = []
    for begin, finish in segments:
        size = (finish - begin) / scale
        result.append({"start": round((start_px + begin) / scale, 1), "end": round((start_px + finish) / scale, 1),
                       "size": round(size, 1), "hex": to_hex(np.median(line[begin:finish], axis=0))})
    merged = [segment for segment in result if segment["size"] >= 0.5 or len(result) < 40]
    return merged


def corner_coverage(patch, inside, flip):
    """How much of each pixel the shape covers (0..1), oriented so the corner being measured is at [0, 0]."""
    oriented = patch[:, ::-1] if flip else patch
    outside = oriented[0, 0]
    span = inside - outside
    if np.abs(span).max() < 6:
        return None
    return np.clip(np.einsum("ijk,k->ij", oriented - outside, span) / float(np.dot(span, span)), 0, 1)


def missing_corner_area(coverage, size):
    """Area the rounded corner cuts out of a size x size box, in px^2.

    Each row is read from the outer edge inward until it reaches the row's own fill level, so text or icons
    inside the shape never count, and a top edge that sits on a fractional pixel compares against its own
    partial coverage. The left edge's partial column is the deficit of the last row, subtracted from all rows."""
    width = coverage.shape[1]
    middle = slice(int(width * 0.2), max(int(width * 0.8), int(width * 0.2) + 1))
    deficits = []
    for row in coverage[:size]:
        fill = row[middle].max()
        if fill < 0.05:
            deficits.append(0.0)
            continue
        deficit = 0.0
        for value in row[:size]:
            if value >= 0.98 * fill:
                break
            deficit += fill - value
        deficits.append(deficit)
    edge = deficits[-1]
    return sum(max(0.0, deficit - edge) for deficit in deficits)


def diagonal_inset(coverage, size):
    """Distance from the corner, along its diagonal, where the shape's edge crosses (px, sub-pixel)."""
    values = [float(coverage[step, step]) for step in range(size)]
    for step in range(1, len(values)):
        if values[step] >= 0.5 > values[step - 1]:
            fraction = (0.5 - values[step - 1]) / (values[step] - values[step - 1])
            return step - 1 + fraction + 0.5  # pixel centers sit at step + 0.5
    return 0.0 if values and values[0] >= 0.5 else None


def corner_radius(pixels, scale, spec):
    """Radius of a shape framed exactly by spec, from its two top corners.

    radius_pt fits a circle to the area each corner cuts away, r = sqrt(area / (1 - pi/4)). Anti-aliasing
    preserves area, so this is the CSS border-radius to within about 0.3 px on browser renders.
    continuous_pt reads the corner's diagonal instead (r = inset / (1 - 1/sqrt 2)); it is the CSS radius that
    best matches an iOS/macOS continuous corner, whose shoulder is softer than a circle's."""
    label, (x, y, w, h) = parse_frame(spec, scale)
    patch = pixels[y:y + h, x:x + w].astype(float)
    middle_row = patch[h // 2, int(w * 0.2):max(int(w * 0.8), int(w * 0.2) + 1)]
    inside = np.median(middle_row.reshape(-1, 3), axis=0)
    size = min(h, w) // 2
    coverages = [c for c in (corner_coverage(patch, inside, False), corner_coverage(patch, inside, True)) if c is not None]
    if not coverages or size < 2:
        return {"label": label, "error": "corner equals the fill: frame the shape exactly, including its edge"}
    area_px = float(np.mean([np.sqrt(missing_corner_area(c, size) / (1 - np.pi / 4)) for c in coverages]))
    insets = [inset for inset in (diagonal_inset(c, size) for c in coverages) if inset is not None]
    result = {"label": label, "radius_pt": round(area_px / scale, 1)}
    if insets:
        result["continuous_pt"] = round(float(np.mean(insets)) / (1 - 2 ** -0.5) / scale, 1)
    if area_px >= min(h, w) / 2 - 1.5:
        result.update(radius_pt=round(min(h, w) / 2 / scale, 1), capsule=True,
                      note="Capsule: the corners meet, so the radius is half the shorter side (CSS: border-radius: 999px).")
        result.pop("continuous_pt", None)
    else:
        result["note"] = ("radius_pt: the CSS border-radius, +-0.5 pt (web, Android, anything drawn with circular corners). "
                          "continuous_pt: use it instead for iOS/macOS continuous corners (squircles).")
    return result


def relative_luminance(hex_color):
    channels = [int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first, second):
    lighter, darker = sorted([relative_luminance(first), relative_luminance(second)], reverse=True)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", help="screenshot path, or - for contrast")
    parser.add_argument("command", choices=["info", "palette", "color", "frame", "text", "profile", "radius", "bands", "columns", "crop", "contrast"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--x", nargs=2, type=float, help="bands: only look at this horizontal slice (pt)")
    parser.add_argument("--y", nargs=2, type=float, help="columns: the row band to segment; bands/profile --col: vertical slice (pt)")
    parser.add_argument("--row", type=float, help="profile: the y of a horizontal line (pt)")
    parser.add_argument("--col", type=float, help="profile: the x of a vertical line (pt)")
    parser.add_argument("--tolerance", type=int, default=12, help="max channel difference still counted as background")
    parser.add_argument("--min", type=float, default=1.0, help="ignore runs shorter than this (pt)")
    parser.add_argument("--top", type=int, default=12)
    parser.add_argument("--scale", type=float)
    options = parser.parse_args()

    if options.command == "contrast":
        first, second = options.args
        print(json.dumps({"pair": [first, second], "ratio": contrast(first, second)}))
        return

    image, pixels, scale = load_pixels(options.image, options.scale)
    header = {"image": options.image, "scale": scale,
              "size_px": [pixels.shape[1], pixels.shape[0]],
              "size_pt": [round(pixels.shape[1] / scale, 1), round(pixels.shape[0] / scale, 1)]}

    if options.command == "info":
        body = {}
    elif options.command == "palette":
        body = {"palette": common_colors(pixels, options.top)}
    elif options.command == "color":
        body = {"colors": sample_colors(pixels, scale, [float(value) for value in options.args])}
    elif options.command == "frame":
        body = {"frames": [frame_colors(pixels, scale, spec) for spec in options.args]}
    elif options.command == "text":
        body = {"text": [text_metrics(pixels, scale, spec) for spec in options.args]}
    elif options.command == "radius":
        body = {"radius": [corner_radius(pixels, scale, spec) for spec in options.args]}
    elif options.command == "profile":
        if (options.row is None) == (options.col is None):
            raise SystemExit("profile needs exactly one of --row y or --col x (pt)")
        axis, at, span = ("row", options.row, options.x) if options.row is not None else ("col", options.col, options.y)
        body = {"profile": color_profile(pixels, scale, axis, at, span, max(options.tolerance // 2, 3))}
    elif options.command == "bands":
        x0, x1 = to_px(options.x, scale) if options.x else (0, pixels.shape[1])
        y0, y1 = to_px(options.y, scale) if options.y else (0, pixels.shape[0])
        offset = y0 / scale
        bands = describe_runs(content_mask(pixels[y0:y1, x0:x1], 1, options.tolerance), scale, options.min)
        for band in bands:
            band["start"], band["end"] = round(band["start"] + offset, 1), round(band["end"] + offset, 1)
        body = {"bands": bands}
    elif options.command == "columns":
        if not options.y:
            raise SystemExit("columns needs --y top bottom (pt)")
        y0, y1 = to_px(options.y, scale)
        x0, x1 = to_px(options.x, scale) if options.x else (0, pixels.shape[1])
        offset = x0 / scale
        columns = describe_runs(content_mask(pixels[y0:y1, x0:x1].transpose(1, 0, 2), 1, options.tolerance), scale, options.min)
        for column in columns:
            column["start"], column["end"] = round(column["start"] + offset, 1), round(column["end"] + offset, 1)
        body = {"columns": columns}
    else:
        if len(options.args) != 5:
            raise SystemExit("crop needs: x y w h out.png (pt)")
        x, y, w, h = to_px([float(value) for value in options.args[:4]], scale)
        if os.path.dirname(options.args[4]):
            os.makedirs(os.path.dirname(options.args[4]), exist_ok=True)
        image.crop((x, y, x + w, y + h)).save(options.args[4])
        body = {"crop": options.args[4], "box_px": [x, y, w, h]}
    print(json.dumps({**header, **body}, indent=2))


if __name__ == "__main__":
    main()
