---
name: vr-mod-test-harness
description: Build and use a VR mod test harness with eye-image checks, scripted inputs, gameplay observations and short verdicts. Use for rendering and GPU/AA compatibility, stereo visibility/history, performance comparisons and workaround reviews, or reproducing control issues without a human in the headset.
---

# VR mod test harness

The human is the slowest part of the loop. Before asking them to put the headset on, check
whether you can see, play or measure it yourself. Their headset time is for feel and fun.

## Verdicts, not pixels

Every image or log you read stays in your context and is paid for again on every later request.
A screenshot or a raw trace is the most expensive way to learn "it worked". So every check
should print a verdict first, and you only open the evidence when the verdict is FAIL:

- Images: `scripts/frame_check.py` (below). Look at the preview it writes on failure, not the
  full-size capture: a 720 px preview costs roughly a quarter of a full eye, a crop less still.
- Runs: an `expect` list in each scenario, judged by `scripts/check_expect.py`.
- Traces: `scripts/trace_query.py` for a few columns around an event, never the whole file.
- Flicker: `scripts/eye_flicker.py` on a both-eye recording, never the video itself.
- Stale or flipped eyes: `scripts/eye_freshness.py` and `scripts/upright_check.py` (below).
- Missing objects or a damaged picture: `scripts/tile_change.py`, tiles against a noise pair.
- Performance A/B: `scripts/ab_judge.py` on interleaved windows
  ([performance](references/performance.md)).
- When an orchestrating agent hands a check to a worker or sub-agent, ask for the verdict lines
  and file paths back, not the evidence.
- Exit codes: 0 PASS, 1 FAIL, 2 no result (an ERROR or INCONCLUSIVE line). Treat 2 as "not
  checked", never as a pass or a fail.

Scripts need numpy and Pillow in the repo's venv; the kit's setup installs them:

```
python -m pip install -r .agents/skills/vr-mod-test-harness/scripts/requirements.txt
```

Commands below run from the repo root, with the venv's Python.

## See

- **SteamVR's VR View** mirrors the headset to a desktop window. Set it to Both Eyes; a screenshot
  of it is a screenshot of the headset.
- **Record both eyes, not OBS.** OBS's OpenVR capture records one eye (a right-eye checkbox), so a
  clip can show the worse eye without anyone knowing. `scripts/mirror_capture/` builds a
  background OpenVR client that records both eyes' mirror textures, downscaled on the GPU, with a
  clock time per frame and no window focus change. Method:
  [references/eye-flicker.md](references/eye-flicker.md).
- **Grab the mirror at the snapshot moment.** When comparing the mirror with the mod's own eye
  snapshots, the scene moves between snapshot and grab. Take several grabs around the snapshot
  time and keep the best match; single grabs make a correct headset look broken.
