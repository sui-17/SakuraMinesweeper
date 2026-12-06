#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用内容定位切图脚本（透明底 / 不透明白底均支持）：RoyalGold、Genshin 共用。

用法: python tools/split_skin_sheet.py <skin_name>
  输入: SakuraMinesweeper/Skins/<skin_name>/raw_sheet.png (4x4 面板+图标)
       SakuraMinesweeper/Skins/<skin_name>/raw_numbers.png (2x4 数字)
  输出: 21 张 128x128 RGBA PNG（4 底图 + 9 图标 + 8 数字）

映射（行,列 从 0 起；第 3 行仅 (3,3)；皮肤特例见 SKIN_SPECIALS）：
  (0,0)tile_covered (0,1)tile_hover (0,2)tile_pressed (0,3)tile_empty
  (1,0)flag (1,1)question (1,2)mine (1,3)mine_exploded
  (2,0)mine_wrong (2,1)icon_clock (2,2)icon_mine_counter (2,3)icon_trophy
  (3,3)icon_restart

处理：
  1) 背景模式自动检测：四角 alpha≈0 → 透明底（保留原生 alpha，仅清理白边并羽化）；
     否则为不透明白底 → 四边 BFS 泛洪（容差 22）剥离，剥离出的前景边缘做
     1~2px 羽化（半透明 Alpha 渐变），保证金色花纹/花刺/数字边缘无毛刺无白边。
  2) 内部封闭亮区/残渍（数字 6/8 内圈、怀表链条环等）置透明。
  3) 第 0 行底图：solid 主体 bbox（alpha>180）+ 3px 内边距，透明补方后等比缩放，
     四格主体尺寸完全一致（hover 发光不参与定界，鼠标悬停格子不会忽大忽小）。
  4) 图标/数字：bbox + 9% 内边距等比缩放居中。
  5) 皮肤特例（RoyalGold）：(2,2) 大炮弃用，icon_mine_counter 由 mine.png
     等比缩小 68% 居中派生，更符合"剩余地雷数"直觉。
  6) 输出前逐张自检（尺寸/模式/四角透明/主体占比/白框残留/底图主体一致性）。
