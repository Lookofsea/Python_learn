from datetime import datetime, timedelta
import unittest

from ecu_testing.check_ev_soc import Sample, analyze


class ValidationTimeTests(unittest.TestCase):
    def test_three_seconds_requires_four_samples(self):
        start = datetime(2026, 1, 1)
        samples = [
            Sample(start + timedelta(seconds=second), 19, "EV")
            for second in range(4)
        ]

        self.assertEqual(analyze(samples[:3], 20, 3, "EV").verdict, "INCONCLUSIVE")
        result = analyze(samples, 20, 3, "EV")
        self.assertEqual(result.verdict, "FAIL")
        self.assertEqual(result.events[0].duration, 3)

    def test_gap_breaks_candidate(self):
        start = datetime(2026, 1, 1)
        samples = [
            Sample(start + timedelta(seconds=second), 19, "EV")
            for second in (0, 1, 3, 4, 5)
        ]

        result = analyze(samples, 20, 3, "EV")
        self.assertEqual(result.verdict, "INCONCLUSIVE")
        self.assertEqual(result.gaps, 1)
        self.assertEqual(result.events, [])

    def test_recovery_at_threshold_clears_candidate(self):
        start = datetime(2026, 1, 1)
        samples = [
            Sample(start + timedelta(seconds=second), soc, "EV")
            for second, soc in enumerate((19, 19, 19, 20))
        ]

        self.assertEqual(analyze(samples, 20, 3, "EV").verdict, "PASS")
