# Hands on a tabletop: pieces, keys and gloves

Read this if the human wants to touch a [diorama](../archetypes/diorama.md): pick up a character or
unit, push buttons with a finger, or see their hands over the board. The laser stays for anything out
of reach. Seen in one turn-based game so far, mostly with scripted hands, so treat the distances as
starting values and let the human judge the feel.

## Hands that sit where the player's hands are

- **Fit the glove to the controller, not to a raw pose.** OpenXR's grip pose runs along the handle and
  its aim pose along the pointing direction, 55 to 60 degrees apart on two common controllers. A glove
  drawn straight in the grip pose lies along the controller. Fit it to the runtime's own hand model for
  each controller, in the pose that rests a finger on the trigger. Log the grip pose relative to the aim
  pose from real controllers, so a complaint about the angle starts from numbers.
- **One hand for everything.** Measure reach, pickup and finger presses from the glove as drawn. If the
  drawn hand and the grab point differ, the player reaches for a piece and misses.
- Curl the index finger on trigger touch, the rest on the grip. Bind touch as optional: if the runtime
  refuses the bindings because of it, suggest them again without it.
- Prove the drawing with the head looking down
  ([test driver](../../vr-mod-test-harness/references/test-driver.md#take-the-real-path)).

## Picking up a piece

- **Make it findable.** Light the piece the grip would take, and say how once, in the headset. If only
  the test script knows where to grab, a player never finds it.
- **Grab anywhere on the body**, measured to a line from the feet to the top of the visible model, not to
  a point at the base (7 cm is a start). Leave effects and markers out of that model. Prefer the lit
  piece slightly, so two neighbours don't flicker.
- **It stays where it was gripped.** Don't snap it to a fixed hold point; the player chooses head or base.
  Pull it in only if the grip closed some way off it (3 cm).
- **Let it be seen.** Fade the holding glove (12% opacity was picked by comparing eye images) and hide the
  labels and markers that belong to the original.
- **Looking costs nothing.** Carry a render-only copy and leave the game's unit where it is. Letting go,
  Back or lost tracking puts it back.
- A grip that takes nothing still does what it did before, such as pulling the table. Log each miss with
  its reason and the distance to the nearest piece.

## Moving by letting go

Ask the human first: this turns looking into an order.

- Use the game's own list of legal cells and its own preview. Light the cell the piece would land on,
  and keep it until another is clearly closer.
- **A free move happens on release. One with a cost waits.** If it spends a resource, draws fire or the
  cost can't be read, stop at the game's preview and wait for the confirm button. Offer a setting that
  makes every move wait.
- Letting go high above the board, off it or over the piece's own cell puts it back.
- **Automatic presses need arming too.** When the game changes context after the drop, hover the confirm
  button and wait until the pointer has had an unpressed sample there. A press sent too early is lost.

## Keys pushed with a finger

- **One push is one press.** It counts only when the fingertip comes down through the top of the key.
  Coming from the side or behind, after a tracking jump, or under a key that has just appeared does
  nothing. Starting values: press at 8 mm, release above 4 mm, cancel after 14 mm sideways.
- Click the game's own button, after checking its hit test finds that button. Play the click and the
  buzz when the click is sent, so a refused push stays silent.
- **An irreversible action is a push and hold** with visible progress. Lifting, sliding off or the button
  changing cancels it. Finger and laser share one timer.
- Near the keys, point the finger and hide that hand's laser. A fist closed there doesn't grab the
  table until it opens.
- Only the plate under the keys blocks the laser. A transparent margin that blocks it refuses clicks
  meant for what's behind.
- Place the keys within a seated reach without covering the board. The human found the first guess too
  small and too far, so ask early about size and distance.
