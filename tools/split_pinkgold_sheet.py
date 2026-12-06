#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PinkGold（粉金甜心）切图脚本：透明底 4x4 面板 + 4x2 金边立体数字。

复用 split_skin_sheet.py 的裁切/缩放设施（LANCZOS、square_fit_tile、slice_cell_content），
素材实测为【透明底】（四角 alpha=0，无纯白背景）——BFS 泛洪去白底与羽化均为零操作：
人物高光/白手套/眼白/奶油底面/金色立体反光天然完整，无需"容差防误伤"。

数字与 icon_clock 孔洞实测为【半透明残渍】（alpha≤150），而非纯白填充：
  - 清理规则 = 封闭残渍：被 alpha>150 实心内容围住、不与边框连通（8 邻域）的
    alpha∈(1,150] 区域置透明 → num_4 三角孔(32px)、num_6 上下两孔(2080+713px)、
    num_8 上下两孔(1698+1261px)、icon_clock 顶部挂环内腔(1284px) 全部清干净；
  - 立体高光（alpha>150 的纯白反光，如 num_8 顶弧 1747px、num_1 帽部 159px）
    不属于残渍 → 完整保留，绝不误伤。

第 0 行底图：alpha>180 主体 bbox（排除 hover 粉色外发光）+ 3px 内边距，居中放入
128x128（保留四角透明）；hover 主体与 covered/empty 严格对齐，悬停不会忽大忽小。
第 1~3 行徽章与数字：alpha>60 bbox + 7% 内边距，LANCZOS 等比居中；(2,2) 原图略小，
裁切后与其他图标等大。

