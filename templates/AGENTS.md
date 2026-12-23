# [Game] VR mod

Adds VR to [game] ([engine], [graphics API]) for [headset].
Project scope: [user's chosen modes and relevant publisher guidance; see RESEARCH.md].

## Before you change anything

- Read `STATUS.md` (the shared scratch pad; add a dated entry before you stop), `RESEARCH.md` and
  `CONTROLS.md` if they exist. Build on what's there; don't redo or undo another agent's work.
  Old handoff notes are historical: check the latest status before acting on them.
- Decisions, measurements and open issues go in versioned files with dates and run or commit IDs.
  Nothing should depend on chat history or private memory.

## Rules

Each of these is explained in the skill that covers it.

### Testing

- **Don't ask the human to check what you can check.** See the headset through the mod's own eye
  snapshots (or the headset mirror), drive the controllers with the test driver, and read the trace
  and logs. Ask for the headset only for feel and comfort.
- **But get a first headset look early.** Once stereo and the camera pass their checks, ask for five
  minutes in the headset before performance work, soak runs or new features.
- **Look, don't count.** A submission counter or a flat fallback isn't proof of stereo. Only
  VERDICT PASS from `frame_check.py`, `eye_freshness.py` and `upright_check.py` confirms an eye.
  INCONCLUSIVE means not checked.
- **Requested input isn't a game outcome.** Verify that the game accepted and performed the action.
- **Reproduce before you fix.** Every reported issue gets a check that fails before the fix and passes
  after. If you can't reproduce it, say what you'd need.
- **Never wave off a failing check.** Fix the check with a test, or write why the FAIL doesn't apply in
  the run log, before building on the result.
- **When scripts pass and the human still fails, record the human:** turn on the per-press controls
  recording for the next playtest instead of writing another script.
- **Soak before "ready"**, and put every crash in the crash ledger in `STATUS.md`.
- **Verdicts before evidence.** Every image and log you read is re-sent with every later request. Open
  one only when a check fails. Hand checks and per-issue work to fresh sub-agents or worktree sessions
  that report back verdicts and file paths.

### Running the game

- **One run owns the game install.** Other sessions don't launch the game or change the mod's files
  until that run ends.
- **Check the build you launch.** The launcher logs the mod binary's hash, refuses an installed copy
  that differs from the build under test, and removes the mod after every run, even on failure.
- **Pin the game build and fail closed.** An unknown build or mismatched bytes means no hook. If the
  headset suddenly shows nothing, check the exe's build first.
- **Nothing of the game's in the repo.** No decompiler output, disassembly, crash dumps or game data;
  byte patterns from game code are digests, never literals.

### Design

- **The human decides** what's fun, the project's scope and whether to publish. Write the decision
  down, and don't reverse it later.
- **Publisher rules are theirs to check.** Find dated official sources on mods, anti-cheat and online
  play, and flag what's uncertain. Record their decision in `RESEARCH.md` and `STATUS.md`. Don't impose
  a blanket offline-only rule or treat "it works" as publisher approval.
- **Discover what the game can do before choosing interactions.** Camera and input are separate
  decisions; record both in `CONTROLS.md`.
- Every tunable value (thresholds, offsets, angles) is a live setting, not a constant.
- **Rendering changes pass two gates:** correct stereo without any vendor SDK, and matched performance
  runs in real gameplay, not a test room. Register every broad workaround in `STATUS.md` when you add it.
- **Report kit faults, don't just work around them.** If a kit script or skill is wrong, fix it in
  both `.agents/skills/` and `.claude/skills/`, log it in `STATUS.md` under "Open issues" with the
  prefix `kit:`, and tell the human, who decides whether to report it to the kit's repo.

## Commands

Fill these in as the tooling gets built.

- Build: [command]
- Tests: [command]
- Launch a test run: [command, e.g. scripts/run.ps1 -DirectLaunch -Trace -Seconds 1200]
- Test driver: [command]
- Voice playtest: see the vr-playtest-loop skill

## Skills

- `vr-mod-research`: before writing any mod code.
- `vr-controls-design`: choosing the camera, input and interactions.
- `vr-mod-test-harness`: see, play and measure without the human. Holds both rendering gates.
- `vr-playtest-loop`: voice-recorded playtests, and turning complaints into proven fixes.
- `vr-mod-game-patches`: hooks, addresses, and porting the mod after a game update.
- `vr-mod-release`: the player package and the public repo, once the human decides to share.
