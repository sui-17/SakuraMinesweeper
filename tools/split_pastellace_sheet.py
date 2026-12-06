#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PastelLace（粉彩猫耳）切图脚本：透明底 4x4 面板 + 4x2 糖果光泽数字。

复用 split_pinkgold_sheet.py 的透明底管线（load_grid / clear_enclosed_fog /
slice_cell_content / square_fit_tile）。素材实测为【透明底】（四角 alpha=0）——
BFS 泛洪去白底与柔和去白边均为零操作；蕾丝花边、奶油底面、白肚皮等天然完整，
不存在"容差啃穿"问题（sheet 白边残渍仅 255px/0.016%，numbers 为 0，无需羽化）。

孔洞与高光实测（与 PinkGold 同构）：
  - 数字计数器 = 半透明残渍（alpha≤150）：num_4 三角孔 332px、num_6 下孔 463px、
    num_8 上下两孔 727px → clear_enclosed_fog 清空；
  - 白色糖果高光 = 实心白区（alpha>150，num_8 达 4594px）→ 完整保留；
  - icon_clock 无顶部挂环（实测），539px 封闭白区为表盘/指针细节 → 不清除；
  - icon_restart 内腔 6078px 近透明残渍（alpha≤40 为主，不可见）不在清理清单 → 保留。
  面板其余单元格（蕾丝/人偶/鲨鱼肚皮）一律不做封闭清理。

第 0 行底图：alpha>180 主体 bbox + 3px 内边距，等比居中放入 128x128（四角透明），
四格主体实测 239x236 / 239x236 / 239x235 / 240x232，缩放后大小严格一致。
第 1~3 行图标与数字：alpha>60 bbox + 7% 内边距，LANCZOS 等比居中。

用法: python tools/split_pastellace_sheet.py
输入: SakuraMinesweeper/Skins/PastelLace/raw_sheet.png, raw_numbers.png
输出: SakuraMinesweeper/Skins/PastelLace/ 下 21 张 128x128 RGBA PNG
"""

import os

import numpy as np
from PIL import Image

from split_pinkgold_sheet import (
    MAPPING, NUM_MAPPING, SIZE,
    TILE_PAD, TILE_CUT, ICON_MARGIN, SOLID_CUT,
    load_grid, clear_enclosed_fog, slice_cell_content, square_fit_tile, enclosed_mask,
)
from split_skin_sheet import cell_bbox


def main():
    out_dir = "SakuraMinesweeper/Skins/PastelLace/"

    img, arr, vx, hy = load_grid(out_dir + "raw_sheet.png", 4, 4)
    print(f"[PastelLace] 面板 4x4，竖边界 {vx} 横边界 {hy}")

    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
        cell = arr[hy[r]:hy[r + 1], vx[c]:vx[c + 1]].copy()
        img_cell = img.crop((vx[c], hy[r], vx[c + 1], hy[r + 1]))
        if r == 0:
            # 底图：solid 主体 bbox + 3px 内边距，等比居中 128x128（保留四角透明）
            bbox = cell_bbox(cell, TILE_CUT)
            if bbox is None:
                raise SystemExit(f"({r},{c}) 底图为空")
            x0, y0, x1, y1 = bbox
            ch, cw = hy[r + 1] - hy[r], vx[c + 1] - vx[c]
            x0, x1 = max(0, x0 - TILE_PAD), min(cw - 1, x1 + TILE_PAD)
            y0, y1 = max(0, y0 - TILE_PAD), min(ch - 1, y1 + TILE_PAD)
            out = square_fit_tile(Image.fromarray(cell[y0:y1 + 1, x0:x1 + 1].astype(np.uint8)))
        else:
            # 图标：蕾丝/人偶/肚皮等封闭白区全部保留，不做封闭清理
            out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
        out.save(out_dir + name)
        print(f"  ({r},{c}) -> {name}")

    img_n, arr_n, vx_n, hy_n = load_grid(out_dir + "raw_numbers.png", 4, 2)
    print(f"[PastelLace] 数字 4x2，竖边界 {vx_n} 横边界 {hy_n}")
    for r, c, name in NUM_MAPPING:
        cell = arr_n[hy_n[r]:hy_n[r + 1], vx_n[c]:vx_n[c + 1]].copy()
        img_cell = img_n.crop((vx_n[c], hy_n[r], vx_n[c + 1], hy_n[r + 1]))
        clear_enclosed_fog(cell)  # 数字：清计数器残渍，糖果高光（实心白）保留
        out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
        out = Image.fromarray(clear_enclosed_fog(np.array(out, copy=True)))  # 缩放后孔壁 AA 再清一次
        out.save(out_dir + name)
        print(f"  num ({r},{c}) -> {name}")

    verify_outputs(out_dir)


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

    # 第 0 行：四格主体尺寸一致（alpha>180）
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

    # tile_covered 蕾丝花边保留：面板单元格不做任何封闭清理，白色蕾丝未被啃穿
    #（花边为 1~3px 细点，缩放到 128 后多数与底色抗锯齿融合，存在性即可）
    a = np.asarray(Image.open(out_dir + "tile_covered.png")).astype(np.int32)
    lace = enclosed_mask(a) & (a[..., 3] > SOLID_CUT) & (a[..., :3].min(axis=2) > 245)
    if lace.sum() == 0:
        ok = False
        print(f"  FAIL tile_covered: 蕾丝花边缺失")
    else:
        print(f"  tile_covered 蕾丝花边保留: {lace.sum()}px")

    # icon_clock：表盘/指针白色细节保留，无封闭残渍
    a = np.asarray(Image.open(out_dir + "icon_clock.png")).astype(np.int32)
    enc = enclosed_mask(a)
    fog = enc & (a[..., 3] > 0) & (a[..., 3] <= SOLID_CUT)
    if fog.sum():
        ok = False
        print(f"  FAIL icon_clock: 封闭残渍 {fog.sum()}px")
    dial = enc & (a[..., 3] > SOLID_CUT) & (a[..., :3].min(axis=2) > 245)
    if dial.sum() == 0:
        ok = False
        print(f"  FAIL icon_clock: 表盘白色细节缺失")
    else:
        print(f"  icon_clock 表盘细节保留: {dial.sum()}px")

    # 数字：孔洞干净（无封闭 alpha≤150 残渍）+ 糖果高光保留（num_8 实心白区仍在）
    for name in [f"num_{i}.png" for i in range(1, 9)]:
        a = np.asarray(Image.open(out_dir + name)).astype(np.int32)
        enc = enclosed_mask(a)
        fog = enc & (a[..., 3] > 0) & (a[..., 3] <= SOLID_CUT)
        if fog.sum():
            ok = False
            print(f"  FAIL {name}: 孔洞残渍残留 {fog.sum()}px")
    a = np.asarray(Image.open(out_dir + "num_8.png")).astype(np.int32)
    gloss = enclosed_mask(a) & (a[..., 3] > SOLID_CUT) & (a[..., :3].min(axis=2) > 245)
    if gloss.sum() < 200:
        ok = False
        print(f"  FAIL num_8: 糖果高光疑似缺失 ({gloss.sum()}px)")
    else:
        print(f"  num_8 糖果高光保留: {gloss.sum()}px")
    print("  数字: 孔洞干净 + 糖果高光保留")

    print("自检:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    main()
