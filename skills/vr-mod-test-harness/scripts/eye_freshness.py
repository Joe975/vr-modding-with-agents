"""Check that each eye's image follows a moving head, not a stale image, and print a verdict.

  python eye_freshness.py --hold H1 H2 --move M1 M2
  python eye_freshness.py --hold H1-left H1-right H2-left H2-right --move M1-left M1-right M2-left M2-right
                          [--min-level 4] [--min-move 0.3] [--max-hold 0.25]

Static checks (frame_check.py, a golden comparison) pass a frozen eye: a stale image still looks
like the game. So take two captures while the view is held still (--hold, the noise control) and
two while a scripted head path moves the view (--move). Each capture is one side-by-side stereo
image (left eye on the left half) or a left and a right image; two images per option means
side-by-side, four means left, right, left, right. It shows that an eye updated between the
captures, not that it updates every frame.

Each eye is split into tiles (16 px at 256 px across). Only tiles with some texture count. Per eye:
  hold  share of tiles that changed by more than --min-level (0-255 levels) between the hold pair:
        scene motion, animation, temporal anti-aliasing
  move  share of tiles that changed between the move pair by --min-level more than the same tile
        changed in the hold pair
An eye is fresh when move is at least --min-move and at least twice hold. A tile measure, not
whole-image correlation: a frozen eye under a small head turn can still correlate highly with the
moved view, and a moving scene in the hold pair shows as tiles, not as a single number.

The last line is the verdict, with its exit code:
  0  VERDICT PASS          both eyes changed with the head clearly more than while held
  1  VERDICT FAIL          an eye didn't change with the head: frozen or stale
  2  VERDICT INCONCLUSIVE  no eye failed, but the hold pair changed a lot (scene motion: capture
                           somewhere quieter or pause the game), or an eye has too little texture
  2  ERROR                 the script couldn't run (unreadable image, wrong number of images)
Blank eyes have no texture to judge: frame_check.py's blank check covers them. The thresholds are
starting defaults: calibrate them on your own captures.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_check import load_gray  # noqa: E402
from tile_change import grid_shape, tile_contrast, tile_diffs  # noqa: E402

LONG_SIDE, TILE = 256, 16


def split_stereo(image):
    """(left, right) halves of a side-by-side stereo image."""
    half = image.shape[1] // 2
    return image[:, :half], image[:, half:2 * half]


def as_captures(images):
    """Two captures as [(left, right), (left, right)] from 2 side-by-side images or 4 eye images
    (left, right, left, right)."""
    if len(images) == 2:
        return [split_stereo(images[0]), split_stereo(images[1])]
    if len(images) == 4:
        return [(images[0], images[1]), (images[2], images[3])]
    raise ValueError(f"give 2 side-by-side images or 4 eye images (left, right, left, right), not {len(images)}")


def eye_change(hold, move, min_level=4.0, min_contrast=0.02, long_side=LONG_SIDE, tile=TILE):
    """One eye's {tiles, hold, move}: textured tiles, and the shares of them that changed while
    held and (beyond the hold change) while moving. hold and move are pairs of grey images."""
    shape = grid_shape(move[0], long_side, tile)
    dh = tile_diffs(hold[0], hold[1], shape, tile)
    dm = tile_diffs(move[0], move[1], shape, tile)
    textured = np.max([tile_contrast(img, shape, tile) for img in (*hold, *move)], axis=0) >= min_contrast
    n = int(textured.sum())
    if not n:
        return {"tiles": 0, "hold": 0.0, "move": 0.0}
    return {"tiles": n,
            "hold": float(((dh > min_level) & textured).sum() / n),
            "move": float(((dm > min_level) & (dm > dh + min_level) & textured).sum() / n)}


def measure(hold, move, **kw):
    """{eye: eye_change} for two hold captures and two move captures, each (left, right)."""
    return {eye: eye_change((hold[0][i], hold[1][i]), (move[0][i], move[1][i]), **kw)
            for i, eye in enumerate(("left", "right"))}


def judge(eyes, min_move=0.3, max_hold=0.25, min_tiles=8):
    """(verdict, reason, lines) for measure()'s result."""
    lines, failed, unsure = [], [], []
    for eye, m in eyes.items():
        lines.append(f"{eye:<6} move: {m['move']:.0%} of {m['tiles']} textured tiles changed beyond the hold pair "
                     f"(min {min_move:.0%} and twice hold); hold: {m['hold']:.0%} changed (max {max_hold:.0%})")
        if m["tiles"] < min_tiles:
            unsure.append(f"{eye} eye has only {m['tiles']} textured tiles (min {min_tiles})")
        elif m["move"] < min_move or m["move"] < 2 * m["hold"]:
            if m["hold"] > max_hold:
                unsure.append(f"{eye} eye's hold pair changed in {m['hold']:.0%} of tiles: the scene moves by itself")
            else:
                failed.append(f"{eye} eye changed in only {m['move']:.0%} of tiles with the head: frozen or stale")
        elif m["hold"] > max_hold:
            unsure.append(f"{eye} eye's hold pair changed in {m['hold']:.0%} of tiles: the scene moves by itself")
    if failed:
        return "FAIL", "; ".join(failed), lines
    if unsure:
        return "INCONCLUSIVE", "; ".join(unsure), lines
    return "PASS", "both eyes change with the head", lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hold", type=Path, nargs="+", required=True, help="two captures with the view held still")
    parser.add_argument("--move", type=Path, nargs="+", required=True, help="two captures while the head path moves the view")
    parser.add_argument("--min-level", type=float, default=4.0, help="tile change in 0-255 levels")
    parser.add_argument("--min-move", type=float, default=0.3, help="share of tiles that must change with the head")
    parser.add_argument("--max-hold", type=float, default=0.25, help="share of tiles the hold pair may change")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        hold = as_captures([load_gray(p) for p in args.hold])
        move = as_captures([load_gray(p) for p in args.move])
        word, reason, lines = judge(measure(hold, move, min_level=args.min_level),
                                    min_move=args.min_move, max_hold=args.max_hold)
    except Exception as error:  # a crash is not a FAIL: nothing was judged
        print(f"ERROR {type(error).__name__}: {error}")
        return 2
    print("\n".join(lines))
    print(f"VERDICT {word} ({reason})")
    return {"PASS": 0, "FAIL": 1}.get(word, 2)


if __name__ == "__main__":
    sys.exit(main())
