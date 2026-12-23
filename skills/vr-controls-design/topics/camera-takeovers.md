# When the game takes the camera during play

Read this for an embodied view of a game that pulls its own camera away for finishers, get-ups,
grapples or lunges, or to let the player fly a free camera around a paused scene. Full cutscenes:
[defaults](defaults.md).

- **Stand the eyes beside the character.** When the game pulls its camera a few metres back for an animation (a get-up, a finisher, a
  ledge drop) and the view follows it, the player sees their body from outside with the hands
  floating. Stand the eyes beside the character at the learned standing eye height instead, keep
  the first-person heading, and return when the game gives control back.
- **Takeovers end when control returns, not when the camera does.** After a finisher, grapple or
  similar, the game hands movement back to the player before its camera glides back to the head,
  often by a second or two. Waiting for the camera leaves the player watching their character walk
  off before the view cuts onto it. Detect control back from the game's state if it exposes it, or
  from the character's root moving with the stick (e.g. 1.5 m/s or more within 30° of the stick's
  direction for 0.1 s), and keep the camera return as a fallback. Also check the stick's heading
  during a takeover: if it's read against the game's turned camera rather than the view, movement
  goes off in an unrelated direction.
- **Takeovers also end when the animation has settled.** With no stick push the game's camera can
  stay out for a long time, and the view waits on a character that has already stopped. Hand back
  once the character has moved and then stayed still: root, head and both hands all under about
  0.35 m/s for about 0.3 s. The root alone isn't enough, because it can stop while the arms work
  through the rest of the animation for seconds. Requiring movement first keeps a takeover that
  hasn't started from ending, and a new animation moving the character should hold again.
- **Not every camera excursion is a takeover.** Camera distance alone can't separate a lunging
  combo strike from a real takeover: the game's camera trails the lunge past the limit, the view
  holds, and the character ends up metres away from the player. If the game's animation state
  can't be read live, input history may separate them. After an unbroken chain of attacks (three,
  each within about 1.5 s, no parry or finisher input since), widen the limit (2.5 m against a 1 m
  limit) until the camera is back, and let the view ride with the character. Count the rule over
  every recorded takeover before trusting it, and ask the human about comfort, because the view
  now travels with the lunge.
- **Free-camera viewer:** where the game has a pause or photo mode, the mod can fly the eyes around
  the frozen scene. A button can also let the game run under that free camera with a neutral pad,
  so an animation plays out with sound. End it with the settle rule above, a short limit if nothing
  moves (3 s) and a cap (10 s). A play that runs its course goes back to the game rather than
  freezing; only the player's own press freezes it. Controls still held at the end wait for their
  release.
