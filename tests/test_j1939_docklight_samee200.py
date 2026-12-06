"""Replay reported Docklight examples without opening a CAN interface."""
import unittest
from pathlib import Path

from j1939.config import load_yaml
from j1939.decoder import SignalDecoder
from j1939.parser import parse_slcan_line


class DocklightReferenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.config = load_yaml(root / 'config/j1939_signals.yml')
        cls.decoder = SignalDecoder(cls.config['signals'])

    def test_reported_frames(self):
        cases = (
            ('0CF004EA', 'FFFFFF0000FFFFFF', 'engine_speed', 0),
            ('0CF004EA', 'FFFFFF4038FFFFFF', 'engine_speed', 1800),
            ('18FEEEEA', '60FFFFFFFFFFFFFF', 'coolant_temperature', 56),
            ('18FEE5EA', '301B0000FFFFFFFF', 'engine_total_hours', 348),
        )
        for can_id, payload, key, expected in cases:
            with self.subTest(key=key, payload=payload):
                frame = parse_slcan_line(f'T{can_id}8{payload}\r')
                signal = next(item for item in self.decoder.decode(frame) if item.key == key)
                self.assertEqual(signal.value, expected)
                self.assertEqual(signal.source_address, 0xEA)
                self.assertEqual(signal.quality, 'GOOD')

    def test_fe06_remains_disabled_despite_reference_candidate(self):
        candidate = next(item for item in self.config['signals'] if item['key'] == 'generator_frequency_candidate')
        self.assertFalse(candidate['enabled'])
        frame = parse_slcan_line('T0CFE06EA829019700001E0000\r')
        self.assertEqual(frame.j1939.pgn, 0xFE06)
        self.assertEqual(frame.j1939.source_address, 0xEA)
        self.assertEqual(self.decoder.decode(frame), [])


if __name__ == '__main__':
    unittest.main()
