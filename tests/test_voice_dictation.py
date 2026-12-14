"""Voice Dictation - comprehensive tests"""
import ctypes
import unittest
import sys
from unittest.mock import MagicMock, patch

import numpy as np


from voice_dictation import (
    Settings,
    AudioRecorder,
    WhisperTranscriber,
    TextInserter,
    VoiceDictationCore,
    TRIGGERS,
    format_trigger_key,
    normalize_trigger_key,
    is_valid_trigger,
    _get_sound_bytes,
)


class TestSettings(unittest.TestCase):
    def test_defaults(self):
        s = Settings()
        self.assertEqual(s.trigger_key, "f9")
        self.assertEqual(s.activation_mode, "hybrid")
        self.assertEqual(s.language, "ru")
        self.assertTrue(s.show_popup)
        self.assertTrue(s.auto_paste)
        self.assertTrue(s.play_sounds)

    def test_from_dict_filters_unknown_keys(self):
        data = {"trigger_key": "f9", "activation_mode": "toggle", "unknown_key": 123}
        s = Settings.from_dict(data)
        self.assertEqual(s.trigger_key, "f9")
        self.assertEqual(s.activation_mode, "toggle")

    def test_from_dict_clamps_opacity(self):
        s = Settings.from_dict({"popup_opacity": 2.0})
        self.assertEqual(s.popup_opacity, 1.0)
        s = Settings.from_dict({"popup_opacity": 0.2})
        self.assertEqual(s.popup_opacity, 0.5)

    def test_combo_trigger_preserved(self):
        s = Settings.from_dict({"trigger_key": "Ctrl + Space"})
        self.assertEqual(s.trigger_key, "ctrl+space")
        self.assertTrue(is_valid_trigger("alt_r"))
        self.assertTrue(is_valid_trigger("ctrl+shift"))


class TestTriggerMapping(unittest.TestCase):
    def test_ctrl_both(self):
        from pynput import keyboard
        self.assertTrue(TRIGGERS["ctrl"](keyboard.Key.ctrl_l))
        self.assertTrue(TRIGGERS["ctrl"](keyboard.Key.ctrl_r))
        self.assertFalse(TRIGGERS["ctrl"](keyboard.Key.shift))

    def test_specific_right_ctrl(self):
        from pynput import keyboard
        self.assertTrue(TRIGGERS["ctrl_r"](keyboard.Key.ctrl_r))
        self.assertFalse(TRIGGERS["ctrl_r"](keyboard.Key.ctrl_l))

    def test_f9(self):
        from pynput import keyboard
        self.assertTrue(TRIGGERS["f9"](keyboard.Key.f9))

    def test_format_label(self):
        self.assertEqual(format_trigger_key("ctrl"), "Ctrl (любой)")
        self.assertEqual(format_trigger_key("ctrl+space"), "Ctrl (любой) + Space")
        self.assertEqual(format_trigger_key("f9"), "F9")
        self.assertEqual(normalize_trigger_key("Alt + Space + Alt"), "alt+space")


class TestSoundSynthesis(unittest.TestCase):
    def test_all_sounds_generate_valid_wav(self):
        for kind in ("start", "stop", "done", "cancel", "error"):
            data = _get_sound_bytes(kind)
            self.assertIsNotNone(data)
            self.assertTrue(data.startswith(b"RIFF"))
            self.assertGreater(len(data), 100)


class TestTextInserterStruct(unittest.TestCase):
    def test_win32_input_struct_size(self):
        INPUT = TextInserter._build_input_types()
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(INPUT), expected)


class TestTranscriber(unittest.TestCase):
    def test_configure_updates_and_clears_model(self):
        t = WhisperTranscriber(model_size="base", device="cpu")
        t.model = MagicMock()
        t.configure(model_size="small", device="cpu")
        self.assertIsNone(t.model)
        self.assertEqual(t.model_size, "small")

    def test_trim_silence(self):
        sr = 16000
        audio = np.zeros(sr * 2, dtype=np.float32)
        audio[sr : sr + 4000] = 0.5
        trimmed = WhisperTranscriber._trim_silence(audio, sample_rate=sr)
        self.assertLess(len(trimmed), len(audio))
        self.assertGreater(len(trimmed), 4000)


