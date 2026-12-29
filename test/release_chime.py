"""Reproduce the two-note reminder sound offline, without an audio sample."""
import hashlib
import io
import math
from pathlib import Path
import struct
import unittest
import wave

CHIME = Path(__file__).resolve().parents[1] / "asset/chime.wav"
SHA256 = "3e5d02a97838446104a2cf7d38a08b24c6972ee4d1e74450d681215256b4f753"


def synthesized_chime():
    """Independent reproduction, not a claim about the original recording process."""
    rate = 22050
    pcm = bytearray()
    for frequency, duration in ((880, 0.22), (1318.5, 0.38)):
        count = round(rate * duration)
        for i in range(count):
            t = i / rate
            phase = math.tau * frequency * t
            tone = math.sin(phase) + 0.25 * math.sin(2 * phase)
            envelope = min(1.0, t / 0.01) * math.exp(-4.5 * i / count)
            pcm.extend(struct.pack("<h", int(32767 * 0.35 * tone * envelope)))
    result = io.BytesIO()
    with wave.open(result, "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)
    return result.getvalue()


class ReminderChime(unittest.TestCase):
    def test_whole_wav_matches_the_two_tones(self):
        generated = synthesized_chime()
        self.assertEqual(len(generated), 26504)
        self.assertEqual(hashlib.sha256(generated).hexdigest(), SHA256)
        self.assertEqual(CHIME.read_bytes(), generated)


if __name__ == "__main__":
    unittest.main()
