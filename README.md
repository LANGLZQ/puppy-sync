# 小狗文件同步 puppy-sync v1.1.0

本地两个文件夹之间的真文件同步。无广告、无会员、无弹窗，纯标准库 + tkinter。
同步状态与日志默认存 `~/.puppy-sync`（`--data-dir` 可改），不污染被同步的文件夹。

## 三种模式
- **two-way 双向**：两边新文件互拷；一边改了同步到另一边；一边删了（另一边没改）删除传播到另一边（移入回收区）；
  两边都改了同一文件且内容不同 → **冲突**：较新版本成为正式文件，较旧版本保留为
  `<文件名>.sync-conflict-<时间戳>` 副本，两边各留一份，绝不静默丢数据。
- **mirror 镜像**：以 A 为准同步到 B；B 多余文件默认**移入 `B/.puppy-sync-trash/<时间戳>/`** 回收而非真删；
  真删必须显式 `--delete-mode delete --confirm-delete`。
- **update 单向更新**：A→B 新增/更新，B 多余文件不动。

## 安全设计
- **默认预览**：CLI 不加 `--yes` 只出计划清单不执行；GUI 先预览再确认执行。
- 哈希比对（sha256）为准，内容相同仅时间不同不重复拷贝。
- 拒绝：两边同一目录、互为嵌套、同步文件系统根目录；执行时校验目标路径必须在目标根内（防路径穿越）。
- 符号链接跳过不跟随；忽略规则：glob 列表 + 文件夹内 `.puppyignore` 文件（每行一个 glob，`#` 注释）。
- 每次同步动作写入日志可查；定时配置 + `run-due`/`loop` 基础版。
- 改名识别（哈希相同免拷贝）、冲突策略可选（newer/older/larger/smaller/a/b，败者留副本）、`--max-size` 跳过大文件、回收区按天清理（默认预览）。

## 用法
```bash
python puppy_sync.py                                   # GUI
python puppy_sync.py --cli demo                        # 临时目录真同步演示
python puppy_sync.py --cli sync D:/资料 E:/备份 --mode two-way          # 只预览
python puppy_sync.py --cli sync D:/资料 E:/备份 --mode two-way --yes    # 执行
python puppy_sync.py --cli sync A B --mode mirror --yes --ignore "*.tmp" --ignore "缓存/*"
python puppy_sync.py --cli schedule set A B --mode two-way --interval 3600
python puppy_sync.py --cli schedule run-due
python puppy_sync.py --cli logs
python puppy_sync.py --cli check D:/资料 E:/备份        # 只读校验是否一致
python puppy_sync.py --cli trash-list E:/备份           # 列回收区
python puppy_sync.py --cli trash-restore E:/备份 20261223-120000          # 只预览
python puppy_sync.py --cli trash-restore E:/备份 20261223-120000 --yes    # 确认恢复
# 大批量删除刹车：删除类 ≥10 且 >50% 时需预览确认后加 --force-large-delete
python puppy_sync.py --cli sync A B --conflict-resolve larger --max-size 10MB --yes  # 冲突按较大者赢+跳过大文件
python puppy_sync.py --cli trash-prune E:/备份 --keep-days 30          # 只预览将清理的回收批次
python puppy_sync.py --cli trash-prune E:/备份 --keep-days 30 --yes    # 确认清理
```
打包 `python build.py`；测试 `python -m unittest discover -s tests -v`。

## 诚实短板
没有 P2P 设备发现/加密传输、没有云后端、没有块级增量（整文件拷贝）；空目录已同步，权限/属主不同步（见 RESEARCH.md）。
