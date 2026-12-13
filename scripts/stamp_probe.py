#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把 Uptime CI 最近一次探测完成时间写进 api-data.json 的 lastProbe。

为什么不在 build_page.py 里算：
  Uptime 只在该站点状态发生变化时才重写 history/<站点>.yml，
  所以历史文件里的 lastUpdated 实际是“状态最后变化时间”，而不是“最后探测时间”，
  拿它当页面的“最后更新”会在数据正常刷新时也误报过期。
  “最后探测时间”只有 Actions 的运行记录里才有，因此由工作流传入。

用法：python3 scripts/stamp_probe.py <gh-pages 目录> <ISO 时间>
"""

import json
import os
import sys


def main():
    if len(sys.argv) < 3:
        print("用法: stamp_probe.py <gh-pages 目录> <ISO 时间>")
        return 1
    out_dir, iso = sys.argv[1], sys.argv[2].strip()
    path = os.path.join(out_dir, "api-data.json")
    if not os.path.isfile(path):
        print("找不到 api-data.json，跳过")
        return 1
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["lastProbe"] = iso
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"lastProbe 已更新为 {iso}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