- **Look, don't count.** A mod can report thousands of submitted stereo pairs with zero failures
  while the headset shows SteamVR's Waiting screen. One cause: SteamVR rejects every projection
  layer when the game made its DXGI factory through the 1.0 entry point (`CreateDXGIFactory`).
  `xrEndFrame` still succeeds; only SteamVR's client log says so ("Failed to create sync
  texture", `SharedTexturesNotSupported`). A `dxgi.dll` proxy can hand the game a DXGI 1.1
  factory instead. Read the runtime's client log for errors every run. Only an image settles
  it, but a script can do the looking:

  ```
  python .agents/skills/vr-mod-test-harness/scripts/frame_check.py left.png right.png --reject waiting.png --ref golden_left.png
  ```

  It checks each eye isn't blank, doesn't match a known-bad screen (save one capture of the
  runtime's Waiting or loading screen as `--reject`), matches a golden capture taken at the same
  scripted pose (`--ref`), and that the eyes are a real stereo pair: not identical copies (mono),
  the same scene once the left/right offset is undone, no vertical offset between them, and more
  than one depth (a whole frame at one disparity is a flat picture, like a 2D panel). One
  PASS/FAIL line per check, then the verdict: PASS (exit 0), FAIL (1), or INCONCLUSIVE (2) when
  nothing failed but it was given one image, or neither `--reject` nor `--ref`. Treat
  INCONCLUSIVE as not confirmed. ERROR (2) means it couldn't run. Previews are written on FAIL
  and INCONCLUSIVE. Thresholds are starting defaults; calibrate them on a few known-good and
  known-bad captures of your own. Golden images only work for captures at a fixed scripted pose
  in a fixed scene. Two stronger checks, worth adding as soon as the mod can set them up:
  - `--same-pose`: render both eyes from one pose (eye separation 0) and one projection, and every
    region must line up within a pixel. This catches post effects that warp the finished image,
    which the plain stereo checks pass. Mirrored offsets (left eye pushed left, right eye pushed
    right) are a warp. If the eyes keep the headset's off-centre projections, they also sit apart as
    a whole: give that distance as `--pose-offset`, worked out from the projections (formula in
    the script's `--help`), never read off the images.
  - `--near x0,y0,x1,y1 --far x0,y0,x1,y1`: boxes, as fractions of the eye image, on something
    close and something distant at a scripted pose; the near box must sit at the larger
    disparity. That proves depth in the right direction, which the tile check can't.

  The depth check reports UNSURE, not FAIL, when too few tiles match, or when tiles differ only
  slightly: a distant scene, a slanted panel and a warped mono image look the same to it. Take the
  capture with something within arm's reach, or give the near and far boxes. **Never wave off a
  FAIL** ("the headset's asymmetric view probably explains it"): either fix the check, with a
  test, or write the reason in the run log before building on the result.
- **A fallback can pass a frame check.** If the mod falls back to a flat panel or mono view when
  stereo stops, "frames submitted" keeps climbing. Run checkers should require the primary path
  (real stereo pairs from the stereo producer) and fail on any stop or fallback line. Prove each
  checker on a known-bad run before trusting its PASS.
- **A stale eye passes every still check.** An eye that stopped rendering keeps its last image,
  and an old image of the scene passes blank, golden, stereo and upright checks. One eye frozen
  while the other moved went unnoticed until the human looked. Move the view and require both eyes
  to change: two captures while a scripted head path holds still (the noise control), two while it
  sways or yaws, for the mod's own eye snapshots and for the mirror. `scripts/eye_freshness.py`
  judges the four captures:

  ```
  python .agents/skills/vr-mod-test-harness/scripts/eye_freshness.py --hold hold1.png hold2.png --move move1.png move2.png
  ```

  Side-by-side stereo captures (left eye on the left), or four per-eye images per option in the
  order left, right, left, right. FAIL names the eye that didn't change; INCONCLUSIVE means the
  hold pair itself moved (scene motion) or an eye has too little texture to judge.

  Prove a new render path from a fresh launch, never only after a live switch from a working one:
  the old path's last image stays in the target and passes. Keep the eyes rendering while the
  runtime reports it shouldn't (an unworn headset), behind a test flag, so this runs with nobody in
  the headset.
- **An upside-down eye passes the frame check.** Engine render textures can be stored bottom-up,
  and a flipped pair is still a valid stereo pair. Compare each mirror eye with the mod's own
  snapshot from the same moment, as is and flipped; the as-is match must win clearly.
  `scripts/upright_check.py` does that:

  ```
  python .agents/skills/vr-mod-test-harness/scripts/upright_check.py mirror.png left_snapshot.png --half left
  ```

  It scores the mirror as is, upside down, mirrored and rotated, tolerating a different size and
  a cropped mirror. FAIL names the flip; INCONCLUSIVE means no orientation matched or two tied
  (a flat or symmetric scene).

  A flip folded into the projection (swapping the up and down angles) costs nothing but depends on
  the runtime honouring it; check both eyes after any runtime update.
- **A crop passes a size check.** An eye image of the right size with no letterbox can still be
  the left half of a wider frame at twice the magnification. Compare aspect at every stage (swap
  chain, eye copies, colour targets, upscaler input) and compare a capture against a known whole
  eye at the same pose: a crop differs far more than a resize does.
- **Focus trap.** Bringing the mirror window to the foreground takes focus from the game, which can
  stop the game's controller input. Prefer having the mod save its own per-eye snapshots (an
  opt-in flag) so tests never touch the mirror. Surviving focus loss means two separate things:
  the engine may pause entirely while unfocused (force it to keep running), and its input library
  may ignore controllers while unfocused even when it runs. Fixing the first hides the second
  until a human picks up the pad, so have the launcher focus the game window once gameplay starts
  and log the foreground window in the trace.
- **A passing check is not a passing image.** Stereo and hook checks say nothing about overlays,
  shadows, glows or dark bands that don't sit on their surface or that follow the head. When you
  open an eye snapshot, look for exactly those, and treat "my captures don't show it" as a gap in
  the capture (wrong moment, fake eyes too narrow) until proven otherwise.

## Play

A test driver feeds scripted controller actions and poses in at the VR backend boundary, through
the same applicable recognizers and integration routes as real controllers. Contract and
melee, puzzle and vehicle examples:
[references/test-driver.md](references/test-driver.md).

Use it to reproduce every reported control issue before fixing it. "Sideways dodges go forward"
becomes a direction/view-heading test measuring displacement; "the lever doesn't operate"
becomes a selected-target interaction test measuring puzzle state. Use poses to test recognizers,
action inputs to test mapping, and game observations to test outcomes. A requested input is
never proof the game performed it. Keep the failing scenario as a regression after fixing it
(check that removing the fix fails it). Write the pass condition as an `expect` list and judge
each run with it, so a run reads as a few PASS/FAIL lines and the trace is only opened when
something fails:

```
python .agents/skills/vr-mod-test-harness/scripts/check_expect.py scenario.json run.metrics.json
```

**Let a model play the real game.** For getting somewhere in the real game (past the intro, into
a later area) and making a save there, freeze the game between turns and let a vision model pick
the inputs from a window grab: play becomes turn-based, so a slow model still reacts in time.
Loop, prompting, reflexes for timed prompts, and judging save progress:
[references/player-sim.md](references/player-sim.md).

**Replay recorded traces through the production rules.** When a playtest says a gesture "stopped
working", feed the human's recorded traces through the same recognizer code the mod runs,
offline, and count outcomes per motion: which were rejected, and by which gate. Retune, then
replay every recorded session before a live run, with a flag to switch each change off, so a fix
for one complaint is shown not to break earlier ones (intentional swings counted rise, incidental
motions counted stay at zero). It needs the recognizer built as a library the replay tool can
link, and traces carrying every input the recognizer reads.

The same works for any rule that decides from recorded inputs: camera holds, held-item state,
pause timing. Prove the replay first: with the new rule off, it should reproduce what the run
logged. Then count the rule over every recorded run, and cut the frames around the complaint into
a small fixture for a regression test.

**The test scene is not the real game.** A direct test launch can use a different character, level
or asset set from a normal launch, so a check can pass there while the feature does nothing for
players. Have each feature log what it changed (parts written, not just "ran"), make every refusal
name the field that failed, and have the run report flag a feature that ran with zero effect on a
normal launch. Two mechanisms for one job hide this: while one half works, nobody notices the
other never applied. A hook proven in one scene type can miss in another (a per-level object
that bypasses the class you hooked), and co-installing another mod or a mod framework can change
which callbacks reach yours. Rerun the outcome checks in each scene type the mod supports, and
again whenever another mod is installed alongside.

**Check the outcome, not the label.** A check that reads a state ("held in the right hand") passes
while the result is wrong (the weapon tens of degrees off). Assert what the player would see. When
a fault turns up, reread the numbers in the last passing checks: it's often already there, in a
column nobody asserted.

**A probe that skips a stage can't find its bugs.** Scripted input that enters below the mod's
per-frame controller update, or aims straight at a screen pixel instead of casting a tracked ray,
passes while the human fails at the stages it skipped: occlusion, eye-to-game mapping, re-arming
after a load. A still scripted head hides every bug caused by the view or the game camera following
the head. Feed tracked-space poses where real controllers enter, move the head during the action,
and write down which stages each probe bypasses. Details:
[references/test-driver.md](references/test-driver.md#take-the-real-path). When scripts pass and the
human still fails, record the human's own session press by press
([playtest loop](../vr-playtest-loop/SKILL.md#recording)) rather than writing another script.

## Measure and record

- **Trace**: a fixed-rate JSON-lines log of the player, the game's view of the player, and every
  decision the mod made. Fields: [references/trace.md](references/trace.md).
- **Session summary script**: boils a trace down to one page (requested versus observed actions,
  context changes, gesture outcomes, warnings and relevant capability metrics). Offset/drift
  measurements apply only where tracked body/camera alignment is meaningful. Read it after
  every run; human feedback still decides feel and comfort.
- **Query, don't read.** A trace runs to megabytes per minute. Use `trace_query.py` with
  `--count` for what's in it, then `--around <event> --window 1 --fields t,<path>,... --every 3`
  for the few seconds that matter:
  `python .agents/skills/vr-mod-test-harness/scripts/trace_query.py trace.jsonl --count`. Output is tab-separated and
  capped at 50 rows.
- **Run report against known states**: a script that reads any run's mod log (the agent's or a
  playtest's) and lists the game states, refusal and error codes, fallbacks, stops, recoveries and
  hangs it saw, marking anything missing from a versioned known-states table as `NEW`. A strict
  mode exits non-zero on a `NEW` item or a verdict (stereo stopped for good, a hang); a learn mode
  adds a run's states once a human has looked. Seed it from every old log: that alone tends to turn
  up faults nobody reported.
- **Hang watchdog**: when no frame is presented for ~10 s, the mod writes one thread-stack dump.
  It is one per process, so a stall at startup can use it up; the launcher should also detect a
  hang (status lines stop, window not responding) and take stacks itself.
- **Benchmark**: PresentMon (pinned version) at a fixed checkpoint, with a mode switch that
  isolates costs (tracking only / copy only / full submit). Reject captures taken in menus, pause
  or cutscenes. Per-frame costs hiding in setup code (like re-validating the graphics adapter
  every frame) show up here long before anyone notices them in play.

## Crashes and soak

- **Soak before "ready".** A build isn't ready for a playtest until it has run several minutes of
  the heaviest gameplay it supports (combat with effects, crowds, fast traversal) over several
  fresh launches, with the crash count recorded. The five-minute first headset look comes earlier
  and doesn't wait for this ([playtest loop](../vr-playtest-loop/SKILL.md)). A few shots in a test
  room misses crashes that only come under load. Two to three fresh launches of five minutes each is a starting gate; a
  driver or development autopilot that plays the scene makes it cheap.
- **Count crashes per condition, alternating fresh launches.** Crashes are rare events: compare a
  suspect switch on and off over alternating fresh launches, and report launches, minutes and
  crashes per condition. A fix is proven when the on-condition's crash-free time would be very
  unlikely at the off-condition's rate, not when one run survives.
- **Keep a crash ledger.** Append every crash to a versioned table: signature (module and offset,
  or the engine's error ID), run, build, settings, what the game was doing. A signature seen three
  times gets its own trial count before any fix ships, and a fix that wasn't trialled stays an
  open issue.
- **One change per relaunch.** After a crash, write the signature and one hypothesis before
  launching again, and change one thing. Check hooked engine calls against every viewport and
  state they can meet (boot screens, menus) offline first: several guessed fixes in a few minutes
  of relaunches teach nothing.

## Rendering gates

Rendering changes require two gates. Read
[rendering-compatibility.md](references/rendering-compatibility.md) when adding or changing an
AA path, frame tracking, eye resources, visibility or supported hardware. Read
[performance.md](references/performance.md) when changing rendering costs, adding a broad
workaround, entering a new scene type or preparing a release. Record both-eye correctness,
representative repeated comparisons and remaining evidence gaps in `STATUS.md`. A fast flat
fallback does not pass either gate as stereo.

## Stereo side effects

When the second eye is drawn by adding a camera or view to the game's own render list, the game
runs its per-view code for both eyes, but also any per-frame code that happens to sit inside the
view pass. Per-frame work done twice causes bugs that look unrelated to stereo: a resource release
that isn't idempotent corrupts bookkeeping until a level teardown hangs; a temporal effect (eye
adaptation, history ping-pong) steps twice per frame and the second eye runs ahead of the first.
The extra view can also shift the game's own views (picture-in-picture, mirrors) into different
slots, and anything the game derives from a slot number then indexes out of range.

- **Count calls per eye.** Using hooks the mod already installs (no new ones to port per game
  patch), count each hook's calls per frame in mono and in stereo. Label each hook per-view (should
  double) or per-frame (must not). Flag a per-frame hook above ~1.25x its mono rate and a per-view
  hook below ~1.75x (it skipped an eye); report mixed hooks without flagging. Wait for enough frames
  in both buckets (loads and recoveries are mono, so a normal run has both).
- **Audit the view pass once**, read-only: list the per-frame work inside it and say what would
  confirm or rule out each risk. Turn the confirmed ones into guards that skip exactly the
  duplicate, and log how often each guard fires and from which call site.
- **Flicker in one eye** usually means the second view reuses view-dependent state from the
  first: a per-view selection (shadowed lights) written into a shared atlas by list position, or a
  temporal history advanced once per view. Measure one-eye blips, then swap which pose each pass
  renders and try both passes at the same pose:
  [references/eye-flicker.md](references/eye-flicker.md).
- **Check the game's other views** while stereo is on: where they land in the render list, and
  whether anything is indexed by that position. Fix whatever uses the position: holding stereo off
  while such a view is showing only moves the crash to the moment stereo returns.
- **A second render call brings its own side effects.** When the mod draws the second eye by
  calling the engine's render function again, whatever the engine runs after each render (an
  update of particles or other render-owned objects, garbage collection, culling bookkeeping) now
  runs between the eyes. It can free objects the second eye's visible list, built earlier, still
  points at: a use after free that crashes only under load (effects spawning and expiring in
  combat). Before blaming your own patches for a crash that appears with stereo, trace the
  engine's per-render callbacks in mono and in stereo, with thread and frame numbers. Write "the
  second render adds no calls" in the docs only after measuring it.
- **A render hook can damage the picture without crashing.** Patching a method inside the render
  pipeline (its culling step, say) can change what every camera draws, the game's own flat view
  included: darkened patches, missing lights, no error anywhere. After adding any render-pipeline
  hook, capture the flat view with the hook, without it and with no mod at all, and compare by
  tiles against a noise pair, with a dark-pixel share for darkening:

  ```
  python .agents/skills/vr-mod-test-harness/scripts/tile_change.py nomod.png hooked.png --noise nomod2.png --dark 20
  ```

  `--expect same` (the default) fails when more than `--max-tiles` tiles changed beyond the noise
  pair or the dark share rose; `--expect changed` checks a toggle really did something. Whole-image
  correlation is printed for comparison only: it stays near 0.98 with a building gone.

  Every cost or speed-up measured while a damaging hook was installed is void; mark those numbers
  retracted in `STATUS.md` rather than leaving them beside good ones.

## The image matches the camera

Each eye's image must show the world where that eye's projection says it is. A post effect that
warps the finished image (lens distortion, barrel or panini projection, a sprint FOV kick, an
upscaler fed the wrong input rectangle) breaks that without breaking anything you'd notice in one
eye. A warp of a few pixels pushed outward in both eyes is a vergence error over the whole world:
it looks roughly right, scale feels a bit off, and nobody reports it. It shows up when the mod draws
something in 3D (a crosshair, a marker, a guide) and the player sees it double while looking at
what it marks.

- **Check where the image says straight ahead is.** In an eye snapshot at a known pose, pick lines
  that run straight away from the camera in the world (floor grid lines, corridor edges), fit them,
  and find where they meet at the horizon. Project the same direction through the eye's own world
  and projection matrices. They should agree to a pixel or two. An offset mirrored in the two eyes
  (left eye out to the left, right eye out to the right) is a warp, not a pose error. Record the
  matrices beside every snapshot so this needs no guessing.
- **Find the stage.** Rerun at native render resolution (no upscaler) and then with each suspect
  post effect off (most engines expose them as data presets). The run where the offset drops to
  about zero names the cause. Switch it off for the headset in the mod's data, and rerun the
  check after every rebuild of that data.
- **Check overlays against the scene, not against your own maths.** A test that the overlay lands
  where your projection puts it only proves the projection agrees with itself. Measure the
  horizontal shift between the eyes of the overlay and of the surface it marks, and compare: equal
  shift means it sits on that surface. Match on a feature that doesn't repeat (an edge, a shadow
  boundary); a regular texture or grid matches at several shifts and fools the comparison.
- **Measure after stereo settles.** Many mods restart stereo a few times in the first seconds.
  A mode switch or measurement in that window picks up its gaps and looks like a regression;
  wait until stereo has run cleanly for a while, then switch.

### Every camera field matches the eye

The eye's pose and projection are not the only camera state that shapes the picture. List every
field that does, and assert each one equals the eye's value during the eye render, with a test:

- **A separate field of view for held items.** Many first-person games draw the arms and the held
  weapon or tool in a pass of their own, with a narrower field of view than the world. Left at the
  flat value inside a much wider eye, it magnifies them several times over: they loom in front of
  the face and stop matching the tracked hands. Set it to the eye's field of view (or drop the
  separate pass) while stereo runs. Also check near and far planes, depth range and any offsets
  applied to that pass.
