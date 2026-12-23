import contextlib
import datetime as dt
import io
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "vr-playtest-loop" / "scripts"
HARNESS = ROOT / "skills" / "vr-mod-test-harness" / "scripts"
sys.path.insert(0, str(HARNESS))  # as when a script is run: they import each other


def load(name, folder=SCRIPTS):
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


voice = load("voice_capture")
inter = load("interleave")
frames = load("frame_check", HARNESS)
tq = load("trace_query", HARNESS)
expect = load("check_expect", HARNESS)
flicker = load("eye_flicker", HARNESS)
fresh = load("eye_freshness", HARNESS)
upright = load("upright_check", HARNESS)
tiles = load("tile_change", HARNESS)
ab = load("ab_judge", HARNESS)


class VoiceCaptureTests(unittest.TestCase):
    def test_trigger_requires_whole_utterance(self):
        self.assertTrue(voice.is_trigger("Go ahead."))
        for text in ("Don't go ahead", "I'll go ahead and test the pistol", "go ahead now"):
            self.assertFalse(voice.is_trigger(text))
        self.assertFalse(voice.is_trigger("anything", ""))

    def test_device_never_falls_back_to_unrelated_microphone(self):
        devices = [{"name": "Valve output", "max_input_channels": 0},
                   {"name": "Desk mic", "max_input_channels": 1},
                   {"name": "Valve VR Radio & HMD Mic", "max_input_channels": 1}]
        self.assertEqual(voice.resolve_device(devices, "Valve")[0], 2)
        self.assertEqual(voice.resolve_device(devices, "1")[0], 1)
        with self.assertRaises(ValueError):
            voice.resolve_device(devices, "Missing")

    def test_pause_flush_preserves_capture_start_and_preroll(self):
        segmenter = voice.Segmenter(silence=0.09)
        quiet, speech = np.zeros(voice.BLOCK), np.ones(voice.BLOCK) * 0.1
        for i in range(8):
            self.assertIsNone(segmenter.feed(quiet, i))
        for i in range(5):
            self.assertIsNone(segmenter.feed(speech, 8 + i))
        self.assertIsNone(segmenter.feed(quiet, 13))
        self.assertIsNone(segmenter.feed(quiet, 14))
        stamp, audio = segmenter.feed(quiet, 15)
        self.assertEqual(stamp, 2)
        self.assertEqual(len(audio), 14 * voice.BLOCK)

    def test_continuous_commentary_is_bounded_without_silence(self):
        segmenter = voice.Segmenter(maximum=0.3)
        speech = np.ones(voice.BLOCK) * 0.1
        chunks = [part for i in range(30) if (part := segmenter.feed(speech, i))]
        self.assertEqual([stamp for stamp, _ in chunks], [0, 10, 20])

    def test_short_click_does_not_generate_a_transcript(self):
        segmenter = voice.Segmenter(silence=0.09)
        self.assertIsNone(segmenter.feed(np.ones(voice.BLOCK) * 0.1, 0))
        for i in range(1, 20):
            self.assertIsNone(segmenter.feed(np.zeros(voice.BLOCK), i))
        self.assertIsNone(segmenter.flush())


class VoiceSessionTests(unittest.TestCase):
    """A whole session with a fake microphone and speech model. All the audio is already queued when
    the loop starts, as it is while a busy PC transcribes the previous remark."""

    def session(self, remarks, on_transcribe):
        """Run a session of remarks, each a second of speech and a pause; (transcript text, WAV seconds)."""
        import sys
        import tempfile
        import types
        import wave
        from unittest import mock
        speech = [np.full((voice.BLOCK, 1), 0.1, np.float32)] * 34
        pause = [np.zeros((voice.BLOCK, 1), np.float32)] * 50
        blocks = [b for i in range(remarks) for b in speech + (pause if i < remarks - 1 else [])]
        calls = []

        class Stream:
            def __init__(self, callback, **_):
                self.callback = callback

            def __enter__(self):
                for block in blocks:
                    self.callback(block, voice.BLOCK, None, None)

            def __exit__(self, *_):
                return False

        class Model:
            def __init__(self, *_, **__):
                pass

            def transcribe(self, audio, **_):
                calls.append(len(audio))
                on_transcribe(len(calls), out)
                return [types.SimpleNamespace(text=f"remark {len(calls)}")], None

        mic = types.SimpleNamespace(query_devices=lambda: [{"name": "Mic", "max_input_channels": 1}],
                                    check_input_settings=lambda **_: None, InputStream=Stream)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "session"
            argv = ["voice_capture.py", "--device", "Mic", "--out", str(out), "--seconds", "20"]
            with mock.patch.dict(sys.modules, sounddevice=mic, faster_whisper=types.SimpleNamespace(WhisperModel=Model)), \
                    mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                voice.main()
            with wave.open(str(out / "audio.wav")) as recording:
                seconds = recording.getnframes() / voice.RATE
            return (out / "transcript.md").read_text(encoding="utf-8"), seconds, len(blocks) * voice.BLOCK / voice.RATE

    def test_what_was_said_before_the_stop_is_kept(self):
        def stop_while_transcribing(call, out):
            (out / "STOP").write_text("")
        text, recorded, spoken = self.session(3, stop_while_transcribing)
        self.assertEqual([f"remark {n}" in text for n in (1, 2, 3)], [True, True, True], text)
        self.assertAlmostEqual(recorded, spoken)
        self.assertIn("stop file", text)

    def test_a_failed_transcription_does_not_end_the_recording(self):
        def fail_once(call, out):
            if call == 1:
                raise RuntimeError("out of memory")
            (out / "STOP").write_text("")
        text, recorded, spoken = self.session(3, fail_once)
        self.assertIn("not transcribed: RuntimeError: out of memory", text)
        self.assertIn("remark 2", text)
        self.assertIn("remark 3", text)
        self.assertAlmostEqual(recorded, spoken)


TRANSCRIPT = """# VR playtest feedback

Started: 2026-10-18T14:14:02+13:00

- [2026-10-18T14:19:11.310+13:00] It suddenly stopped taking my inputs.
- [2026-10-18T14:21:00.000+13:00] Shadows differ in each eye.
<!-- Closed: stop file -->
"""


