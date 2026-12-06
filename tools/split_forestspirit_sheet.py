#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""雨林叶灵皮肤切图脚本（ForestSpirit 专用扩展，复用 split_magicalgirl_sheet 通用机制）。

用法: python tools/split_forestspirit_sheet.py
  输入: SakuraMinesweeper/Skins/ForestSpirit/raw_sheet.png   (4x4 图标与格子底图, 透明底)
       SakuraMinesweeper/Skins/ForestSpirit/raw_numbers.png (2x4 彩色数字, 透明底)
  输出: 21 张 128x128 RGBA PNG（4 底图 + 9 图标 + 8 数字）

映射（行,列 从 0 起；第 3 行仅 (3,3)）：
  (0,0)tile_covered (0,1)tile_hover (0,2)tile_pressed (0,3)tile_empty
  (1,0)flag (1,1)question (1,2)mine (1,3)mine_exploded
  (2,0)mine_wrong (2,1)icon_clock (2,2)icon_mine_counter (2,3)icon_trophy
  (3,3)icon_restart

与通用脚本的差异（本素材特征驱动）：
  1) 第 0 行底图：四格均以 tile_covered 的主体窗口（alpha>180 bbox）为基准，
     各自居中裁同尺寸窗口 → 输出主体完全一致；tile_hover 的浅绿外发光
     不参与定界，悬停不会忽大忽小。
  2) icon_clock：顶部挂环内部为金色渐变填充（被环圈封闭），整体清空成透孔；
     表盘本体为 alpha>200 实心，不受影响。其余图标仅清封闭亮白残留。
  3) 数字 4/6/8 内部封闭深色渐变孔洞整体置透明（1/2/3/5/7 无封闭区）。
  4) 图标/数字均从预处理后的单元格裁切（羽化/清洞效果落盘），
     全局连通分量归属排除邻格渗色；LANCZOS 等比居中，9% 内边距。
