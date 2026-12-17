"""Check that a headset mirror eye is the right way up, by comparing it with the mod's own snapshot
of that eye taken at the same moment, and print a verdict.

  python upright_check.py mirror.png snapshot.png [--half left|right] [--margin 0.1] [--min-match 0.3]

A render target read back by the mod and the image the headset shows can disagree about which way
is up (texture origin conventions differ between graphics APIs). frame_check.py can't see an
upside-down eye: a flipped scene still has contrast, stereo and depth. This correlates the mirror
with the snapshot as-is, flipped top to bottom, flipped left to right and rotated half a turn,
each at the best small shift (up to --max-shift of the frame) and centre crop of the snapshot (all,
90% or 80% of it: a mirror often shows less of the eye than was rendered). Both images are fitted
to one small size first, so their resolutions and aspect ratios can differ.

--half takes the left or right half of a side-by-side mirror image.

The last line is the verdict, with its exit code:
  0  VERDICT PASS          the mirror matches the snapshot as-is better than any flip, by --margin
  1  VERDICT FAIL          a flipped snapshot matches better: upside down, mirrored or rotated
  2  VERDICT INCONCLUSIVE  nothing matches by --min-match (a flat image, a different scene or
                           moment), or the scene looks the same flipped (no orientation wins)
  2  ERROR                 the script couldn't run (unreadable image, bad arguments)
The thresholds are starting defaults: calibrate them on your own captures.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_check import fit, load_gray, working_shape  # noqa: E402

ORIENTATIONS = {
    "as-is": lambda a: a,
    "upside down": lambda a: a[::-1],
    "mirrored left-right": lambda a: a[:, ::-1],
    "rotated half a turn": lambda a: a[::-1, ::-1],
}


def best_correlation(a, b, max_shift=0.08):
    """Highest Pearson correlation of a with b over shifts up to max_shift of the frame."""
    h, w = a.shape
    reach_y, reach_x = int(h * max_shift), int(w * max_shift)
    best = None
    for dy in range(-reach_y, reach_y + 1):
        for dx in range(-reach_x, reach_x + 1):
            x = a[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)]
            y = b[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
            x, y = x - x.mean(), y - y.mean()
            norm = np.sqrt((x * x).sum() * (y * y).sum())
            if norm > 1e-9:
                score = float((x * y).sum() / norm)
                best = score if best is None else max(best, score)
    return 0.0 if best is None else best  # a flat image matches nothing


def centre_crop(img, scale):
    h, w = img.shape
    ch, cw = max(1, round(h * scale)), max(1, round(w * scale))
    return img[(h - ch) // 2:(h - ch) // 2 + ch, (w - cw) // 2:(w - cw) // 2 + cw]


def orientation_scores(mirror, snapshot, long_side=64, max_shift=0.08, scales=(1.0, 0.9, 0.8)):
    """{orientation: best correlation of the mirror with the snapshot in that orientation}, over
    small shifts and centre crops of the snapshot (a headset mirror often shows less of the eye)."""
    shape = working_shape(mirror, long_side)
    m = fit(mirror, shape)
    return {name: max(best_correlation(m, fit(centre_crop(turn(snapshot), s), shape), max_shift) for s in scales)
            for name, turn in ORIENTATIONS.items()}


def judge(scores, margin=0.1, min_match=0.3):
    """(verdict, reason) from orientation_scores()."""
    best = max(scores, key=scores.get)
    runner_up = max(v for k, v in scores.items() if k != best)
    if scores[best] < min_match:
        return "INCONCLUSIVE", f"no orientation matches the snapshot (best {scores[best]:.2f}, min {min_match})"
    if scores[best] - runner_up < margin:
        tied = [k for k, v in scores.items() if scores[best] - v < margin]
        return "INCONCLUSIVE", f"{' and '.join(tied)} match about equally (margin {margin}): the scene can't show which way is up"
    if best == "as-is":
        return "PASS", f"as-is {scores[best]:.2f}, next best {runner_up:.2f}"
    return "FAIL", f"the mirror is {best}: {best} {scores[best]:.2f}, as-is {scores['as-is']:.2f}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mirror", type=Path, help="the headset mirror image of one eye")
    parser.add_argument("snapshot", type=Path, help="the mod's own snapshot of the same eye at the same moment")
    parser.add_argument("--half", choices=("left", "right"), help="take this half of a side-by-side mirror image")
    parser.add_argument("--margin", type=float, default=0.1)
    parser.add_argument("--min-match", type=float, default=0.3)
    parser.add_argument("--max-shift", type=float, default=0.08, help="largest shift tried, as a fraction of the frame")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        mirror = load_gray(args.mirror)
        if args.half:
            half = mirror.shape[1] // 2
            mirror = mirror[:, :half] if args.half == "left" else mirror[:, half:2 * half]
        scores = orientation_scores(mirror, load_gray(args.snapshot), max_shift=args.max_shift)
        word, reason = judge(scores, args.margin, args.min_match)
    except Exception as error:  # a crash is not a FAIL: nothing was judged
        print(f"ERROR {type(error).__name__}: {error}")
        return 2
    print("match   " + ", ".join(f"{k} {v:.2f}" for k, v in scores.items()))
    print(f"VERDICT {word} ({reason})")
    return {"PASS": 0, "FAIL": 1}.get(word, 2)


if __name__ == "__main__":
    sys.exit(main())
