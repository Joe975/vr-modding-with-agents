---
name: vr-playtest-loop
description: Run a voice-recorded VR playtest and turn the human's spoken complaints into reproduced, fixed and proven work items. Use when the human is about to playtest in the headset, says "record my feedback", "process the playtest", or hands over playtest notes.
---

# VR playtest loop

1. The human plays with the mic recording and complains about everything that's wrong.
2. For each complaint, make sure you can reproduce it (test driver, eye snapshots, trace; see the
   vr-mod-test-harness skill). If you can't, come back to the human for guidance.
3. Fix it and prove the fix against your own reproduction.
4. The human goes back in only to check it feels right, after a batch of fixes rather than each one.

**Get the first look early.** As soon as stereo and the basic camera (and aim, if the mod tracks
it) pass their checks, ask for a five-minute headset check, before performance tuning, soak
runs, crash hunts or more features. Scale, held objects that don't match the hands, the HUD and
comfort are seen in seconds by a person and missed by every automated check, and they change what
later measurements mean. Record the check as a gate in `STATUS.md` ("first headset look: passed,
date, findings"). A look that found something wrong leaves the gate open: fix that and ask for
another. Don't spend hours of unattended work past it while it's open.

## Recording

`scripts/voice_capture.py` (in this skill's folder, e.g. `.agents/skills/vr-playtest-loop/scripts/`)
records the mic for the whole session, keeps the full WAV, and appends timestamped faster-whisper
lines to `transcript.md`. Transcription runs locally on the CPU and never needs the network once the
model is downloaded.

One-time setup, from the mod repo's venv:

```
python -m pip install -r .agents/skills/vr-playtest-loop/scripts/requirements.txt
python -c "from faster_whisper import WhisperModel; WhisperModel('small.en', device='cpu', compute_type='int8')"
```

The second line downloads the `small.en` model (a few hundred MB) into the Hugging Face cache. Ask
the human before running it.

Each session:

```
python .agents/skills/vr-playtest-loop/scripts/voice_capture.py --list-devices
python .agents/skills/vr-playtest-loop/scripts/voice_capture.py --device "[mic name]" --out [absolute path]/sessions/session-YYYYMMDD_HHMM
```

- `--device` matches part of the microphone's name or its index ("Valve" picks a Valve Index
  headset mic). `--out` must be an absolute path to a new folder.
- Start it as a background task you'll be notified about, and confirm it printed `LISTENING`
  before telling the human to start.
- It closes when the human says only "go ahead", when a `STOP` file appears in the session folder,
  or at the time limit: an hour, unless `--seconds` sets a longer one. Humans forget the phrase: use
  the STOP file to close it yourself, and wait for `CLOSED` before reading the transcript, because
  the last remarks are still being transcribed.

### Record the controls too

Voice says what felt wrong; a controls recording says what happened. Give the mod an opt-in,
per-session recorder of every press, as one chain per press: controller pose and buttons, analog
values and arming state, the ray and what it hit, what the mod sent the game (pixel, mouse or pad
event) and what the game accepted, read back from the game's own state. Keep it on in local
playtest builds and force it off in public ones.

- **Measure from intent to outcome.** Score error from where the player pointed to what the game
  actually did. An error between two of the mod's own intermediate values can sit near zero while
  every order lands metres away.
- **When scripts pass and the human still fails, record the human** instead of writing another
  script. One recorded session can end a bug that survived several rounds of scripted fixes: a
  pattern (every large miss on a frame where the camera moved) shows up at once.
- **Count the presses that did nothing**, with a reason for each refusal, and read that list before the
  complaints. In one battle session 39% of trigger pulls had no effect, and nobody
  had reported it. The list led to a card that trapped the player and to icons they kept pressing.
- **Archive each session's logs before the next launch.** Many mod loaders overwrite their log on
  every start, so the launcher should copy the log, trace and recording into the session folder
  when the game exits, and refuse to start over an unarchived human session.

## Lining it up with the game

`scripts/interleave.py` merges the transcript with the mod's log or trace by time, and attaches
the game events before each note. A trace's times are relative to its run, so its header needs
the wall-clock `start` (see the trace reference in the test-harness skill); the script stops
with an error rather than guess. It exits 1 when the transcript has no notes.

```
python .agents/skills/vr-playtest-loop/scripts/interleave.py [session]/transcript.md [mod log] --context 15 > timeline.md
```

Now "the gun's aiming low" sits next to an aim/hit event, or "the lever didn't move" next to an
interaction request and the unchanged puzzle state. Record the active context (on foot, vehicle,
menu, etc.) so the same binding's different uses aren't confused. Expect transcription errors
and off-topic chatter; the timestamps matter more than the words.

Start each session's note with a table: time, what the human said, what the run shows at that
moment. Complaints seconds apart need not share a cause, so keep them apart until the run says
otherwise.

## Turning notes into work

For each note: reproduce it without the human (a test driver script, eye snapshots, the trace),
show it failing, fix it, and show it passing. Record each one in `STATUS.md`.

If an issue can't be reproduced, either the harness has a gap to fix, or the note needs a better
description from the human. Say which, and what you'd need.

- **Label what's proven.** Mark each finding proven (a log, trace or test shows it), inferred, or
  unknown. A later reader will otherwise build on a guess.
- **Don't close a report as "by design" from reading the design.** If the human reports something
  the rules say is intended, prove from the run which state the game was really in. The rule may
  be right and the mod's idea of the state wrong.
- **A repeat report the trace can't explain means the trace has a gap.** Fix the gap in the same
  pass, even if the bug stays open, so the next occurrence is evidence. Don't set a threshold from
  an event the trace never measured.
- **Give every fix not proven in the game a live check:** what to do, and which log line or value
  should show it worked. Keep "built, not played" visible in `STATUS.md` until the human has tried it.
- **Where a fix changes the feel, offer options with their costs** and let the human pick. Note the
  choice beside the evidence, so a later fix doesn't quietly reverse it.
- **Prove the controls by finishing the game's core loop with them.** Before calling a control
  scheme done, have an agent complete a real session using only the VR controls: a whole match, a
  level, a puzzle chain, whatever the game's unit of play is, against an easy setting. Keep a table
  of evidence per control (the game's accepted outcome, not the mod's request). It finds input bugs
  that single-action tests miss.

## Splitting the work

A long session that does everything itself carries every screenshot, log and file it has read
into every later request. The same goes outside the loop: start a new session for each new feature
or unrelated change. Keep the coordinating session small:

- **One orchestrator** holds the complaint list in `STATUS.md`, decides the order, and owns the
  game install and headset. It doesn't read code, traces or images itself.
- **One worker per complaint or feature**, each in its own git worktree with a fresh context. The
  worker reproduces, fixes and proves its one item, commits, and reports back a few lines:
  verdict, commit, the evidence file paths and anything it needs from the human.
- **Checks go to throwaway contexts too.** Launch, run the scenario, read `frame_check.py` and
  `check_expect.py`, and return the verdict lines. If a worker needs to look at an image, it
  looks at the failure preview, in its own context.
- **One run at a time.** Worktrees are separate, but the game install, the runtime and the headset
  are shared. The orchestrator queues runs (or workers take a lock file) and every run removes
  the mod afterwards. When the lock blocks a run the human is waiting for, say who holds it and
  ask whether to wait, take over or stop; don't sit out a long timeout in silence.
- **After a playtest, work from the evidence first.** A session's complaints can go to parallel
  workers using only its logs, trace and code, with none launching the game. Merge them, run every
  test on the merged build, then do the live checks one at a time.
- **Workers write progress as they go.** Each long-running worker keeps a short progress file
  (outside git, in the run or build folder) updated at every milestone: what it's doing, last
  result, what's next. The orchestrator answers "how's it going?" from those, and re-checks a
  worker's final claims (commit, tests, clean game folder) itself before relaying them.

When a worker's report doesn't settle it, the orchestrator asks that worker a follow-up question
rather than reading the evidence itself.

## Guards, not one-off fixes

After a few playtests, fixes tend to arrive one screen at a time: this menu, that loading screen,
this cutscene. Each is proven against its own reproduction, and the next playtest finds the next
one. When that happens, stop and sort the recent fixes into families, then build one shared guard
per family that would have caught the next case. Prove each guard changes no existing decision
(sweep every input combination against the old rules) before switching consumers to it.
Families that recur in VR mods:

- **What is on screen.** Gameplay, menu, loading, cutscene, photo mode: if several parts of the
  mod each read the game's raw state flags their own way, a new flag combination is gameplay to
  some and a menu to others. Put one classifier in front of the flags. Unknown bits don't change
  the mode; log each new mask the first time it's seen.
- **The headset always shows something.** Stereo when the mod can produce it, the flat game on a
  panel whenever it isn't flowing (a short stall, e.g. 500 ms, is enough), never the runtime's
  waiting screen.
- **Stereo stops for good.** If every recovery is a special case, stopping is the default. Add a
  last rung that resets the whole stereo stack to its startup state without needing the cause,
  once it has been stopped a few seconds and no load is in progress, with a budget (e.g. three
  restarts in ten minutes) before it gives up for the session. Prove it by suspending the test game's
  render thread for longer than the mod's timeout: one 0.9 s stall turned VR off until a restart.
  Also guard the other way stereo disappears: nothing stopped, but readiness refusing every job for a
  player-state reason.
- **Gates that refuse while a state is unknown.** Each is a deadlock risk when the refused action
  is what would resolve the state (a draw that would tell you which weapon is held; a trigger that
  never fires for an unrecognised weapon). One rule: refuse a brief unknown, then act on the best
  default after a grace period (2 s is a start).
- **Checks tighter than the game's data.** A strict validity check can refuse harmless data during
  a rare animation. A world matrix that must be rigid to 1e-4 fails on a tiny uniform scale, and
  stereo stands down for seconds. Accept the harmless shape (equal-length axes at right angles,
  scale 0.8-1.25), divide it out, keep refusing the rest (shear, mirrors) and count how often each
  case fires.
- **Tables keyed by per-level game objects.** They fill after enough level loads and then refuse
  the player's own objects. Evict the least recently seen row once it's stale; never evict live
  rows.
- **Timers that outlived their cause.** A hold added while chasing a bug often stays after the real
  cause is found, costing a degraded view every time it fires and hiding the next cause. Audit
  them: what each was for, whether the cause is known now, and a switch to test without it.
- **Controls that can't reach an action.** A test presses every controller input in each mode
  (menus first) and checks the union reaching the game covers every native button, with listed,
  reasoned gaps. Check it by mutation: dropping one route must fail it.

## Keeping going between playtests

If the human wants you to work through the list unattended, suggest they set a standing goal with
`/goal` in Codex or Claude Code, e.g. "Fix all the issues I complained about in the last
playtest". Then work the list in `STATUS.md` until it's done or blocked on the headset.