"""

import os
import sys

import numpy as np
from PIL import Image

from split_magicalgirl_sheet import (
    MAPPING, NUM_MAPPING, TILE_PAD, ICON_MARGIN, GLOW_PAD,
    find_grid, component_union_bbox, clear_enclosed_all,
    prepare_digits, prepare_icons, slice_prepared, enclosed_mask,
)
import split_skin_sheet as G

# 底图统一裁切：以 tile_covered 的 alpha>180 主体窗口为基准尺寸
TILE_CUT = 180


def tile_window(cell, target_w, target_h):
    """在单元格内取以主体 bbox 中心为中心、target 尺寸的窗口。"""
    bb = G.cell_bbox(cell, TILE_CUT)
    if bb is None:
        return None
    cx = (bb[0] + bb[2]) // 2
    cy = (bb[1] + bb[3]) // 2
    x0, x1 = cx - target_w // 2, cx + (target_w - target_w // 2)
    y0, y1 = cy - target_h // 2, cy + (target_h - target_h // 2)
    h, w = cell.shape[:2]
    x0, x1 = max(0, x0), min(w, x1)
    y0, y1 = max(0, y0), min(h, y1)
    return (x0, y0, x1, y1)


def main():
    out_dir = "SakuraMinesweeper/Skins/ForestSpirit/"
    img = Image.open(out_dir + "raw_sheet.png").convert("RGBA")
    arr = np.asarray(img).astype(np.int32)
    print("[ForestSpirit] raw_sheet:", img.size)
    vx, hy = find_grid(arr)

    # ---- 第 0 行：底图（统一窗口对齐） ----
    tile_cells = {}
    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        if r != 0:
            continue
        cell = arr[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        G.prepare_cell(cell, "transparent", "icons")
        tile_cells[name] = cell
    # 基准窗口：tile_covered 的 alpha>180 主体尺寸
    ref = G.cell_bbox(tile_cells["tile_covered.png"], TILE_CUT)
    if ref is None:
        raise SystemExit("tile_covered 主体为空")
    tw, th = ref[2] - ref[0] + 1, ref[3] - ref[1] + 1
    print(f"  底图基准主体窗口: {tw}x{th}")

    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        if r != 0:
            continue
        cell = tile_cells[name]
        win = tile_window(cell, tw, th)
        if win is None:
            raise SystemExit(f"{name} 定界为空")
        x0, y0, x1, y1 = win
        crop = Image.fromarray(cell[y0:y1, x0:x1].astype(np.uint8))
        out = G.square_fit_tile(crop)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name} (窗口 {x1-x0}x{y1-y0})")

    # ---- 第 1~3 行：图标（连通分量归属；icon_clock 清挂环孔洞） ----
    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        if r == 0:
            continue
        bb = component_union_bbox(arr, (vx[c], hy[r], vx[c + 1], hy[r + 1]))
        if bb is None:
            raise SystemExit(f"({r},{c}) {name} 无归属分量")
        x0, y0, x1, y1 = bb
        x0, y0 = max(0, x0 - GLOW_PAD), max(0, y0 - GLOW_PAD)
        x1, y1 = min(arr.shape[1] - 1, x1 + GLOW_PAD), min(arr.shape[0] - 1, y1 + GLOW_PAD)
        img_cell = img.crop((x0, y0, x1 + 1, y1 + 1))
        cell = np.asarray(img_cell).astype(np.int32).copy()
        if name == "icon_clock.png":
            # 挂环内部金色填充整体清空（表盘 alpha>200 实心，不受影响）
            G.feather_edges(cell, cell[..., 3] < 8)
            clear_enclosed_all(cell)
            G.feather_edges(cell, cell[..., 3] < 8)
        else:
            prepare_icons(cell)
        out = slice_prepared(cell)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name} (分量 {bb[2]-bb[0]+1}x{bb[3]-bb[1]+1})")

    # ---- 数字：2x4（封闭孔洞整体清空） ----
    img_n = Image.open(out_dir + "raw_numbers.png").convert("RGBA")
    arr_n = np.asarray(img_n).astype(np.int32)
    print("[ForestSpirit] raw_numbers:", img_n.size)
    vx, hy = G.detect_content_grid(arr_n, "transparent", alpha_cut=100, min_gap=14)
    if len(vx) != 5 or len(hy) != 3:
        raise SystemExit(f"raw_numbers 网格应为 4x2，实测 {len(vx)-1}x{len(hy)-1}")
    for r, c, name in NUM_MAPPING:
        cell = arr_n[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        prepare_digits(cell)
        out = slice_prepared(cell)
        out.save(out_dir + name)
        print(f"  num ({r},{c}) -> {name}")

    verify_outputs(out_dir)


# ---------------- 自检 ----------------

def verify_outputs(out_dir):
    """逐张自检：尺寸/四角/占比 + ForestSpirit 特检（数字/挂环孔洞、底图一致）。"""
    ok = True
    rgb_all = {}
    for name in sorted(os.listdir(out_dir)):
        if not name.endswith(".png") or name.startswith("raw_"):
            continue
        im = Image.open(os.path.join(out_dir, name))
        a = np.asarray(im)
        rgb_all[name] = a
        if im.size != (128, 128) or im.mode != "RGBA":
            ok = False
            print(f"  FAIL {name}: 尺寸/模式 {im.size} {im.mode}")
            continue
        corners = [a[y, x, 3] for y, x in [(0, 0), (0, 127), (127, 0), (127, 127)]]
        if any(corners):
            ok = False
            print(f"  FAIL {name}: 四角不透明 {corners}")
        frac = (a[..., 3] > 10).mean()
        if not (0.15 <= frac <= 0.98):
            ok = False
            print(f"  FAIL {name}: 主体占比异常 {frac:.2f}")

    # 数字：内部封闭区只允许缩放抗锯齿边缘，不得有实体残留（4/6/8 孔洞清空）
    for i in range(1, 9):
        a = rgb_all[f"num_{i}.png"]
        enc = enclosed_mask(a)
        solid = enc & (a[..., 3] > 160)
        if solid.sum() > 40:
            ok = False
            print(f"  FAIL num_{i}.png: 内部封闭实体残留 {solid.sum()}px")

    # icon_clock：挂环孔洞清空——封闭实体残留必须极少（表盘为实心，不产生封闭区）
    a = rgb_all["icon_clock.png"]
    enc = enclosed_mask(a)
    solid = enc & (a[..., 3] > 160)
    if solid.sum() > 40:
        ok = False
        print(f"  FAIL icon_clock.png: 内部封闭实体残留 {solid.sum()}px")

    # 底图主体一致性：统一窗口裁切后四格输出主体应完全一致
    bodies = {}
    for t in ["tile_covered.png", "tile_hover.png", "tile_pressed.png", "tile_empty.png"]:
        a = rgb_all[t]
        vis = a[..., 3] > 180
        ys, xs = np.where(vis)
        bodies[t] = (xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
    ws = [b[0] for b in bodies.values()]
    hs = [b[1] for b in bodies.values()]
    if max(ws) - min(ws) > 4 or max(hs) - min(hs) > 8:
        ok = False
        print(f"  FAIL 底图主体不一致: {bodies}")
    if abs(bodies["tile_hover.png"][0] - bodies["tile_covered.png"][0]) > 2 or \
       abs(bodies["tile_hover.png"][1] - bodies["tile_covered.png"][1]) > 2:
        ok = False
        print(f"  FAIL hover 主体与 covered 不一致: {bodies['tile_hover.png']} vs {bodies['tile_covered.png']}")
    print("  底图主体 bbox:", bodies)
    print("自检:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    main()
