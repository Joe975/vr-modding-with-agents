# Stereo faults: side effects of the second eye, and images that miss the camera

Read this when adding the second eye or a render hook, when something breaks only with stereo on, or
when scale, overlays, shadows or held items look wrong in the headset while each eye looks fine.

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
  [eye-flicker.md](eye-flicker.md).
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
- **Check each way the mod draws, with the head turned down.** Engines have more than one immediate draw
  call, and one can ignore the view matrix that another honours. Hands drawn by one path sat about 25
  degrees too low when the player looked down, while the lasers drawn by another were right and every
  level-head check passed. Compare snapshots with the overlay on and off against the position the mod
  logged for it, in both eyes, and use at least two of each so the scene's own motion drops out.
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
