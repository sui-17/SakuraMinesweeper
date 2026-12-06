#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用 4x4 贴图切图脚本（Cyberpunk / NeonStickers 共用）。
透明/白底内容定位皮肤（Genshin / RoyalGold 等）请用 tools/split_skin_sheet.py。

用法: python tools/split_neon_sheet.py <skin_name>
  输入: SakuraMinesweeper/Skins/<skin_name>/raw_sheet.png
  输出: SakuraMinesweeper/Skins/<skin_name>/ 下 128x128 RGBA PNG

自动检测结构（二选一）：
  A) 不透明面板 + 网格线（Cyberpunk：暗青线）→ 青色连续线定界，内缩 5px 去线；
  B) 透明底 + 内容间隙（NeonStickers）→ 内容密集带间隙中点定界，无需内缩。

映射（行,列 从 0 起，第 3 行仅 (3,3)）：
  (0,0)tile_covered (0,1)tile_hover (0,2)tile_pressed (0,3)tile_empty
  (1,0)flag (1,1)question (1,2)mine (1,3)mine_exploded
  (2,0)mine_wrong (2,1)icon_clock (2,2)icon_mine_counter (2,3)icon_trophy
  (3,3)icon_restart

处理：
  第 0 行底图：不透明铺满 128x128（透明底时用自动提取的深色背景色填充，四格几何统一对齐）；
  第 1~3 行图标：保留原 alpha（黑底霓虹用 Max-RGB 转 Alpha + RGB 反算），
    预乘后 LANCZOS 缩放，避免暗边。
