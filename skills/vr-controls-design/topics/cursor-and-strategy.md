# Cursor-driven games: strategy, top-down and tabletop views

Read this when the game is played with a mouse cursor over a world seen from above: strategy,
management, tactics, city builders, top-down games. The usual VR shape is a
[diorama](../archetypes/diorama.md) with a hand ray standing in for the mouse. The game still
thinks it is being played on a flat screen, and most bugs come from forgetting that.

## The game's camera is still the game's eye

The game keeps a flat camera even when nobody sees its image. It uses that camera for mouse
picking, for which units and buildings are drawn, for on-screen labels and health bars, for the
audio listener and for edge scrolling. If the mod leaves it parked while the player looks elsewhere
on the table, picks miss, units outside its view vanish from the eyes, labels go missing and sound
comes from the wrong place.

- **Keep it on what the player looks at.** Once the ground under the gaze is more than a radius from
  the game camera's centre, move the game camera to it and subtract the same move from the VR
  offset, so the table doesn't shift in the headset. Log the gap between the gaze point and the
  game camera's centre, and the audio listener's distance from it.
- **Hold the follow while the player is doing something.** Suspend it while any native mouse button
  is down, during a drag, during building placement and while a HUD panel is held. Resume on the
  game's observed release, not on a timer: a pan on the frame the game reads a release moves the
  order with it (tens of metres on a large map). Let minimap clicks and camera-jump shortcuts settle
  before the follow takes over again.
- **Block the game's edge scrolling** while VR input is active. The mod's synthetic cursor often
  rests at a screen edge (a pixel short of the width is enough), and the map keeps sliding after the
  player lets go.
- **The game culls what its own camera can't see.** See [diorama](../archetypes/diorama.md): the
  headset sees far wider than the game camera, so force distant objects to keep drawing.

## From hand ray to click

1. Cast the hand ray into the world and take the ground or object hit.
2. Project that point through the game camera to a native pixel, then cast back from that pixel and
   check it lands on the same spot. The game camera looks from a different angle than the eye: a
   point the player can see may be behind a tall building, a cliff or the game's own HUD from there.
3. Treat a point that is off screen, under native UI or more than a small distance off on the
   round trip (2 m on a battlefield-sized map is a starting value) as blocked. Pan the game camera to
   the point and retry once. Never press a blocked pixel: it issues the order somewhere else.
4. Store a press as a world point, not a pixel, and project it again when the button is released.
   The camera may have moved in between.
5. Log three values per press: the laser hit, the point the game resolves from the routed pixel, and
   the distance between them. A playtest complaint about orders "going the wrong place" then points
   at the stage that broke. Also read back the order the game accepted (see
   [playtest loop](../../vr-playtest-loop/SKILL.md#recording)).

Rays pointing down from a hand held high hit overhead geometry: invisible ceilings, tree canopies,
camera colliders. Clip downward rays to the playable ceiling, or start the ground query at the
highest playable surface. A selection that needed three or four tries went to first-try after
clipping.

## Clicks versus drags

A long ray turns small hand tremor into large cursor motion. Smooth the hand pose once, before anything
reads it, so the visible beam, the hit test and the click agree. Smooth less as the hand moves faster:
about 30 ms at rest, none in a deliberate sweep. Measure that speed from raw samples; measuring it
against the smoothed ray amplified jitter.

A held press still drifts, and the game reads a click as a drag (a box select or a camera drag). Use a
drag threshold per context, in fractions of the display height:

| Context | Starting threshold |
|---|---|
| Native UI (buttons, build menus) | 6% |
| World click | 4% for the first 0.25 s, then 1.2% |
| Queued order (with the queue modifier held) | 15% |

Measure release drift from recorded presses before tuning: one recorded session had half of all
world releases moving 17-58 px. A held selection box keeps following the ray over native UI and
clamps at the screen edge rather than ending early. A fresh press never lands on native UI unless
it was aimed at it.

## Building placement

The game snaps and adjusts a footprint before it shows the preview (to a grid, around obstacles).
Draw the beam's end at the game's adjusted preview, not the raw hit, and colour it with the game's
own legality result. A test that the raw hit matches what the player aimed at proves nothing about
where the building goes.

## Input conventions that held up

Starting points to propose, not decisions; the human picks in the headset.

- Trigger is the left click (select), a face button the right click (order). Separate buttons for
  select and order beat a modal "next trigger is an order": a playtester reversed that design.
- The other hand's held button acts as the queue modifier (Shift), so queued orders are one chord.
- On a grid, let the ray hit anywhere in a unit's cell. Small figures are hard to hit at table scale.
- When the game shows a confirm button, let a face button press it without aiming, and say so beside it.
- One cursor owns hover. The first trigger owns a drag until it is released; the other hand can't
  steal it.
- Control groups: tap to recall; hold about 0.75 s with visible progress to assign; moving off the
  button cancels. A plain press-to-assign overwrote groups by accident.
- A toggleable in-headset card listing the controls; the player forgets them between sessions.

## The HUD is the control surface

In these games the HUD is where most actions happen, so a copy of it head-locked or fixed under the
table isn't enough.

- Split the native HUD into panels the player can grab, move and resize. Each panel maps laser hits
  back to the original pixels, so clicks on it reach the game.
- **Few panels, grouped by use.** Start with two: what the player acts with, close to the hands, and what
  they read, along the top. One panel per native widget came back as "too many little chunks". Show
  anything else only while it's needed.
- **Moving a panel must be the obvious gesture.** Hold the trigger on its tab to move it (0.3 s separated
  taps from holds), and have the tab say so. One player pressed the tabs 45 times in a session without
  finding that the grip moved them. Hang the tab from a part of the panel that stays put when the game
  slides or expands the widget.
- **Test every panel after moving it.** Some native cards rely on a full-screen click target behind them.
  Once the card is moved, a press on it lands on nothing and the player is stuck.
- A grabbed panel follows the hand that grabbed it, wrist roll included. Two grips resize. Panels
  snap to each other's edges, and the layout is saved per player and kept across updates.
- Tooltips follow the panel that raised them; one can cross a panel seam, so draw it whole.
- Crop markers the game draws in screen space (health bars, selection and capture rings) and
  re-anchor them above their targets in both eyes. Shrink and fade those outside a head-facing cone
  (full detail within about 60°, fading over the next 20°).
- Full-screen art (a pause or tutorial dimmer, a vignette behind a toolbar) becomes a dark sheet hanging
  in the room on a transparent layer. Leave out anything that covers about 90% of the screen both ways,
  keep its clicks working, and log each one once.

## Pause, scale and travel

- Keep flying, turning and scaling during the game's tactical pause; that's when players plan.
- Two-hand scale about the ground point under the laser or between the hands, sampled once at the
  start of the gesture. Scaling about the head flies the player away from what they were looking at.
- Travel speed should follow scale: at life size a tabletop speed is far too slow. Multiplying stick
  speed by the inverse square root of the scale ratio, capped at 5x, is a starting point.

## Prove it by playing

Scripted clicks can pass while the human still fails. Before calling the controls done, have an
agent finish a whole match against an easy opponent using only the VR controls, with a table of
evidence per control (the game's accepted order or selection, not the mod's request). It finds
input bugs that single-action tests miss.
