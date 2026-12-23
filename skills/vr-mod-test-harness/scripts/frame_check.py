"""Check VR eye captures and print a verdict, so the agent reads one line per check instead of
looking at the images.

  python frame_check.py left.png [right.png] [--ref golden.png] [--reject waiting.png ...]
                        [--near x0,y0,x1,y1 --far x0,y0,x1,y1] [--same-pose [--pose-offset PX]]

Checks, cheapest first:
  blank   every image has some contrast (catches black, white and flat loading frames)
  reject  no image looks like a known-bad reference (the runtime's waiting screen, a loading screen)
  ref     the left image looks like a golden capture taken at the same scripted pose
  stereo  the two eyes show the same scene, are not identical copies, and line up vertically
  depth   parts of the scene sit at different disparities; one disparity across the whole frame
          is a flat picture (a 2D panel, a mono image shown at one depth), not a rendered scene.
          Tiles are searched around the eyes' overall offset, so an asymmetric headset field of
          view doesn't push them out of reach. UNSURE when too few tiles match, or when the
          differences are small: a distant scene, a slanted panel and a warped mono image all look
          like that. Capture something within arm's reach, or prove depth with --near and --far
  near    with --near and --far (boxes as fractions of the image), the near box's disparity
          (left position minus right position, in source pixels) exceeds the far box's. A box
          that matches nothing in the other eye can't be judged (UNSURE)
  pose    with --same-pose, for eyes rendered from one pose (zero separation): every region of the
          two eyes lines up within --max-pose-px. A post effect that warps the finished image
          (lens distortion, a projection warp) shows here as a few pixels, often mirrored.
          Eyes that keep their headset's off-centre projections still sit apart as a whole: render
          both with one projection, or give the known distance as --pose-offset. It is where
          straight ahead lands in the left image minus where it lands in the right, each being
          width * -l / (r - l) for that eye's left and right half-angle tangents (l is negative).
          Work it out from the projections; a value read off the images would hide a warp

The last line is the verdict, with its exit code:
  0  VERDICT PASS          every check passed, and there was enough to judge
  1  VERDICT FAIL          a check failed
  2  VERDICT INCONCLUSIVE  nothing failed, but a check couldn't judge (UNSURE), one image can't
                           show stereo, or without --reject or --ref nothing tells the game's view
                           from another screen
  2  ERROR                 the script couldn't run (unreadable image, bad arguments)
On FAIL or INCONCLUSIVE it writes `<image>.preview.png` beside each image, downscaled to
--max-side (720 px by default), for the agent to look at. The thresholds are starting defaults:
calibrate them on your own captures.
"""
import argparse
import sys
from pathlib import Path

import numpy as np


def load_gray(path):
    from PIL import Image  # only the CLI needs Pillow; the checks work on arrays
    return np.asarray(Image.open(path).convert("L"), dtype=np.float64) / 255.0


