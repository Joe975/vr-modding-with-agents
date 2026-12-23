# Eye images: capturing them, and getting the most from the checks

Read this when setting up captures, when a check is UNSURE or INCONCLUSIVE, or to add the stronger
checks. What each check is for is in the [harness](../SKILL.md); every option is in the script's
`--help`.

## Capture

- **The mod's own per-eye snapshots** (an opt-in flag) are the routine source: they never touch window
  focus. Save the eye's matrices beside each one.
- **SteamVR's VR View** mirrors the headset to a desktop window. Set it to Both Eyes; a screenshot
  of it is a screenshot of the headset.
- **Record both eyes, not OBS.** OBS's OpenVR capture records one eye (a right-eye checkbox), so a
  clip can show the worse eye without anyone knowing. `scripts/mirror_capture/` builds a
  background OpenVR client that records both eyes' mirror textures, downscaled on the GPU, with a
  clock time per frame and no window focus change ([how](eye-flicker.md#record-both-eyes)).
- **Grab the mirror at the snapshot moment.** When comparing the mirror with the mod's own eye
  snapshots, the scene moves between snapshot and grab. Take several grabs around the snapshot
  time and keep the best match; single grabs make a correct headset look broken.
- **Focus trap.** Bringing the mirror window to the foreground takes focus from the game, which can
  stop the game's controller input. Surviving focus loss takes two fixes:
  the engine may pause entirely while unfocused (force it to keep running), and its input library
  may ignore controllers while unfocused even when it runs. Fixing the first hides the second
  until a human picks up the pad, so have the launcher focus the game window once gameplay starts
  and log the foreground window in the trace.

## The headset shows a waiting screen while the mod counts frames

One cause: SteamVR rejects every projection layer when the game made its DXGI factory through the 1.0
entry point (`CreateDXGIFactory`). `xrEndFrame` still succeeds; only SteamVR's client log says so
("Failed to create sync texture", `SharedTexturesNotSupported`). A `dxgi.dll` proxy can hand the game
a DXGI 1.1 factory instead.

## Two stronger stereo checks

Add these to `frame_check.py` as soon as the mod can set them up:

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
capture with something within arm's reach, or give the near and far boxes.

Golden images (`--ref`) only work for captures at a fixed scripted pose in a fixed scene.

## Freshness, orientation and crops

- **`eye_freshness.py` input:** two side-by-side stereo captures per option (left eye on the left), or
  four per-eye images in the order left, right, left, right. FAIL names the eye that didn't change.
  INCONCLUSIVE means the hold pair itself moved (scene motion) or an eye has too little texture.
- **Run it with nobody in the headset.** Keep the eyes rendering while the runtime says they shouldn't
  (an unworn headset), behind a test flag.
- **`upright_check.py`** scores the mirror as is, upside down, mirrored and rotated, tolerating a
  different size and a cropped mirror. FAIL names the flip. INCONCLUSIVE means no orientation matched
  or two tied (a flat or symmetric scene).
- **A flip folded into the projection** (swapping the up and down angles) costs nothing but depends on
  the runtime honouring it; check both eyes after any runtime update.
- **A crop passes a size check.** An eye image of the right size with no letterbox can still be
  the left half of a wider frame at twice the magnification. Compare aspect at every stage (swap
  chain, eye copies, colour targets, upscaler input) and compare a capture against a known whole
  eye at the same pose: a crop differs far more than a resize does.
