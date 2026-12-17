"""Judge an interleaved A/B performance study and print a verdict: accept B, reject it, or not
enough evidence.

  python ab_judge.py windows.csv [--metric fps|work] [--covariate COLUMN] [--aa]
                     [--min-gain 0.05] [--max-p95 0.03] [--min-share 0.75] [--min-pairs 3]

The input holds one measurement window per row, in the order they were taken: a CSV with a header
row (lines starting with # are skipped) or JSON lines, one object per window. Columns:
  arm        A (the baseline) or B (the change)
  fps        windows' delivered frame rate, or frame_ms (mean frame time); one is enough
  p95_ms     optional: 95th percentile frame time in the window
  wait_ms    optional: mean time per frame spent waiting on the runtime's frame pacing
  any other  numeric column can be named with --covariate (e.g. a count of active objects)
Record windows of equal length and alternate the arms (A B A B ..., or A B B A blocks).

Most scenes drift over a session (load builds up, things spawn, caches warm), so pooled A and B
means can point the wrong way. Each B window is judged against the mean of its nearest A windows
before and after it (one, at the ends), and each window counts once however many frames it held:
a faster window has more frames and must not get more votes. Changes are relative:
  fps    + is faster          p95    + is a slower tail
  work   frame - wait: the time the frame took apart from waiting for the runtime. A runtime that
         locks the rate to a fraction of the display refresh hides a speed-up in fps; work still
         shows it. --metric work judges the rate the work allows (1000 / work_ms) instead of fps.
  covariate  + is more of it in B. With --covariate, a median change above --max-covariate-change
         means the arms saw different scenes: INCONCLUSIVE.

Accept B when the median paired gain is at least --min-gain, the median p95 change is at most
--max-p95 (when p95_ms is recorded) and at least --min-share of the pairs are faster. The spread
is the median absolute deviation of the paired gains; when it is larger than both the median gain
and --min-gain, the study can't tell.

A/A: with --aa, or a file with only A windows (split alternately into two arms), the two arms are
the same build and the result is the bench's noise floor: the median absolute paired change. Use
it to set --min-gain. PASS means the noise floor is below --min-gain and the accept rule didn't
fire on identical builds.

The last line is the verdict, with its exit code:
  0  VERDICT PASS          accept B (A/A: the bench can resolve --min-gain)
  1  VERDICT FAIL          reject B: too small a gain, a worse tail or too few faster pairs
                           (A/A: the bench is too noisy for --min-gain)
  2  VERDICT INCONCLUSIVE  fewer than --min-pairs pairs, spread larger than the effect, or the
                           covariate differs between the arms
  2  ERROR                 the script couldn't run (unreadable file, missing columns)
The thresholds are starting defaults: set them for your project.
"""
import argparse
import csv
import io
import json
import math
import statistics
import sys
from pathlib import Path


def number(row, key, where):
    value = row.get(key)
    if value is None or str(value).strip() == "":
        return None
    try:
        value = float(value)
    except ValueError:
        raise ValueError(f"{where}: {key} is not a number: {value!r}") from None
    if not math.isfinite(value):
        raise ValueError(f"{where}: {key} is not finite")
    return value


def window(row, where, covariate=None):
    """One window as {arm, fps, frame_ms, p95_ms, wait_ms, work_ms, covariate}."""
    row = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    arm = str(row.get("arm", "")).strip().upper()
    if arm not in ("A", "B"):
        raise ValueError(f"{where}: arm must be A or B, not {row.get('arm')!r}")
    fps, frame_ms = number(row, "fps", where), number(row, "frame_ms", where)
    if fps is None and frame_ms is None:
        raise ValueError(f"{where}: needs fps or frame_ms")
    fps = fps if fps is not None else 1000 / frame_ms
    frame_ms = frame_ms if frame_ms is not None else 1000 / fps
    if fps <= 0 or frame_ms <= 0:
        raise ValueError(f"{where}: fps and frame_ms must be positive")
    w = {"arm": arm, "fps": fps, "frame_ms": frame_ms,
         "p95_ms": number(row, "p95_ms", where), "wait_ms": number(row, "wait_ms", where)}
    w["work_ms"] = frame_ms - w["wait_ms"] if w["wait_ms"] is not None else None
    if covariate:
        w["covariate"] = number(row, covariate.strip().lower(), where)
        if w["covariate"] is None:
            raise ValueError(f"{where}: no {covariate} value")
    return w


