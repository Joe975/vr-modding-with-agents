# Crosshair where the weapon points

Read this if the game draws a crosshair and the gameplay camera, the head and the weapon can point
different ways (gamepad aim, tracked aiming, external or tabletop views). A crosshair fixed to the
player's face only marks the aim when the head steers the aim.

- First person, gameplay camera aims: lock the game's HUD canvas to the gameplay camera rather
  than the head: a plane at a fixed distance in front of that camera, drawn into each eye with a
  per-eye projective map (a 3x3 homography from eye image coordinates to canvas coordinates).
  Exact on the camera's line.
- That lock is for plain gameplay only. It assumes the gameplay camera stays near the gaze, which
  holds only while the mod steers it. In hubs, menus, photo modes, cutscenes and unknown states,
  keep the canvas head-locked, or a pop-up drawn on it can end up beside or behind the player.
  Keep the rule in one place and log which way it went.
- External views and tracked aiming: the eye is far from the gameplay camera (a plane there has
  parallax and can be seen edge-on), or the weapon isn't aimed by that camera. A direction alone
  can't place the crosshair; the hit point can. Read the aim ray's hit point from the game's own
  targeting (it usually computes one every frame) and draw the game's own crosshair there,
  facing the eye at the angular size it has on the gameplay camera, so reload, heat and hit
  markers on it stay live. Leave that patch out of the canvas so it doesn't show twice. In first
  person, apply the plain-gameplay rule above to this patch too.
- Handle the ray's gaps. A hit point behind the eye (a weapon lowered past the player) draws
  nothing; falling back to the canvas snaps the crosshair to the face. If the mod steers the ray,
  a lone frame the hook misses reports the game's own aim, so let a steered hit stand for about
  100 ms over newer unsteered ones. Some games report a point at fixed range for open sky, so a
  hit point can always exist.
- Don't assume the crosshair is at the canvas centre: many cameras look below the aim, first-person
  ones included. Its canvas position is the hit point projected through the gameplay camera while
  the game's own ray aims. Take the median over ordinary play, because rays during animations can
  be well off. Once a controller steers the ray there is nothing left to measure, so keep that
  position as a setting. Cut the patch wide enough for indicators beside the crosshair; anything
  else crossing the patch moves with it.
