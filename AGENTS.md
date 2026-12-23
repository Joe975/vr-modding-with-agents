# Maintaining this kit

This file is for agents working **on the kit itself**. If you've been asked to set the kit up in
someone's mod repo, ignore this file and follow `README.md` ("For agents: setting up the kit");
the files to copy are in `templates/`.

## What the kit is for

Someone with a VR headset, a flat-screen PC game and a coding agent wants to play that game in VR.
They needn't be a developer. The kit gives their agent the method and the tools. Judge every part
of it against these outcomes. The left column is the author's; the right was inferred from the kit,
so question it if it gets in the way.

| Outcome | It's working when |
|---|---|
| **Homework first.** The agent finds existing mods, frameworks and how the engine draws before it writes code. | `RESEARCH.md` has sources, and the person agreed the plan before any mod code. |
| **The agent tests its own work.** It sees both eyes, drives the controls and reads the game's state. The person isn't asked "did that work?". | Each fix has a check that failed before it and passes after. A flat fallback, a frozen eye or an input the game ignored can't pass. |
| **Headset time goes on feel.** The person plays, talks and complains. The agent reproduces, fixes and proves each complaint, or asks. | Complaints come back as proven fixes, in batches. A short first look comes early, before long unattended work. |
| **The person decides** what's fun, the project's scope and whether to publish. The agent proposes. | Their choices are written down and later work doesn't reverse them. |
| **The mod can be shared.** | Nothing of the game's is in the repo or package. After a game update the mod refuses to hook and says why. |

Constraints, from the author's guide and this repo's history:

- It aims to help with any game, from the same files in Codex and Claude Code. One prompt sets it up.
- Checks are cheap to read: a script prints a verdict, and images and traces are opened only when
  it fails.
- Publisher rules are reported with sources and the person decides. No blanket offline-only rule.
- OpenXR by default, and same-frame stereo where the engine allows it.

It is a method with checking tools. It isn't a VR framework, a test driver or a game adapter: those
are built in each mod.

## How it's laid out

Each layer is read less often than the one above it, so put a lesson as far down as it can go:

1. `templates/AGENTS.md` is in every session of a mod repo. It holds the rules, one or two lines each.
2. A skill's `SKILL.md` is loaded when its job comes up. It holds the method, and says when to read the
   pages below it.
3. `references/` and `topics/` are read for one task or one kind of game.

State a rule in full in one place and link to it from the others. The template's one-line version is
the exception, because an agent may not have loaded the skill. Owners of the ones that used to spread:

| Rule | Owner |
|---|---|
| Look don't count, a fallback can pass, the three eye checks | `vr-mod-test-harness/SKILL.md` |
| Correct stereo and hardware claims; workarounds and measuring speed | its `rendering-compatibility.md`; its `performance.md` |
| First headset look, reproduce before fixing | `vr-playtest-loop/SKILL.md` |
| Auditing the built package | `vr-mod-release/SKILL.md` |

Every harness script ends through `scripts/verdict.py`, so exit codes and the ERROR line mean the same
in all of them. Mod repos call the scripts by path and import from `eye_flicker.py`, and the guide links
to several files, so don't rename them casually.

## What belongs here

Only what mod developers copy and use: `README.md`, `LICENSE`, `templates/`, `skills/`,
`checklists/`, and `tests/` for the scripts. Nothing else.

- **Game-agnostic only.** No examples, numbers, names or screenshots from any particular game
  mod, and no references to the author's own project, notes, timeline or playtests. Turn a lesson
  from a specific mod into general advice ("a mod can report thousands of submitted pairs while
  the headset shows Waiting"), keeping any useful number as a starting default.
- Check applicability beyond game names: combat, skeletons, virtual pads and on-foot locomotion
  are optional capabilities, not universal prerequisites. Keep concrete patterns conditional;
  distinguish requested actions from observed game outcomes. Exercise the harness examples for
  melee, puzzle interaction and vehicles when changing the shared contracts.
- **No writeup content.** The narrative guide, its images, the site and the author's working
  notes live elsewhere and are not part of this repo. Don't add them back.
- Skills use the `SKILL.md` format with `name` and a trigger-rich `description`, and are written
  as instructions to an agent, not prompts in the human's voice.

## Before you commit

Run `python -m unittest tests.test_kit` (needs `numpy` and `pillow`). It checks the scripts, the skill
frontmatter, links, that the repo holds only the kit, and that no game-specific names slipped in.
CI runs the same tests on every push.