class TestRecordingGeneration(unittest.TestCase):
    def setUp(self):
        self.core = VoiceDictationCore.__new__(VoiceDictationCore)
        self.core.settings = Settings()
        self.core.settings.play_sounds = False
        self.core._recording_gen = 0
        self.core.is_recording = False
        self.core.is_pressed = False
        self.core._pressed_keys = set()
        self.core._pending_start_timer = None
        self.core._combo_pressed = False
        import threading, queue
        self.core._state_lock = threading.Lock()
        self.core._status_queue = queue.Queue()
        self.core.recorder = MagicMock()
        self.core.busy = False
        self.core._pending_modifier = None
        self.core._event_time = 1.0
        self.core.recorder.sample_rate = 16000
        self.core.recorder.stop.return_value = np.zeros(100, dtype=np.float32)

    def test_tap_keeps_recording_until_next_press(self):
        from pynput.keyboard import Key
        self.core._handle_press(Key.f9)
        self.core._event_time += .1
        self.core._handle_release(Key.f9)
        self.assertTrue(self.core.is_recording)
        self.core._handle_press(Key.f9)
        self.assertFalse(self.core.is_recording)
        self.core.recorder.stop.assert_called_once()

    def test_hold_ignores_repeat(self):
        from pynput.keyboard import Key
        self.core._handle_press(Key.f9)
        self.core._event_time += .6
        self.core._handle_press(Key.f9)
        self.assertTrue(self.core.is_recording)
        self.core._handle_release(Key.f9)
        self.assertFalse(self.core.is_recording)
        self.core.recorder.start.assert_called_once()

    def test_cancel_discards_audio(self):
        from pynput.keyboard import Key
        self.core._handle_press(Key.f9)
        self.core._handle_press(Key.esc)
        self.core._handle_release(Key.f9)
        self.assertFalse(self.core.is_recording)
        self.assertFalse(self.core.busy)
        self.core.recorder.stop.assert_called_once()

    def test_new_recording_increments_gen(self):
        self.core._recording_gen = 5
        self.core._start_recording()
        self.assertEqual(self.core._recording_gen, 6)
        self.assertTrue(self.core.is_recording)

    def test_modifiers_are_sided_and_ignore_shortcuts(self):
        for key in ('ctrl_l','ctrl_r','alt_l','alt_r'):
            self.core.settings.trigger_key = key
            other = key[:-1] + ('r' if key.endswith('l') else 'l')
            self.core._handle_press(other)
            self.core._handle_release(other)
            self.core._handle_press(key)
            self.core._handle_press('c')
            self.core._handle_release('c')
            self.core._handle_release(key)
            self.assertFalse(self.core.is_recording)
            self.core._handle_press(key)
            self.core._handle_release(key)
            self.assertTrue(self.core.is_recording)
            self.core._handle_press(key)
            self.core._handle_release(key)
            self.assertFalse(self.core.is_recording)

    def test_multikey_hold(self):
        self.core.settings.trigger_key='ctrl_l+alt_r+shift_l+vk_186'
        for name in ('ctrl_l','alt_r','shift_l','vk_186'):
            self.core._handle_press(name)
        self.assertTrue(self.core.is_recording)
        self.core._event_time += 1
        self.core._handle_release('ctrl_l')
        self.assertFalse(self.core.is_recording)

    def test_toggle_mode_starts_and_stops(self):
        from pynput import keyboard
        self.core.settings.activation_mode = "toggle"
        self.core.settings.trigger_key = "f9"
        self.core.recorder.sample_rate = 16000
        self.core.recorder.stop.return_value = np.zeros(100, dtype=np.float32)

        self.core._handle_press(keyboard.Key.f9)
        self.assertTrue(self.core.is_recording)
        self.core._handle_release(keyboard.Key.f9)
        self.assertTrue(self.core.is_recording)

        self.core._handle_press(keyboard.Key.f9)
        self.assertFalse(self.core.is_recording)


class TestAudioLevel(unittest.TestCase):
    def test_level_returns_latest(self):
        rec = AudioRecorder()
        rec._latest_level = 0.75
        self.assertEqual(rec.get_level(), 0.75)


if __name__ == "__main__":
    unittest.main(verbosity=2)
