# 调研记录 RESEARCH

## 搜了谁、抽什么
| 对象 | 抽取的优点 |
|---|---|
| Syncthing | 双向/只发送/只接收模式、`.stignore` 忽略文件、冲突保留 `.sync-conflict` 副本、版本保留（trash/simple/staggered）、块哈希比对 |
| FreeFileSync | 可视化对比、Mirror/Update/Two-way 三模式、预览后执行 |
| rclone | dry-run 预览、过滤规则、云后端（学预览与过滤，不做云） |
| rsync | 增量同步、`--delete` 危险需预览、过滤规则 |

## 落地了什么
- 本地两文件夹三模式：two-way / mirror / update（仿 FreeFileSync 三模式）。
- 默认预览 dry-run，确认后才执行（仿 rclone dry-run + FreeFileSync 预览）。
- 冲突保留 `.sync-conflict-<时间戳>` 副本两边各一份（仿 Syncthing），靠保存的上次同步哈希判断"两边都改"。
- 忽略规则：glob 列表 + `.puppyignore`（仿 `.stignore`）。
- 镜像多余文件默认移入 `.puppy-sync-trash` 回收（仿 Syncthing trash 版本保留），真删需显式双确认。
- sha256 哈希比对、同步日志、定时 run-due/loop 基础版、防穿越/防嵌套/防同目录。

## 没做什么及理由
- P2P 设备发现与加密传输（Syncthing 核心）：需要网络协议与密钥体系，v1 只做本地两文件夹。
- 云后端（rclone）：涉及各云厂商账号与 API，本地优先不做。
- 块级增量（Syncthing/rsync）：v1 整文件拷贝，大文件改一点也要整拷，诚实标注。
- 空目录同步、权限/属主同步：v1 只管文件内容。

## 2026-12-23 中午轮复查（v1.1.0）
逐家列名（网络横评/文档 + GitHub）：
- Syncthing（2.1/2.2 动态）：版本保留 trash/simple/staggered、.stignore、冲突副本。
  学：回收区不只进不出——本轮加 trash-list/trash-restore（预览确认、拒静默覆盖）。
- FreeFileSync（14.x 横评）：预览对比、删除处理=回收站/版本保留、删除过半警告。
  学：大批量删除刹车 + 预览汇总。
- rclone bisync（GitHub 文档）：--max-delete 安全检查、--check-access 防未挂载、
  --create-empty-src-dirs 空目录、--backup-dir、check 校验。学：删除刹车（≥10 且 >50%
  需 force 放行）、空目录同步、check 只读一致性校验。
- rsync（3.5 横评）：--dry-run itemize、--backup-dir dated。学：预览汇总计数。
- Unison / GoodSync / Resilio / Syncovery / SyncBack / FolderSync / luckyBackup
  （ArrowLoop 对比表）：删除刹车、空侧拒绝、删除进回收站为共识。
  学：刹车默认开；空侧完全拒绝未做（小目录正常删除场景多，用比例刹车替代）。
落地：大批量删除刹车、空目录同步（mirror 独有空目录预览后移除）、check 校验、
回收区列出/恢复。没做：P2P/云后端/块级增量/权限同步（理由同前）。

## 2026-12-23 晚轮（助手三，不升版）
广搜（网络横评+GitHub，逐家列名）：Syncthing（冲突副本/版本保留天数/改名检测）、
FreeFileSync（预览/改名移动检测/版本历史）、rclone bisync（GitHub 文档：
--conflict-resolve newer/older/larger/smaller/path1/path2、--max-size/过滤、
--max-delete 刹车）、Resilio Sync（选择性同步/版本历史）、微力同步（中文易用，
不学会员）、Unison（prefer 策略/交互确认）、GoodSync/SyncBack/Syncovery/
FolderSync/luckyBackup/ArrowLoop（GitHub，先计划后执行/删除刹车）、
ChronoSync/Seafile/Copyparty/Robocopy/Dropbox（横评对照）。
抽优点落地：①冲突策略可选 newer/older/larger/smaller/a/b（学 rclone/Unison，
败者仍留冲突副本）；②改名/移动识别（学 FreeFileSync/Syncthing，哈希相同
另一侧直接改名免拷贝，two-way 需上次状态佐证防巧合）；③--max-size 跳过大
文件选择性同步（学 Resilio/rclone，预览汇总明说跳过数）；④trash-prune 按天
清理回收区（学 Syncthing 版本保留天数，默认预览、不可解析批次不动）。
没做：P2P/云后端/块级增量/带宽限速/实时监听（理由同前，本地两文件夹定位）。
