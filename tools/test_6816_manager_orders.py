"""Tests of the owner script 6816_manager_orders.py. Run: python3 tools/test_6816_manager_orders.py"""
import importlib.util, io, os, shutil, sys, tempfile, tomllib, types, unittest
from contextlib import redirect_stdout
from pathlib import Path
ROOT = Path(os.environ.get("ROOT_6816") or Path(__file__).resolve().parents[1]); P = ROOT / "tools/owner_scripts/6816_manager_orders.py"
sys.path[:0] = [str(P.parent), str(ROOT / "tools/runner")]; s_ = importlib.util.spec_from_file_location("s6816", P); S = importlib.util.module_from_spec(s_); s_.loader.exec_module(S)
class T(unittest.TestCase):
    def setUp(s):
        s.d = Path(tempfile.mkdtemp(prefix="s6816-")); s.addCleanup(shutil.rmtree, s.d, True); s.run = s.d / "repo/tools/runner"; s.run.mkdir(parents=True); (s.run / "manager_orders.py").write_text("")
        s.loc = s.run / "config.local.toml"; s.loc.write_text("# mine\na = 1\n\n[t]\nb = 2\n"); (s.d / "manager").mkdir(); (s.d / "manager/orders-dir.txt").write_text("/some/folder\n")
    def go(s, test=lambda d: "", **k):
        with redirect_stdout(io.StringIO()) as o: rc = S.main(root=s.d / "repo", home=s.d, backup_dir=s.d / "bak", test=test, **k)
        return rc, o.getvalue()
    def test_on_twice_and_undo(s):
        was = s.loc.read_text(); s.assertEqual(s.go(check=True)[0], 0); s.assertEqual(s.loc.read_text(), was); s.assertFalse((s.d / "bak").exists())
        rc, o = s.go(); s.assertEqual(rc, 0, o); s.assertEqual(tomllib.loads(s.loc.read_text()), {"a": 1, "manager_orders_dir": "/some/folder", "t": {"b": 2}}); s.assertIn("# mine", s.loc.read_text()); s.assertIn("Already done", s.go()[1])
        s.assertEqual(s.go(undo=True)[0], 0); s.assertEqual(tomllib.loads(s.loc.read_text()), {"a": 1, "t": {"b": 2}}); s.assertIn("Already done", s.go(undo=True)[1])
    def test_nothing_changes(s):
        was = s.loc.read_text(); s.assertEqual(s.go(test=lambda d: "no")[0], 1); (s.d / "manager/orders-dir.txt").unlink(); s.assertEqual(s.go()[0], 1); s.assertEqual(s.loc.read_text(), was)
        (s.run / "manager_orders.py").unlink(); s.assertEqual(s.go()[0], 1); (s.run / "manager_orders.py").write_text(""); s.loc.write_text("a = ["); s.assertEqual(s.go(undo=True)[0], 1); s.assertEqual(s.loc.read_text(), "a = [")
    def test_which_folder(s):
        st = lambda mode, uid: lambda d: types.SimpleNamespace(st_mode=mode, st_uid=uid); D, M = str(s.d), os.getuid() + 1
        s.assertEqual(S.why_not(D, M, st(0o42750, M)), ""); [s.assertTrue(S.why_not(D, M, st(m, u))) for m, u in ((0o40750, M + 1), (0o40750, 0), (0o40770, M), (0o40757, M), (0o120777, M), (0o100640, M))]; s.assertTrue(S.why_not(D, 0, st(0o40750, 0))); s.assertTrue(S.why_not(D, os.getuid()))
        s.assertTrue(S.why_not("rel/path", M)); s.assertTrue(S.why_not(D + "/none", M)); s.assertTrue(S.why_not(D))
if __name__ == "__main__": unittest.main()
