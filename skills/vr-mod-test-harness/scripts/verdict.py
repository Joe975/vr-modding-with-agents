"""How every script in this folder ends, so an agent reads them all the same way. Not run directly.

  0  VERDICT PASS          (or a query or measurement that ran)
  1  VERDICT FAIL          something was judged, and it is wrong
  2  VERDICT INCONCLUSIVE  it ran but couldn't judge
  2  ERROR                 it couldn't run (unreadable file, bad arguments)
"""
import sys

EXIT = {"PASS": 0, "FAIL": 1, "INCONCLUSIVE": 2}


def finish(word, reason, note=""):
    """Print the verdict line and return its exit code."""
    print(f"VERDICT {word} ({reason}){note}")
    return EXIT[word]


def guarded(work):
    """Run work() and return its exit code. A crash exits 2: Python's own exit code for one is 1,
    which would read as FAIL when nothing was judged."""
    if hasattr(sys.stdout, "reconfigure"):  # a piped Windows console can't print every character
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        return work()
    except Exception as error:
        print(f"ERROR {type(error).__name__}: {error}")
        return 2
