#!/usr/bin/env python3
"""小狗文件同步 入口：无参数开 GUI，--cli 转 CLI（也可直接跟子命令）。"""
import sys
from synccore.cli import main
if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--cli":
        args = args[1:]
    raise SystemExit(main(args))
