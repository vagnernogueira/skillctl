from pathlib import Path
import unittest
from unittest.mock import patch

import skillctl


class Inventory(unittest.TestCase):
    def setUp(self):
        self.path = Path("link")
        self.legacy = [2855551353, 12345, 1750000000000000000]
        self.full = [16332924648519123321, *self.legacy[1:]]
        self.old = dict(target="skills", id=self.legacy)
        self.new = dict(target="skills", id=self.full)
        self.enterContext(patch.object(skillctl, "WIN", True))
        self.ids = self.enterContext(patch.object(skillctl, "windows_link_ids",
                                                 return_value=(self.legacy, self.full)))

    def test_both_directions(self):
        for actual, record in [(self.old, self.new), (self.new, self.old)]:
            self.assertTrue(skillctl.owns_link(self.path, actual, record))
        self.assertEqual(self.ids.call_count, 2)

    def test_strict_comparisons(self):
        self.assertTrue(skillctl.owns_link(self.path, self.new, self.new))
        for record in (None, dict(self.old, target="other"), dict(self.old, extra=1),
                       dict(self.old, id=[self.legacy[0], 42, self.legacy[2]]),
                       dict(self.old, id=[*self.legacy[:2], self.legacy[2] + 100]),
                       dict(self.new, id=[self.full[0] - 2**32, *self.full[1:]])):
            self.assertFalse(skillctl.owns_link(self.path, self.new, record))
        with patch.object(skillctl, "WIN", False):
            self.assertFalse(skillctl.owns_link(self.path, self.new, self.old))
        self.ids.assert_not_called()

    def test_wrong_volume_or_replaced_link(self):
        for ids in ((self.legacy, [self.full[0] - 2**32, *self.full[1:]]),
                    ([1, *self.legacy[1:]], self.full),
                    (self.legacy, [self.full[0], 42, self.full[2]]),
                    ([*self.legacy[:2], 0], self.full)):
            self.ids.return_value = ids
            self.assertFalse(skillctl.owns_link(self.path, self.old, self.new))

    def test_native_failure_is_conflict(self):
        self.ids.side_effect = OSError("indisponível")
        with patch.object(skillctl, "directory", return_value=True), patch.object(
                skillctl, "info", return_value=object()), patch.object(
                skillctl, "link_record", return_value=self.new):
            row = skillctl.inspect(Path("."), "agents/test", self.old, False, remove=True)
        self.assertEqual(row["acao"], "conflito")
        self.assertIn("indisponível", row["motivo"])