def fit(gray, shape):
    """Area-average down by a whole factor, then nearest-sample to exactly `shape`."""
    factor = max(1, min(gray.shape[0] // shape[0], gray.shape[1] // shape[1]) // 2)
    h, w = (gray.shape[0] // factor) * factor, (gray.shape[1] // factor) * factor
    small = gray[:h, :w].reshape(h // factor, factor, w // factor, factor).mean((1, 3))
    rows = (np.arange(shape[0]) * small.shape[0] / shape[0]).astype(int)
    cols = (np.arange(shape[1]) * small.shape[1] / shape[1]).astype(int)
    return small[np.ix_(rows, cols)]


def working_shape(gray, long_side=256):
    h, w = gray.shape
    scale = long_side / max(h, w)
    return max(8, round(h * scale)), max(8, round(w * scale))


def contrast(gray):
    return float(gray.std())


def similarity(a, b, block=8):
    """Mean SSIM over non-overlapping blocks, after fitting both images to the same small size."""
    shape = working_shape(a)
    a, b = fit(a, shape), fit(b, shape)
    h, w = (shape[0] // block) * block, (shape[1] // block) * block
    A = a[:h, :w].reshape(h // block, block, w // block, block)
    B = b[:h, :w].reshape(h // block, block, w // block, block)
    ma, mb = A.mean((1, 3)), B.mean((1, 3))
    va, vb = A.var((1, 3)), B.var((1, 3))
    cov = ((A - ma[:, None, :, None]) * (B - mb[:, None, :, None])).mean((1, 3))
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    ssim = ((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma ** 2 + mb ** 2 + c1) * (va + vb + c2))
    return float(ssim.mean())


def correlation_peak(a, b):
    window = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
    fa = np.fft.fft2((a - a.mean()) * window)
    fb = np.fft.fft2((b - b.mean()) * window)
    cross = fa * np.conj(fb)
    peak = np.fft.ifft2(cross / (np.abs(cross) + 1e-12)).real
    y, x = np.unravel_index(np.argmax(peak), peak.shape)
    return peak, int(y), int(x)


def shift(a, b):
    """Phase correlation: (dx, dy) in pixels such that a is roughly b moved by (dx, dy)."""
    peak, y, x = correlation_peak(a, b)
    h, w = peak.shape
    return (x - w if x > w // 2 else x), (y - h if y > h // 2 else y)


def subpixel_shift(a, b):
    """As shift(), refined to a fraction of a pixel by a parabola through the peak's neighbours."""
    peak, y, x = correlation_peak(a, b)
    h, w = peak.shape

    def refine(before, at, after):
        bend = before - 2 * at + after
        return 0.0 if abs(bend) < 1e-12 else 0.5 * (before - after) / bend

    fx = x + refine(peak[y, (x - 1) % w], peak[y, x], peak[y, (x + 1) % w])
    fy = y + refine(peak[(y - 1) % h, x], peak[y, x], peak[(y + 1) % h, x])
    return (fx - w if fx > w / 2 else fx), (fy - h if fy > h / 2 else fy)


def parse_box(text):
    """'x0,y0,x1,y1' as fractions of the image (0-1)."""
    box = tuple(float(v) for v in text.split(","))
    if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        raise ValueError(f"box {text!r}: give x0,y0,x1,y1 as fractions with x0 < x1 and y0 < y1")
    return box


def aligned_correlation(a, b, dx, dy):
    """Correlation of a with b once b is moved by whole pixels (dx, dy), as shift() reports them."""
    h, w = a.shape
    x = a[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)]
    y = b[max(-dy, 0):h + min(-dy, 0), max(-dx, 0):w + min(-dx, 0)]
    return float(np.corrcoef(x.ravel(), y.ravel())[0, 1]) if x.size > 1 and x.std() and y.std() else 0.0


def region_shift(left, right, box, long_side=512, min_contrast=0.02, offset=0):
    """(dx, dy, match) of a box of the left eye against the right eye. dx and dy are in the left
    image's source pixels: dx is the left position minus the right position. match is the
    correlation with what was found there. The right eye is read `offset` pixels to the left of the
    box (the eyes' overall offset), because phase correlation can't measure a shift larger than half
    the box. None if the box has too little texture to tell or is mostly outside the right eye."""
    offset = round(offset)
    h, w = left.shape
    y0, y1, x0, x1 = round(box[1] * h), round(box[3] * h), round(box[0] * w), round(box[2] * w)
    lo, hi = max(x0, offset), min(x1, right.shape[1] + offset)
    if hi - lo < (x1 - x0) / 2:
        return None
    a, b = left[y0:y1, lo:hi], right[y0:y1, lo - offset:hi - offset]
    if min(a.shape) < 8 or min(b.shape) < 8 or a.std() < min_contrast or b.std() < min_contrast:
        return None
    factor = max(1, -(-max(a.shape) // long_side))  # whole-factor block means keep sub-pixel detail
    shape = (min(a.shape[0], b.shape[0]) // factor, min(a.shape[1], b.shape[1]) // factor)

    def down(g):
        g = g[:shape[0] * factor, :shape[1] * factor]
        return g.reshape(shape[0], factor, shape[1], factor).mean((1, 3))

    a, b = down(a), down(b)
    dx, dy = subpixel_shift(a, b)
    return dx * factor + offset, dy * factor, aligned_correlation(a, b, round(dx), round(dy))


def find_region(left, right, box, center, min_match, min_contrast=0.02, reach=0.15):
    """(dx, dy) of the best match for a box, searched in half-box steps up to `reach` of the frame
    width either side of `center`: something close sits further from the eyes' overall offset than a
    small box can measure in one go. None if nothing matches by min_match."""
    step = (box[2] - box[0]) / 2
    n = int(np.ceil(reach / step))
    found = [region_shift(left, right, box, min_contrast=min_contrast, offset=center + k * step * left.shape[1])
             for k in range(-n, n + 1)]
    best = max((s for s in found if s is not None), key=lambda s: s[2], default=None)
    return best[:2] if best is not None and best[2] >= min_match else None


def same_pose(left, right, grid=(3, 4), min_contrast=0.02, offset=0):
    """Shifts of a grid of regions between two eyes rendered from one pose: [(box, dx, dy)].
    `offset` is the eyes' overall offset, where the search starts."""
    found = []
    for row in range(grid[0]):
        for col in range(grid[1]):
            box = (col / grid[1], row / grid[0], (col + 1) / grid[1], (row + 1) / grid[0])
            s = region_shift(left, right, box, min_contrast=min_contrast, offset=offset)
            if s is not None:
                found.append((box, *s[:2]))
    return found


def stereo(left, right):
    shape = working_shape(left)
    l, r = fit(left, shape), fit(right, shape)
    dx, dy = shift(l, r)
    # Correlate after undoing the shift, so ordinary disparity doesn't read as a mismatch.
    corr = aligned_correlation(l, r, dx, dy)
    return {
        "identical": left.shape == right.shape and float(np.abs(left - right).max()) < 1 / 255,
        "corr": corr,
        "dx": dx / shape[1],
        "dy": dy / shape[0],
    }


def disparities(left, right, grid=(6, 8), min_contrast=0.02, min_match=0.6, center=0, max_dy=0.02):
    """Horizontal disparity, in the left image's source pixels, of each textured tile of the left
    eye that matches the right eye around `center` (the eyes' overall offset). Small tiles at source
    detail: a larger tile of floor holds a range of disparities and matches none of them."""
    found = []
    for row in range(grid[0]):
        for col in range(grid[1]):
            box = (col / grid[1], row / grid[0], (col + 1) / grid[1], (row + 1) / grid[0])
            s = find_region(left, right, box, center, min_match, min_contrast)
            if s is not None and abs(s[1]) <= max_dy * left.shape[0]:
                found.append(s[0])
    return found


def depth(found, min_px):
    """How many tiles sit at least min_px away from the median disparity."""
    return int((np.abs(np.asarray(found) - np.median(found)) >= min_px).sum()) if found else 0


def run_checks(images, ref=None, reject=(), min_contrast=0.02, min_ref=0.6, max_reject=0.85,
               min_corr=0.4, max_dy=0.02, min_depth_tiles=2, min_matched_tiles=16,
               near=None, far=None, min_near_far_px=1.0, same_pose_mode=False, max_pose_px=1.0,
               pose_offset=None, min_box_match=0.4):
    """images: {name: gray array}, first is the left eye. Returns [(ok, line)], where ok is True,
    False, or None when the check couldn't judge."""
    results = []
    for name, gray in images.items():
        c = contrast(gray)
        results.append((c >= min_contrast, f"blank   {name}: contrast {c:.3f} (min {min_contrast})"))
        for bad_name, bad in reject:
            s = similarity(gray, bad)
            results.append((s <= max_reject, f"reject  {name} vs {bad_name}: similarity {s:.2f} (max {max_reject})"))
    first_name, first = next(iter(images.items()))
    if ref is not None:
        s = similarity(first, ref[1])
        results.append((s >= min_ref, f"ref     {first_name} vs {ref[0]}: similarity {s:.2f} (min {min_ref})"))
    if len(images) == 2 and same_pose_mode:
        (_, left), (_, right) = images.items()
        around = pose_offset if pose_offset is not None else stereo(left, right)["dx"] * left.shape[1]
        expected = pose_offset or 0.0
        found = same_pose(left, right, min_contrast=min_contrast, offset=around)
        if not found:
            results.append((None, "pose    no region has enough texture to compare"))
        else:
            box, dx, dy = max(found, key=lambda f: max(abs(f[1] - expected), abs(f[2])))
            worst = max(abs(dx - expected), abs(dy))
            line = (f"pose    worst of {len(found)} regions dx {dx:+.2f} dy {dy:+.2f} px at "
                    f"x {box[0]:.2f}-{box[2]:.2f} y {box[1]:.2f}-{box[3]:.2f} "
                    f"(max {max_pose_px} px from dx {expected:+.2f} dy 0)")
            shifts = [f[1] for f in found]
            if (worst > max_pose_px and pose_offset is None and max(shifts) - min(shifts) <= max_pose_px
                    and max(abs(f[2]) for f in found) <= max_pose_px):
                line += (". Every region moved alike: if the eyes keep their own off-centre projections, "
                         "work out the offset from those and give it as --pose-offset")
            results.append((worst <= max_pose_px, line))
    elif len(images) == 2:
        (_, left), (_, right) = images.items()
        st = stereo(left, right)
        results.append((not st["identical"], "stereo  eyes are " + ("identical copies (mono?)" if st["identical"] else "different images")))
        results.append((st["corr"] >= min_corr, f"stereo  correlation {st['corr']:.2f} (min {min_corr})"))
        results.append((abs(st["dy"]) <= max_dy,
                        f"stereo  shift dx {st['dx']:+.3f} dy {st['dy']:+.3f} of frame (|dy| max {max_dy})"))
        around = st["dx"] * left.shape[1]
        near_ok = None
        if near is not None and far is not None:
            n, f = (find_region(left, right, box, around, min_box_match) for box in (near, far))
            if n is None or f is None:
                which = " and ".join(name for name, s in (("near", n), ("far", f)) if s is None)
                results.append((None, f"near    the {which} box has too little texture or matches nothing in "
                                      f"the right eye"))
            else:
                near_ok = bool(n[0] - f[0] >= min_near_far_px)
                results.append((near_ok,
                                f"near    near box disparity {n[0]:+.2f} px, far box {f[0]:+.2f} px "
                                f"(near must exceed far by {min_near_far_px} px)"))
        found = disparities(left, right, center=around, max_dy=max_dy)
        clear_px = max(left.shape) / 128  # nothing flat reaches this unless it is steeply slanted
        clear, slight = depth(found, clear_px), depth(found, clear_px / 4)
        if len(found) < min_matched_tiles:
            results.append((None, f"depth   only {len(found)} tiles matched (min {min_matched_tiles}): "
                                  f"can't tell depth"))
        elif clear >= min_depth_tiles or slight < min_depth_tiles:
            results.append((clear >= min_depth_tiles,
                            f"depth   {clear} of {len(found)} matched tiles {clear_px:.1f} px or more from the "
                            f"median disparity (min {min_depth_tiles})"
                            + ("" if clear >= min_depth_tiles else ": one flat picture")))
        else:
            results.append((True if near_ok else None,
                            f"depth   {slight} of {len(found)} matched tiles differ, but by under {clear_px:.1f} px: "
                            + ("the near and far boxes confirm depth" if near_ok else
                               "a distant scene, a slanted panel or a warp; put something close in view or "
                               "give --near and --far")))
    # Comparing numpy numbers gives np.False_, which `is False` misses: plain booleans only from here.
    return [(None if ok is None else bool(ok), line) for ok, line in results]


def verdict(results, images, ref=None, reject=()):
    """('PASS' | 'FAIL' | 'INCONCLUSIVE', reason)."""
    failed = sum(ok is False for ok, _ in results)
    if failed:
        return "FAIL", f"{failed} of {len(results)} checks"
    missing = [line.split()[0] + " couldn't judge" for ok, line in results if ok is None]
    if len(images) < 2:
        missing.append("one image can't show stereo: give both eyes")
    if ref is None and not reject:
        missing.append("nothing tells the game's view from another screen: add --reject <the runtime's "
                       "waiting screen> or --ref <golden capture>")
    if missing:
        passed = sum(ok is True for ok, _ in results)
        return "INCONCLUSIVE", f"{passed} checks passed, but " + "; ".join(missing)
    return "PASS", f"{len(results)} checks"


def write_preview(path, max_side):
    from PIL import Image
    out = Path(path).with_suffix(".preview.png")
    with Image.open(path) as image:
        image.thumbnail((max_side, max_side))
        image.save(out)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("images", nargs="+", type=Path, help="left eye, then optionally the right eye")
    parser.add_argument("--ref", type=Path, help="golden capture of the left eye at the same pose")
    parser.add_argument("--reject", type=Path, action="append", default=[], help="known-bad screen; repeatable")
    parser.add_argument("--max-side", type=int, default=720, help="preview size on failure")
    parser.add_argument("--min-contrast", type=float, default=0.02)
    parser.add_argument("--min-ref", type=float, default=0.6)
    parser.add_argument("--max-reject", type=float, default=0.85)
    parser.add_argument("--min-corr", type=float, default=0.4)
    parser.add_argument("--max-dy", type=float, default=0.02)
    parser.add_argument("--min-depth-tiles", type=int, default=2)
    parser.add_argument("--min-matched-tiles", type=int, default=16, help="of 48 tiles, to judge depth at all")
    parser.add_argument("--near", type=parse_box, help="box on something near the eyes: x0,y0,x1,y1 fractions")
    parser.add_argument("--far", type=parse_box, help="box on something far away: x0,y0,x1,y1 fractions")
    parser.add_argument("--min-near-far-px", type=float, default=1.0)
    parser.add_argument("--same-pose", action="store_true",
                        help="the eyes were rendered from one pose (zero separation): they must line up")
    parser.add_argument("--max-pose-px", type=float, default=1.0)
    parser.add_argument("--pose-offset", type=float, metavar="PX",
                        help="with --same-pose: known horizontal offset between the eyes' projections, in source pixels")
    args = parser.parse_args(argv)
    if len(args.images) > 2:
        parser.error("give one or two images")
    if (args.near is None) != (args.far is None):
        parser.error("give --near and --far together")
    if args.same_pose and args.near is not None:
        parser.error("--same-pose eyes have no depth to compare: use --near and --far on a normal pair")
    if args.pose_offset is not None and not args.same_pose:
        parser.error("--pose-offset only applies to --same-pose")
    if hasattr(sys.stdout, "reconfigure"):  # a piped Windows console can't print every character
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        labels = ["left", "right"] if len(args.images) == 2 else ["image"]
        images = {f"{label} {p.name}": load_gray(p) for label, p in zip(labels, args.images)}
        ref = (args.ref.name, load_gray(args.ref)) if args.ref else None
        reject = [(p.name, load_gray(p)) for p in args.reject]
        results = run_checks(
            images, ref=ref, reject=reject,
            min_contrast=args.min_contrast, min_ref=args.min_ref, max_reject=args.max_reject,
            min_corr=args.min_corr, max_dy=args.max_dy, min_depth_tiles=args.min_depth_tiles,
            min_matched_tiles=args.min_matched_tiles, near=args.near, far=args.far,
            min_near_far_px=args.min_near_far_px, same_pose_mode=args.same_pose,
            max_pose_px=args.max_pose_px, pose_offset=args.pose_offset)
        for ok, line in results:
            print({True: "PASS ", False: "FAIL ", None: "UNSURE "}[ok] + line)
        word, reason = verdict(results, images, ref, reject)
        if word == "PASS":
            print(f"VERDICT PASS ({reason})")
            return 0
        previews = [write_preview(p, args.max_side) for p in args.images]
        print(f"VERDICT {word} ({reason}). Previews: " + ", ".join(str(p) for p in previews))
        return 1 if word == "FAIL" else 2
    except Exception as error:  # a crash is not a FAIL: nothing was judged
        print(f"ERROR {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
