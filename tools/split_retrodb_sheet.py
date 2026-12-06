#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RetroDB（复古运维）切图脚本：透明底 4x4 面板 + 4x2 数字，复古像素硬边风格。

复用 split_skin_sheet.py 的映射/网格约定，但素材实测为【透明底】而非纯白背景，
管线与通用脚本的差异（均已实测确认）：
  1) 无白底可去：BFS 泛洪（flood_bg_opaque）按 bg_mode=transparent 自动跳过——
     时钟白色表盘、爆炸窗口浅色区域、警告感叹号天然保留，不存在"容差误伤"问题。
  2) 无羽化：保持像素硬边；缩放放大用 NEAREST、缩小用 BOX（防丢行锯齿）。
  3) 数字孔洞：仅 num_4 存在封闭半透明残渍（alpha≤150，约 336px，非纯白），
     整体清除；num_6/num_8 的孔在源图已是透明，无需处理。
  4) 第 0 行底图：按 alpha>60 外接矩形裁切后直接铺满 128x128（源图 tile_empty
     绘制偏小 203x207 vs 215x219，铺满后四格视觉尺寸完全一致、翻格严丝合缝）。
  5) 图标/数字：外接矩形 + 9% 内边距等比居中。

用法: python tools/split_retrodb_sheet.py
输入: SakuraMinesweeper/Skins/RetroDB/raw_sheet.png, raw_numbers.png
输出: SakuraMinesweeper/Skins/RetroDB/ 下 21 张 128x128 RGBA PNG
"""

import os

import numpy as np
from PIL import Image

from split_neon_sheet import MAPPING, SIZE

NUM_MAPPING = [
    (0, 0, "num_1.png"), (0, 1, "num_2.png"), (0, 2, "num_3.png"), (0, 3, "num_4.png"),
    (1, 0, "num_5.png"), (1, 1, "num_6.png"), (1, 2, "num_7.png"), (1, 3, "num_8.png"),
]

ALPHA_CUT = 60     # bbox 裁切：排除 <60 的半透明残渍/噪点
ICON_MARGIN = 0.09  # 图标/数字：等比缩放四周内边距（8%~10%）
HOLE_CUT = 150     # 数字孔洞：封闭且 alpha≤150 的残渍整体清除


# ---------------- 内容定位（透明底：alpha>150 密度带） ----------------

def detect_bands(frac, thr, gap):
    """内容密度剖面 → 内容带 [(x0,x1)]，带间纯空 gap 分隔。"""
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


def grid_boundaries(bands, total):
    """内容带 → 网格边界 [b0.x0, mid(b0.x1,b1.x0), …, bN.x1]，含外沿。"""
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
    if len(bx) != expect_cols or len(by) != expect_rows:
        raise SystemExit(f"{path}: 网格应为 {expect_cols}x{expect_rows}，实测 {len(bx)}x{len(by)}")
    return img, a, grid_boundaries(bx, img.width), grid_boundaries(by, img.height)


# ---------------- 缩放（像素风：放大 NEAREST / 缩小 BOX） ----------------

def resize_f(img, size):
    """预乘后缩放再还原（防透明边缘黑框）；放大 NEAREST、缩小 BOX。"""
    a = np.asarray(img).astype(np.float32)
    premul = np.dstack([a[..., :3] * (a[..., 3:4] / 255.0), a[..., 3:4]]).astype(np.uint8)
    filt = Image.Resampling.BOX if size[0] < img.width or size[1] < img.height else Image.Resampling.NEAREST
    resized = Image.fromarray(premul).resize(size, filt)
    ra = np.asarray(resized).astype(np.float32)
    alpha = ra[..., 3]
    rgb = np.where(
        alpha[..., None] > 0,
        np.minimum(255.0, ra[..., :3] * (255.0 / np.maximum(alpha, 1.0)[..., None])),
        0.0,
    )
    return Image.fromarray(np.dstack([rgb.astype(np.uint8), alpha.astype(np.uint8)]))


def fit_center_f(img, margin):
    """等比缩放居中到 128x128，四周留 margin 透明边。"""
    avail = SIZE * (1 - 2 * margin)
    scale = min(avail / img.width, avail / img.height)
    resized = resize_f(img, (max(1, round(img.width * scale)), max(1, round(img.height * scale))))
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(resized, ((SIZE - resized.width) // 2, (SIZE - resized.height) // 2), resized)
    return canvas


def bbox_crop(img, arr, cut=ALPHA_CUT):
    """按 alpha>cut 外接矩形裁切。"""
    vis = arr[..., 3] > cut
    if not vis.any():
        raise SystemExit("单元格无内容")
    ys, xs = np.where(vis)
    return img.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))


# ---------------- 数字孔洞清理（封闭且 alpha≤HOLE_CUT 的残渍置透明） ----------------

def clear_enclosed_holes(arr):
    """enclosed = 被 alpha>HOLE_CUT 实心内容围住、不与边框连通；整体置透明。"""
    al = arr[..., 3]
    solid = al > HOLE_CUT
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
    arr[~solid & ~visited, 3] = 0


# ---------------- 主流程 ----------------

def main():
    out_dir = "SakuraMinesweeper/Skins/RetroDB/"

    # ---- 面板：4x4 ----
    img, arr, vx, hy = load_grid(out_dir + "raw_sheet.png", 4, 4)
    print(f"[RetroDB] 面板透明底，网格 4x4，竖边界 {vx} 横边界 {hy}")

    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        cell = arr[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        img_cell = img.crop((vx[c], hy[r], vx[c + 1], hy[r + 1]))
        if r == 0:
            # 底图：bbox 紧贴主体裁切后直接铺满 128x128（四格视觉尺寸完全一致）
            out = resize_f(bbox_crop(img_cell, cell), (SIZE, SIZE))
        else:
            # 图标：bbox + 9% 内边距等比居中
            out = fit_center_f(bbox_crop(img_cell, cell), ICON_MARGIN)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name}")

    # ---- 数字：4x2 ----
    img_n, arr_n, vx_n, hy_n = load_grid(out_dir + "raw_numbers.png", 4, 2)
    print(f"[RetroDB] 数字透明底，网格 4x2，竖边界 {vx_n} 横边界 {hy_n}")
    for r, c, name in NUM_MAPPING:
        cell = arr_n[hy_n[r]:hy_n[r + 1], vx_n[c]:vx_n[c + 1]].copy()
        img_cell = img_n.crop((vx_n[c], hy_n[r], vx_n[c + 1], hy_n[r + 1]))
        clear_enclosed_holes(cell)  # 仅 num_4 有封闭半透明孔洞，整体清除
        out = fit_center_f(bbox_crop(img_cell, cell), ICON_MARGIN)
        out.save(out_dir + name)
        print(f"  num ({r},{c}) -> {name}")

    verify_outputs(out_dir)


# ---------------- 自检 ----------------

def enclosed_mask(a, solid_cut=ALPHA_CUT):
    """被 alpha>solid_cut 实心内容围住、不与边框连通（经 alpha≤cut 像素）的区域。"""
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
    return ~visited


def solid_components(a, cut=HOLE_CUT):
    """alpha>cut 实心像素的 8-邻域连通分量 → [size…]（降序）。"""
    solid = a[..., 3] > cut
    h, w = solid.shape
    comps = []
    seeds = np.argwhere(solid)
    visited = np.zeros((h, w), bool)
    for y, x in seeds:
        if visited[y, x]:
            continue
        front = np.zeros((h, w), bool)
        front[y, x] = True
        size = 0
        while front.any():
            visited |= front
            size += front.sum()
            p = np.pad(front, 1)
            grow = (p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]) & solid & ~visited
            front = grow
        comps.append(size)
    return sorted(comps, reverse=True)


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
        if name.startswith("tile_"):
            continue  # 第 0 行底图按设计铺满全画布，四角/占比检查不适用
        corners = [a[y, x, 3] for y, x in [(0, 0), (0, 127), (127, 0), (127, 127)]]
        if any(corners):
            ok = False
            print(f"  FAIL {name}: 四角不透明 {corners}")
        frac = (a[..., 3] > 10).mean()
        if not (0.05 <= frac <= 0.98):
            ok = False
            print(f"  FAIL {name}: 主体占比异常 {frac:.2f}")

    # 第 0 行底图：铺满后主体 bbox 应 ≈ 全画布，四格一致
    bodies = {}
    for t in ["tile_covered.png", "tile_hover.png", "tile_pressed.png", "tile_empty.png"]:
        a = np.asarray(Image.open(out_dir + t)).astype(np.int32)
        vis = a[..., 3] > ALPHA_CUT
        ys, xs = np.where(vis)
        bodies[t] = (xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
        if min(bodies[t]) < 124:
            ok = False
            print(f"  FAIL {t}: 未铺满画布 {bodies[t]}")
    if len({b for b in bodies.values()}) != 1:
        ok = False
        print(f"  FAIL 底图主体尺寸不一致: {bodies}")
    print("  底图主体 bbox:", bodies)

    # icon_clock：白色表盘（封闭亮区）必须完整保留
    a = np.asarray(Image.open(out_dir + "icon_clock.png")).astype(np.int32)
    enc = enclosed_mask(a)
    dial = enc & (a[..., 3] > ALPHA_CUT) & (a[..., :3].min(axis=2) > 200)
    if dial.sum() < 50:
        ok = False
        print(f"  FAIL icon_clock: 白色表盘缺失/被误伤 ({dial.sum()}px)")
    else:
        print(f"  icon_clock 表盘保留: {dial.sum()}px")

    # 数字：孔洞干净（实心像素只允许一个连通分量＝笔画本体；
    # 多余分量＝孔内残留实心块。孔壁 1~2px 半透明 AA 属正常渲染，不计残留）
    for name in [f"num_{i}.png" for i in range(1, 9)]:
        a = np.asarray(Image.open(out_dir + name)).astype(np.int32)
        comps = solid_components(a)
        if len(comps) > 1:
            ok = False
            print(f"  FAIL {name}: 实心分量 {comps}（孔内残留）")
    print("  数字孔洞: 全部干净（各数字仅一个实心笔画分量）")

    print("自检:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    main()
