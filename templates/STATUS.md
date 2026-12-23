# Status

The agents' scratch pad for this mod. Every session reads this first and adds a dated entry to the
Log (newest first) before it stops: what changed, the evidence (commit, run folder, test result),
and what's next. Keep the sections above the Log current. Keep it factual; it's how the next
session (or the other agent) picks up the work.

## Current state

- Runtime: [OpenXR (default) / OpenVR, and why]
- Stereo: [alternate-eye / same-frame]
- Camera mode(s): [embodied / cockpit / external / tabletop / other, per context]
- Input mode(s): [existing controls / tracked pointing / tracked interaction / mixed, per context]
- Capabilities and action mappings: [RESEARCH.md / CONTROLS.md; confirmed hooks and unknowns]
- Publisher guidance and chosen scope: [dated sources in RESEARCH.md; user decision and unknowns]
- Launch for testing: [command]
- Who owns the game install right now: [nobody / session, run folder, deadline]

## Rendering compatibility

What each row needs: `.agents/skills/vr-mod-test-harness/references/rendering-compatibility.md`.

- Minimum capabilities: [graphics API/features, formats, runtime and memory; confirmed or unknown]
- Evidence, one row per combination: [GPU/driver, runtime/headset, build, AA, actual size; image checks,
  recovery, performance, human comfort; run IDs; tested / experimental / untested / unsupported]
- Unsupported settings: [visible fallback and how stereo resumes]

## Rendering workarounds

One entry per broad workaround; link longer evidence rather than copying logs here.

- [ ] [ID and commit: what's disabled or forced, the fault it fixes, scope, A/B switch, cost per
  representative scene (unknown stays unknown), what would replace it, when to revisit]

## Performance and release evidence

What to measure: `.agents/skills/vr-mod-test-harness/references/performance.md`.

- Budgets and review triggers: [per scene]
- Results: [scene, matched A/B runs, frame times, delivered stereo, missing metrics]
- Package audit: [package hash, effective defaults, active workaround IDs, checks repeated, gaps]

## Waiting on the human

- [ ] First headset look (once stereo and the camera pass): [open / failed / passed, date, findings;
  tick only when passed]
- [ ] [Headset checks that need a person: what to launch, what to do, what to look for]

## Open issues

- [ ] [Issue: how to reproduce it, current evidence]

## Crash ledger

| Date | Signature (module+offset or error ID) | Run | Build and settings | Doing what | Linked issue |
|---|---|---|---|---|---|

## Log

### [YYYY-MM-DD] [agent]: [what this session did]

[What changed, with commit and run IDs. Tests run and results. Anything left half done.]
