import argparse, json, os, sys, tempfile, time
from .core import SyncEngine, MODES, CONFLICT_STRATEGIES


def _print_plan(plan):
    print(f"A={plan['a']}\nB={plan['b']}\n模式={plan['mode']}")
    if not plan["actions"]:
        print("（无差异，无需同步）")
    for x in plan["actions"]:
        print(f"  {x['action']:12s} {x['rel']}  # {x['reason']}")
    if plan.get("summary"):
        sm = plan["summary"]
        print(f"汇总：拷贝{sm['copy']} 删除类{sm['trash_or_delete']} 冲突{sm['conflict']} "
              f"建目录{sm['mkdir']} 改名{sm.get('rename',0)} 跳过大文件{sm.get('skipped_large',0)}（A {sm['files_a']} 文件 / B {sm['files_b']} 文件）")
    if plan.get("delete_brake"):
        print("⚠ 大批量删除刹车：" + plan["brake_reason"])


def _demo():
    tmp = tempfile.mkdtemp(prefix="puppy-sync-demo-")
    a, b = os.path.join(tmp, "A"), os.path.join(tmp, "B")
    os.makedirs(os.path.join(a, "子目录")); os.makedirs(b)
    eng = SyncEngine(os.path.join(tmp, "data"))
    with open(os.path.join(a, "报告.txt"), "w", encoding="utf-8") as f:
        f.write("第一版报告")
    with open(os.path.join(a, "子目录", "笔记.md"), "w", encoding="utf-8") as f:
        f.write("# 笔记")
    with open(os.path.join(b, "照片说明.txt"), "w", encoding="utf-8") as f:
        f.write("B 侧独有")
    with open(os.path.join(a, "临时.tmp"), "w") as f:
        f.write("忽略我")
    print(f"[演示] 临时目录 {tmp}")
    print("== 预览（dry-run，不执行）==")
    _print_plan(eng.sync(a, b, "two-way", ignores=["*.tmp"])["plan"])
    print("B 侧现在有：", os.listdir(b))
    print("== 执行双向同步 ==")
    r = eng.sync(a, b, "two-way", ignores=["*.tmp"], dry_run=False)
    print("执行动作：", [(x["action"], x["rel"]) for x in r["results"]])
    print("A：", sorted(os.listdir(a)), " B：", sorted(os.listdir(b)))
    # 冲突演示
    time.sleep(1.1)
    with open(os.path.join(a, "报告.txt"), "w", encoding="utf-8") as f:
        f.write("A 改的第二版")
    time.sleep(1.1)
    with open(os.path.join(b, "报告.txt"), "w", encoding="utf-8") as f:
        f.write("B 改的第二版（较新）")
    r = eng.sync(a, b, "two-way", ignores=["*.tmp"], dry_run=False)
    print("== 冲突处理 ==", [(x["action"], x.get("conflict_copy"), "赢家" + x.get("winner", "")) for x in r["results"]])
    print("A 报告内容：", open(os.path.join(a, "报告.txt"), encoding="utf-8").read())
    # 镜像回收演示
    with open(os.path.join(b, "多余.txt"), "w") as f:
        f.write("镜像时应进回收区")
    r = eng.sync(a, b, "mirror", ignores=["*.tmp"], dry_run=False)
    print("== 镜像（多余文件进回收区而非真删）==", [(x["action"], x["rel"]) for x in r["results"]])
    trash = os.path.join(b, ".puppy-sync-trash")
    print("回收区存在：", os.path.isdir(trash), " B 顶层：", sorted(os.listdir(b)))
    print("日志条数：", len(eng.logs()))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="puppy-sync", description="小狗文件同步")
    p.add_argument("--data-dir")
    sub = p.add_subparsers(dest="cmd")
    g = sub.add_parser("gui"); g.add_argument("--smoke", action="store_true")
    sub.add_parser("demo"); sub.add_parser("version"); sub.add_parser("logs")
    for name in ("plan", "sync"):
        q = sub.add_parser(name); q.add_argument("a"); q.add_argument("b")
        q.add_argument("--mode", default="two-way", choices=MODES)
        q.add_argument("--ignore", action="append", default=[])
        q.add_argument("--delete-mode", default="trash", choices=["trash", "delete"])
        q.add_argument("--conflict-resolve", default="newer", choices=CONFLICT_STRATEGIES,
                       help="冲突赢家策略（败者仍留冲突副本）")
        q.add_argument("--max-size", help="跳过大于此大小的文件，如 10MB/512K（选择性同步）")
        if name == "sync":
            q.add_argument("--yes", action="store_true", help="确认执行（不加只预览）")
            q.add_argument("--confirm-delete", action="store_true", help="真删模式的显式确认")
            q.add_argument("--force-large-delete", action="store_true",
                           help="预览确认后放行大批量删除刹车")
    ck = sub.add_parser("check", help="只读校验两边是否一致"); ck.add_argument("a"); ck.add_argument("b")
    ck.add_argument("--ignore", action="append", default=[])
    tl = sub.add_parser("trash-list", help="列回收区"); tl.add_argument("root")
    tp = sub.add_parser("trash-prune", help="按天清理回收区（默认只预览）"); tp.add_argument("root")
    tp.add_argument("--keep-days", type=float, default=30); tp.add_argument("--yes", action="store_true")
    tr = sub.add_parser("trash-restore", help="从回收区恢复（默认只预览）")
    tr.add_argument("root"); tr.add_argument("stamp"); tr.add_argument("--rel")
    tr.add_argument("--yes", action="store_true", help="确认恢复（不加只预览）")
    tr.add_argument("--overwrite", action="store_true", help="目标已存在时先把现文件进回收区再恢复")
    sc = sub.add_parser("schedule"); scs = sc.add_subparsers(dest="scmd")
    q = scs.add_parser("set"); q.add_argument("a"); q.add_argument("b")
    q.add_argument("--mode", default="two-way", choices=MODES); q.add_argument("--interval", type=int, default=3600)
    scs.add_parser("show"); scs.add_parser("run-due")
    q = scs.add_parser("loop"); q.add_argument("--max-runs", type=int, default=0, help="0=一直循环")
    a = p.parse_args(argv)
    try:
        if a.cmd == "demo":
            return _demo()
        if a.cmd == "version":
            print("puppy-sync 1.1.0"); return 0
        eng = SyncEngine(a.data_dir)
        if a.cmd in (None, "gui"):
            from .gui import run_gui
            return run_gui(eng, smoke=getattr(a, "smoke", False))
        elif a.cmd == "plan":
            _print_plan(eng.plan(a.a, a.b, a.mode, a.ignore, a.delete_mode, conflict_resolve=a.conflict_resolve, max_size=a.max_size))
        elif a.cmd == "sync":
            r = eng.sync(a.a, a.b, a.mode, a.ignore, a.delete_mode,
                         dry_run=not a.yes, confirm_delete=a.confirm_delete,
                         force=a.force_large_delete, conflict_resolve=a.conflict_resolve, max_size=a.max_size)
            _print_plan(r["plan"])
            print("已执行。" if r["executed"] else "【仅预览，未执行】确认无误后加 --yes 执行。")
        elif a.cmd == "check":
            r = eng.verify(a.a, a.b, a.ignore)
            print(f"相同 {r['same']}，仅A {len(r['only_a'])}，仅B {len(r['only_b'])}，内容不同 {len(r['differ'])}")
            for label, key in (("仅A", "only_a"), ("仅B", "only_b"), ("不同", "differ")):
                for rel in r[key]: print(f"  {label} {rel}")
            print("✅ 两边完全一致" if r["identical"] else "⚠ 两边不一致（只校验，未改任何文件）")
        elif a.cmd == "trash-list":
            entries = eng.list_trash(a.root)
            for e in entries: print(f"{e['stamp']}  {e['rel']}  {e['size']}B")
            print(f"回收区共 {len(entries)} 个文件")
        elif a.cmd == "trash-prune":
            r = eng.prune_trash(a.root, a.keep_days, dry_run=not a.yes)
            for b in r["batches"]: print(f"  {b['stamp']}  {b['files']} 文件  {b['age_days']} 天前")
            print(f"{'【仅预览】' if r['dry_run'] else '已清理'}：{len(r['batches'])} 批 {r['files']} 文件（保留 {a.keep_days} 天内）" + ("，确认后加 --yes" if r["dry_run"] and r["batches"] else ""))
        elif a.cmd == "trash-restore":
            entries = [e for e in eng.list_trash(a.root)
                       if e["stamp"] == a.stamp and (a.rel is None or e["rel"] == a.rel)]
            if not entries: print("错误：回收区没有匹配条目", file=sys.stderr); return 1
            for e in entries: print(f"将恢复 {e['rel']}（{e['size']}B）")
            if not a.yes:
                print("【仅预览，未恢复】确认无误后加 --yes 恢复。")
            else:
                done = eng.restore_trash(a.root, a.stamp, a.rel, overwrite=a.overwrite)
                print(f"已恢复 {len(done)} 个文件：{done}")
        elif a.cmd == "logs":
            for e in eng.logs():
                print(e["ts"], e["action"], e["rel"], e.get("reason", ""))
        elif a.cmd == "schedule":
            if a.scmd == "set":
                print(json.dumps(eng.set_schedule(a.a, a.b, a.mode, a.interval), ensure_ascii=False))
            elif a.scmd == "show":
                print(json.dumps(eng.get_schedule(), ensure_ascii=False) or "无定时配置")
            elif a.scmd == "run-due":
                print(eng.run_due())
            elif a.scmd == "loop":
                runs = 0
                while True:
                    r = eng.run_due()
                    print(r, flush=True)
                    if r.get("ran"):
                        runs += 1
                        if a.max_runs and runs >= a.max_runs:
                            break
                    time.sleep(2)
    except (ValueError, OSError) as e:
        print("错误：", e, file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
