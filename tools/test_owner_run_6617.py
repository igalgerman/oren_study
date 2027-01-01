"""#6617: the reminder only lists locally actionable pending owner scripts."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import owner_run as R

sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import link
import owner_todo as OT


class OwnerReminderTests(unittest.TestCase):
    now = R.epoch("2026-12-30T00:00:00Z")
    pc_only = {"2456", "3385", "4149", "5665"}

    def test_retired_1890_is_offered_nowhere(self):
        """#6780: task #1890 is closed and its script ran only on the old Windows host: retired, no reminder on any machine."""
        entry = {e["id"]: e for e in R.load_registry()}["1890"]
        self.assertEqual(entry["status"], "retired")
        for machine in ("server", "pc"):
            self.assertNotIn("1890", self.pending_ids(machine))

    def pending_ids(self, machine):
        with patch.object(link, "load_cfg", return_value={"this_machine": machine}):
            return {e["id"] for e in R.stale_pending(R.load_registry(), {}, self.now)}

    def test_server_reminder_excludes_pc_only_scripts(self):
        registry = {e["id"]: e for e in R.load_registry()}
        entries = [registry[i] for i in sorted(self.pc_only)]
        entries.append({"id": "server-task", "status": "pending", "added": "2026-12-29T00:00:00Z"})
        with patch.object(link, "load_cfg", return_value={"this_machine": "server"}):
            stale = R.stale_pending(entries, {}, self.now)
        text = R.alarm_text(stale)
        self.assertIn("server-task", text)
        for script_id in self.pc_only:
            self.assertNotIn(script_id, text)
        self.assertLessEqual(self.pc_only, self.pending_ids("pc"))

    def test_already_merged_scripts_leave_reminder_and_todo(self):
        pending = self.pending_ids("server")
        backup_root = Path(tempfile.mkdtemp(prefix="owner-6617-"))
        with patch.object(R, "home_dir", return_value=backup_root):
            for script_id in ("5623", "5888"):
                with self.subTest(script_id=script_id):
                    self.assertNotIn(script_id, pending)
                    self.assertIs(OT.run_check(f"script-done:{script_id}", "", None), True)

    def test_closed_or_declined_cards_do_not_return(self):
        pending = self.pending_ids("pc")
        for script_id in ("5285", "4119", "5273", "2596", "5061"):
            with self.subTest(script_id=script_id):
                self.assertNotIn(script_id, pending)


if __name__ == "__main__":
    unittest.main()