"""

import os
import sys

import numpy as np
from PIL import Image

from split_neon_sheet import MAPPING, SIZE, fit_center, resize_rgba

NUM_MAPPING = [
    (0, 0, "num_1.png"), (0, 1, "num_2.png"), (0, 2, "num_3.png"), (0, 3, "num_4.png"),
    (1, 0, "num_5.png"), (1, 1, "num_6.png"), (1, 2, "num_7.png"), (1, 3, "num_8.png"),
]

TILE_PAD = 3        # 底图：solid 主体外接矩形 + 四周内边距（2~4px）
ICON_MARGIN = 0.09  # 图标/数字：等比缩放四周内边距（8%~10%）
TILE_CUT = 180      # 底图主体阈值：排除发光/羽化边，只按实体定界

# 皮肤特例：单元格不切原图、改用派生图。value 解释：
#   "mine_derived" → 由同皮肤 mine.png 等比缩小 68% 居中派生
SKIN_SPECIALS = {
    "RoyalGold": {(2, 2): "mine_derived"},
}


# ---------------- 背景模式与内容掩码 ----------------

def bg_mode(arr):
    """透明底（四角 alpha≈0）→ 'transparent'；否则按不透明白底处理。"""
    h, w = arr.shape[:2]
    corners = [arr[0, 0, 3], arr[0, w - 1, 3], arr[h - 1, 0, 3], arr[h - 1, w - 1, 3]]
    return "transparent" if max(corners) < 30 else "opaque_white"


def content_mask(arr, mode, alpha_cut=100):
    """内容掩码：透明底按 alpha；白底按 alpha + 与白色色差（泛洪用种子同口径）。"""
    al = arr[..., 3] > alpha_cut
    if mode == "transparent":
        return al
    rgb = arr[..., :3].astype(np.int32)
    return al & (np.abs(rgb - 255).max(axis=2) > 35)


def detect_content_grid(arr, mode, alpha_cut=100, eps=0.003, min_gap=10):
    """内容密度间隙定界 → (竖边界, 横边界)，各含外沿。"""
    content = content_mask(arr, mode, alpha_cut)

    def build(frac):
        idx = np.where(frac > eps)[0]
        if len(idx) == 0:
            raise SystemExit("内容剖面无有效带，无法定界")
        first, last = idx[0], idx[-1]
        g = []
        below = frac <= eps
        s = None
        for i in range(len(below)):
            if below[i]:
                if s is None:
                    s = i
            elif s is not None:
                if i - s >= min_gap and s > first and i - 1 < last:
                    g.append((s + i - 1) // 2)
                s = None
        return [first // 2] + g + [(last + len(frac) - 1) // 2]

    return build(content.mean(axis=0)), build(content.mean(axis=1))


# ---------------- 去背景 / 羽化 / 空洞清理 ----------------

def flood_bg_opaque(cell, tol=22):
    """不透明白底：从四条边缘 BFS 泛洪与白色近似的像素 → True=背景。
    只吃白底/白边，绝不穿透金色、黑金等实心内容。"""
    rgb = cell[..., :3].astype(np.int32)
    h, w = cell.shape[:2]
    alike = np.abs(rgb - 255).max(axis=2) <= tol
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & alike
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = alike & ~visited & grow
    return visited


def feather_edges(cell, bg_mask, nearwhite=230, hard=1.0):
    """前景边缘 1~2px 羽化：与背景相邻 1px 的像素 alpha ×0.6、2px ×0.8；
    发白边缘（min RGB>nearwhite 的半透明残留）额外 ×0.45，杜绝白边。"""
    al = cell[..., 3].astype(np.float32)
    rgb = cell[..., :3].astype(np.int32)
    h, w = al.shape
    bg = bg_mask | (al < 8)

    def dilate(m):
        p = np.pad(m, 1)
        return p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]

    edge1 = ~bg & dilate(bg)
    edge2 = ~bg & ~edge1 & dilate(dilate(bg))
    factor = np.ones_like(al)
    factor[edge1] *= 0.6
    factor[edge2] *= 0.8
    whitish = rgb.min(axis=2) > nearwhite
    factor[edge1 & whitish] *= 0.45
    factor[edge2 & whitish] *= 0.7
    if hard:
        # 与背景贴邻且仍不透明（alpha>200）的实心像素：整圈半透明化，避免硬边
        hard_edge = edge1 & (al > 200) & ~whitish
        factor[hard_edge] *= 0.8
    cell[..., 3] = np.minimum(255, al * factor).astype(np.uint8)


def clear_enclosed(cell, kind, mode, solid=200, bright=200, sat=40):
    """solid 阈值围成、不与边框连通的区域置透明。
    kind='digits'：清 alpha<40 残渍 + 亮白洞（数字 6/8 内圈必清）；
    kind='icons'：只清亮白低饱和洞（保护怀表盘面、圣杯内壁等实心装饰）。"""
    al = cell[..., 3]
    rgb = cell[..., :3].astype(np.int32)
    solid_m = al > solid
    h, w = al.shape
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & ~solid_m
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = ~solid_m & ~visited & grow
    enclosed = ~solid_m & ~visited
    if kind == "digits":
        clear = (al < 40) | ((rgb.min(axis=2) > bright) & (rgb.max(axis=2) - rgb.min(axis=2) < sat))
    else:
        clear = (rgb.min(axis=2) > bright) & (rgb.max(axis=2) - rgb.min(axis=2) < sat)
    cell[enclosed & clear, 3] = 0


def prepare_cell(cell, mode, kind):
    """整格预处理：去背景 → 羽化 → 空洞清理（原地修改 cell 数组）。"""
    if mode == "opaque_white":
        cell[flood_bg_opaque(cell), 3] = 0
    bg = cell[..., 3] < 8
    feather_edges(cell, bg)
    clear_enclosed(cell, kind, mode)
    return cell


# ---------------- 裁切与缩放 ----------------

def cell_bbox(cell, cut):
    """alpha>cut 的外接矩形 (x0, y0, x1, y1)；空单元格返回 None。"""
    al = cell[..., 3]
    vis = al > cut
    if not vis.any():
        return None
    ys, xs = np.where(vis)
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


def square_fit_tile(crop):
    """底图：透明补边成方形后等比缩放，四周留 TILE_PAD 内边距 → 128x128。
    四格统一贴满画布、主体尺寸一致，发光不参与定界故不会缩得更小。"""
    S = max(crop.size)
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    canvas.paste(crop, ((S - crop.width) // 2, (S - crop.height) // 2), crop)
    return fit_center(canvas, margin=TILE_PAD / SIZE)


def slice_cell_content(img, cell, cut, margin):
    """按 alpha>cut 外接矩形裁切 + fit_center 等比缩放居中。"""
    bbox = cell_bbox(cell, cut)
    if bbox is None:
        raise SystemExit("单元格无内容（空洞）")
    x0, y0, x1, y1 = bbox
    return fit_center(img.crop((x0, y0, x1 + 1, y1 + 1)), margin=margin)


# ---------------- 皮肤特例派生 ----------------

def apply_specials(skin, out_dir):
    """RoyalGold：(2,2) 大炮弃用，icon_mine_counter = mine.png 缩小 68% 居中。"""
    mine = Image.open(out_dir + "mine.png").convert("RGBA")
    scale = 0.68
    w, h = round(mine.width * scale), round(mine.height * scale)
    small = resize_rgba(mine, (w, h))
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(small, ((SIZE - w) // 2, (SIZE - h) // 2), small)
    canvas.save(out_dir + "icon_mine_counter.png")
    print(f"[{skin}] 特例：icon_mine_counter 由 mine.png 缩小 {int(scale*100)}% 派生")


# ---------------- 主流程与自检 ----------------

def verify_outputs(out_dir, expect_mine_derived=False):
    """逐张自检：尺寸/模式、四角透明、占比合理、无白框残留、底图主体一致性。"""
    ok = True
    for name in sorted(os.listdir(out_dir)):
        if not name.endswith(".png") or name.startswith("raw_"):
            continue
        im = Image.open(os.path.join(out_dir, name))
        a = np.asarray(im)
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
        ring = np.zeros((128, 128), bool)
        ring[0:2, :] = ring[-2:, :] = ring[:, 0:2] = ring[:, -2:] = True
        edge = a[ring]
        white = (edge[..., 3] > 150) & (edge[..., :3].min(axis=1) > 230)
        if white.sum() > 40:
            ok = False
            print(f"  FAIL {name}: 边缘白框 {white.sum()}px")

    # 底图主体一致性：四格 solid 主体 bbox 应几乎一致（hover 不得小于 covered）
    bodies = {}
    for t in ["tile_covered.png", "tile_hover.png", "tile_pressed.png", "tile_empty.png"]:
        a = np.asarray(Image.open(out_dir + t))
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


def main():
    if len(sys.argv) != 2:
        raise SystemExit("用法: python tools/split_skin_sheet.py <skin_name>")
    skin = sys.argv[1]
    out_dir = f"SakuraMinesweeper/Skins/{skin}/"
    specials = SKIN_SPECIALS.get(skin, {})

    # ---- 面板：4x4 ----
    src = out_dir + "raw_sheet.png"
    img = Image.open(src).convert("RGBA")
    arr = np.asarray(img).astype(np.int32)
    mode = bg_mode(arr)
    vx, hy = detect_content_grid(arr, mode)
    if len(vx) != 5 or len(hy) != 5:
        raise SystemExit(f"raw_sheet 网格应为 4x4，实测 {len(vx)-1}x{len(hy)-1}")
    print(f"[{skin}] 面板背景模式: {mode}，网格 4x4，竖边界 {vx} 横边界 {hy}")

    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        if (r, c) in specials:
            continue  # 特例单元格：不切原图，稍后派生
        cell = arr[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        if r == 0:
            # 底图：solid 主体 bbox + 3px 内边距，方化等比 → 四格视觉一致
            prepare_cell(cell, mode, "icons")
            bbox = cell_bbox(cell, TILE_CUT)
            if bbox is None:
                raise SystemExit(f"({r},{c}) 底图为空")
            x0, y0, x1, y1 = bbox
            ch, cw = hy[r + 1] - hy[r], vx[c + 1] - vx[c]
            x0, x1 = max(0, x0 - TILE_PAD), min(cw - 1, x1 + TILE_PAD)
            y0, y1 = max(0, y0 - TILE_PAD), min(ch - 1, y1 + TILE_PAD)
            crop = Image.fromarray(cell[y0:y1 + 1, x0:x1 + 1].astype(np.uint8))
            out = square_fit_tile(crop)
        else:
            # 图标：保留装饰（花刺/辉光），bbox + 9% 内边距
            prepare_cell(cell, mode, "icons")
            img_cell = img.crop((vx[c], hy[r], vx[c + 1], hy[r + 1]))
            out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name}")

    apply_specials(skin, out_dir)

    # ---- 数字：2x4 ----
    nums_src = out_dir + "raw_numbers.png"
    img_n = Image.open(nums_src).convert("RGBA")
    arr_n = np.asarray(img_n).astype(np.int32)
    mode_n = bg_mode(arr_n)
    vx, hy = detect_content_grid(arr_n, mode_n, min_gap=14)
    if len(vx) != 5 or len(hy) != 3:
        raise SystemExit(f"raw_numbers 网格应为 4x2，实测 {len(vx)-1}x{len(hy)-1}")
    for r, c, name in NUM_MAPPING:
        cell = arr_n[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        prepare_cell(cell, mode_n, "digits")
        img_cell = img_n.crop((vx[c], hy[r], vx[c + 1], hy[r + 1]))
        out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
        out.save(out_dir + name)
        print(f"  num ({r},{c}) -> {name}")

    verify_outputs(out_dir)


if __name__ == "__main__":
    main()
