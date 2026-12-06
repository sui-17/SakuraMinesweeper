#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""魔法少女皮肤切图脚本（MagicalGirl 专用扩展，复用 split_skin_sheet / split_neon_sheet 通用工具）。

用法: python tools/split_magicalgirl_sheet.py
  输入: SakuraMinesweeper/Skins/MagicalGirl/raw_sheet.png   (4x4 樱花星辉图集, 透明底)
       SakuraMinesweeper/Skins/MagicalGirl/raw_numbers.png (2x4 数字, 透明底)
  输出: 21 张 128x128 RGBA PNG（4 底图 + 9 图标 + 8 数字）

映射（行,列 从 0 起；第 3 行仅 (3,3)）：
  (0,0)tile_covered (0,1)tile_hover (0,2)tile_pressed (0,3)tile_empty
  (1,0)flag (1,1)question (1,2)mine (1,3)mine_exploded
  (2,0)mine_wrong (2,1)icon_clock (2,2)icon_mine_counter (2,3)icon_trophy
  (3,3)icon_restart

与通用脚本的差异（本素材特征驱动）：
  1) 面板网格：格间缝隙被 alpha 100~170 的辉光桥接，通用 alpha>100 定界失效。
     按 alpha 阈值扫描，取首个 5x5 网格（带隙 frac<=0.02、min_gap=5）。
  2) 第 0 行底图：按"金色方框"主体定界（R>200,G>120,B<180，行/列密度>=120px），
     tile_hover 的粉色外发光/四角星芒不参与定界 → 四格主体尺寸一致；
     tile_empty 为浅色面板，按 alpha>180 整面板定界。
  3) 图标/数字：全局 alpha>150 连通分量按质心归属格子，并集 bbox 裁切，
     排除邻格辉光/棘刺渗色（问号格左右两侧均会被渗）。
  4) 数字 4/6/8 内部封闭孔洞（渐变残留）整体置透明；icon_clock 顶部挂环孔洞按通用
     "封闭亮白"规则清理，表盘（金色/粉色）保留。