- **Prove a held object in the headset image, never on the monitor.** A desktop screenshot of the
  weapon following the hand looks right with the wrong field of view, because the monitor shows
  the flat projection. Check it in an eye snapshot against the hand's projected position, then get
  a human to confirm it feels in the hand.
- **Every camera that renders, not just the main one.** Enumerate the active cameras and their
  parents at gameplay start (lighting masks, outline or stencil cameras, overlay cameras). A child
  camera left on the flat projection draws ghost copies of the scene in each eye.
- **Engines that derive state from field of view and aspect.** Shadows, screen-space backdrops and
  some effects compute their own frustum from the camera's field of view and aspect, not from a
  custom projection matrix. A custom off-centre projection then leaves those parts in the flat
  view: shadows that don't match their objects, shapes that follow the head. On such engines start
  with an ordinary centred camera whose frustum encloses the eye's, render that, and crop the
  eye's own view out of it. Treat a custom projection as a later optimisation with its own check.
- **Effects that pair screen-sized buffers.** Some effects allocate buffers at the screen's size and
  pair them with the camera's depth buffer; an eye-sized target then gives size-mismatch errors or
  missing effects. Rendering at the screen's size and resampling to the eye works; register it as
  a workaround (pixel cost, vertical detail capped by the screen) and look for a narrower fix.

