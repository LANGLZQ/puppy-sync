import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from synccore.core import SyncEngine, validate_roots


def write(root, rel, text):
    p = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def read(root, rel):
    with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.a, self.b = os.path.join(self.tmp, "A"), os.path.join(self.tmp, "B")
        os.makedirs(self.a); os.makedirs(self.b)
        self.eng = SyncEngine(os.path.join(self.tmp, "data"))

    def test_validate_same_nested_root_missing(self):
        with self.assertRaises(ValueError):
            validate_roots(self.a, self.a)
        inner = os.path.join(self.a, "inner"); os.makedirs(inner)
        with self.assertRaises(ValueError):
            validate_roots(self.a, inner)
        with self.assertRaises(ValueError):
            validate_roots("/", self.b)
        with self.assertRaises(ValueError):
            validate_roots(os.path.join(self.tmp, "不存在"), self.b)

    def test_update_copies_no_delete(self):
        write(self.a, "x.txt", "x"); write(self.b, "extra.txt", "keep")
        r = self.eng.sync(self.a, self.b, "update", dry_run=False)
        self.assertEqual(read(self.b, "x.txt"), "x")
        self.assertTrue(os.path.exists(os.path.join(self.b, "extra.txt")))

    def test_dry_run_default_no_change(self):
        write(self.a, "x.txt", "x")
        r = self.eng.sync(self.a, self.b, "two-way")  # 默认预览
        self.assertFalse(r["executed"])
        self.assertFalse(os.path.exists(os.path.join(self.b, "x.txt")))

    def test_mirror_trash_not_delete(self):
        write(self.a, "x.txt", "x"); write(self.b, "extra.txt", "bye")
        self.eng.sync(self.a, self.b, "mirror", dry_run=False)
        self.assertFalse(os.path.exists(os.path.join(self.b, "extra.txt")))
        trash = os.path.join(self.b, ".puppy-sync-trash")
        found = [os.path.join(dp, f) for dp, _, fs in os.walk(trash) for f in fs]
        self.assertEqual(len(found), 1)  # 进回收区而非真删

    def test_mirror_true_delete_needs_confirm(self):
        write(self.b, "extra.txt", "bye")
        with self.assertRaises(ValueError):
            self.eng.sync(self.a, self.b, "mirror", delete_mode="delete", dry_run=False)
        self.assertTrue(os.path.exists(os.path.join(self.b, "extra.txt")))
        self.eng.sync(self.a, self.b, "mirror", delete_mode="delete",
                      dry_run=False, confirm_delete=True)
        self.assertFalse(os.path.exists(os.path.join(self.b, "extra.txt")))

    def test_two_way_new_both_directions_and_subdir(self):
        write(self.a, "子/笔记.md", "n"); write(self.b, "b.txt", "b")
        self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertEqual(read(self.b, "子/笔记.md"), "n")
        self.assertEqual(read(self.a, "b.txt"), "b")

    def test_two_way_one_side_change(self):
        write(self.a, "x.txt", "v1")
        self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        write(self.b, "x.txt", "v2-from-b")
        r = self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertEqual([x["action"] for x in r["results"]], ["copy_b_to_a"])
        self.assertEqual(read(self.a, "x.txt"), "v2-from-b")

    def test_conflict_both_changed_keeps_copy(self):
        write(self.a, "x.txt", "v1")
        self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        write(self.a, "x.txt", "A版")
        time.sleep(1.1)
        write(self.b, "x.txt", "B版较新")
        r = self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertEqual(r["results"][0]["action"], "conflict")
        self.assertEqual(read(self.a, "x.txt"), "B版较新")  # 较新为正式文件
        copies_a = [f for f in os.listdir(self.a) if ".sync-conflict-" in f]
        copies_b = [f for f in os.listdir(self.b) if ".sync-conflict-" in f]
        self.assertEqual(len(copies_a), 1); self.assertEqual(len(copies_b), 1)
        self.assertEqual(read(self.a, copies_a[0]), "A版")  # 较旧版本保留

    def test_deletion_propagates_to_trash(self):
        write(self.a, "x.txt", "v1")
        self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        os.remove(os.path.join(self.a, "x.txt"))
        r = self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertEqual([x["action"] for x in r["results"]], ["trash_b"])
        self.assertFalse(os.path.exists(os.path.join(self.b, "x.txt")))

    def test_ignore_glob_and_puppyignore(self):
        write(self.a, "keep.txt", "k"); write(self.a, "skip.tmp", "t")
        write(self.a, "缓存/c.txt", "c")
        write(self.a, ".puppyignore", "*.log\n")
        write(self.a, "app.log", "log")
        self.eng.sync(self.a, self.b, "two-way", ignores=["*.tmp", "缓存/*"], dry_run=False)
        self.assertTrue(os.path.exists(os.path.join(self.b, "keep.txt")))
        for f in ("skip.tmp", "app.log", ".puppyignore"):
            self.assertFalse(os.path.exists(os.path.join(self.b, f)), f)
        self.assertFalse(os.path.exists(os.path.join(self.b, "缓存", "c.txt")))

    def test_same_content_diff_mtime_no_copy(self):
        write(self.a, "x.txt", "same"); write(self.b, "x.txt", "same")
        os.utime(os.path.join(self.b, "x.txt"), (1000000000, 1000000000))
        r = self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertEqual(r["results"], [])

    def test_traversal_in_plan_rejected(self):
        plan = {"a": self.a, "b": self.b, "mode": "update", "patterns": [],
                "actions": [{"action": "copy_a_to_b", "rel": "../evil.txt", "reason": "x"}]}
        with self.assertRaises(ValueError):
            self.eng.execute(plan)

    def test_symlink_skipped(self):
        write(self.a, "real.txt", "r")
        try:
            os.symlink(os.path.join(self.a, "real.txt"), os.path.join(self.a, "link.txt"))
        except OSError:
            self.skipTest("平台不支持符号链接")
        self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertTrue(os.path.exists(os.path.join(self.b, "real.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.b, "link.txt")))

    def test_schedule_run_due_and_logs(self):
        write(self.a, "x.txt", "x")
        self.eng.set_schedule(self.a, self.b, "two-way", interval_seconds=60)
        r = self.eng.run_due()
        self.assertTrue(r["ran"])
        self.assertTrue(os.path.exists(os.path.join(self.b, "x.txt")))
        self.assertFalse(self.eng.run_due()["ran"])  # 未到下次时间
        self.assertTrue(self.eng.logs())


if __name__ == "__main__":
    unittest.main()

class SyncV11Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.a, self.b = os.path.join(self.tmp, "A"), os.path.join(self.tmp, "B")
        os.makedirs(self.a); os.makedirs(self.b)
        self.eng = SyncEngine(os.path.join(self.tmp, "data"))
    def test_empty_dirs_synced(self):
        os.makedirs(os.path.join(self.a, "空相册", "子空"))
        write(self.a, "x.txt", "x")
        r = self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertTrue(os.path.isdir(os.path.join(self.b, "空相册", "子空")))
        self.assertTrue(any(x["action"] == "mkdir_b" for x in r["results"]))
    def test_mirror_removes_extra_empty_dir_only(self):
        write(self.a, "x.txt", "x"); write(self.b, "x.txt", "x")
        os.makedirs(os.path.join(self.b, "多余空"))
        os.makedirs(os.path.join(self.b, "有文件"))
        write(self.b, "有文件/y.txt", "y")
        self.eng.sync(self.a, self.b, "mirror", dry_run=False)
        self.assertFalse(os.path.exists(os.path.join(self.b, "多余空")))
        # 有文件的目录：文件进回收区，目录本身不强删
        self.assertFalse(os.path.exists(os.path.join(self.b, "有文件", "y.txt")))
    def test_delete_brake_blocks_and_force(self):
        for i in range(12):
            write(self.a, f"f{i}.txt", "v1")
        self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        for i in range(12):  # A 侧看似被清空（如移动盘未挂载）
            os.remove(os.path.join(self.a, f"f{i}.txt"))
        plan = self.eng.plan(self.a, self.b, "two-way")
        self.assertTrue(plan["delete_brake"])
        with self.assertRaises(ValueError):
            self.eng.execute(plan)
        self.assertTrue(os.path.exists(os.path.join(self.b, "f0.txt")))  # 刹车保住文件
        self.eng.execute(plan, force=True)
        self.assertFalse(os.path.exists(os.path.join(self.b, "f0.txt")))
    def test_verify_readonly(self):
        write(self.a, "x.txt", "same"); write(self.b, "x.txt", "same")
        write(self.a, "only_a.txt", "a"); write(self.b, "diff.txt", "b")
        write(self.a, "diff.txt", "a2")
        r = self.eng.verify(self.a, self.b)
        self.assertFalse(r["identical"]); self.assertEqual(r["only_a"], ["only_a.txt"])
        self.assertEqual(r["differ"], ["diff.txt"]); self.assertEqual(r["same"], 1)
        self.eng.sync(self.a, self.b, "two-way", dry_run=False)
        self.assertTrue(self.eng.verify(self.a, self.b)["identical"])
    def test_trash_list_and_restore(self):
        write(self.a, "x.txt", "x"); write(self.b, "extra.txt", "bye")
        self.eng.sync(self.a, self.b, "mirror", dry_run=False)
        entries = self.eng.list_trash(self.b)
        self.assertEqual(len(entries), 1); self.assertEqual(entries[0]["rel"], "extra.txt")
        done = self.eng.restore_trash(self.b, entries[0]["stamp"])
        self.assertEqual(done, ["extra.txt"]); self.assertEqual(read(self.b, "extra.txt"), "bye")
        # 目标已存在拒绝静默覆盖
        write(self.b, "extra2.txt", "new")
        self.eng.sync(self.a, self.b, "mirror", dry_run=False)
        stamp = self.eng.list_trash(self.b)[0]["stamp"]
        write(self.b, "extra2.txt", "现文件")
        with self.assertRaises(ValueError):
            self.eng.restore_trash(self.b, stamp, rel="extra2.txt")
        self.assertEqual(read(self.b, "extra2.txt"), "现文件")

class TestRound20261223(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); self.a = os.path.join(self.tmp, "A"); self.b = os.path.join(self.tmp, "B")
        os.makedirs(self.a); os.makedirs(self.b); self.eng = SyncEngine(os.path.join(self.tmp, "data"))
    def w(self, root, rel, text):
        p = os.path.join(root, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f: f.write(text)
        return p
    def test_conflict_resolve_larger_and_a(self):
        self.w(self.a, "f.txt", "base"); self.eng.sync(self.a, self.b, dry_run=False)
        self.w(self.a, "f.txt", "A much longer content here"); self.w(self.b, "f.txt", "B")
        r = self.eng.sync(self.a, self.b, dry_run=False, conflict_resolve="smaller")
        self.assertEqual(open(os.path.join(self.a, "f.txt")).read(), "B")
        self.assertTrue(any(".sync-conflict-" in x for x in os.listdir(self.a)))
        with self.assertRaises(ValueError):
            self.eng.plan(self.a, self.b, conflict_resolve="bogus")
    def test_rename_detection_mirror_and_twoway(self):
        self.w(self.a, "old.txt", "same-content"); self.eng.sync(self.a, self.b, dry_run=False)
        os.rename(os.path.join(self.a, "old.txt"), os.path.join(self.a, "new.txt"))
        plan = self.eng.plan(self.a, self.b, "two-way")
        self.assertIn(("rename_b", "new.txt"), [(x["action"], x["rel"]) for x in plan["actions"]])
        self.eng.execute(plan)
        self.assertTrue(os.path.exists(os.path.join(self.b, "new.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.b, "old.txt")))
    def test_max_size_skips_large(self):
        self.w(self.a, "big.bin", "x" * 5000); self.w(self.a, "small.txt", "hi")
        plan = self.eng.plan(self.a, self.b, "update", max_size="1KB")
        self.assertEqual([x["rel"] for x in plan["actions"]], ["small.txt"])
        self.assertEqual(plan["summary"]["skipped_large"], 1)
        from synccore.core import parse_size
        self.assertEqual(parse_size("10MB"), 10 << 20)
        with self.assertRaises(ValueError): parse_size("abc")
    def test_trash_prune_preview_then_yes(self):
        old = os.path.join(self.b, ".puppy-sync-trash", "20200101-000000")
        os.makedirs(old); self.w(old, "gone.txt", "x")
        weird = os.path.join(self.b, ".puppy-sync-trash", "not-a-date")
        os.makedirs(weird); self.w(weird, "keep.txt", "y")
        r = self.eng.prune_trash(self.b, keep_days=30, dry_run=True)
        self.assertEqual(r["files"], 1); self.assertTrue(os.path.isdir(old))
        r = self.eng.prune_trash(self.b, keep_days=30, dry_run=False)
        self.assertFalse(os.path.isdir(old)); self.assertTrue(os.path.isdir(weird))
