# 更新日志

## 2026-12-23 晚轮优化（不升版本号，仍 v1.1.0）
- 冲突策略可选：--conflict-resolve newer/older/larger/smaller/a/b（学 rclone bisync/Unison），败者仍留冲突副本；GUI 加下拉
- 改名/移动识别：哈希相同且旧路径消失时另一侧直接改名免拷贝（学 FreeFileSync/Syncthing；two-way 需上次状态佐证）
- 选择性同步：--max-size 10MB/512K 跳过大文件，预览汇总明说跳过数（学 Resilio/rclone）
- 回收区按天清理：trash-prune --keep-days 30 默认只预览、--yes 才删，不可解析批次不动（学 Syncthing 版本保留）
- 测试 19→23 全过；CLI demo/新命令真跑、GUI Xvfb 冒烟通过

## v1.1.0 - 2026-12-23
- 大批量删除刹车（学 rclone bisync --max-delete / FreeFileSync 删除警告）：删除类动作
  ≥10 且占较多一侧文件 >50% 时拒绝执行，预览确认后 --force-large-delete 放行（GUI 有勾选）
- 空目录同步（学 rclone --create-empty-src-dirs）：空目录两边补齐；mirror 独有空目录预览后移除
- check 只读一致性校验（学 rclone check）：相同/仅A/仅B/内容不同，不改任何文件
- 回收区恢复：trash-list 列条目、trash-restore 默认只预览、--yes 才恢复、
  目标已存在拒绝静默覆盖（--overwrite 先把现文件进回收区）
- 预览加汇总计数（拷贝/删除类/冲突/建目录）

## v1.0.0
- 首个正式版：本地两文件夹同步：双向/镜像/单向更新、预览、冲突副本、忽略规则（无广告）。
- 纯标准库 + tkinter GUI，中文界面，本地优先，无广告无会员无弹窗。
- CLI 演示（demo）、单元测试、PyInstaller 打包与 GitHub Actions 三平台构建。