"""

import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

from split_neon_sheet import SIZE, fit_center, resize_rgba
import split_skin_sheet as G

MAPPING = {
    (0, 0): "tile_covered.png", (0, 1): "tile_hover.png",
    (0, 2): "tile_pressed.png", (0, 3): "tile_empty.png",
    (1, 0): "flag.png", (1, 1): "question.png", (1, 2): "mine.png", (1, 3): "mine_exploded.png",
    (2, 0): "mine_wrong.png", (2, 1): "icon_clock.png",
    (2, 2): "icon_mine_counter.png", (2, 3): "icon_trophy.png",
    (3, 3): "icon_restart.png",
}
NUM_MAPPING = G.NUM_MAPPING

TILE_PAD = 3        # 底图：主体外接矩形 + 四周内边距
ICON_MARGIN = 0.09  # 图标/数字：等比缩放四周内边距（8%~10%）
GLOW_PAD = 12       # 图标分量 bbox 外扩（容纳 alpha 60~150 软辉光）
GOLD_DENSITY = 120  # 金色方框行/列密度阈值（排除角部星芒）
GRID_CUTS = [180, 200, 220, 240, 255]  # 网格检测阈值扫描顺序


# ---------------- 网格检测（辉光桥接容差） ----------------

def detect_grid_bands(arr, cut=220, frac_thr=0.02, min_gap=5):
    """带隙定界：alpha>cut 的内容剖面，frac<=frac_thr 且宽>=min_gap 的间隙取中点。"""
    al = arr[..., 3]
    content = al > cut

    def build(frac):
        idx = np.where(frac > 0.001)[0]
        if len(idx) == 0:
            raise SystemExit("内容剖面无有效带，无法定界")
        first, last = idx[0], idx[-1]
        low = frac <= frac_thr
        gaps = []
        s = None
        for i in range(len(low)):
            if low[i]:
                if s is None:
                    s = i
            elif s is not None:
                if i - s >= min_gap and s > first and i - 1 < last:
                    gaps.append((s + i - 1) // 2)
                s = None
        return [first // 2] + gaps + [(last + len(frac) - 1) // 2]

    return build(content.mean(axis=0)), build(content.mean(axis=1))


def find_grid(arr):
    """从高到低扫描阈值，返回首个 5 竖 + 5 横边界。"""
    for cut in GRID_CUTS:
        try:
            vx, hy = detect_grid_bands(arr, cut=cut)
        except SystemExit:
            continue
        if len(vx) == 5 and len(hy) == 5:
            print(f"  网格阈值 alpha>{cut}：竖 {vx} 横 {hy}")
            return vx, hy
    raise SystemExit("raw_sheet 无法定出 5x5 网格")


# ---------------- 金色方框定界（底图） ----------------

def gold_ring_bbox(cell, density=GOLD_DENSITY):
    """金色方框主体外接矩形：行/列上金色像素数 >= density 的连续带。"""
    rgb = cell[..., :3].astype(np.int32)
    al = cell[..., 3]
    gold = (rgb[..., 0] > 200) & (rgb[..., 1] > 120) & (rgb[..., 2] < 180) & (al > 150)
    rowsum = gold.sum(axis=1)
    colsum = gold.sum(axis=0)
    ys = np.where(rowsum >= density)[0]
    xs = np.where(colsum >= density)[0]
    if len(ys) == 0 or len(xs) == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


def tile_bbox(cell, name):
    """底图定界：covered/hover/pressed 用金色方框（排除 hover 外发光/星芒）；
    empty 是浅色面板，用 alpha>180 整面板。"""
    if name == "tile_empty.png":
        bb = G.cell_bbox(cell, G.TILE_CUT)
        return bb if bb is not None else None
    bb = gold_ring_bbox(cell)
    if bb is None:
        bb = G.cell_bbox(cell, G.TILE_CUT)
    return bb


# ---------------- 图标：全局连通分量归属 ----------------

def component_union_bbox(arr, rect, cut=150):
    """alpha>cut 的全局连通分量中，质心落在 rect 内的分量并集 bbox。"""
    al = arr[..., 3] > cut
    lab, n = ndimage.label(al, structure=np.ones((3, 3)))
    if n == 0:
        return None
    x0, y0, x1, y1 = rect
    bboxes = np.zeros((n, 4), dtype=np.int64)
    for i in range(1, n + 1):
        ys, xs = np.where(lab == i)
        if len(ys) == 0:
            continue
        bboxes[i - 1] = (xs.min(), ys.min(), xs.max(), ys.max())
    cx = (bboxes[:, 0] + bboxes[:, 2]) / 2
    cy = (bboxes[:, 1] + bboxes[:, 3]) / 2
    inside = (cx >= x0) & (cx <= x1) & (cy >= y0) & (cy <= y1)
    if not inside.any():
        return None
    bb = bboxes[inside]
    return (int(bb[:, 0].min()), int(bb[:, 1].min()), int(bb[:, 2].max()), int(bb[:, 3].max()))


# ---------------- 空洞清理 ----------------

def clear_enclosed_all(cell, solid=200):
    """把 solid 阈值围成、不与边框连通的区域整体置透明（数字 4/6/8 孔洞）。"""
    al = cell[..., 3]
    solid_m = al > solid
    h, w = cell.shape[:2]
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & ~solid_m
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = ~solid_m & ~visited & grow
    cell[~solid_m & ~visited, 3] = 0


def prepare_digits(cell):
    """数字格：羽化 → 封闭孔洞整体清空 → 再次羽化（软化孔洞边缘）。"""
    G.feather_edges(cell, cell[..., 3] < 8)
    clear_enclosed_all(cell)
    G.feather_edges(cell, cell[..., 3] < 8)


def prepare_icons(cell):
    """图标格：沿用通用处理（羽化 + 封闭亮白残留清理，保护表盘等实心装饰）。"""
    G.prepare_cell(cell, "transparent", "icons")


def slice_prepared(cell, cut=60, margin=ICON_MARGIN):
    """从预处理后的单元格数组裁切缩放（通用 slice_cell_content 从原图裁切，
    羽化/清洞效果不落盘；这里直接取处理结果）。"""
    bbox = G.cell_bbox(cell, cut)
    if bbox is None:
        raise SystemExit("单元格无内容（空洞）")
    x0, y0, x1, y1 = bbox
    return fit_center(Image.fromarray(cell[y0:y1 + 1, x0:x1 + 1].astype(np.uint8)), margin=margin)


# ---------------- 主流程 ----------------

def main():
    out_dir = "SakuraMinesweeper/Skins/MagicalGirl/"
    img = Image.open(out_dir + "raw_sheet.png").convert("RGBA")
    arr = np.asarray(img).astype(np.int32)
    print("[MagicalGirl] raw_sheet:", img.size)
    vx, hy = find_grid(arr)

    # ---- 第 0 行：底图（金色方框定界） ----
    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        if r != 0:
            continue
        cell = arr[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        G.prepare_cell(cell, "transparent", "icons")
        bb = tile_bbox(cell, name)
        if bb is None:
            raise SystemExit(f"({r},{c}) {name} 定界为空")
        x0, y0, x1, y1 = bb
        ch, cw = hy[r + 1] - hy[r], vx[c + 1] - vx[c]
        x0, x1 = max(0, x0 - TILE_PAD), min(cw - 1, x1 + TILE_PAD)
        y0, y1 = max(0, y0 - TILE_PAD), min(ch - 1, y1 + TILE_PAD)
        crop = Image.fromarray(cell[y0:y1 + 1, x0:x1 + 1].astype(np.uint8))
        out = G.square_fit_tile(crop)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name} (主体 {x1-x0+1}x{y1-y0+1})")

    # ---- 第 1~3 行：图标（连通分量归属） ----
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
        prepare_icons(cell)
        out = slice_prepared(cell)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name} (分量 {bb[2]-bb[0]+1}x{bb[3]-bb[1]+1})")

    # ---- 数字：2x4（封闭孔洞整体清空） ----
    img_n = Image.open(out_dir + "raw_numbers.png").convert("RGBA")
    arr_n = np.asarray(img_n).astype(np.int32)
    print("[MagicalGirl] raw_numbers:", img_n.size)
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

def enclosed_mask(cell, solid=200):
    al = cell[..., 3]
    solid_m = al > solid
    h, w = cell.shape[:2]
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & ~solid_m
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = ~solid_m & ~visited & grow
    return ~solid_m & ~visited


def verify_outputs(out_dir):
    """逐张自检：尺寸/四角/占比/白框 + MagicalGirl 特检（孔洞清空、翅膀保留、底图对齐）。"""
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

    # 数字：内部封闭区域只允许缩放抗锯齿边缘（alpha<=160），不得有实体残留
    for i in range(1, 9):
        a = rgb_all[f"num_{i}.png"]
        enc = enclosed_mask(a)
        solid = enc & (a[..., 3] > 160)
        if solid.sum() > 40:
            ok = False
            print(f"  FAIL num_{i}.png: 内部封闭实体残留 {solid.sum()}px（孔洞未清空）")

    # icon_clock：顶部挂环孔洞清空——封闭亮白残留必须极少（表盘为金色/粉色，允许保留）
    a = rgb_all["icon_clock.png"]
    enc = enclosed_mask(a)
    white_enc = enc & (a[..., :3].min(axis=2) > 245)
    if white_enc.sum() > 150:
        ok = False
        print(f"  FAIL icon_clock.png: 挂环封闭亮白残留 {white_enc.sum()}px")

    # 白色翅膀保留（主体内存在亮白像素）
    winged = [f"num_{i}.png" for i in range(1, 9)] + ["flag.png", "question.png",
             "mine.png", "icon_clock.png", "icon_trophy.png", "icon_restart.png"]
    for name in winged:
        a = rgb_all[name]
        white = (a[..., 3] > 150) & (a[..., :3].min(axis=2) > 220)
        if white.sum() < 40:
            ok = False
            print(f"  FAIL {name}: 亮白像素不足（翅膀疑似被抠穿） {white.sum()}px")

    # 底图主体一致性：四格 solid 主体 bbox 几乎一致（hover 不得小于 covered）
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