## Plumbing

- **Launcher**: installs the mod, launches straight into a test scene if the game has a modders'
  autostart or scene argument, waits with a deadline, collects logs, trace and snapshots into a
  per-run folder, and always removes the mod afterwards.
- **The launcher proves which build runs.** Log the hash of every mod binary it installs at launch,
  and refuse to start (or update first) when an installed copy differs from the build under test.
  A playtest on a stale installed copy costs a headset session and teaches nothing.
- **Unattended runs.** A free lease isn't a free machine: check for game, runtime and other test
  processes by executable path before launching. Snapshot the runtime and game settings you change,
  including keys that were absent, set them through the runtime's own API, and restore and verify
  them afterwards. Honour a STOP file during waits, cap each trial's time, stop the run if cleanup
  fails, and stop only processes the run started (by ID, never by name). Verify a scenario by its
  internal name, not its menu position. The first mirror grab after a launch can still hold the
  previous process's image; discard it.
- **Fake eyes**: a synthetic mode with per-frame head poses and per-eye projections so stereo code
  runs with no headset attached. Copy the target headset's per-eye field of view, asymmetry
  included (or the widest headset you support). Symmetric, narrow fake eyes hide everything that
  only goes wrong at the edges of a real eye: flat-projection parts, backdrops sized for the
  screen, crops.
