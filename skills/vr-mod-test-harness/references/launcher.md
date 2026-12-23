# Launching, unattended runs and other plumbing

Read this when building the launcher, running tests with nobody at the PC, driving menus, or setting up
fake eyes and hot reload.

- **Launcher**: installs the mod, launches straight into a test scene if the game has a modders'
  autostart or scene argument, waits with a deadline, collects logs, trace and snapshots into a
  per-run folder, and always removes the mod afterwards.
- **The launcher proves which build runs.** Log the hash of every mod binary it installs at launch,
  and refuse to start (or update first) when an installed copy differs from the build under test.
  A playtest on a stale installed copy costs a headset session and teaches nothing.
- **Tests get their own profile.** A copied game folder still shares the player's saves and settings, which
  usually live in the user folder or registry under the game's name. Find both, point test runs at a
  separate profile, and have the mod refuse scripted input until it sees that path. Hash the real saves
  before and after the first few runs. Archive each run's profile, so a later run can start from its save.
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
  [player-sim.md](player-sim.md)) and start runs from it.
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
