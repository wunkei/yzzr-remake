"""Frame decoding stays lazy and repeated weapon selections reuse results."""

import unittest

from frame_cache import LazyFrames


class LazyFramesTests(unittest.TestCase):
    def test_first_frame_does_not_decode_entire_animation_and_is_reused(self):
        calls = []

        def decode(index):
            calls.append(index)
            return object()

        frames = LazyFrames(413, decode)
        self.assertEqual(len(frames), 413)
        self.assertEqual(frames.loaded_count, 0)
        first = frames[24]
        self.assertIs(frames[24], first)
        self.assertEqual(calls, [24])
        self.assertEqual(frames.loaded_count, 1)

    def test_negative_indices_and_slices_decode_only_requested_frames(self):
        calls = []

        def decode(index):
            calls.append(index)
            return f"frame-{index}"

        frames = LazyFrames(6, decode)
        self.assertEqual(frames[-1], "frame-5")
        self.assertEqual(frames[4:0:-2], ["frame-4", "frame-2"])
        self.assertEqual(frames[2:6:2], ["frame-2", "frame-4"])
        self.assertEqual(calls, [5, 4, 2])
        self.assertEqual(frames.loaded_count, 3)
        for index in (-7, 6):
            with self.assertRaises(IndexError):
                frames[index]
        self.assertEqual(calls, [5, 4, 2])

    def test_iteration_preserves_order_and_caches_empty_frames(self):
        calls = []

        def decode(index):
            calls.append(index)
            return None if index == 1 else index

        frames = LazyFrames(3, decode)
        self.assertEqual(list(frames), [0, None, 2])
        self.assertEqual(list(frames), [0, None, 2])
        self.assertEqual(calls, [0, 1, 2])
        self.assertEqual(frames.loaded_count, 3)

    def test_decoder_failure_propagates_and_failed_frame_can_be_retried(self):
        calls = []

        def decode(index):
            calls.append(index)
            if len(calls) == 1:
                raise IndexError("broken source frame")
            return "recovered"

        frames = LazyFrames(1, decode)
        with self.assertRaisesRegex(IndexError, "broken source frame"):
            list(frames)
        self.assertEqual(frames.loaded_count, 0)
        self.assertEqual(frames[0], "recovered")
        self.assertEqual(calls, [0, 0])
        self.assertEqual(frames.loaded_count, 1)


if __name__ == "__main__":
    unittest.main()