def parse(text, covariate=None):
    """Windows in order from CSV or JSON-lines text."""
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not lines:
        raise ValueError("no windows")
    if lines[0].lstrip().startswith("{"):
        rows = [json.loads(line) for line in lines]
    else:
        rows = list(csv.DictReader(io.StringIO("\n".join(lines))))
    return [window(row, f"window {i}", covariate) for i, row in enumerate(rows, 1)]


def read_windows(path, covariate=None):
    return parse(Path(path).read_text(encoding="utf-8-sig"), covariate)


def as_aa(windows):
    """An A-only study split alternately into two arms, labelled A and B."""
    return [dict(w, arm="AB"[i % 2]) for i, w in enumerate(windows)]


def rate(w, metric):
    if metric == "fps":
        return w["fps"]
    if w["work_ms"] is None or w["work_ms"] <= 0:
        raise ValueError("--metric work needs wait_ms in every window, smaller than the frame time")
    return 1000 / w["work_ms"]


def pairs(windows):
    """[(B index, [neighbouring A indices])]: the nearest A before and after each B window."""
    out = []
    a_at = [i for i, w in enumerate(windows) if w["arm"] == "A"]
    for i, w in enumerate(windows):
        if w["arm"] != "B":
            continue
        before = [j for j in a_at if j < i][-1:]
        after = [j for j in a_at if j > i][:1]
        if before or after:
            out.append((i, before + after))
    return out


def relative(windows, i, refs, value):
    """Relative change of value(B window) against the mean of value(A windows); None if missing."""
    b = value(windows[i])
    a = [value(windows[j]) for j in refs]
    if b is None or None in a:
        return None
    ref = sum(a) / len(a)
    return (b - ref) / ref if ref else None


def compare(windows, metric="fps", covariate=False):
    """Per-pair changes: [{b, refs, gain, fps, p95, work, covariate}], each relative or None."""
    out = []
    for i, refs in pairs(windows):
        out.append({
            "b": i, "refs": refs,
            "gain": relative(windows, i, refs, lambda w: rate(w, metric)),
            "fps": relative(windows, i, refs, lambda w: w["fps"]),
            "p95": relative(windows, i, refs, lambda w: w["p95_ms"]),
            "work": relative(windows, i, refs, lambda w: w["work_ms"]),
            "covariate": relative(windows, i, refs, lambda w: w["covariate"]) if covariate else None,
        })
    return out


def median_of(found, key):
    values = [p[key] for p in found if p[key] is not None]
    return statistics.median(values) if values else None


def summarise(found):
    gains = [p["gain"] for p in found]
    med = statistics.median(gains) if gains else None
    return {
        "pairs": len(found),
        "median_gain": med,
        "share_better": sum(g > 0 for g in gains) / len(gains) if gains else None,
        "spread": statistics.median(abs(g - med) for g in gains) if gains else None,
        "noise_floor": statistics.median(abs(g) for g in gains) if gains else None,
        "median_fps": median_of(found, "fps"),
        "median_p95": median_of(found, "p95"),
        "median_work": median_of(found, "work"),
        "median_covariate": median_of(found, "covariate"),
        "p95_complete": bool(found) and all(p["p95"] is not None for p in found),
    }


def judge(s, min_gain=0.05, max_p95=0.03, min_share=0.75, min_pairs=3, max_covariate_change=0.10, aa=False):
    """(verdict, reason) for summarise()'s result."""
    if s["pairs"] < min_pairs:
        return "INCONCLUSIVE", f"{s['pairs']} pairs (min {min_pairs}): record more interleaved windows"
    accept, problems = [], []
    if s["median_gain"] >= min_gain:
        accept.append(f"median gain {s['median_gain']:+.1%}")
    else:
        problems.append(f"median gain {s['median_gain']:+.1%} (min {min_gain:+.1%})")
    if s["share_better"] >= min_share:
        accept.append(f"{s['share_better']:.0%} of pairs faster")
    else:
        problems.append(f"{s['share_better']:.0%} of pairs faster (min {min_share:.0%})")
    if s["p95_complete"]:
        if s["median_p95"] <= max_p95:
            accept.append(f"p95 {s['median_p95']:+.1%}")
        else:
            problems.append(f"p95 frame time {s['median_p95']:+.1%} (max {max_p95:+.1%})")
    else:
        accept.append("p95 not recorded in every window: tail not checked")
    if aa:
        if not problems:
            return "FAIL", (f"identical builds pass the accept rule (median change {s['median_gain']:+.1%}): "
                            f"the bench is too noisy for --min-gain {min_gain:.1%}")
        if s["noise_floor"] >= min_gain:
            return "FAIL", (f"noise floor {s['noise_floor']:.1%} is at least --min-gain {min_gain:.1%}: "
                            f"the bench can't resolve that change")
        return "PASS", f"noise floor {s['noise_floor']:.1%} is below --min-gain {min_gain:.1%}"
    if s["median_covariate"] is not None and abs(s["median_covariate"]) > max_covariate_change:
        return "INCONCLUSIVE", (f"the covariate changed {s['median_covariate']:+.1%} between the arms "
                                f"(max {max_covariate_change:.0%}): the arms saw different scenes")
    if s["spread"] > max(abs(s["median_gain"]), min_gain):
        return "INCONCLUSIVE", (f"spread {s['spread']:.1%} is larger than the median gain {s['median_gain']:+.1%} "
                                f"and --min-gain {min_gain:.1%}: record more pairs or steady the scene")
    if problems:
        return "FAIL", "reject B: " + "; ".join(problems)
    return "PASS", "accept B: " + "; ".join(accept)


