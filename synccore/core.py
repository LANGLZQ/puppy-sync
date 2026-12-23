"""小狗文件同步核心：本地两文件夹 two-way/mirror/update 真文件同步。

安全：默认预览、镜像多余文件移入 .puppy-sync-trash 回收（真删需显式确认）、
冲突保留 .sync-conflict-<时间戳> 副本、拒绝同目录/嵌套/根目录、防路径穿越、跳过符号链接。
"""
import fnmatch, hashlib, json, os, shutil, time
from datetime import datetime

MODES = ("two-way", "mirror", "update")
CONFLICT_STRATEGIES = ("newer", "older", "larger", "smaller", "a", "b")

def parse_size(text):
    """解析 10MB/512K/1G/1024 为字节数（学 rclone --max-size 人类单位）。"""
    if text is None: return None
    if isinstance(text,(int,float)): return int(text)
    t=str(text).strip().upper()
    for suf,mult in (("TB",1<<40),("GB",1<<30),("MB",1<<20),("KB",1<<10),("T",1<<40),("G",1<<30),("M",1<<20),("K",1<<10),("B",1)):
        if t.endswith(suf):
            try: return int(float(t[:-len(suf)])*mult)
            except ValueError: raise ValueError(f"大小格式不对：{text}（例 10MB/512K）")
    try: return int(float(t))
    except ValueError: raise ValueError(f"大小格式不对：{text}（例 10MB/512K）")
TRASH = ".puppy-sync-trash"


def _hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def validate_roots(a, b):
    ra, rb = os.path.realpath(os.path.expanduser(a)), os.path.realpath(os.path.expanduser(b))
    for r in (ra, rb):
        if not os.path.isdir(r):
            raise ValueError(f"不是存在的目录：{r}")
        if os.path.dirname(r) == r:
            raise ValueError(f"拒绝同步文件系统根目录：{r}")
    if ra == rb:
        raise ValueError("两边是同一个目录，拒绝同步")
    if ra.startswith(rb + os.sep) or rb.startswith(ra + os.sep):
        raise ValueError("两个目录互为嵌套，拒绝同步（会无限递归/误删）")
    return ra, rb


def _ignored(rel, patterns):
    parts = rel.split("/")
    for pat in patterns:
        pat = pat.strip().strip("/")
        if not pat:
            continue
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(parts[-1], pat):
            return True
        if any(fnmatch.fnmatch("/".join(parts[:i + 1]), pat) for i in range(len(parts))):
            return True
    return False


def load_ignore_file(root):
    path = os.path.join(root, ".puppyignore")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]


def scan_dirs(root, patterns):
    """相对目录集合（posix），跳过回收区/忽略/符号链接。空目录同步用（v1.1）。"""
    out = set()
    for dirpath, dirnames, _filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d != TRASH and not os.path.islink(os.path.join(dirpath, d))
                       and not _ignored(os.path.relpath(os.path.join(dirpath, d), root).replace(os.sep, "/"), patterns)]
        for d in dirnames:
            out.add(os.path.relpath(os.path.join(dirpath, d), root).replace(os.sep, "/"))
    return out


def scan(root, patterns):
    """返回 {相对路径(posix): {hash,size,mtime}}，跳过回收区/忽略/符号链接。"""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d != TRASH and not os.path.islink(os.path.join(dirpath, d))
                       and not _ignored(os.path.relpath(os.path.join(dirpath, d), root).replace(os.sep, "/"), patterns)]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if fn == ".puppyignore" or os.path.islink(full) or _ignored(rel, patterns):
                continue
            st = os.stat(full)
            out[rel] = {"hash": _hash(full), "size": st.st_size, "mtime": st.st_mtime}
    return out