- **Tests on real code**: real detours, a mock of the game's middleware, and real GPU work where
  you can get it (on D3D12, the WARP software device can copy eye textures and read them back).
- **Headset awake**: an unworn headset stops the runtime rendering. Cover the proximity sensor, or
  turn off SteamVR's "Pause VR when headset is idle". An unworn headset also reports a wrong
  head height (resting on a desk or stool): don't calibrate or place anything from it, and start
  timed snapshots from the first sign of a wearer, not from launch.
- **Narrow log watches.** A watch the agent is notified from should match errors, human input and
  quit only; per-frame or per-recentre events flood the conversation. Match log levels exactly:
  a search for `ERROR` also matches an empty `error=""` field.
- **Stall timing from the first headset run.** Log per-step worst times, frames over 50 ms and
  garbage collections per few-second window from the start. When the human reports input delay,
  the evidence is then already in the run.
- **Hot reload** for anything tuned by feel (head height, wrist angle).
- **Transient failures:** one refused capture, one stale poll or one late frame is normal. Don't
  switch a feature off for the run on the first; require a run of consecutive failures with no
  success between (30 is a starting point), log the first with its cause, and carry the count in
  the periodic status line.
- **Driving menus**: computer use can click through menus, but synthetic key taps may not reach the
  game; send mod hotkeys as window messages. Every computer-use step returns a screenshot, so
  clicking through menus and watching loading screens is the most image-hungry thing an agent
  does. Skip menus with a direct test-scene launch for most runs, and have the mod log a
  `scene_ready` event (or similar) that the launcher waits on instead of watching the screen.
  Where there is no test scene, make a save past the intro once (a player sim can,
  [references/player-sim.md](references/player-sim.md)) and start runs from it.
- **But script the real menu flow too.** A direct launch never exercises startup screens, pause
  menus, level exits or loads, so their bugs only turn up in playtests. Drive them with key presses
  into the game window, keyed off the game's menu/loading state as the mod logs it rather than
  screenshots, and keep a fixed tour (startup, into the game, pause, back, quit to title) that each
  build runs, followed by the run report. Pitfalls: menus that open with nothing selected (the
  first press only selects, so every count is off by one); keys only land while the game window
  is in front, and the OS may refuse to bring a window started from a background process forward;
  screenshotting a hung window blocks forever; a run whose VR session never started is testing a
  different mod, so fail it; a launcher killed mid-run skips its cleanup, so check for leftover mod
  files before the next launch. Read menu item positions off a screenshot once and record them;
  don't guess.
- **Bisect with switches**: let the launcher take one named feature switch out of an otherwise
  normal launch, or add one diagnostic switch, and clear everything it doesn't set. Swapping in an
  older build of the mod answers "is this a regression?".