"""

import os
import sys

import numpy as np
from PIL import Image

SIZE = 128
THRESH = 8


def load(path):
    im = Image.open(path).convert("RGBA")
    return im, np.asarray(im).astype(np.int32)


def find_cyan_boundaries(arr):
    """模式 A：青色网格线 → 5 竖 + 5 横线中心（Cyberpunk 面板为不透明暗青）。"""
    rgb = arr[..., :3]
    cyan = (rgb[..., 1] >= 40) & (rgb[..., 0] <= 8) & (rgb[..., 2] >= rgb[..., 1] - 10)
    h, w = cyan.shape[:2]
    mid = slice(h // 5, 4 * h // 5)
    frac_v = cyan[mid, :].mean(axis=0)
    frac_h = cyan[:, mid].mean(axis=1)

    def bands(frac):
        m = frac > 0.85
        idx = np.where(m)[0]
        out, i = [], 0
        while i < len(idx):
            j = i
            while j + 1 < len(idx) and idx[j + 1] - idx[j] <= 6:
                j += 1
            out.append((idx[i], idx[j]))
            i = j + 1
        return out

    v, hh = bands(frac_v), bands(frac_h)
    if len(v) != 5 or len(hh) != 5:
        raise SystemExit(f"青色网格线检测失败: 竖 {len(v)} 条、横 {len(hh)} 条，期望 5+5")
    return [(a[0] + a[1]) // 2 for a in v], [(a[0] + a[1]) // 2 for a in hh]


def find_gap_boundaries(arr):
    """模式 B：透明底 + 内容间隙 → 内容密集带之间取间隙中点（5 竖 + 5 横）。"""
    rgb, al = arr[..., :3], arr[..., 3]
    content = (rgb.max(axis=2) > 16) | (al > 40)

    def axis_boundaries(frac):
        dense = frac > 0.3
        idx = np.where(dense)[0]
        if len(idx) == 0:
            raise SystemExit("内容密集带检测失败：无内容")
        bands = []
        s = p = idx[0]
        for v in idx[1:]:
            if v - p > 10:
                bands.append((s, p))
                s = v
            p = v
        bands.append((s, p))
        if len(bands) != 4:
            raise SystemExit(f"内容密集带数量 {len(bands)} ≠ 4（无法定 4x4 网格）")
        b = [bands[0][0] // 2]  # 左边距中点
        for i in range(3):
            b.append((bands[i][1] + bands[i + 1][0]) // 2)
        b.append((bands[3][1] + len(frac) - 1) // 2)
        return b

    return axis_boundaries(content.mean(axis=0)), axis_boundaries(content.mean(axis=1))


def derive_bg_color(arr):
    """自动提取深色背景：可见但较暗的像素均值向黑压暗（霓虹阴影的深蓝黑）。"""
    rgb, al = arr[..., :3], arr[..., 3]
    dark = (al > 8) & (rgb.max(axis=2) < 80)
    if dark.sum():
        bg = (rgb[dark].mean(axis=0) * 0.65).round(0).astype(int)
    else:
        bg = np.array([10, 20, 40])
    return tuple(np.clip(bg, 0, 255))


def icon_to_alpha(rgba):
    """黑底转透明（模式 A 图标）：alpha = max(R,G,B)（<16 极暗归零），RGB 按 c*255/alpha 反算。"""
    rgb = rgba[..., :3].astype(np.float32)
    mx = rgb.max(axis=2)
    alpha = np.where(mx < 16, 0.0, mx)
    scale = np.where(alpha > 0, 255.0 / np.maximum(alpha, 1.0), 0.0)
    rgb2 = np.minimum(255.0, rgb * scale[..., None])
    return np.dstack([rgb2.astype(np.uint8), alpha.astype(np.uint8)])


def composite_on_bg(rgba, bg):
    """将 RGBA 预合成到不透明背景色上（霓虹辉光与底色融合），返回全不透明 RGBA。
    之后缩放无 alpha 振铃，杜绝空洞。"""
    a = rgba.astype(np.float32)
    alpha = a[..., 3:4] / 255.0
    rgb = a[..., :3] * alpha + np.array(bg, np.float32) * (1 - alpha)
    out = np.dstack([rgb.astype(np.uint8), np.full(a.shape[:2] + (1,), 255, np.uint8)])
    return Image.fromarray(out)


def fit_center(img, margin=0.0):
    """等比缩放居中到 128x128（不拉伸）。margin 为四周保留的透明边比例（图标用，避免贴边/溢出）。"""
    avail = SIZE * (1 - 2 * margin)
    scale = min(avail / img.width, avail / img.height)
    resized = resize_rgba(img, (max(1, round(img.width * scale)), max(1, round(img.height * scale))))
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(resized, ((SIZE - resized.width) // 2, (SIZE - resized.height) // 2), resized)
    return canvas


def resize_rgba(img, size):
    """预乘后缩放再还原，避免透明边缘暗边/黑框。size 为 (宽,高) 或整数（正方形）。"""
    if isinstance(size, int):
        size = (size, size)
    a = np.asarray(img).astype(np.float32)
    premul = np.dstack([a[..., :3] * (a[..., 3:4] / 255.0), a[..., 3:4]]).astype(np.uint8)
    resized = Image.fromarray(premul).resize(size, Image.Resampling.LANCZOS)
    ra = np.asarray(resized).astype(np.float32)
    alpha = ra[..., 3]
    rgb = np.where(
        alpha[..., None] > 0,
        np.minimum(255.0, ra[..., :3] * (255.0 / np.maximum(alpha, 1.0)[..., None])),
        0.0,
    )
    return Image.fromarray(np.dstack([rgb.astype(np.uint8), alpha.astype(np.uint8)]))


MAPPING = {
    (0, 0): "tile_covered.png", (0, 1): "tile_hover.png",
    (0, 2): "tile_pressed.png", (0, 3): "tile_empty.png",
    (1, 0): "flag.png", (1, 1): "question.png", (1, 2): "mine.png", (1, 3): "mine_exploded.png",
    (2, 0): "mine_wrong.png", (2, 1): "icon_clock.png",
    (2, 2): "icon_mine_counter.png", (2, 3): "icon_trophy.png",
    (3, 3): "icon_restart.png",
}


def find_icon_islands(al, y0, y1, merge=15):
    """行内内容岛（alpha>60，列间隙>merge 分隔）：返回 [(x0,x1,y0,y1)]，x 升序。"""
    row = al[y0:y1, :] > 60
    colfrac = row.mean(axis=0)
    idx = np.where(colfrac > 0.005)[0]
    if len(idx) == 0:
        return []
    islands = []
    s = p = idx[0]
    for v in idx[1:]:
        if v - p > merge:
            islands.append((s, p))
            s = v
        p = v
    islands.append((s, p))
    out = []
    for (a0, a1) in islands:
        ys = np.where(row[:, a0:a1 + 1].any(axis=1))[0]
        out.append((a0, a1, y0 + ys.min(), y0 + ys.max()))
    return out


def main():
    if len(sys.argv) != 2:
        raise SystemExit("用法: python tools/split_neon_sheet.py <skin_name>")
    skin = sys.argv[1]
    out_dir = f"SakuraMinesweeper/Skins/{skin}/"
    src = out_dir + "raw_sheet.png"
    if os.path.exists(out_dir + "raw_numbers.png"):
        raise SystemExit(
            f"[{skin}] 含 raw_numbers.png 的透明/白底内容定位皮肤"
            f"请改用: python tools/split_skin_sheet.py {skin}")
    img, arr = load(src)
    al = arr[..., 3]

    mode_b = (arr[..., 3] < THRESH).mean() > 0.2  # 透明底 → 间隙定界；不透明面板 → 线定界
    if mode_b:
        vx, hy = find_gap_boundaries(arr)
        inset = 0
        bg = derive_bg_color(arr)
        icon_islands = {}
        for r in [1, 2]:
            islands = find_icon_islands(al, hy[r], hy[r + 1])
            if len(islands) != 4:
                raise SystemExit(f"第 {r} 行内容岛 {len(islands)} ≠ 4")
            for c, iso in enumerate(islands):
                icon_islands[(r, c)] = iso
        islands3 = find_icon_islands(al, hy[3], hy[4])
        if len(islands3) == 0:
            raise SystemExit("第 3 行无内容岛（缺 icon_restart）")
        icon_islands[(3, 3)] = islands3[-1]
        print(f"[{skin}] 模式 B（透明底 + 内容间隙），背景色 {bg}，图标按内容岛定位")
    else:
        vx, hy = find_cyan_boundaries(arr)
        inset = 5
        bg = None
        icon_islands = None
        print(f"[{skin}] 模式 A（不透明面板 + 青色网格线）")
    print("竖边界:", vx, "横边界:", hy)

    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        x0, x1 = vx[c] + inset, vx[c + 1] - inset
        y0, y1 = hy[r] + inset, hy[r + 1] - inset
        if x1 <= x0 or y1 <= y0:
            raise SystemExit(f"({r},{c}) 内缩后尺寸非法: {x0}-{x1}, {y0}-{y1}")
        crop = img.crop((x0, y0, x1, y1))
        if r == 0:
            if bg is not None:
                # 透明底：按贴纸体 bbox（alpha>200，透明区 RGB 为白不可用 RGB 阈值）裁剪，
                # 预合成背景色后方形缩放 → 四格均为 128x128 方形贴纸、几何对齐
                crop_a = np.asarray(crop)[..., 3]
                vis = crop_a > 200
                if vis.any():
                    ys, xs = np.where(vis)
                    pad2 = 4
                    xa, xb = max(0, xs.min() - pad2), min(crop.width - 1, xs.max() + pad2)
                    ya, yb = max(0, ys.min() - pad2), min(crop.height - 1, ys.max() + pad2)
                    crop = crop.crop((xa, ya, xb + 1, yb + 1))
                crop = composite_on_bg(np.asarray(crop).astype(np.uint8), bg)
            out = resize_rgba(crop, SIZE)
        else:
            # 模式 A：不透明面板上的图标 → 黑底转透明（Max-RGB → Alpha + RGB 反算）；
            # 模式 B：原图已透明 → 按内容岛裁剪居中（bbox + 10% 内边距），杜绝邻格污染/裁边
            if bg is None:
                crop = Image.fromarray(icon_to_alpha(np.asarray(img.crop((x0, y0, x1, y1))).astype(np.float32)))
                out = resize_rgba(crop, SIZE)
            else:
                # 行岛给出干净的 x 范围（行内 alpha>60 连通簇）；y 用整行带（行带边界在透明间隙中，
                # 不会混入邻行图标）。fit_center 按裁剪宽高等比留边距。
                ix0, ix1, _, _ = icon_islands[(r, c)]
                crop = img.crop((ix0, hy[r], ix1 + 1, hy[r + 1]))
                out = fit_center(crop, margin=0.12)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name}: {out.size}")


if __name__ == "__main__":
    main()