用法: python tools/split_pinkgold_sheet.py
输入: SakuraMinesweeper/Skins/PinkGold/raw_sheet.png, raw_numbers.png
输出: SakuraMinesweeper/Skins/PinkGold/ 下 21 张 128x128 RGBA PNG
"""

import os

import numpy as np
from PIL import Image

from split_neon_sheet import MAPPING, SIZE
from split_skin_sheet import cell_bbox, square_fit_tile, slice_cell_content, bg_mode

NUM_MAPPING = [
    (0, 0, "num_1.png"), (0, 1, "num_2.png"), (0, 2, "num_3.png"), (0, 3, "num_4.png"),
    (1, 0, "num_5.png"), (1, 1, "num_6.png"), (1, 2, "num_7.png"), (1, 3, "num_8.png"),
]

TILE_PAD = 3      # 底图：主体 bbox + 四周内边距（与 split_skin_sheet 一致）
TILE_CUT = 180    # 底图主体阈值：排除 hover 外发光/羽化边，只按实体定界
ICON_MARGIN = 0.07  # 图标/数字：等比缩放四周内边距（6%~8%）
SOLID_CUT = 150   # 实心阈值：alpha>150 为实体，孔洞残渍 = 封闭且 alpha≤150


# ---------------- 内容定位（透明底：alpha>150 密度带，含合并带拆分） ----------------

def detect_bands(frac, thr, gap):
    dense = frac > thr
    idx = np.where(dense)[0]
    out = []
    if not len(idx):
        raise SystemExit("内容剖面无有效带")
    s = p = idx[0]
    for v in idx[1:]:
        if v - p > gap:
            out.append((s, p))
            s = v
        p = v
    out.append((s, p))
    return out


def split_merged(bands, frac):
    """内容带数量不足时，把超宽带（≈2 倍中位宽）在密度最低处拆成两带。"""
    widths = [b[1] - b[0] for b in bands]
    med = sorted(widths)[len(widths) // 2]
    out = []
    for b in bands:
        if b[1] - b[0] > med * 1.5:
            seg = frac[b[0]:b[1] + 1]
            s = np.convolve(seg, np.ones(5) / 5, mode="same")
            i = int(np.argmin(s[60:-60])) + 60
            out.append((b[0], b[0] + i - 1))
            out.append((b[0] + i, b[1]))
        else:
            out.append(b)
    return out


def grid_boundaries(bands, total):
    b = [bands[0][0]]
    for i in range(len(bands) - 1):
        b.append((bands[i][1] + bands[i + 1][0]) // 2)
    b.append(bands[-1][1])
    return b


def load_grid(path, expect_cols, expect_rows):
    img = Image.open(path).convert("RGBA")
    a = np.asarray(img).astype(np.int32)
    al = a[..., 3] > 150
    bx = detect_bands(al.mean(axis=0), 0.002, 8)
    by = detect_bands(al.mean(axis=1), 0.002, 8)
    if len(bx) != expect_cols:
        bx = split_merged(bx, al.mean(axis=0))
    if len(by) != expect_rows:
        by = split_merged(by, al.mean(axis=1))
    if len(bx) != expect_cols or len(by) != expect_rows:
        raise SystemExit(f"{path}: 网格应为 {expect_cols}x{expect_rows}，实测 {len(bx)}x{len(by)}")
    return img, a, grid_boundaries(bx, img.width), grid_boundaries(by, img.height)


# ---------------- 孔洞残渍清理（封闭且 alpha≤150 → 透明） ----------------

def clear_enclosed_fog(arr):
    """被 alpha>SOLID_CUT 实心围住、不与边框连通（经 alpha≤cut 像素可达）的
    半透明残渍整体置透明；不触碰 alpha>150 的立体高光与实心笔画。返回 arr。"""
    al = arr[..., 3]
    solid = al > SOLID_CUT
    h, w = solid.shape
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & ~solid
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = ~solid & ~visited & grow
    d = np.pad(visited, 1)
    adj8 = d[1:-1, :-2] | d[1:-1, 2:] | d[:-2, 1:-1] | d[2:, 1:-1] \
        | d[:-2, :-2] | d[:-2, 2:] | d[2:, :-2] | d[2:, 2:]
    arr[~visited & ~adj8 & (al > 0) & (al <= SOLID_CUT), 3] = 0
    return arr


# ---------------- 主流程 ----------------

def main():
    out_dir = "SakuraMinesweeper/Skins/PinkGold/"

    img, arr, vx, hy = load_grid(out_dir + "raw_sheet.png", 4, 4)
    mode = bg_mode(arr)
    print(f"[PinkGold] 面板背景模式: {mode}，网格 4x4，竖边界 {vx} 横边界 {hy}")

    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        cell = arr[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        img_cell = img.crop((vx[c], hy[r], vx[c + 1], hy[r + 1]))
        if r == 0:
            # 底图：solid 主体 bbox（排除 hover 发光）+ 3px 内边距，居中 128x128
            if mode == "opaque_white":
                cell[..., 3] = 0  # 兜底：若素材为白底，剥离后再切（当前实测透明底）
            bbox = cell_bbox(cell, TILE_CUT)
            if bbox is None:
                raise SystemExit(f"({r},{c}) 底图为空")
            x0, y0, x1, y1 = bbox
            ch, cw = hy[r + 1] - hy[r], vx[c + 1] - vx[c]
            x0, x1 = max(0, x0 - TILE_PAD), min(cw - 1, x1 + TILE_PAD)
            y0, y1 = max(0, y0 - TILE_PAD), min(ch - 1, y1 + TILE_PAD)
            out = square_fit_tile(Image.fromarray(cell[y0:y1 + 1, x0:x1 + 1].astype(np.uint8)))
        else:
            if (r, c) == (2, 1):
                clear_enclosed_fog(cell)  # icon_clock：仅清顶部挂环内腔残渍
            out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
            out = Image.fromarray(clear_enclosed_fog(np.array(out, copy=True)))  # 缩放后孔壁 AA 残渍再清一次，外缘软边不受影响
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name}")

    img_n, arr_n, vx_n, hy_n = load_grid(out_dir + "raw_numbers.png", 4, 2)
    print(f"[PinkGold] 数字背景模式: {bg_mode(arr_n)}，网格 4x2，竖边界 {vx_n} 横边界 {hy_n}")
    for r, c, name in NUM_MAPPING:
        cell = arr_n[hy_n[r]:hy_n[r + 1], vx_n[c]:vx_n[c + 1]].copy()
        img_cell = img_n.crop((vx_n[c], hy_n[r], vx_n[c + 1], hy_n[r + 1]))
        clear_enclosed_fog(cell)  # 数字：清计数器孔洞残渍，保留立体高光
        out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
        out = Image.fromarray(clear_enclosed_fog(np.array(out, copy=True)))  # 缩放后孔壁 AA 残渍再清一次
        out.save(out_dir + name)
        print(f"  num ({r},{c}) -> {name}")

    verify_outputs(out_dir)


# ---------------- 自检 ----------------

def enclosed_mask(a, solid_cut=SOLID_CUT):
    solid = a[..., 3] > solid_cut
    h, w = solid.shape
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & ~solid
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = ~solid & ~visited & grow
    d = np.pad(visited, 1)
    adj8 = d[1:-1, :-2] | d[1:-1, 2:] | d[:-2, 1:-1] | d[2:, 1:-1] \
        | d[:-2, :-2] | d[:-2, 2:] | d[2:, :-2] | d[2:, 2:]
    return ~visited & ~adj8


def verify_outputs(out_dir):
    ok = True
    names = sorted(f for f in os.listdir(out_dir) if f.endswith(".png") and not f.startswith("raw_"))
    if len(names) != 21:
        ok = False
        print(f"  FAIL 输出数量 {len(names)} ≠ 21")

    for name in names:
        im = Image.open(out_dir + name)
        a = np.asarray(im).astype(np.int32)
        if im.size != (SIZE, SIZE) or im.mode != "RGBA":
            ok = False
            print(f"  FAIL {name}: 尺寸/模式 {im.size} {im.mode}")
            continue
        corners = [a[y, x, 3] for y, x in [(0, 0), (0, 127), (127, 0), (127, 127)]]
        if any(corners):
            ok = False
            print(f"  FAIL {name}: 四角不透明 {corners}")
        frac = (a[..., 3] > 10).mean()
        if not (0.05 <= frac <= 0.98):
            ok = False
            print(f"  FAIL {name}: 主体占比异常 {frac:.2f}")

    # 底图：hover/covered/empty/pressed 主体框（alpha>180）应几乎一致（发光不参与定界）
    bodies = {}
    for t in ["tile_covered.png", "tile_hover.png", "tile_pressed.png", "tile_empty.png"]:
        a = np.asarray(Image.open(out_dir + t)).astype(np.int32)
        vis = a[..., 3] > TILE_CUT
        ys, xs = np.where(vis)
        bodies[t] = (xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
    ws = [b[0] for b in bodies.values()]
    hs = [b[1] for b in bodies.values()]
    if max(ws) - min(ws) > 4 or max(hs) - min(hs) > 4:
        ok = False
        print(f"  FAIL 底图主体不一致: {bodies}")
    print("  底图主体 bbox:", bodies)

    # 数字：孔洞干净（无封闭 alpha≤150 残渍），高光保留（封闭 alpha>150 白区仍在）
    for name in [f"num_{i}.png" for i in range(1, 9)]:
        a = np.asarray(Image.open(out_dir + name)).astype(np.int32)
        enc = enclosed_mask(a)
        fog = enc & (a[..., 3] > 0) & (a[..., 3] <= SOLID_CUT)
        if fog.sum():
            ok = False
            print(f"  FAIL {name}: 孔洞残渍残留 {fog.sum()}px")
        hl = enc & (a[..., 3] > SOLID_CUT) & (a[..., :3].min(axis=2) > 245)
        if hl.sum() == 0:
            ok = False
            print(f"  FAIL {name}: 立体高光缺失（封闭实心白区为 0）")
    print("  数字: 孔洞干净 + 立体高光保留")

    # icon_clock：挂环内腔残渍已清（无封闭半透明），表盘/高光保留
    a = np.asarray(Image.open(out_dir + "icon_clock.png")).astype(np.int32)
    enc = enclosed_mask(a)
    fog = enc & (a[..., 3] > 0) & (a[..., 3] <= SOLID_CUT)
    if fog.sum():
        ok = False
        print(f"  FAIL icon_clock: 挂环残渍残留 {fog.sum()}px")
    else:
        print("  icon_clock: 挂环内腔已清空，实心表体完整")

    print("自检:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    main()