def report(windows, found, s, metric, covariate=None):
    """Lines for the pairs and the summary."""
    def pct(v):
        return "n/a" if v is None else f"{v:+.1%}"
    lines = []
    for n, p in enumerate(found, 1):
        parts = [f"{metric if metric == 'fps' else 'work rate'} {pct(p['gain'])}"]
        if metric != "fps":
            parts.append(f"fps {pct(p['fps'])}")
        parts.append(f"p95 {pct(p['p95'])}")
        if p["work"] is not None:
            parts.append(f"work {pct(p['work'])}")
        if covariate:
            parts.append(f"{covariate} {pct(p['covariate'])}")
        refs = ",".join(str(j + 1) for j in p["refs"])
        lines.append(f"pair {n:<3} B window {p['b'] + 1} vs A {refs}: " + ", ".join(parts))
    if not found:
        lines.append("median  no B window has an A window beside it")
    else:
        lines.append(f"median  gain {pct(s['median_gain'])} over {s['pairs']} pairs, "
                     f"{s['share_better']:.0%} faster, spread {s['spread']:.1%}, p95 {pct(s['median_p95'])}")
    if s["median_work"] is not None:
        lines.append(f"work    frame - wait: median change {pct(s['median_work'])} (- is less work per frame)")
    if covariate:
        lines.append(f"covar   {covariate}: median change {pct(s['median_covariate'])}")
    pooled = {arm: [w["fps"] for w in windows if w["arm"] == arm] for arm in "AB"}
    if pooled["A"] and pooled["B"]:
        a, b = statistics.mean(pooled["A"]), statistics.mean(pooled["B"])
        lines.append(f"pooled  A {a:.2f} fps, B {b:.2f} fps ({(b - a) / a:+.1%}): not judged, drift biases it")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("windows", type=Path, help="CSV or JSON-lines file of windows in time order")
    parser.add_argument("--metric", choices=("fps", "work"), default="fps")
    parser.add_argument("--covariate", help="numeric column that should match between the arms")
    parser.add_argument("--aa", action="store_true", help="A/A study: both arms are the same build; report the noise floor")
    parser.add_argument("--min-gain", type=float, default=0.05)
    parser.add_argument("--max-p95", type=float, default=0.03)
    parser.add_argument("--min-share", type=float, default=0.75)
    parser.add_argument("--min-pairs", type=int, default=3)
    parser.add_argument("--max-covariate-change", type=float, default=0.10)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        windows = read_windows(args.windows, args.covariate)
        aa = args.aa or all(w["arm"] == "A" for w in windows)
        if all(w["arm"] == "A" for w in windows):
            windows = as_aa(windows)
        found = compare(windows, args.metric, bool(args.covariate))
        s = summarise(found)
        word, reason = judge(s, args.min_gain, args.max_p95, args.min_share, args.min_pairs,
                             args.max_covariate_change, aa)
    except Exception as error:  # a crash is not a FAIL: nothing was judged
        print(f"ERROR {type(error).__name__}: {error}")
        return 2
    print("\n".join(report(windows, found, s, args.metric, args.covariate)))
    if aa and s["noise_floor"] is not None:
        print(f"A/A     noise floor {s['noise_floor']:.1%} (median absolute paired change)")
    if (args.metric == "fps" and s["median_work"] is not None and s["median_gain"] is not None
            and abs(s["median_gain"]) < args.min_gain <= abs(s["median_work"])):
        print("note    fps barely moved but work did: a runtime rate lock may hide the change; try --metric work")
    print(f"VERDICT {word} ({reason})")
    return {"PASS": 0, "FAIL": 1}.get(word, 2)


if __name__ == "__main__":
    sys.exit(main())