class InterleaveTests(unittest.TestCase):
    def test_parses_only_note_lines(self):
        notes = inter.parse_notes(TRANSCRIPT)
        self.assertEqual([text for _, text in notes],
                         ["It suddenly stopped taking my inputs.", "Shadows differ in each eye."])
        self.assertEqual(notes[0][0].utcoffset(), dt.timedelta(hours=13))

    def test_window_uses_iso_and_bare_clock_lines(self):
        log = [
            "14:18:40.000 too early, outside the 15 s window",
            "2026-10-18T14:19:07.173+13:00 trace disarmed: game not foreground",
            "[14:19:09.5] input: native polls stalled",
            "no timestamp here",
            "14:19:20.000 after the window",
        ]
        out = inter.interleave(inter.parse_notes(TRANSCRIPT), log, context=15, after=3)
        first = out.split("## 14:21:00")[0]
        self.assertIn("trace disarmed", first)
        self.assertIn("native polls stalled", first)
        self.assertNotIn("too early", first)
        self.assertNotIn("after the window", first)
        self.assertNotIn("no timestamp", out)
        self.assertIn("(no log lines in this window)", out.split("## 14:21:00")[1])

    def test_utc_log_lines_line_up_with_local_notes(self):
        log = ["2026-10-18T01:19:05Z focus lost"]
        out = inter.interleave(inter.parse_notes(TRANSCRIPT), log, context=15)
        self.assertIn("focus lost", out.split("## 14:21:00")[0])

    def test_trace_events_are_placed_by_the_header_start(self):
        # `t` is seconds from the run's start, so it only lines up through the header's wall clock.
        trace = [json.dumps(r) for r in (
            {"t": 0.0, "type": "header", "start": "2026-10-18T14:19:00.000+13:00", "hz": 30},
            {"t": 5.0, "type": "sample", "metrics": {"x": 1}},
            {"t": 9.25, "type": "event", "event": "parry", "detail": "rejected: too slow"},
            {"t": 115.0, "type": "event", "event": "focus_lost"},
        )]
        lines = inter.trace_lines(trace)
        self.assertEqual(lines[1], '2026-10-18T14:19:09.250+13:00 [trace t=9.250] parry {"detail": "rejected: too slow"}')
        self.assertEqual(len(lines), 3)  # samples are left out
        out = inter.interleave(inter.parse_notes(TRANSCRIPT), lines, context=15)
        first, second = out.split("## 14:21:00")
        self.assertIn("parry", first)
        self.assertIn("focus_lost", second)
        self.assertIsNone(inter.trace_lines(["14:19:09 plain log line"]))
        with self.assertRaisesRegex(ValueError, "wall-clock start"):
            inter.trace_lines([json.dumps({"t": 0.0, "type": "header"})])

    def test_a_trace_cut_short_by_a_crash_keeps_its_events(self):
        # The game died mid-write: the whole trace used to be read as an ordinary log and every event
        # vanished from the timeline. A header without `t`, or a byte-order mark, did the same.
        import tempfile
        event = json.dumps({"t": 9.25, "type": "event", "event": "parry"})
        start = {"type": "header", "start": "2026-10-18T14:19:00.000+13:00"}
        with tempfile.TemporaryDirectory() as tmp:
            transcript, trace = Path(tmp) / "t.md", Path(tmp) / "trace.jsonl"
            transcript.write_text(TRANSCRIPT, encoding="utf-8")
            for text, encoding in ((json.dumps({"t": 0.0} | start) + f'\n{event}\n{{"t": 9.3, "ty', "utf-8"),
                                   (json.dumps(start) + f"\n{event}", "utf-8"),
                                   (json.dumps({"t": 0.0} | start) + f"\n{event}", "utf-8-sig")):
                trace.write_text(text, encoding=encoding)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(inter.main([str(transcript), str(trace)]), 0)
                self.assertIn("[trace t=9.250] parry", out.getvalue())

    def test_a_log_without_timestamps_is_named_in_the_timeline(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            transcript, log = Path(tmp) / "t.md", Path(tmp) / "game.log"
            transcript.write_text(TRANSCRIPT, encoding="utf-8")
            log.write_text("frame 100 stereo stopped\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(inter.main([str(transcript), str(log)]), 0)
            self.assertTrue(out.getvalue().startswith("WARNING: no line with a timestamp in"), out.getvalue())

    def test_clock_times_cross_midnight_and_lookalikes_are_skipped(self):
        notes = inter.parse_notes("- [2026-10-18T23:59:50+13:00] before\n- [2026-10-19T00:00:10+13:00] after")
        out = inter.interleave(notes, ["23:59:45 loading", "00:00:05 spawned", "adapter 99:88:77 found"], context=8)
        before, after = out.split('"after"')
        self.assertIn("loading", before)
        self.assertIn("spawned", after)
        self.assertNotIn("adapter", out)

    def test_cli_writes_utf8_on_a_legacy_console_and_fails_without_notes(self):
        import sys
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            transcript, log, empty = Path(tmp) / "t.md", Path(tmp) / "game.log", Path(tmp) / "empty.md"
            transcript.write_text(TRANSCRIPT.replace("Shadows", "Shadows → flicker"), encoding="utf-8")
            log.write_text("14:20:55 renderer: ≈ 3 ms\n", encoding="utf-8")
            empty.write_text("# nothing said\n", encoding="utf-8")
            raw = io.BytesIO()
            legacy = io.TextIOWrapper(raw, encoding="cp1252")  # what `> timeline.md` gets on Windows
            saved, sys.stdout = sys.stdout, legacy
            try:
                self.assertEqual(inter.main([str(transcript), str(log)]), 0)
                sys.stdout.flush()
            finally:
                sys.stdout = saved
            self.assertIn("→ flicker", raw.getvalue().decode("utf-8"))
            with contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(inter.main([str(empty), str(log)]), 1)
            self.assertIn("No notes found", err.getvalue())


def scene(seed, shape=(240, 360)):
    # Smooth random "scene": low-res noise blown up and blurred a little.
    rng = np.random.default_rng(seed)
    coarse = rng.random((shape[0] // 12 + 2, shape[1] // 12 + 2))
    img = np.kron(coarse, np.ones((12, 12)))[: shape[0], : shape[1]]
    return (img + np.roll(img, 3, 0) + np.roll(img, 3, 1) + np.roll(img, (3, 3), (0, 1))) / 4


def depth_pair():
    """Two eyes of a scene with depth: the background at one disparity, a nearer block at another."""
    wide, near = scene(7, (240, 400)), scene(13, (240, 400))
    left, right = wide[:, 10:370].copy(), wide[:, 2:362].copy()  # background: left[x] == right[x + 8]
    left[80:200, 120:240] = near[80:200, 120:240]
    right[80:200, 134:254] = near[80:200, 120:240]  # nearer: left[x] == right[x + 14]
    return left, right


def verdict(results):
    return {line.split()[0] + ("-" + line.split()[1] if line.startswith("stereo") else ""): ok
            for ok, line in results}


class FrameCheckTests(unittest.TestCase):
    def test_flat_frame_fails_blank_and_textured_frame_passes(self):
        results = frames.run_checks({"left": np.zeros((100, 120))})
        self.assertFalse(results[0][0])
        self.assertTrue(frames.run_checks({"left": scene(1)})[0][0])

    def test_known_bad_screen_is_rejected_and_other_scenes_are_not(self):
        waiting = scene(2)
        noisy = np.clip(waiting + np.random.default_rng(0).normal(0, 0.02, waiting.shape), 0, 1)
        self.assertFalse(frames.run_checks({"left": noisy}, reject=[("waiting", waiting)])[1][0])
        self.assertTrue(frames.run_checks({"left": scene(3)}, reject=[("waiting", waiting)])[1][0])

    def test_golden_reference_survives_resolution_change_but_not_a_different_scene(self):
        golden = scene(4, (480, 720))
        capture = golden[::2, ::2]
        self.assertGreater(frames.similarity(capture, golden), 0.9)
        self.assertLess(frames.similarity(scene(5), golden), 0.6)

    def test_shift_sign_and_size(self):
        wide = scene(6, (240, 400))
        left, right = wide[:, 10:370], wide[:, 4:364]  # left[x] == right[x + 6]
        dx, dy = frames.shift(left, right)
        self.assertEqual((dx, dy), (-6, 0))

    def test_stereo_pair_with_disparity_passes(self):
        left, right = depth_pair()
        results = frames.run_checks({"left": left, "right": right})
        self.assertTrue(all(ok for ok, _ in results), results)

    def test_one_disparity_across_the_frame_is_a_flat_picture(self):
        # A 2D panel (a waiting screen, a mono image at one depth) shifts as a whole: it correlates
        # well and lines up, so only the depth check catches it.
        wide = scene(7, (240, 400))
        results = verdict(frames.run_checks({"left": wide[:, 10:370], "right": wide[:, 2:362]}))
        self.assertTrue(results["stereo-correlation"] and results["stereo-shift"])
        self.assertFalse(results["depth"])

    def test_passing_checks_without_enough_evidence_are_inconclusive(self):
        left, right = depth_pair()
        two = {"left": left, "right": right}
        ok = frames.run_checks(two)
        self.assertEqual(frames.verdict(ok, two)[0], "INCONCLUSIVE")
        self.assertEqual(frames.verdict(ok, two, reject=[("waiting", scene(2))])[0], "PASS")
        self.assertEqual(frames.verdict(ok, two, ref=("golden", left))[0], "PASS")
        one = {"left": left}
        word, reason = frames.verdict(frames.run_checks(one, reject=[("waiting", scene(2))]), one,
                                      reject=[("waiting", scene(2))])
        self.assertEqual(word, "INCONCLUSIVE")
        self.assertIn("both eyes", reason)

    def test_stereo_catches_mono_copy_wrong_scene_and_vertical_offset(self):
        tall = scene(8, (300, 360))
        mono = verdict(frames.run_checks({"left": tall[:240], "right": tall[:240].copy()}))
        self.assertFalse(mono["stereo-eyes"])
        other = verdict(frames.run_checks({"left": tall[:240], "right": scene(9)}))
        self.assertFalse(other["stereo-correlation"])
        offset = verdict(frames.run_checks({"left": tall[:240], "right": tall[30:270]}))
        self.assertFalse(offset["stereo-shift"])

    def test_depth_is_searched_around_a_large_overall_offset(self):
        # Headset eyes with asymmetric fields of view sit ~20% of the frame apart as a whole; a
        # search around zero matches nothing and used to fail real stereo.
        wide, near = scene(21, (240, 520)), scene(22, (240, 520))
        left, right = wide[:, 0:360].copy(), wide[:, 62:422].copy()  # background: left - right = +62
        left[:, 90:180] = near[:, 90:180]
        right[:, 50:140] = near[:, 90:180]  # a pillar at its own disparity: +40
        results = frames.run_checks({"left": left, "right": right})
        self.assertTrue(verdict(results)["depth"], results)

    def test_receding_floor_with_near_objects_is_not_a_flat_picture(self):
        # Every row of a floor sits at its own disparity, so a large tile matches nothing; real eye
        # captures of a room used to fail as "one flat picture" because of it.
        wide = np.kron(scene(29, (360, 600)), np.ones((3, 3)))
        rows = np.arange(1080)
        gap = np.where(rows < 540, 0, (rows - 540) * 60 // 540)
        left = wide[:, 200:1160].copy()
        right = np.stack([wide[y, 200 + gap[y]:1160 + gap[y]] for y in rows])
        results = frames.run_checks({"left": left, "right": right})
        self.assertTrue(verdict(results)["depth"], results)

    def test_slight_depth_is_unsure_until_near_and_far_boxes_confirm_it(self):
        # A distant scene: the lower half is 4 px nearer than the rest of a 960 px wide eye.
        wide = np.kron(scene(30, (360, 600)), np.ones((3, 3)))
        left, right = wide[:, 200:1160].copy(), wide[:, 200:1160].copy()
        right[700:] = wide[700:, 204:1164]
        two = {"left": left, "right": right}
        results = frames.run_checks(two)
        self.assertIsNone(verdict(results)["depth"], results)
        boxed = verdict(frames.run_checks(two, near=(0.2, 0.7, 0.8, 1.0), far=(0.2, 0.0, 0.8, 0.5)))
        self.assertTrue(boxed["near"] and boxed["depth"], boxed)
        upside = verdict(frames.run_checks(two, near=(0.2, 0.0, 0.8, 0.5), far=(0.2, 0.7, 0.8, 1.0)))
        self.assertFalse(upside["near"])
        self.assertIsNone(upside["depth"])

    def test_too_few_matched_tiles_is_unsure_not_a_fail(self):
        left, right = depth_pair()
        left, right = left.copy(), right.copy()
        left[:, 90:], right[:, 90:] = 0.5, 0.5  # only the left quarter has texture
        results = frames.run_checks({"left": left, "right": right})
        depth_ok = [ok for ok, line in results if line.startswith("depth")]
        self.assertEqual(depth_ok, [None])
        word, reason = frames.verdict(results, {"l": left, "r": right}, reject=[("waiting", scene(2))])
        self.assertEqual(word, "INCONCLUSIVE")
        self.assertIn("depth couldn't judge", reason)

    def test_region_shift_measures_source_pixels_to_a_fraction(self):
        wide = scene(23, (720, 1200))
        big = np.kron(wide, np.ones((2, 2)))  # smooth at source scale, 1440 x 2400
        left, right = big[:, 12:1812], big[:, 0:1800]  # left[x] == right[x + 12]: left - right = -12
        dx, dy, _ = frames.region_shift(left, right, (0.2, 0.2, 0.8, 0.8))
        self.assertAlmostEqual(dx, -12, delta=0.5)
        self.assertAlmostEqual(dy, 0, delta=0.5)

    def test_near_box_must_sit_at_a_larger_disparity_than_far(self):
        wide, near = scene(24, (240, 400)), scene(25, (240, 400))
        left, right = wide[:, 8:368].copy(), wide[:, 10:370].copy()  # background: left - right = +2
        left[60:220, 128:268] = near[60:220, 120:260]
        right[60:220, 120:260] = near[60:220, 120:260]  # nearer block: left - right = +8
        two = {"left": left, "right": right}
        near_box, far_box = (0.40, 0.30, 0.70, 0.88), (0.0, 0.0, 1.0, 0.22)
        good = verdict(frames.run_checks(two, near=near_box, far=far_box))
        self.assertTrue(good["near"])
        swapped = verdict(frames.run_checks(two, near=far_box, far=near_box))
        self.assertFalse(swapped["near"])

    def test_same_pose_eyes_must_line_up_everywhere(self):
        # Zero separation: identical eyes pass; a warp that moves part of one eye by a few pixels
        # (lens distortion pushes the edges out) fails, though the plain stereo checks can't see it.
        img = np.kron(scene(26, (240, 360)), np.ones((3, 3)))
        warped = img.copy()
        warped[:, 540:] = np.roll(img, 4, axis=1)[:, 540:]
        same = frames.run_checks({"left": img, "right": img.copy()}, same_pose_mode=True)
        self.assertTrue(all(ok for ok, _ in same), same)
        bad = verdict(frames.run_checks({"left": img, "right": warped}, same_pose_mode=True))
        self.assertFalse(bad["pose"])

    def test_every_failed_check_fails_the_verdict_and_the_exit_code(self):
        # The pose and near checks compare numpy numbers, and np.False_ is not False: their FAIL lines
        # used to be followed by VERDICT PASS.
        import tempfile
        img = np.kron(scene(26, (240, 360)), np.ones((3, 3)))
        warped = img.copy()
        warped[:, 540:] = np.roll(img, 4, axis=1)[:, 540:]
        left, right = depth_pair()
        with tempfile.TemporaryDirectory() as tmp:
            waiting = save_image(tmp, "waiting.png", scene(2))
            pose = [save_image(tmp, "a.png", img), save_image(tmp, "b.png", warped), "--same-pose"]
            # depth_pair() has the right eye's image first by this check's sign: near sits at -14, far at -8.
            near = [save_image(tmp, "l.png", left), save_image(tmp, "r.png", right),
                    "--near", "0.36,0.36,0.64,0.8", "--far", "0,0,1,0.3"]
            for args, name in ((pose, "pose"), (near, "near")):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = frames.main([*args, "--reject", waiting])
                self.assertIn(f"FAIL {name}", out.getvalue())
                self.assertIn("VERDICT FAIL (1 of", out.getvalue())
                self.assertEqual(code, 1, out.getvalue())

    def offset_eyes(self, offset, near):
        """Eyes with off-centre projections: the background at +offset px (left - right), a block at
        +offset + near."""
        wide, block = scene(24, (480, 1000)), scene(25, (480, 1000))
        left, right = wide[:, 200 - offset:800 - offset].copy(), wide[:, 200:800].copy()
        left[200:440, 240:360] = block[200:440, 240:360]
        right[200:440, 240 - offset - near:360 - offset - near] = block[200:440, 240:360]
        return left, right

    def test_near_and_far_boxes_work_with_asymmetric_headset_eyes(self):
        # Both eyes' images sit ~20% of the frame apart as a whole, more than the near box is wide.
        near_box, far_box = (0.41, 0.45, 0.59, 0.9), (0.3, 0.0, 0.9, 0.35)
        for near, expected in ((12, True), (-12, False)):
            left, right = self.offset_eyes(120, near)
            results = frames.run_checks({"left": left, "right": right}, near=near_box, far=far_box)
            self.assertEqual(verdict(results)["near"], expected, results)
            measured = [float(v) for v in re.findall(r"([+-][\d.]+) px", next(line for _, line in results if line.startswith("near")))]
            np.testing.assert_allclose(measured, [120 + near, 120], atol=0.2)

    def test_a_near_box_that_matches_nothing_is_unsure(self):
        left, right = self.offset_eyes(120, 12)
        right[200:440] = scene(27, (240, 600))  # the near object is missing from the right eye
        results = frames.run_checks({"left": left, "right": right}, near=(0.41, 0.45, 0.59, 0.9), far=(0.3, 0.0, 0.9, 0.35))
        self.assertIsNone(verdict(results)["near"], results)

    def test_same_pose_allows_the_known_offset_between_the_eyes_projections(self):
        wide = scene(28, (480, 1000))
        left, right = wide[:, 80:680], wide[:, 200:800]  # one pose, off-centre projections 120 px apart
        two = {"left": left, "right": right}
        unexplained = frames.run_checks(two, same_pose_mode=True)
        self.assertFalse(verdict(unexplained)["pose"])
        self.assertIn("--pose-offset", unexplained[-1][1])  # says what a whole-frame shift can mean
        self.assertTrue(verdict(frames.run_checks(two, same_pose_mode=True, pose_offset=120))["pose"])
        self.assertFalse(verdict(frames.run_checks(two, same_pose_mode=True, pose_offset=117))["pose"])
        warped = right.copy()
        warped[:, 300:] = np.roll(right, 4, axis=1)[:, 300:]
        bent = frames.run_checks({"left": left, "right": warped}, same_pose_mode=True, pose_offset=120)
        self.assertFalse(verdict(bent)["pose"])

    def test_boxes_are_fractions_in_order(self):
        self.assertEqual(frames.parse_box("0.1,0.2,0.5,0.9"), (0.1, 0.2, 0.5, 0.9))
        for text in ("0.5,0.2,0.1,0.9", "0,0,1.5,1", "0,0,1"):
            with self.assertRaises(ValueError):
                frames.parse_box(text)

    def test_cli_writes_previews_only_on_failure(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            def save(name, gray):
                path = Path(tmp) / name
                Image.fromarray((gray * 255).astype(np.uint8)).save(path)
                return str(path)
            left, right = depth_pair()
            left, right, waiting = save("left.png", left), save("right.png", right), save("waiting.png", scene(2))
            flat = save("flat.png", np.zeros((900, 1600)))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(frames.main([left, right, "--reject", waiting]), 0)
                self.assertFalse(Path(left).with_suffix(".preview.png").exists())
                self.assertEqual(frames.main([flat, "--max-side", "400"]), 1)
                self.assertEqual(frames.main([left, right]), 2)
                self.assertEqual(frames.main([left, "--reject", waiting]), 2)
                self.assertEqual(frames.main([str(Path(tmp) / "missing.png"), "--reject", waiting]), 2)
            lines = out.getvalue().splitlines()
            self.assertEqual([line.split(" (")[0].split(":")[0] for line in lines if line.startswith(("VERDICT", "ERROR"))],
                             ["VERDICT PASS", "VERDICT FAIL", "VERDICT INCONCLUSIVE", "VERDICT INCONCLUSIVE",
                              "ERROR FileNotFoundError"])
            self.assertTrue(Path(left).with_suffix(".preview.png").exists())
            with Image.open(Path(flat).with_suffix(".preview.png")) as preview:
                self.assertEqual(max(preview.size), 400)


TRACE = sorted([
    {"t": 0.0, "type": "header", "hz": 30},
    *[{"t": i / 10, "type": "sample", "metrics": {"head_offset_metres": [0.1 * i, None, 0.0]}} for i in range(1, 50)],
    {"t": 2.05, "type": "event", "event": "dodge", "detail": "left"},
    {"t": 4.0, "type": "event", "event": "focus_lost"},
], key=lambda r: r["t"])


class TraceQueryTests(unittest.TestCase):
    def test_count_summarises_without_rows(self):
        out = tq.counts(TRACE)
        self.assertIn("52 records, 0.000-4.900 s", out)
        self.assertIn("49\tsample", out)
        self.assertIn("1\tevent dodge", out)

    def test_window_around_event_keeps_events_and_downsamples_samples(self):
        rows = tq.query(TRACE, around="dodge", width=0.5, every=2)
        self.assertEqual([r["t"] for r in rows], [1.6, 1.8, 2.0, 2.05, 2.2, 2.4])

    def test_fields_dotted_paths_nulls_and_limit(self):
        rows = tq.query(TRACE, type_="sample", start=1.0, end=1.3)
        out = tq.format_rows(rows, ["t", "metrics.head_offset_metres.0", "metrics.head_offset_metres.1"], limit=2)
        self.assertEqual(out.splitlines(), [
            "t\tmetrics.head_offset_metres.0\tmetrics.head_offset_metres.1",
            "1.000\t1.000\t-", "1.100\t1.100\t-", "... 2 more rows (narrow the window, raise --every or --limit)"])

    def test_events_default_to_their_own_keys(self):
        rows = tq.query(TRACE, type_="event")
        self.assertEqual(tq.format_rows(rows, tq.default_fields(rows), 10).splitlines()[0], "t\ttype\tevent\tdetail")

    def test_mistyped_event_names_are_errors_not_empty_results(self):
        for kwargs in ({"around": "doge"}, {"event": "doge"}):
            with self.assertRaisesRegex(ValueError, "no event named 'doge'.*dodge, focus_lost"):
                tq.query(TRACE, **kwargs)
        self.assertEqual(tq.query(TRACE, type_="event", start=10.0), [])  # no match in a window is fine
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "trace.jsonl"
            trace.write_text("\n".join(json.dumps(r) for r in TRACE), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(tq.main([str(trace), "--around", "doge"]), 2)
                self.assertEqual(tq.main([str(Path(tmp) / "missing.jsonl"), "--count"]), 2)
                self.assertEqual(tq.main([str(trace), "--around", "dodge"]), 0)
            self.assertEqual([line.split(":")[0] for line in out.getvalue().splitlines()[:2]],
                             ["ERROR NoSuchEvent", "ERROR FileNotFoundError"])


class CheckExpectTests(unittest.TestCase):
    METRICS = {"terminal": "completed", "root": {"right_metres": 0.62, "forward_metres": 0.11},
               "dodge_windows": [{"right_metres": 0.6}], "error": None}

    def test_min_max_equals_count_and_index(self):
        results = expect.check([
            {"metric": "root.right_metres", "min": 0.5},
            {"metric": "root.forward_metres", "max": 0.08, "why": "no forward drift"},
            {"metric": "terminal", "equals": "completed"},
            {"metric": "dodge_windows.#", "equals": 1},
            {"metric": "dodge_windows.0.right_metres", "min": 0.5, "max": 1.0},
        ], self.METRICS)
        self.assertEqual([ok for ok, _ in results], [True, False, True, True, True])
        self.assertEqual(results[1][1], "root.forward_metres = 0.110 (max 0.08)  [no forward drift]")

    def test_missing_metric_and_non_numbers_fail(self):
        results = expect.check([{"metric": "root.up_metres", "min": 0}, {"metric": "terminal", "min": 0}], self.METRICS)
        self.assertEqual([ok for ok, _ in results], [False, False])
        self.assertIn("= missing", results[0][1])
        with self.assertRaises(ValueError):
            expect.check([{"metric": "terminal"}], self.METRICS)

    def test_every_bound_counts_and_a_misspelt_one_is_an_error(self):
        self.assertFalse(expect.check([{"metric": "root.right_metres", "equals": 0.62, "max": 0.5}], self.METRICS)[0][0])
        with self.assertRaisesRegex(ValueError, "unknown keys: maximum"):
            expect.check([{"metric": "root.right_metres", "min": 0, "maximum": 0.5}], self.METRICS)

    def test_a_run_that_cannot_be_judged_exits_2_not_1(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            scenario, metrics = Path(tmp) / "s.json", Path(tmp) / "m.json"
            scenario.write_text(json.dumps({"expect": [{"metric": "terminal", "equals": "completed"}]}), encoding="utf-8")
            metrics.write_text("{not json", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(expect.main([str(scenario), str(metrics)]), 2)
                self.assertEqual(expect.main([str(scenario), str(Path(tmp) / "missing.json")]), 2)
                metrics.write_text(json.dumps({"terminal": "aborted"}), encoding="utf-8")
                self.assertEqual(expect.main([str(scenario), str(metrics)]), 1)
                scenario.write_text(json.dumps({"frames": []}), encoding="utf-8")
                self.assertEqual(expect.main([str(scenario), str(metrics)]), 2)
            lines = out.getvalue().splitlines()
            self.assertTrue(lines[0].startswith("ERROR JSONDecodeError") and lines[1].startswith("ERROR FileNotFoundError"), lines)
            self.assertIn("no expect list", lines[-1])


EYE_H, EYE_W = 88, 160


def game_frames(n, edit=None, repeat=2):
    """n game frames, each captured `repeat` times: a texture brightening smoothly."""
    x = np.arange(EYE_W, dtype=np.float32)
    frames = []
    for t in range(n):
        rgb = np.repeat(np.tile(40 + 0.4 * x + 0.5 * t, (EYE_H, 1))[..., None], 3, axis=2)
        if edit:
            edit(t, rgb)
        frames += [rgb] + [rgb.copy() for _ in range(repeat - 1)]
    return np.stack(frames)


def write_stream(prefix, left, right, start="20:05:10"):
    both = np.concatenate([left, right], axis=2).astype(np.uint8)
    both.tofile(f"{prefix}.rgb")
    Path(f"{prefix}.json").write_text(json.dumps({"width": 2 * EYE_W, "height": EYE_H, "eye_width": EYE_W, "downscale": 16, "format": "rgb24"}))
    t0 = flicker.clock_seconds(start)
    Path(f"{prefix}.times").write_text("".join(f"{i * 33.3:.1f} {flicker.clock_text(t0 + i * 0.0333)}\n" for i in range(len(both))))


def spark_and_one_eye_loss(t, rgb, shift):
    if t == 8:
        rgb[22:33, 40 + shift:60 + shift] += 60  # a spark both eyes see, a little shifted
    if t == 20 and shift:
        rgb[55:66, 100:120] -= 30  # a light the right eye alone loses for one frame


class EyeFlickerTests(unittest.TestCase):
    def test_repeated_capture_frames_count_once(self):
        self.assertEqual(len(flicker.unique_frames(flicker.luma(game_frames(30)))), 30)

    def test_blip_on_a_still_view_is_not_taken_for_a_repeat(self):
        still = game_frames(1, repeat=20)
        still[10, 0:11, 0:20] += 60  # one cell lights for one frame, nothing else moves
        gray = flicker.luma(still)
        keep = flicker.unique_frames(gray)
        self.assertEqual(list(keep), [0, 10, 11])
        up, down, _ = flicker.blips(gray[keep])
        self.assertEqual((int(up.sum()), int(down.sum())), (1, 0))

    def test_one_frame_light_on_and_off_are_blips_and_lasting_change_is_not(self):
        def edit(t, rgb):
            if t == 12:
                rgb[0:11, 0:20] += 60  # on for one game frame
            if t == 25:
                rgb[44:55, 100:120] -= 30  # off for one game frame
            if t >= 30:
                rgb[66:77, 0:20] += 60  # stays on
        gray = flicker.luma(game_frames(40, edit))
        up, down, _ = flicker.blips(gray[flicker.unique_frames(gray)])
        self.assertEqual((int(up.sum()), int(down.sum())), (1, 1))
        self.assertEqual((int(np.argmax(up)) + 1, int(np.argmax(down)) + 1), (12, 25))
        self.assertEqual(int(flicker.blips(flicker.luma(game_frames(40)))[0].sum()), 0)

    def test_one_eye_blips_leave_out_events_both_eyes_see(self):
        left = flicker.luma(game_frames(30, lambda t, rgb: spark_and_one_eye_loss(t, rgb, 0), repeat=1))
        right = flicker.luma(game_frames(30, lambda t, rgb: spark_and_one_eye_loss(t, rgb, 22), repeat=1))
        self.assertEqual(flicker.one_eye_blips(left, right), (0, 1, 28))
        self.assertEqual(flicker.one_eye_blips(left, left)[:2], (0, 0))
        # Counted per eye, the shared spark still shows in the left eye.
        self.assertEqual(int(flicker.blips(left)[0].sum()), 1)

    def test_same_pose_eyes_match_after_the_fixed_shift(self):
        wide = scene(11, (EYE_H, EYE_W + 40))[None] * 255
        left, right = wide[..., 30:30 + EYE_W], wide[..., 6:6 + EYE_W]  # right[x + 24] == left[x]
        dx, diff = flicker.aligned_difference(left, right)
        self.assertEqual(dx, 24)
        self.assertLess(diff, 0.01)
        self.assertGreater(float(np.median(np.abs(left - right))), 1.0)

    def test_marks_split_counts_by_condition(self):
        marks = flicker.read_marks(["20:05:10.400 fix off", "noise line", "[skip] 20:05:11 not at start",
                                    "20:05:10.800 fix on"])
        self.assertEqual([label for _, label in marks], ["fix off", "fix on"])
        left = game_frames(30, lambda t, rgb: spark_and_one_eye_loss(t, rgb, 0), repeat=1)
        right = game_frames(30, lambda t, rgb: spark_and_one_eye_loss(t, rgb, 22), repeat=1)
        times = flicker.clock_seconds("20:05:10") + np.arange(30) * 0.0333  # game frame 20 at 10.666
        lines, worst, fewest = flicker.summarise(left, right, times, marks, events=True)
        self.assertLess(fewest, 12)  # the shorter condition, not the whole recording
        sections = "\n".join(lines).split("== ")
        self.assertEqual([s.splitlines()[0] for s in sections[1:]], ["before marks", "fix off", "fix on"])
        self.assertIn("right-only 1", sections[2])
        self.assertIn("20:05:10.666  right-only", sections[2])
        self.assertIn("right-only 0", sections[3])
        self.assertGreater(worst, 5)

    def test_stream_cli_gives_a_verdict_and_saves_event_frames(self):
        import tempfile
        left = game_frames(30, lambda t, rgb: spark_and_one_eye_loss(t, rgb, 0), repeat=1)
        right = game_frames(30, lambda t, rgb: spark_and_one_eye_loss(t, rgb, 22), repeat=1)
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / "run"
            write_stream(prefix, left, right)
            l, _, times, info = flicker.load_stream(f"{prefix}.rgb")
            self.assertEqual((l.shape, info["eye_width"]), ((30, EYE_H, EYE_W, 3), EYE_W))
            self.assertAlmostEqual(times[1] - times[0], 0.033, places=3)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(flicker.main([str(prefix), "--max-one-eye", "2"]), 1)
                self.assertEqual(flicker.main([str(prefix), "--from", "20:05:10.700", "--max-one-eye", "2",
                                               "--min-frames", "5"]), 0)
                try:
                    from PIL import Image
                except ImportError:
                    return
                flicker.main([str(prefix), "--save-events", str(Path(tmp) / "events")])
            self.assertIn("VERDICT FAIL (one-eye blips", out.getvalue())
            saved = list((Path(tmp) / "events").glob("*_right.png"))
            self.assertEqual(len(saved), 1)
            with Image.open(saved[0]) as strip:
                self.assertEqual(strip.size, (2 * EYE_W, 3 * EYE_H))

    def test_a_recording_without_new_frames_in_both_eyes_cannot_pass(self):
        # No blips in a frozen eye, a waiting screen or a second of video proves nothing.
        import tempfile
        live, frozen = game_frames(130, repeat=1), game_frames(1, repeat=130)
        with tempfile.TemporaryDirectory() as tmp:
            for name, left, right, code, word in (("live", live, live, 0, "PASS"),
                                                  ("frozen", frozen, frozen, 2, "INCONCLUSIVE"),
                                                  ("one", frozen, live, 2, "INCONCLUSIVE"),
                                                  ("short", live[:40], live[:40], 2, "INCONCLUSIVE")):
                prefix = Path(tmp) / name
                write_stream(prefix, left, right)
                got, last = run_cli(flicker.main, [str(prefix), "--max-one-eye", "1"])
                self.assertEqual((got, last.split()[:2]), (code, ["VERDICT", word]), name)

    def test_a_half_written_last_frame_is_dropped(self):
        import tempfile
        live = game_frames(20, repeat=1)
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / "killed"
            write_stream(prefix, live, live)
            for suffix, cut in ((".rgb", 1000), (".times", 9)):
                path = Path(f"{prefix}{suffix}")
                path.write_bytes(path.read_bytes()[:-cut])
            self.assertEqual(len(flicker.load_stream(prefix)[2]), 19)

    def test_marks_without_a_leading_clock_are_an_error(self):
        with self.assertRaisesRegex(ValueError, "HH:MM:SS"):
            flicker.read_marks(["2026-10-18 20:05:10 fix on"])

    def test_a_stream_that_cannot_be_measured_exits_2_not_1(self):
        import tempfile
        left = game_frames(10, repeat=1)
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / "run"
            write_stream(prefix, left, left)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(flicker.main([str(Path(tmp) / "missing"), "--max-one-eye", "1"]), 2)
                self.assertEqual(flicker.main([str(prefix), "--from", "21:00:00", "--max-one-eye", "1"]), 2)
            lines = out.getvalue().splitlines()
            self.assertTrue(lines[0].startswith("ERROR FileNotFoundError"), lines)
            self.assertTrue(lines[1].startswith("ERROR ValueError: too few frames"), lines)


def save_image(folder, name, img):
    from PIL import Image
    path = Path(folder) / name
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path)
    return str(path)


def run_cli(main, argv):
    """(exit code, last printed line)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue().splitlines()[-1]


@contextlib.contextmanager
def text_file(text, suffix=".csv"):
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"windows{suffix}"
        path.write_text(text, encoding="utf-8")
        yield str(path)


class EyeFreshnessTests(unittest.TestCase):
    WIDE = scene(31, (240, 460))

    def eyes(self, x, noise=None):
        """Left and right eye looking at x across a wide scene, optionally with capture noise."""
        left, right = self.WIDE[:, x + 8:x + 368].copy(), self.WIDE[:, x:x + 360].copy()
        if noise is not None:
            rng = np.random.default_rng(noise)
            left, right = (np.clip(e + rng.normal(0, 0.01, e.shape), 0, 1) for e in (left, right))
        return left, right

    def test_moving_eyes_pass_and_a_frozen_eye_fails(self):
        hold = [self.eyes(20), self.eyes(20, noise=1)]
        self.assertEqual(fresh.judge(fresh.measure(hold, [self.eyes(20), self.eyes(50)]))[0], "PASS")
        # The right eye keeps showing the first image (plus noise) while the head turns.
        stale = [self.eyes(20), (self.eyes(50)[0], self.eyes(20, noise=2)[1])]
        eyes = fresh.measure(hold, stale)
        self.assertGreater(eyes["left"]["move"], 0.9)
        self.assertLess(eyes["right"]["move"], 0.05)
        word, reason, _ = fresh.judge(eyes)
        self.assertEqual(word, "FAIL")
        self.assertIn("right eye", reason)
        self.assertNotIn("left eye", reason)

    def test_scene_motion_in_the_hold_pair_is_inconclusive(self):
        # The view pans by itself while "held": the control can't separate head from scene motion.
        word, reason, _ = fresh.judge(fresh.measure([self.eyes(20), self.eyes(40)], [self.eyes(20), self.eyes(50)]))
        self.assertEqual(word, "INCONCLUSIVE")
        self.assertIn("hold pair", reason)

    def test_cli_takes_side_by_side_or_per_eye_captures(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            def capture(name, eyes):
                return [save_image(tmp, f"{name}-left.png", eyes[0]), save_image(tmp, f"{name}-right.png", eyes[1])]

            def side_by_side(name, eyes):
                return save_image(tmp, f"{name}.png", np.concatenate(eyes, axis=1))
            hold = capture("h1", self.eyes(20)) + capture("h2", self.eyes(20, noise=1))
            move = capture("m1", self.eyes(20)) + capture("m2", self.eyes(50))
            self.assertEqual(run_cli(fresh.main, ["--hold", *hold, "--move", *move])[0], 0)
            frozen = capture("m1", self.eyes(20)) + capture("f2", (self.eyes(50)[0], self.eyes(20)[1]))
            self.assertEqual(run_cli(fresh.main, ["--hold", *hold, "--move", *frozen])[0], 1)
            sbs_hold = [side_by_side("sh1", self.eyes(20)), side_by_side("sh2", self.eyes(20, noise=1))]
            sbs_move = [side_by_side("sm1", self.eyes(20)), side_by_side("sm2", self.eyes(50))]
            code, last = run_cli(fresh.main, ["--hold", *sbs_hold, "--move", *sbs_move])
            self.assertEqual((code, last.split(" (")[0]), (0, "VERDICT PASS"))
            code, last = run_cli(fresh.main, ["--hold", *sbs_hold, "--move", *move[:3]])
            self.assertEqual((code, last.split(":")[0]), (2, "ERROR ValueError"))


class UprightCheckTests(unittest.TestCase):
    SNAPSHOT = scene(32, (480, 640))
    MIRROR = SNAPSHOT[24:456, 32:608][::2, ::2]  # the headset shows 90% of the eye, at half size

    def test_upright_mirror_passes_at_another_size_and_crop(self):
        word, reason = upright.judge(upright.orientation_scores(self.MIRROR, self.SNAPSHOT))
        self.assertEqual(word, "PASS", reason)

    def test_flipped_mirror_fails_and_names_the_flip(self):
        for mirror, name in ((self.MIRROR[::-1], "upside down"), (self.MIRROR[:, ::-1], "mirrored left-right"),
                             (self.MIRROR[::-1, ::-1], "rotated half a turn")):
            word, reason = upright.judge(upright.orientation_scores(mirror, self.SNAPSHOT))
            self.assertEqual(word, "FAIL")
            self.assertIn(f"the mirror is {name}", reason)

    def test_flat_other_or_symmetric_images_are_inconclusive(self):
        for mirror in (np.full((200, 300), 0.4), scene(33, (240, 320))):
            self.assertEqual(upright.judge(upright.orientation_scores(mirror, self.SNAPSHOT))[0], "INCONCLUSIVE")
        top = self.SNAPSHOT[:240]
        symmetric = np.concatenate([top, top[::-1]])  # looks the same upside down
        word, reason = upright.judge(upright.orientation_scores(symmetric, symmetric))
        self.assertEqual(word, "INCONCLUSIVE")
        self.assertIn("upside down", reason)

    def test_cli_reads_one_half_of_a_side_by_side_mirror(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = save_image(tmp, "snapshot.png", self.SNAPSHOT)
            other = scene(34, self.MIRROR.shape)
            mirror = save_image(tmp, "mirror.png", np.concatenate([other, self.MIRROR], axis=1))
            flipped = save_image(tmp, "flipped.png", np.concatenate([self.MIRROR[::-1], other], axis=1))
            self.assertEqual(run_cli(upright.main, [mirror, snapshot, "--half", "right"])[0], 0)
            self.assertEqual(run_cli(upright.main, [flipped, snapshot, "--half", "left"])[0], 1)
            self.assertEqual(run_cli(upright.main, [mirror, snapshot, "--half", "left"])[0], 2)
            code, last = run_cli(upright.main, [str(Path(tmp) / "missing.png"), snapshot])
            self.assertEqual((code, last.split(":")[0]), (2, "ERROR FileNotFoundError"))


def noisy(img, seed):
    return np.clip(img + np.random.default_rng(seed).normal(0, 0.01, img.shape), 0, 1)


class TileChangeTests(unittest.TestCase):
    GROUND = scene(1, (270, 480))
    WITH_OBJECT = GROUND.copy()
    WITH_OBJECT[100:136, 200:248] = scene(2, (270, 480))[100:136, 200:248]

    def test_vanished_object_changes_tiles_while_correlation_stays_high(self):
        word, reason, _, numbers = tiles.judge(self.WITH_OBJECT, noisy(self.GROUND, 1), noise=noisy(self.WITH_OBJECT, 2))
        self.assertGreater(numbers["correlation"], 0.97)  # a whole-image check would call this the same
        self.assertEqual(word, "FAIL", reason)
        self.assertGreater(numbers["changed"], 5)
        x0, y0, x1, y1 = numbers["box"]  # where it went, give or take a tile
        self.assertTrue(188 / 480 <= x0 <= 200 / 480 and 236 / 480 <= x1 <= 260 / 480, numbers["box"])
        self.assertTrue(88 / 270 <= y0 <= 100 / 270 and 124 / 270 <= y1 <= 148 / 270, numbers["box"])
        same = tiles.judge(self.WITH_OBJECT, noisy(self.WITH_OBJECT, 3), noise=noisy(self.WITH_OBJECT, 2))
        self.assertEqual(same[0], "PASS")

    def test_tiles_that_change_in_the_noise_pair_are_not_counted(self):
        # Something animates in one corner: it differs in the noise pair and the candidate alike.
        animated = self.WITH_OBJECT.copy()
        animated[0:48, 0:60] = scene(3, (48, 60))
        candidate = noisy(animated, 4)
        self.assertEqual(tiles.judge(self.WITH_OBJECT, candidate, noise=animated)[0], "PASS")
        self.assertEqual(tiles.judge(self.WITH_OBJECT, candidate, noise=self.WITH_OBJECT.copy())[0], "FAIL")

    def test_without_a_noise_pair_only_noise_proof_results_are_judged(self):
        same, gone = self.WITH_OBJECT.copy(), self.GROUND
        self.assertEqual(tiles.judge(self.WITH_OBJECT, same)[0], "PASS")
        self.assertEqual(tiles.judge(self.WITH_OBJECT, gone)[0], "INCONCLUSIVE")
        self.assertEqual(tiles.judge(self.WITH_OBJECT, gone, expect="changed")[0], "INCONCLUSIVE")
        self.assertEqual(tiles.judge(self.WITH_OBJECT, same, expect="changed")[0], "FAIL")
        noise = noisy(self.WITH_OBJECT, 2)
        self.assertEqual(tiles.judge(self.WITH_OBJECT, gone, noise=noise, expect="changed")[0], "PASS")
        self.assertEqual(tiles.judge(np.full((90, 160), 0.5), np.full((90, 160), 0.5))[0], "INCONCLUSIVE")
        # A noise pair that changes everywhere can't rule anything out.
        self.assertEqual(tiles.judge(self.WITH_OBJECT, same, noise=scene(5, (270, 480)))[0], "INCONCLUSIVE")

    def test_darkened_patches_fail_with_the_dark_metric(self):
        # Many small dark specks: every tile darkens a little, under the tile threshold.
        damaged = self.WITH_OBJECT.copy()
        damaged[::8, ::8] = 0.0
        noise = noisy(self.WITH_OBJECT, 2)
        self.assertEqual(tiles.judge(self.WITH_OBJECT, damaged, noise=noise)[0], "PASS")
        word, reason, _, numbers = tiles.judge(self.WITH_OBJECT, damaged, noise=noise, dark=20)
        self.assertEqual(word, "FAIL")
        self.assertIn("dark share rose", reason)
        self.assertGreater(numbers["dark_candidate"] - numbers["dark_baseline"], 0.01)

    def test_cli_compares_colour_inside_a_box(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            base = np.stack([self.WITH_OBJECT] * 3, axis=-1)
            recoloured = base.copy()
            recoloured[100:136, 200:248, 2] = 1 - recoloured[100:136, 200:248, 2]  # same place, other colour
            paths = [save_image(tmp, f"{n}.png", img) for n, img in
                     (("base", base), ("candidate", recoloured), ("noise", noisy(base, 2)))]
            base_path, candidate, noise = paths
            self.assertEqual(run_cli(tiles.main, [base_path, candidate, "--noise", noise])[0], 1)
            self.assertEqual(run_cli(tiles.main, [base_path, candidate, "--noise", noise, "--box", "0,0,0.3,1"])[0], 0)
            self.assertEqual(run_cli(tiles.main, [base_path, candidate, "--noise", noise, "--expect", "changed"])[0], 0)
            self.assertEqual(run_cli(tiles.main, [base_path, candidate])[0], 2)
            code, last = run_cli(tiles.main, [base_path, str(Path(tmp) / "missing.png")])
            self.assertEqual((code, last.split(":")[0]), (2, "ERROR FileNotFoundError"))


def ab_csv(fps, arms, extra=None):
    """CSV text of windows in time order; extra: {column: [values]}."""
    extra = extra or {}
    lines = [",".join(["arm", "fps", *extra])]
    for i, (arm, rate) in enumerate(zip(arms, fps)):
        lines.append(",".join([arm, f"{rate:.6f}", *(f"{v[i]:.6f}" for v in extra.values())]))
    return "\n".join(lines)


def drifting(gain, n=8):
    """A B A B ... in a scene that gets 4 fps heavier every window; B is `gain` faster than the
    scene around it."""
    arms = "AB" * (n // 2)
    return [(60 - 4 * i) * (1 + gain if arm == "B" else 1) for i, arm in enumerate(arms)], arms


class ABJudgeTests(unittest.TestCase):
    def judged(self, text, metric="fps", covariate=None, **rule):
        windows = ab.parse(text, covariate)
        found = ab.compare(windows, metric, bool(covariate))
        return ab.judge(ab.summarise(found), **rule), windows, found

    def test_drifting_scene_is_judged_by_neighbouring_pairs_not_pooled_means(self):
        fps, arms = drifting(0.08)
        (word, reason), windows, found = self.judged(ab_csv(fps, arms, {"p95_ms": [1200 / f for f in fps]}))
        pooled = {arm: np.mean([w["fps"] for w in windows if w["arm"] == arm]) for arm in "AB"}
        self.assertLess(pooled["B"], pooled["A"])  # pooled means say B is slower
        self.assertEqual(word, "PASS", reason)
        self.assertEqual([p["refs"] for p in found], [[0, 2], [2, 4], [4, 6], [6]])
        self.assertAlmostEqual(found[0]["fps"], 0.08)
        self.assertAlmostEqual(found[0]["p95"], (1200 / fps[1]) / ((1200 / fps[0] + 1200 / fps[2]) / 2) - 1, places=6)
        fps, arms = drifting(0.0)
        self.assertEqual(self.judged(ab_csv(fps, arms))[0][0], "FAIL")

    def test_too_few_pairs_or_too_much_spread_is_inconclusive(self):
        word, reason = self.judged(ab_csv([50, 60, 50, 60, 50], "ABABA"))[0]
        self.assertEqual(word, "INCONCLUSIVE")
        self.assertIn("2 pairs (min 3)", reason)
        # Pairs swing from -10% to +16%: no median can be trusted.
        word, reason = self.judged(ab_csv([50, 58, 50, 45, 50, 58, 50, 45, 50], "ABABABABA"))[0]
        self.assertEqual(word, "INCONCLUSIVE")
        self.assertIn("spread", reason)

    def test_worse_tail_or_too_few_faster_pairs_rejects_b(self):
        fps, arms = drifting(0.08)
        p95 = {"p95_ms": [1000 / f * (1.4 if arm == "B" else 1.2) for f, arm in zip(fps, arms)]}
        word, reason = self.judged(ab_csv(fps, arms, p95))[0]
        self.assertEqual(word, "FAIL")
        self.assertIn("p95", reason)
        word, reason = self.judged(ab_csv(fps, arms), min_share=1.0)[0]
        self.assertEqual(word, "FAIL")
        self.assertIn("75% of pairs faster", reason)

    def test_work_minus_wait_shows_a_change_a_rate_lock_hides(self):
        # The runtime holds both arms at 45 fps; B leaves 4 ms more of each frame to waiting.
        arms = "ABABABAB"
        text = ab_csv([45.0] * 8, arms, {"wait_ms": [4.0 if a == "A" else 8.0 for a in arms]})
        (word, _), _, found = self.judged(text)
        self.assertEqual(word, "FAIL")
        work = (1000 / 45 - 8) / (1000 / 45 - 4) - 1
        self.assertAlmostEqual(found[0]["work"], work, places=5)
        self.assertEqual(self.judged(text, metric="work")[0][0], "PASS")
        with text_file(text) as path:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(ab.main([path]), 1)
        self.assertIn(f"work    frame - wait: median change {work:+.1%}", out.getvalue())
        self.assertIn("try --metric work", out.getvalue())

    def test_a_only_study_reports_the_noise_floor(self):
        wobble = [50, 51, 49.5, 50.5, 50, 49, 50.5, 50]
        with text_file(ab_csv(wobble, "A" * 8)) as path:
            code, last = run_cli(ab.main, [path])
            self.assertEqual(code, 0, last)
            self.assertIn("noise floor", last)
            self.assertEqual(run_cli(ab.main, [path, "--min-gain", "0.005"])[0], 1)

    def test_covariate_mismatch_is_inconclusive(self):
        fps, arms = drifting(0.08)
        units = {"unit_count": [100 if a == "A" else 80 for a in arms]}
        word, reason = self.judged(ab_csv(fps, arms, units), covariate="unit_count")[0]
        self.assertEqual(word, "INCONCLUSIVE")
        self.assertIn("covariate changed -20.0%", reason)

    def test_cli_reads_json_lines_and_bad_input_exits_2(self):
        fps, arms = drifting(0.08)
        jsonl = "\n".join(json.dumps({"arm": a, "frame_ms": 1000 / f}) for a, f in zip(arms, fps))
        with text_file(jsonl, ".jsonl") as path:
            self.assertEqual(run_cli(ab.main, [path])[0], 0)
        for bad in ("arm,fps\nA,50\nC,40", "arm,fps\nA,fast", "arm,p95_ms\nA,20"):
            with text_file(bad) as path:
                code, last = run_cli(ab.main, [path])
                self.assertEqual((code, last.split(":")[0]), (2, "ERROR ValueError"), bad)


class ConsoleTests(unittest.TestCase):
    """Windows gives a piped script a legacy code page. A character it can't hold used to crash the
    print, and a crash exits 1, which reads as FAIL."""

    def legacy(self, main, argv):
        import sys
        raw = io.BytesIO()
        saved, console = sys.stdout, io.TextIOWrapper(raw, encoding="cp1252")
        sys.stdout = console
        try:
            code = main(argv)
            console.flush()
        finally:
            sys.stdout = saved
        return code, raw.getvalue().decode("utf-8")

    def test_every_script_reports_an_unprintable_path_as_an_error(self):
        gone = "missing \u2192 capture"
        for main, argv in ((frames.main, [gone]), (flicker.main, [gone]), (tq.main, [gone]), (expect.main, [gone, gone]),
                           (upright.main, [gone, gone]), (tiles.main, [gone, gone]), (ab.main, [gone]),
                           (fresh.main, ["--hold", gone, gone, "--move", gone, gone])):
            code, out = self.legacy(main, argv)
            self.assertEqual(code, 2, main.__module__)
            self.assertTrue(out.startswith("ERROR FileNotFoundError") and "\u2192" in out, out)

    def test_a_passing_run_still_passes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            scenario, metrics = Path(tmp) / "s.json", Path(tmp) / "m.json"
            scenario.write_text(json.dumps({"expect": [{"metric": "a", "equals": 1, "why": "left \u2192 right"}]}), encoding="utf-8")
            metrics.write_text('{"a": 1}', encoding="utf-8")
            code, out = self.legacy(expect.main, [str(scenario), str(metrics)])
            self.assertEqual(code, 0)
            self.assertIn("left \u2192 right", out)


class ScenarioExampleTests(unittest.TestCase):
    """Exercise the shipped expectations with observed outcomes, not requested inputs."""

    EXAMPLES = HARNESS.parent / "references" / "scenarios"
    RUNS = {
        "melee": (
            {"combat": {"attacks": [{"target": "practice_target"}]}},
            {"combat": {"attacks": []}},
        ),
        "puzzle": (
            {"puzzle": {"lever_fraction": 1.0, "door_open": True}},
            {"puzzle": {"lever_fraction": 0.0, "door_open": False}},
        ),
        "vehicle": (
            {"vehicle": {"distance_metres": 2.0, "yaw_degrees": 15.0}},
            {"vehicle": {"distance_metres": 2.0, "yaw_degrees": 0.0}},
        ),
    }

    def examples(self):
        for name, outcomes in self.RUNS.items():
            with self.subTest(example=name):
                scenario = json.loads((self.EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
                yield scenario, outcomes

    def test_documented_expectations_accept_observed_results_and_reject_ignored_actions(self):
        for scenario, (good, ignored) in self.examples():
            common = {"terminal": "completed", "unintended_actions": []}
            # No head/hand/weapon bones, IK or virtual gamepad metrics are needed.
            passed = expect.check(scenario["expect"], common | good)
            self.assertTrue(all(ok for ok, _ in passed), passed)
            self.assertTrue(any(not ok for ok, _ in expect.check(scenario["expect"], common | ignored)))
            self.assertTrue(any(not ok for ok, _ in expect.check(scenario["expect"], common)))
            wrong_context = common | good | {"unintended_actions": ["menu_confirm"]}
            self.assertTrue(any(not ok for ok, _ in expect.check(scenario["expect"], wrong_context)))

    def test_examples_have_bounded_keyframes_and_finish_with_neutral_input(self):
        for scenario, _ in self.examples():
            frames = scenario["frames"]
            times = [frame["ms"] for frame in frames]
            self.assertEqual(times[0], 0)
            self.assertEqual(times, sorted(set(times)))
            self.assertEqual(times[-1], scenario["duration_ms"])
            self.assertEqual(frames[-1], {"ms": scenario["duration_ms"]})
            self.assertTrue(any(frame.get("buttons") or frame.get("axes") for frame in frames))


class RenderingReviewTests(unittest.TestCase):
    """Exercise the shipped acceptance contract; these are synthetic, not hardware results."""

    CONTRACT = HARNESS.parent / "references" / "rendering-review.json"

    def rules(self):
        return json.loads(self.CONTRACT.read_text(encoding="utf-8"))["expect"]

    def good(self):
        return {
            "stereo": {"image_verified": True, "output_mode": "stereo", "permanent_stops": 0,
                       "submitted_pairs": 10000},
            "temporal": {"history_failures": 0},
            "visibility": {"missing_visible_objects": 0},
            "required_metrics_missing": [],
            "timing": {"median_change_fraction": 0.02, "p95_change_fraction": 0.04},
        }

    def test_observed_stereo_passes_without_optional_vendor_telemetry(self):
        # An unavailable optional vendor utility does not prevent the baseline review.
        metrics = self.good()
        metrics["vendor_utility"] = None
        self.assertTrue(all(ok for ok, _ in expect.check(self.rules(), metrics)))

    def test_counters_cannot_hide_flat_output_or_rendering_faults(self):
        for group, field, value in (
            ("stereo", "image_verified", False),
            ("stereo", "output_mode", "flat"),
            ("stereo", "permanent_stops", 1),
            ("temporal", "history_failures", 1),
            ("visibility", "missing_visible_objects", 1),
        ):
            with self.subTest(group=group, field=field):
                metrics = self.good()
                metrics[group][field] = value
                self.assertTrue(any(not ok for ok, _ in expect.check(self.rules(), metrics)))

    def test_missing_required_evidence_cannot_pass_as_zero(self):
        for value in (["gpu_frame_ms"], None):
            metrics = self.good()
            metrics["required_metrics_missing"] = value
            self.assertTrue(any(not ok for ok, _ in expect.check(self.rules(), metrics)))
        metrics = self.good()
        metrics["timing"]["p95_change_fraction"] = None
        self.assertTrue(any(not ok for ok, _ in expect.check(self.rules(), metrics)))
        del metrics["timing"]
        self.assertTrue(any(not ok for ok, _ in expect.check(self.rules(), metrics)))

    def test_tail_regression_triggers_review_and_limits_are_configurable(self):
        metrics = self.good()
        metrics["timing"] = {"median_change_fraction": -0.1, "p95_change_fraction": 0.2}
        self.assertTrue(any(not ok for ok, _ in expect.check(self.rules(), metrics)))
        rules = self.rules()
        for rule in rules:
            if rule["metric"] == "timing.p95_change_fraction":
                rule["max"] = 0.25
        self.assertTrue(all(ok for ok, _ in expect.check(rules, metrics)))
        metrics["stereo"]["image_verified"] = False
        self.assertTrue(any(not ok for ok, _ in expect.check(rules, metrics)))


class FeedbackFormTests(unittest.TestCase):
    """The playtest feedback issue form keeps a shape GitHub accepts (no YAML parser needed)."""

    FORM = ROOT / "skills" / "vr-mod-release" / "templates" / "feedback.yml"
    TYPES = {"markdown", "input", "textarea", "dropdown", "checkboxes"}

    def items(self, text):
        body = text.split("\nbody:\n", 1)[1]
        items = []
        for chunk in re.split(r"(?m)^  - type: ", body)[1:]:
            kind = chunk.split("\n", 1)[0].strip()
            found = re.search(r"(?m)^    id: (\S+)$", chunk)
            options = re.search(r"(?ms)^      options:\n((?:        - .+\n?)+)", chunk)
            opts = re.findall(r"(?m)^        - (.+)$", options.group(1)) if options else []
            items.append((kind, found.group(1) if found else None, opts))
        return items

    def test_form_has_valid_items_and_keeps_the_privacy_note(self):
        text = self.FORM.read_text(encoding="utf-8")
        for key in ("name", "description", "body"):
            self.assertRegex(text, rf"(?m)^{key}:", key)
        self.assertNotIn("\t", text)
        self.assertIn("Issues are public", text)
        self.assertIn(".github/ISSUE_TEMPLATE/", text)
        items = self.items(text)
        self.assertGreater(len(items), 3)
        ids = [i for kind, i, _ in items if kind != "markdown"]
        self.assertNotIn(None, ids, "every field needs an id")
        self.assertEqual(len(ids), len(set(ids)), "ids must be unique")
        for kind, item_id, opts in items:
            self.assertIn(kind, self.TYPES)
            if item_id:
                self.assertRegex(item_id, r"^[A-Za-z0-9_-]+$")
            if kind == "dropdown":
                self.assertTrue(opts, item_id)
                self.assertEqual(len(opts), len(set(opts)), item_id)
                self.assertNotIn("None", opts, "GitHub reserves None")


class KitStructureTests(unittest.TestCase):
    """Two promises: the kit holds only general advice for any game, and an agent following the README
    ends up with skills, links and commands that work in the user's repo."""

    def kit_files(self, suffixes=(".md", ".py", ".txt", ".json", ".cpp", ".yml")):
        # Everything a user copies: the README, templates, skills and checklists (not these tests).
        for path in ROOT.rglob("*"):
            rel = path.relative_to(ROOT).parts
            if path.is_file() and path.suffix in suffixes and rel[0] not in {".git", ".venv", "tests"}:
                yield path

    def test_every_skill_has_name_and_description(self):
        skills = sorted(ROOT.glob("skills/*/SKILL.md"))
        self.assertEqual(len(skills), 6)
        for path in skills:
            front = path.read_text(encoding="utf-8").split("---")[1]
            self.assertRegex(front, rf"(?m)^name: {path.parent.name}$", path)
            self.assertRegex(front, r"(?m)^description: .{40,}", path)

    def test_kit_is_game_agnostic(self):
        # A lesson goes in without the game it came from, so it reads as advice for any game.
        banned = re.compile(r"SM2|sm2|Space Marine|Saber|Warhammer|Emperor|chainsword|\bJoe\b"
                            r"|Darktide|Fatshark|Stingray|Cult of the Lamb|Massive Monster|Rewired"
                            r"|Mordor|Middle-earth|Talion|Celebrimbor|Uruk|Udun|LithTech|Monolith"
                            r"|Dawn of War|\bDoW\d?\b", re.I)
        for path in self.kit_files():
            hit = banned.search(path.read_text(encoding="utf-8"))
            self.assertIsNone(hit, f"{path.relative_to(ROOT)}: {hit and hit.group(0)}")

    def test_repo_is_only_the_kit(self):
        # No writeup, site or personal working files at the top level.
        allowed = {".git", ".github", ".gitignore", ".venv", "README.md", "LICENSE", "AGENTS.md", "CLAUDE.md", "templates", "skills", "checklists", "tests"}
        self.assertEqual(sorted(p.name for p in ROOT.iterdir() if p.name not in allowed), [])

    def test_readme_has_the_agent_setup_section_and_prompt(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("## For agents: setting up the kit", readme)
        self.assertRegex(readme, r"(?m)^> Read https://github\.com/Joe975/vr-modding-with-agents ")
        for template in ("AGENTS.md", "CLAUDE.md", "STATUS.md", "gitignore"):
            self.assertIn(f"templates/{template}", readme)
            self.assertTrue((ROOT / "templates" / template).is_file())

    def installed(self, into):
        """The user's repo after the README's setup steps 2-3."""
        import shutil
        for template in ("AGENTS.md", "CLAUDE.md", "STATUS.md"):
            shutil.copy(ROOT / "templates" / template, into / template)
        shutil.copy(ROOT / "templates" / "gitignore", into / ".gitignore")
        (into / "checklists").mkdir()
        shutil.copy(ROOT / "checklists" / "before-publishing.md", into / "checklists")
        for agent in (".agents", ".claude"):
            shutil.copytree(ROOT / "skills", into / agent / "skills")
        return into

    def links(self, path):
        return re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", path.read_text(encoding="utf-8"))

    def test_relative_links_resolve_in_the_kit_and_once_installed(self):
        import tempfile
        for path in self.kit_files((".md",)):
            for target in self.links(path):
                self.assertTrue((path.parent / target).exists(), f"{path.relative_to(ROOT)} -> {target}")
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.installed(Path(tmp))
            for path in repo.rglob("*.md"):
                for target in self.links(path):
                    self.assertTrue((path.parent / target).exists(), f"installed {path.relative_to(repo)} -> {target}")

    def test_links_to_a_section_name_a_heading_that_exists(self):
        for path in self.kit_files((".md",)):
            for target, anchor in re.findall(r"\]\(([^)#:]*)#([^)]+)\)", path.read_text(encoding="utf-8")):
                page = (path.parent / target if target else path).read_text(encoding="utf-8")
                slugs = {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-")
                         for h in re.findall(r"(?m)^#+ (.+)$", page)}
                self.assertIn(anchor, slugs, f"{path.relative_to(ROOT)} -> {target}#{anchor}")

    def test_gitignore_template_keeps_game_material_and_voice_out_but_not_the_mod(self):
        import shutil
        import subprocess
        import tempfile
        if not shutil.which("git"):
            self.skipTest("git not installed")
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.installed(Path(tmp))
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            ignored = ["sessions/session-1/audio.wav", "sessions/session-1/transcript.md", "game.dmp",
                       "re/project.gpr", "re/project.rep/data", "runs/r1/eyes.rgb", "trace.jsonl",
                       "left.preview.png", "build/mod.dll", ".venv/pyvenv.cfg"]
            kept = ["src/mod.cpp", "AGENTS.md", "STATUS.md", "tests/scenarios/dodge.json",
                    "tests/fixtures/missed-parry.jsonl", "tests/known-bad.log",
                    ".agents/skills/vr-mod-research/SKILL.md", "docs/CONTROLS.md"]
            result = subprocess.run(["git", "-C", str(repo), "check-ignore", "--no-index", *ignored, *kept],
                                    capture_output=True, text=True)
            self.assertEqual(sorted(result.stdout.split()), sorted(ignored))

    def test_commands_name_paths_that_exist_once_installed(self):
        # Agents run commands from the repo root, so a bare `scripts/...` path fails there.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.installed(Path(tmp))
            for path in self.kit_files((".md",)):
                text = path.read_text(encoding="utf-8")
                for target in re.findall(r"\.agents/skills/[\w./-]+\.(?:py|txt|md)", text):
                    self.assertTrue((repo / target).is_file(), f"{path.relative_to(ROOT)}: {target}")
                for line in re.findall(r"(?m)^\s*(?:python|cmake -S) +scripts/\S+", text):
                    self.fail(f"{path.relative_to(ROOT)}: runs from the skill folder, not the repo root: {line.strip()}")


if __name__ == "__main__":
    unittest.main()
