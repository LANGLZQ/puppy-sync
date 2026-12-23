"""tkinter GUI：选 A/B 目录、模式、忽略规则，先预览计划再确认执行，日志区。"""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from .core import SyncEngine, MODES, CONFLICT_STRATEGIES

ACCENT = "#2e7d5b"
MODE_CN = {"two-way": "双向 two-way", "mirror": "镜像 mirror（多余进回收区）", "update": "单向更新 update"}


def run_gui(engine=None, smoke=False):
    eng = engine or SyncEngine()
    root = tk.Tk(); root.title("小狗文件同步"); root.geometry("980x620")
    ttk.Label(root, text="小狗文件同步", font=("", 16, "bold"), foreground=ACCENT).pack(anchor="w", padx=10, pady=8)
    status = tk.StringVar(value="先选两个文件夹 → 预览计划 → 确认后执行（不会静默删文件）")
    ttk.Label(root, textvariable=status).pack(anchor="w", padx=10)
    vars_ = {}
    for label, key in [("文件夹 A", "a"), ("文件夹 B", "b")]:
        row = ttk.Frame(root); row.pack(fill="x", padx=10, pady=3)
        ttk.Label(row, text=label, width=10).pack(side="left")
        v = tk.StringVar(); vars_[key] = v
        ttk.Entry(row, textvariable=v).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="选择…",
                   command=lambda v=v: v.set(filedialog.askdirectory() or v.get())).pack(side="left", padx=4)
    row = ttk.Frame(root); row.pack(fill="x", padx=10, pady=3)
    ttk.Label(row, text="模式", width=10).pack(side="left")
    mode = tk.StringVar(value=MODE_CN["two-way"])
    ttk.Combobox(row, textvariable=mode, values=list(MODE_CN.values()), state="readonly", width=34).pack(side="left")
    ttk.Label(row, text="忽略 glob（逗号分隔）").pack(side="left", padx=8)
    ignores = tk.StringVar(value="*.tmp")
    ttk.Entry(row, textvariable=ignores, width=26).pack(side="left")
    row2 = ttk.Frame(root); row2.pack(fill="x", padx=10, pady=3)
    ttk.Label(row2, text="冲突策略", width=10).pack(side="left")
    conflict = tk.StringVar(value="newer")
    ttk.Combobox(row2, textvariable=conflict, values=list(CONFLICT_STRATEGIES), state="readonly", width=14).pack(side="left")
    ttk.Label(row2, text="newer较新/older较旧/larger较大/smaller较小/a/b指定侧；败者留冲突副本").pack(side="left", padx=8)
    plan_box = tk.Listbox(root, font=("", 11), height=14)
    plan_box.pack(fill="both", expand=True, padx=10, pady=6)
    log = tk.Text(root, height=8, wrap="word", font=("", 10)); log.pack(fill="x", padx=10, pady=4)
    state = {"plan": None}
    force_var = tk.BooleanVar(value=False)

    def mode_key():
        return [k for k, v in MODE_CN.items() if v == mode.get()][0]

    def preview():
        try:
            ig = [s.strip() for s in ignores.get().split(",") if s.strip()]
            plan = eng.plan(vars_["a"].get(), vars_["b"].get(), mode_key(), ig, conflict_resolve=conflict.get())
        except Exception as e:
            messagebox.showerror("预览失败", str(e)); return
        state["plan"] = plan
        plan_box.delete(0, "end")
        if not plan["actions"]:
            plan_box.insert("end", "（无差异，无需同步）")
        for x in plan["actions"]:
            plan_box.insert("end", f"{x['action']:12s} {x['rel']}   # {x['reason']}")
        warn = " ⚠大批量删除刹车已触发，确认后勾选放行。" if plan.get("delete_brake") else ""
        status.set(f"预览完成：{len(plan['actions'])} 个动作。确认无误后点「执行同步」。{warn}")

    def execute():
        if not state["plan"]:
            messagebox.showinfo("提示", "请先预览计划"); return
        if not messagebox.askyesno("确认执行", f"按预览计划执行 {len(state['plan']['actions'])} 个动作？\n"
                                              "镜像多余文件只进回收区，不真删。"):
            return
        try:
            results = eng.execute(state["plan"], force=force_var.get())
        except Exception as e:
            messagebox.showerror("执行失败", str(e)); return
        state["plan"] = None
        status.set(f"同步完成：执行 {len(results)} 个动作。")
        log.delete("1.0", "end")
        for e in eng.logs(30):
            log.insert("end", f"{e['ts'][11:]} {e['action']} {e['rel']} {e.get('reason','')}\n")
        preview()

    btns = ttk.Frame(root); btns.pack(fill="x", padx=10, pady=6)
    ttk.Button(btns, text="① 预览计划", command=preview).pack(side="left", padx=3)
    ttk.Button(btns, text="② 执行同步", command=execute).pack(side="left", padx=3)
    ttk.Checkbutton(btns, text="放行大批量删除刹车", variable=force_var).pack(side="left", padx=3)
    ttk.Button(btns, text="查看日志", command=lambda: (
        log.delete("1.0", "end"),
        [log.insert("end", f"{e['ts']} {e['action']} {e['rel']}\n") for e in eng.logs(50)])).pack(side="left", padx=3)
    if smoke:
        root.update_idletasks(); root.update(); root.destroy(); return 0
    root.mainloop()
    return 0