class SyncEngine:
    def __init__(self, data_dir=None):
        self.data_dir = os.path.expanduser(data_dir or "~/.puppy-sync")
        os.makedirs(self.data_dir, exist_ok=True)

    def _state_path(self, ra, rb):
        key = hashlib.sha1((ra + "|" + rb).encode()).hexdigest()[:16]
        return os.path.join(self.data_dir, f"state-{key}.json")

    def _load_state(self, ra, rb):
        p = self._state_path(ra, rb)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f).get("hashes", {})
        return {}

    def _save_state(self, ra, rb, hashes):
        with open(self._state_path(ra, rb), "w", encoding="utf-8") as f:
            json.dump({"a": ra, "b": rb, "hashes": hashes, "ts": _stamp()}, f, ensure_ascii=False, indent=2)

    def _log(self, entry):
        entry = {"ts": datetime.now().isoformat(timespec="seconds"), **entry}
        with open(os.path.join(self.data_dir, "sync-log.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def logs(self, limit=100):
        p = os.path.join(self.data_dir, "sync-log.jsonl")
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8") as f:
            lines = [json.loads(ln) for ln in f if ln.strip()]
        return lines[-limit:]

    # ---------- 计划 ----------
    def plan(self, a, b, mode="two-way", ignores=None, delete_mode="trash",
             max_delete_ratio=0.5, max_delete_min=10, conflict_resolve="newer",
             max_size=None):
        if mode not in MODES:
            raise ValueError(f"mode 只能 {MODES}")
        if delete_mode not in ("trash", "delete"):
            raise ValueError("delete_mode 只能 trash/delete")
        if conflict_resolve not in CONFLICT_STRATEGIES:
            raise ValueError(f"conflict_resolve 只能 {CONFLICT_STRATEGIES}")
        max_size = parse_size(max_size)
        if max_size is not None and max_size < 0:
            raise ValueError("max_size 不能为负")
        ra, rb = validate_roots(a, b)
        patterns = list(ignores or []) + load_ignore_file(ra) + load_ignore_file(rb)
        sa, sb = scan(ra, patterns), scan(rb, patterns)
        last = self._load_state(ra, rb)
        actions = []

        def add(action, rel, reason, **extra):
            actions.append({"action": action, "rel": rel, "reason": reason, **extra})

        # 改名/移动识别（学 FreeFileSync/Syncthing detect renames）：内容哈希相同
        # 且旧路径消失、新路径出现时，在另一侧直接改名，省整文件拷贝。
        consumed = set()
        def _rename_pairs(src_scan, dst_scan, src_is_a):
            pairs=[]
            dst_only={r:v for r,v in dst_scan.items() if r not in src_scan}
            src_only={r:v for r,v in src_scan.items() if r not in dst_scan}
            # two-way 需有上次状态证明是改名而非巧合新文件；mirror/update 以 A 为准可直接配
            for new_rel, nv in sorted(src_only.items()):
                for old_rel, ov in sorted(dst_only.items()):
                    if old_rel in consumed or new_rel in consumed: continue
                    if nv["hash"] != ov["hash"]: continue
                    if mode=="two-way" and last.get(old_rel) != ov["hash"]: continue
                    pairs.append((old_rel,new_rel)); consumed.add(old_rel); consumed.add(new_rel); break
            return pairs
        if mode in ("mirror","update","two-way"):
            for old_rel,new_rel in _rename_pairs(sa,sb,True):
                add("rename_b", new_rel, f"B 内改名 {old_rel} → {new_rel}（哈希相同，免拷贝）", from_rel=old_rel)
        if mode=="two-way":
            for old_rel,new_rel in _rename_pairs(sb,sa,False):
                # 避免与上一轮重复消费
                add("rename_a", new_rel, f"A 内改名 {old_rel} → {new_rel}（哈希相同，免拷贝）", from_rel=old_rel)
        skipped_large=[]
        def _too_big(rel):
            if max_size is None: return False
            sz=max(sa.get(rel,{}).get("size",0), sb.get(rel,{}).get("size",0))
            if sz>max_size:
                skipped_large.append({"rel":rel,"size":sz}); return True
            return False

        for rel in sorted(set(sa) | set(sb) | set(last)):
            if rel in consumed: continue
            if _too_big(rel): continue
            in_a, in_b = rel in sa, rel in sb
            if mode in ("mirror", "update"):
                if in_a and (not in_b or sa[rel]["hash"] != sb[rel]["hash"]):
                    add("copy_a_to_b", rel, "A 新增" if not in_b else "A 已更新")
                elif in_b and not in_a and mode == "mirror":
                    add("delete_b" if delete_mode == "delete" else "trash_b", rel, "镜像：B 多余文件")
                continue
            # two-way
            if in_a and in_b:
                if sa[rel]["hash"] == sb[rel]["hash"]:
                    continue
                prev = last.get(rel)
                a_changed = prev is None or sa[rel]["hash"] != prev
                b_changed = prev is None or sb[rel]["hash"] != prev
                if a_changed and b_changed:
                    add("conflict", rel, f"两边都改了且内容不同，按 {conflict_resolve} 定赢家，败者保留冲突副本")
                elif a_changed:
                    add("copy_a_to_b", rel, "A 已更新")
                else:
                    add("copy_b_to_a", rel, "B 已更新")
            elif in_a and not in_b:
                if rel in last and sa[rel]["hash"] == last[rel]:
                    add("trash_a", rel, "B 已删除，传播删除到 A（进回收区）")
                else:
                    add("copy_a_to_b", rel, "A 新增" if rel not in last else "A 已更新而 B 删除，保留 A 版本")
            elif in_b and not in_a:
                if rel in last and sb[rel]["hash"] == last[rel]:
                    add("trash_b", rel, "A 已删除，传播删除到 B（进回收区）")
                else:
                    add("copy_b_to_a", rel, "B 新增" if rel not in last else "B 已更新而 A 删除，保留 B 版本")
        # 空目录同步（v1.1，学 rclone --create-empty-src-dirs）：只建缺失目录；
        # mirror 下 B 独有空目录预览后移除（rmdir 只删空目录，非空自动跳过）。
        da, db = scan_dirs(ra, patterns), scan_dirs(rb, patterns)
        # 只为源侧空目录建目录（有文件的目录拷贝时自动建父目录，避免预览噪声）
        empty_a = {d for d in da if not any(x.startswith(d + "/") for x in sa)}
        empty_b = {d for d in db if not any(x.startswith(d + "/") for x in sb)}
        if mode in ("mirror", "update"):
            for rel in sorted(empty_a - db):
                add("mkdir_b", rel, "A 有空目录，B 缺失")
            if mode == "mirror":
                for rel in sorted(empty_b - da, reverse=True):
                    add("rmdir_b", rel, "镜像：B 独有空目录")
        else:
            for rel in sorted(empty_a - db):
                add("mkdir_b", rel, "A 有空目录，B 缺失")
            for rel in sorted(empty_b - da):
                add("mkdir_a", rel, "B 有空目录，A 缺失")
        # 大批量删除刹车（学 rclone bisync --max-delete / FreeFileSync 删除警告）：
        # 移动盘未挂载时一侧看似被清空，删除传播会酿灾。删除类动作 >=max_delete_min
        # 且占较多一侧文件数比例 > max_delete_ratio 时标记，执行需显式 force。
        delete_like = [x for x in actions if x["action"] in ("trash_a", "trash_b", "delete_b")]
        total = max(len(sa), len(sb), 1)
        brake = len(delete_like) >= max_delete_min and len(delete_like) / total > max_delete_ratio
        summary = {"copy": sum(1 for x in actions if x["action"].startswith("copy")),
                   "trash_or_delete": len(delete_like),
                   "conflict": sum(1 for x in actions if x["action"] == "conflict"),
                   "mkdir": sum(1 for x in actions if x["action"].startswith("mkdir")),
                   "files_a": len(sa), "files_b": len(sb), "rename": sum(1 for x in actions if x["action"].startswith("rename")), "skipped_large": len(skipped_large)}
        return {"a": ra, "b": rb, "mode": mode, "delete_mode": delete_mode, "conflict_resolve": conflict_resolve, "max_size": max_size, "skipped_large": skipped_large,
                "patterns": patterns, "actions": actions, "summary": summary,
                "delete_brake": brake,
                "brake_reason": (f"删除类动作 {len(delete_like)} 个，占较多一侧 {total} 个文件的 "
                                 f"{len(delete_like)/total:.0%}，疑似一侧未挂载/被清空；"
                                 "确认无误后用 force 显式放行") if brake else ""}

    # ---------- 执行 ----------
    def _inside(self, root, rel):
        dest = os.path.realpath(os.path.join(root, *rel.split("/")))
        if dest != root and not dest.startswith(root + os.sep):
            raise ValueError(f"路径穿越被拒绝：{rel}")
        return dest

    def _copy(self, src_root, dst_root, rel):
        src = self._inside(src_root, rel); dst = self._inside(dst_root, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".puppy-sync-tmp"
        shutil.copy2(src, tmp); os.replace(tmp, dst)

    def _trash(self, root, rel, stamp):
        src = self._inside(root, rel)
        dst = os.path.join(root, TRASH, stamp, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        return dst

    def execute(self, plan, confirm_delete=False, force=False):
        ra, rb = plan["a"], plan["b"]
        validate_roots(ra, rb)
        if any(x["action"] == "delete_b" for x in plan["actions"]) and not confirm_delete:
            raise ValueError("计划含真删（delete_b），需显式 confirm_delete=True 才会执行")
        if plan.get("delete_brake") and not force:
            raise ValueError("大批量删除刹车触发：" + plan.get("brake_reason", "") +
                             "（预览确认后 force=True / CLI --force-large-delete）")
        stamp = _stamp(); results = []
        for x in plan["actions"]:
            rel, act = x["rel"], x["action"]
            if act == "copy_a_to_b":
                self._copy(ra, rb, rel)
            elif act == "copy_b_to_a":
                self._copy(rb, ra, rel)
            elif act == "trash_b":
                self._trash(rb, rel, stamp)
            elif act == "trash_a":
                self._trash(ra, rel, stamp)
            elif act == "delete_b":
                os.remove(self._inside(rb, rel))
            elif act in ("rename_a", "rename_b"):
                root = ra if act == "rename_a" else rb
                src = self._inside(root, x["from_rel"]); dst = self._inside(root, rel)
                if os.path.exists(dst):
                    raise ValueError(f"改名目标已存在，拒绝覆盖：{rel}")
                os.makedirs(os.path.dirname(dst), exist_ok=True); os.replace(src, dst)
            elif act in ("mkdir_a", "mkdir_b"):
                os.makedirs(self._inside(ra if act == "mkdir_a" else rb, rel), exist_ok=True)
            elif act == "rmdir_b":
                try: os.rmdir(self._inside(rb, rel))  # 只删空目录，非空抛错跳过不强删
                except OSError: x = {**x, "skipped": "目录非空，未移除"}
            elif act == "conflict":
                pa, pb = self._inside(ra, rel), self._inside(rb, rel)
                strat = plan.get("conflict_resolve", "newer")
                if strat == "a": winner_a = True
                elif strat == "b": winner_a = False
                elif strat == "older": winner_a = os.path.getmtime(pa) <= os.path.getmtime(pb)
                elif strat == "larger": winner_a = os.path.getsize(pa) >= os.path.getsize(pb)
                elif strat == "smaller": winner_a = os.path.getsize(pa) <= os.path.getsize(pb)
                else: winner_a = os.path.getmtime(pa) >= os.path.getmtime(pb)
                loser_rel = f"{rel}.sync-conflict-{stamp}"
                # 较旧版本保留为冲突副本，两边各一份；较新版本成为正式文件同步到两边
                if winner_a:
                    shutil.copy2(pb, self._inside(rb, loser_rel))
                    shutil.copy2(pb, self._inside(ra, loser_rel))
                    self._copy(ra, rb, rel)
                else:
                    shutil.copy2(pa, self._inside(ra, loser_rel))
                    shutil.copy2(pa, self._inside(rb, loser_rel))
                    self._copy(rb, ra, rel)
                x = {**x, "conflict_copy": loser_rel, "winner": "A" if winner_a else "B"}
            else:
                raise ValueError(f"未知动作 {act}")
            results.append(x)
            self._log({"mode": plan["mode"], **x})
        # 更新同步状态：以执行后 A 侧为准（两边应一致）
        final = scan(ra, plan["patterns"])
        self._save_state(ra, rb, {rel: v["hash"] for rel, v in final.items()
                                  if ".sync-conflict-" not in rel})
        return results

    def sync(self, a, b, mode="two-way", ignores=None, delete_mode="trash",
             dry_run=True, confirm_delete=False, force=False, conflict_resolve="newer", max_size=None):
        """默认 dry_run 只出计划不执行。"""
        p = self.plan(a, b, mode, ignores, delete_mode, conflict_resolve=conflict_resolve, max_size=max_size)
        if dry_run:
            return {"plan": p, "executed": False, "results": []}
        results = self.execute(p, confirm_delete=confirm_delete, force=force)
        return {"plan": p, "executed": True, "results": results}

    # ---------- 一致性校验 / 回收区恢复（v1.1） ----------
    def verify(self, a, b, ignores=None):
        """只读校验两边是否一致（学 rclone check）：不改任何文件。"""
        ra, rb = validate_roots(a, b)
        patterns = list(ignores or []) + load_ignore_file(ra) + load_ignore_file(rb)
        sa, sb = scan(ra, patterns), scan(rb, patterns)
        only_a = sorted(set(sa) - set(sb)); only_b = sorted(set(sb) - set(sa))
        differ = sorted(r for r in set(sa) & set(sb) if sa[r]["hash"] != sb[r]["hash"])
        return {"a": ra, "b": rb, "same": len(set(sa) & set(sb)) - len(differ),
                "only_a": only_a, "only_b": only_b, "differ": differ,
                "identical": not (only_a or only_b or differ)}

    def list_trash(self, root):
        """列回收区条目 [{stamp, rel, size}]，供恢复前预览。"""
        root = os.path.realpath(os.path.expanduser(root))
        trash = os.path.join(root, TRASH); out = []
        if os.path.isdir(trash):
            for stamp in sorted(os.listdir(trash)):
                base = os.path.join(trash, stamp)
                if not os.path.isdir(base): continue
                for dirpath, _dn, filenames in os.walk(base):
                    for fn in filenames:
                        full = os.path.join(dirpath, fn)
                        out.append({"stamp": stamp,
                                    "rel": os.path.relpath(full, base).replace(os.sep, "/"),
                                    "size": os.path.getsize(full)})
        return out

    def restore_trash(self, root, stamp, rel=None, overwrite=False):
        """从回收区恢复（学 Syncthing trash 版本保留的恢复面）。目标已存在默认拒绝，
        绝不静默覆盖；overwrite=True 时先把现文件移入回收区再恢复。"""
        root = os.path.realpath(os.path.expanduser(root))
        if os.path.dirname(root) == root:
            raise ValueError("拒绝在文件系统根目录操作回收区")
        entries = [e for e in self.list_trash(root)
                   if e["stamp"] == stamp and (rel is None or e["rel"] == rel)]
        if not entries:
            raise ValueError(f"回收区没有 stamp={stamp}" + (f" rel={rel}" if rel else ""))
        restored = []
        for e in entries:
            src = os.path.join(root, TRASH, stamp, *e["rel"].split("/"))
            dst = self._inside(root, e["rel"])
            if os.path.exists(dst):
                if not overwrite:
                    raise ValueError(f"目标已存在，拒绝静默覆盖：{e['rel']}（确认后 overwrite=True）")
                self._trash(root, e["rel"], _stamp() + "-pre-restore")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(src, dst); restored.append(e["rel"])
            self._log({"mode": "trash-restore", "action": "restore", "rel": e["rel"],
                       "reason": f"从回收区 {stamp} 恢复"})
        return restored

    def prune_trash(self, root, keep_days=30, dry_run=True, now=None):
        """回收区按天清理（学 Syncthing trash 版本保留天数）：默认只预览。
        只删 stamp 日期可解析且超过 keep_days 的批次；不可解析批次绝不动。"""
        if keep_days < 0: raise ValueError("keep_days 不能为负")
        root = os.path.realpath(os.path.expanduser(root))
        if os.path.dirname(root) == root: raise ValueError("拒绝在文件系统根目录操作回收区")
        trash = os.path.join(root, TRASH); now = time.time() if now is None else now
        batches=[]
        if os.path.isdir(trash):
            for stamp in sorted(os.listdir(trash)):
                base=os.path.join(trash,stamp)
                if not os.path.isdir(base): continue
                try: ts=datetime.strptime(stamp[:15], "%Y%m%d-%H%M%S").timestamp()
                except ValueError: continue
                age_days=(now-ts)/86400
                if age_days>keep_days:
                    n=sum(len(f) for _,_,f in os.walk(base))
                    batches.append({"stamp":stamp,"files":n,"age_days":round(age_days,1)})
                    if not dry_run:
                        shutil.rmtree(base)
                        self._log({"mode":"trash-prune","action":"prune","rel":stamp,"reason":f"回收区超 {keep_days} 天清理 {n} 文件"})
        return {"dry_run":dry_run,"keep_days":keep_days,"batches":batches,
                "files":sum(b["files"] for b in batches)}

    # ---------- 定时（基础版） ----------
    def _schedule_path(self):
        return os.path.join(self.data_dir, "schedule.json")

    def set_schedule(self, a, b, mode="two-way", interval_seconds=3600):
        ra, rb = validate_roots(a, b)
        if interval_seconds < 5:
            raise ValueError("间隔至少 5 秒")
        cfg = {"a": ra, "b": rb, "mode": mode, "interval_seconds": interval_seconds,
               "last_run": None, "next_run": time.time(), "enabled": True}
        with open(self._schedule_path(), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return cfg

    def get_schedule(self):
        if not os.path.exists(self._schedule_path()):
            return None
        with open(self._schedule_path(), encoding="utf-8") as f:
            return json.load(f)

    def run_due(self, now=None):
        cfg = self.get_schedule()
        if not cfg or not cfg.get("enabled"):
            return {"ran": False, "reason": "无定时配置或已停用"}
        now = time.time() if now is None else now
        if now < cfg["next_run"]:
            return {"ran": False, "reason": "未到时间", "next_run": cfg["next_run"]}
        r = self.sync(cfg["a"], cfg["b"], cfg["mode"], dry_run=False)
        cfg["last_run"] = now; cfg["next_run"] = now + cfg["interval_seconds"]
        with open(self._schedule_path(), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return {"ran": True, "actions": len(r["results"])}
