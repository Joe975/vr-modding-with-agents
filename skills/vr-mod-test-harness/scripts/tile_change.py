"""Count the tiles of an image that changed against a baseline by more than a noise pair changes,
and print a verdict.

  python tile_change.py baseline.png candidate.png --noise baseline2.png
                        [--expect same|changed] [--min-level 16] [--max-tiles 2]
                        [--box x0,y0,x1,y1] [--dark 20 --max-dark-rise 0.01]

Whole-image correlation hides a lost object: a building that vanishes from a wide view can leave
the correlation near 0.98. This splits both images into small tiles (12 px at 480 px across) and
compares each tile's mean colour change, in 0-255 levels.

  noise pair  --noise is a second capture of the baseline state (A/A). Animated things, temporal
              anti-aliasing and capture jitter change some tiles even when nothing is wrong; a
              tile counts as changed only when it changed by --min-level AND by --min-level more
              than the same tile changed in the noise pair.
  dark        with --dark LEVEL, also the share of pixels darker than LEVEL (0-255 luma) in each
              image. With --expect same, FAIL when the candidate's dark share rises by more than
              --max-dark-rise (plus however much the noise pair's rose): darkened patches.
  box         --box limits the comparison to part of the image (fractions), e.g. to leave out HUD.

Two uses:
  visibility  lock the eyes, capture, move the game's own camera away, capture again. Anything the
              game culls by its own camera vanishes from the locked eye view: --expect same.
  damage      the game's flat view with and without a hook installed, same pose: --expect same.
              --dark catches a hook that leaves darkened or missing patches.
With --expect changed, the candidate must differ (a toggle you expect to show on screen).

The last line is the verdict, with its exit code:
  0  VERDICT PASS          as expected: at most --max-tiles changed (same), or more did (changed)
  1  VERDICT FAIL          not as expected
  2  VERDICT INCONCLUSIVE  the baseline is flat, the noise pair changed most tiles, or the result
                           depends on noise and there was no --noise pair to rule it out
  2  ERROR                 the script couldn't run (unreadable image, bad arguments)
The thresholds are starting defaults: calibrate them on your own captures.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_check import fit, parse_box, working_shape  # noqa: E402

LONG_SIDE, TILE = 480, 12
LUMA = np.array([0.299, 0.587, 0.114])


def load_rgb(path):
    from PIL import Image  # only the CLI needs Pillow; the checks work on arrays
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.float64) / 255.0


def crop(img, box):
    """The part of a grey or colour image inside `box` (fractions x0,y0,x1,y1)."""
    h, w = img.shape[:2]
    return img[round(box[1] * h):round(box[3] * h), round(box[0] * w):round(box[2] * w)]


def gray(img):
    img = np.asarray(img, dtype=np.float64)
    return img @ LUMA if img.ndim == 3 else img


def fit_any(img, shape):
    """frame_check.fit for a grey (H, W) or colour (H, W, C) image."""
    img = np.asarray(img, dtype=np.float64)
    if img.ndim == 2:
        return fit(img, shape)
    return np.stack([fit(img[..., c], shape) for c in range(img.shape[2])], axis=-1)


def grid_shape(img, long_side=LONG_SIDE, tile=TILE):
    """Working shape for `img`, trimmed to whole tiles."""
    h, w = working_shape(gray(img), long_side)
    return max(tile, h // tile * tile), max(tile, w // tile * tile)


def tiles(img, shape, tile=TILE):
    """(rows, tile, cols, tile[, channels]) view of `img` fitted to `shape`."""
    a = fit_any(img, shape)
    return a.reshape(shape[0] // tile, tile, shape[1] // tile, tile, *a.shape[2:])


def tile_diffs(a, b, shape, tile=TILE):
    """Mean absolute change of each tile, in 0-255 levels (averaged over colour channels)."""
    d = np.abs(tiles(a, shape, tile) - tiles(b, shape, tile)) * 255
    return d.mean(axis=tuple(i for i in range(d.ndim) if i not in (0, 2)))


def tile_contrast(img, shape, tile=TILE):
    """Standard deviation of grey inside each tile, 0-1."""
    return tiles(gray(img), shape, tile).std(axis=(1, 3))


def correlation(a, b, shape):
    a, b = fit(gray(a), shape).ravel(), fit(gray(b), shape).ravel()
    return float(np.corrcoef(a, b)[0, 1]) if a.std() > 1e-9 and b.std() > 1e-9 else 0.0


def dark_share(img, level):
    """Share of pixels whose luma is below `level` (0-255)."""
    return float((gray(img) * 255 < level).mean())


def changed_box(mask):
    """Bounding box of the True tiles as fractions x0,y0,x1,y1, or None."""
    hits = np.argwhere(mask)
    if not len(hits):
        return None
    gh, gw = mask.shape
    return (float(hits[:, 1].min() / gw), float(hits[:, 0].min() / gh),
            float((hits[:, 1].max() + 1) / gw), float((hits[:, 0].max() + 1) / gh))


def judge(baseline, candidate, noise=None, expect="same", min_level=16.0, max_tiles=2, box=None,
          dark=None, max_dark_rise=0.01, max_noise_share=0.5, min_contrast=0.02,
          long_side=LONG_SIDE, tile=TILE):
    """Returns (verdict, reason, lines, numbers). Images are arrays in 0-1, grey or RGB, any size:
    the candidate and noise images are fitted to the baseline's working shape."""
    if expect not in ("same", "changed"):
        raise ValueError(f"expect must be 'same' or 'changed', not {expect!r}")
    if box is not None:
        baseline, candidate = crop(baseline, box), crop(candidate, box)
        noise = crop(noise, box) if noise is not None else None
    shape = grid_shape(baseline, long_side, tile)
    d = tile_diffs(baseline, candidate, shape, tile)
    dn = tile_diffs(baseline, noise, shape, tile) if noise is not None else np.zeros_like(d)
    changed = (d > min_level) & (d > dn + min_level)
    n_changed, n_noise = int(changed.sum()), int((dn > min_level).sum())
    numbers = {"tiles": int(d.size), "changed": n_changed, "changed_share": n_changed / d.size,
               "noise_tiles": n_noise if noise is not None else None,
               "correlation": correlation(baseline, candidate, shape), "box": changed_box(changed)}
    where = ""
    if numbers["box"]:
        where = " in x {0:.2f}-{2:.2f} y {1:.2f}-{3:.2f}".format(*numbers["box"])
    lines = [f"tiles   {n_changed} of {d.size} changed ({n_changed / d.size:.1%}) by more than {min_level:g} "
             f"levels{' beyond the noise pair' if noise is not None else ''}{where}; allowed {max_tiles}",
             f"noise   " + (f"{n_noise} tiles changed between the two baseline captures" if noise is not None
                           else "no noise pair (--noise): can't tell a real change from capture noise"),
             f"corr    whole-image correlation {numbers['correlation']:.3f} (for comparison; not judged)"]
    dark_risen = False
    if dark is not None:
        db, dc = dark_share(baseline, dark), dark_share(candidate, dark)
        dnoise = abs(dark_share(noise, dark) - db) if noise is not None else 0.0
        numbers.update(dark_baseline=db, dark_candidate=dc)
        dark_risen = dc - db > max_dark_rise + dnoise
        lines.append(f"dark    pixels below {dark:g} levels: baseline {db:.1%}, candidate {dc:.1%} "
                     f"(rise {dc - db:+.1%}; allowed {max_dark_rise:.1%} + noise pair {dnoise:.1%})")

    if float(tile_contrast(baseline, shape, tile).max()) < min_contrast:
        return "INCONCLUSIVE", "the baseline is flat: check the capture with frame_check.py", lines, numbers
    if noise is not None and n_noise > max_noise_share * d.size:
        return ("INCONCLUSIVE", f"the noise pair changed {n_noise} of {d.size} tiles: hold the scene still "
                f"between captures", lines, numbers)
    no_noise = "; give --noise (a second baseline capture) to rule out capture noise"
    if expect == "same":
        problems = []
        if n_changed > max_tiles:
            problems.append(f"{n_changed} tiles changed (max {max_tiles}){where}")
        if dark_risen:
            problems.append(f"dark share rose {numbers['dark_candidate'] - numbers['dark_baseline']:+.1%}")
        if not problems:
            return "PASS", f"{n_changed} tiles changed (max {max_tiles})", lines, numbers
        if noise is None:
            return "INCONCLUSIVE", "; ".join(problems) + no_noise, lines, numbers
        return "FAIL", "; ".join(problems), lines, numbers
    if n_changed <= max_tiles:
        return "FAIL", f"only {n_changed} tiles changed, expected more than {max_tiles}", lines, numbers
    if noise is None:
        return "INCONCLUSIVE", f"{n_changed} tiles changed" + no_noise, lines, numbers
    return "PASS", f"{n_changed} tiles changed (more than {max_tiles}){where}", lines, numbers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--noise", type=Path, help="a second capture of the baseline state (A/A)")
    parser.add_argument("--expect", choices=("same", "changed"), default="same")
    parser.add_argument("--min-level", type=float, default=16.0, help="tile change in 0-255 levels")
    parser.add_argument("--max-tiles", type=int, default=2, help="changed tiles still counted as the same")
    parser.add_argument("--box", type=parse_box, help="compare only this part: x0,y0,x1,y1 fractions")
    parser.add_argument("--dark", type=float, metavar="LEVEL", help="also measure the share of pixels below this luma (0-255)")
    parser.add_argument("--max-dark-rise", type=float, default=0.01, help="allowed rise in dark share (fraction)")
    parser.add_argument("--tile", type=int, default=TILE, help="tile size in working pixels")
    parser.add_argument("--long-side", type=int, default=LONG_SIDE, help="working size of the long side")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        word, reason, lines, _ = judge(
            load_rgb(args.baseline), load_rgb(args.candidate), load_rgb(args.noise) if args.noise else None,
            expect=args.expect, min_level=args.min_level, max_tiles=args.max_tiles, box=args.box,
            dark=args.dark, max_dark_rise=args.max_dark_rise, long_side=args.long_side, tile=args.tile)
    except Exception as error:  # a crash is not a FAIL: nothing was judged
        print(f"ERROR {type(error).__name__}: {error}")
        return 2
    print("\n".join(lines))
    print(f"VERDICT {word} (expect {args.expect}: {reason})")
    return {"PASS": 0, "FAIL": 1}.get(word, 2)


if __name__ == "__main__":
    sys.exit(main())
