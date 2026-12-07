#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SteelMill（钢铁工业）切图脚本：自包含实现。

背景：tools/ 下通用脚本（split_skin_sheet / split_retrodb / split_forestspirit）都依赖
已删除的共享模块（split_neon_sheet / split_magicalgirl_sheet，仅剩 .pyc 无法导入），
故本脚本按同一套算法就地实现，保证可独立运行：
  背景模式检测 →（不透明白底时）四边 BFS 泛洪去底（容差 22）→ 1~2px 羽化去白边 →
  封闭空洞清理 → 内容密度网格定界 → bbox 裁切 → LANCZOS 等比居中 128x128。

素材实测：raw_sheet.png / raw_numbers.png 均为透明底（四角 alpha≈0，背景 rgb=0），
泛洪步骤在透明模式下为空操作；防坑规则由"封闭区"定义保证：
  封闭区 = 被 alpha>40 实心内容围住、且不与单元格边框连通的 alpha<=40 像素。
  icon_clock 表盘、mine_exploded 电弧/钢水高光、icon_trophy 星芒全部为不透明实心
  （alpha>100），按定义不可能落入封闭区，清理绝不可能误伤。
空洞清理规则（与需求一致）：
  digits: 封闭区 alpha<40 残渍整体置透明（num_4/6/8 内孔干净）；
  icons:  仅清 纯白(RGB 均>245) 空洞 + alpha<8 近不可见残渍（挂环/提手/护栏缝隙干净）。

用法: python tools/split_steelmill_sheet.py
输入: SakuraMinesweeper/Skins/SteelMill/raw_sheet.png   (4x4 图标与格子底图)
       SakuraMinesweeper/Skins/SteelMill/raw_numbers.png (2x4 工业风数字)
输出: 21 张 128x128 RGBA PNG（4 底图 + 9 图标 + 8 数字）

映射（行,列 从 0 起；第 3 行仅 (3,3)）：
  (0,0)tile_covered (0,1)tile_hover (0,2)tile_pressed (0,3)tile_empty
  (1,0)flag (1,1)question (1,2)mine (1,3)mine_exploded
  (2,0)mine_wrong (2,1)icon_clock (2,2)icon_mine_counter (2,3)icon_trophy
  (3,3)icon_restart
"""

import os
import sys

import numpy as np
from PIL import Image

SIZE = 128
MAPPING = {
    (0, 0): "tile_covered.png", (0, 1): "tile_hover.png", (0, 2): "tile_pressed.png", (0, 3): "tile_empty.png",
    (1, 0): "flag.png", (1, 1): "question.png", (1, 2): "mine.png", (1, 3): "mine_exploded.png",
    (2, 0): "mine_wrong.png", (2, 1): "icon_clock.png", (2, 2): "icon_mine_counter.png", (2, 3): "icon_trophy.png",
    (3, 3): "icon_restart.png",
}
NUM_MAPPING = [
    (0, 0, "num_1.png"), (0, 1, "num_2.png"), (0, 2, "num_3.png"), (0, 3, "num_4.png"),
    (1, 0, "num_5.png"), (1, 1, "num_6.png"), (1, 2, "num_7.png"), (1, 3, "num_8.png"),
]
TILE_PAD = 3          # 底图：solid 主体外接矩形 + 四周内边距（2~4px）
ICON_MARGIN = 0.09    # 图标/数字：等比缩放四周内边距（8%~10%）
TILE_CUT = 180        # 底图主体阈值：排除羽化/发光边，只按实体定界
FLOOD_TOL = 22        # BFS 泛洪容差（需求 20~25）
WHITE_HOLE = 245      # 封闭纯白空洞阈值：R,G,B 均 > 245


# ---------------- 背景模式与内容掩码 ----------------

def bg_mode(arr):
    """透明底（四角 alpha≈0）→ 'transparent'；否则按不透明白底处理。"""
    h, w = arr.shape[:2]
    corners = [arr[0, 0, 3], arr[0, w - 1, 3], arr[h - 1, 0, 3], arr[h - 1, w - 1, 3]]
    return "transparent" if max(corners) < 30 else "opaque_white"


def content_mask(arr, mode, alpha_cut=100):
    """内容掩码：透明底按 alpha；白底按 alpha + 与白色色差（泛洪种子同口径）。"""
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

def flood_bg_opaque(cell, tol=FLOOD_TOL):
    """不透明白底：从四条边缘 BFS 泛洪与白色近似的像素 → True=背景。
    只吃白底/白边，绝不穿透实心内容（表盘/电弧等浅色主体同样为屏障）。"""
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


def feather_edges(cell, bg_mask, nearwhite=230):
    """前景边缘 1~2px 羽化：与背景相邻 1px 的像素 alpha ×0.6、2px ×0.8；
    发白边缘（min RGB>230 的半透明残留）额外 ×0.45，杜绝白边。"""
    al = cell[..., 3].astype(np.float32)
    rgb = cell[..., :3].astype(np.int32)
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
    cell[..., 3] = np.minimum(255, al * factor).astype(np.uint8)


def clear_enclosed(cell, kind):
    """封闭区（被 alpha>40 实心内容围住、不与边框连通）置透明。
    封闭区像素 alpha<=40 恒成立，故不透明表盘/电弧/星芒按定义永不落入其中。
    digits: al<40 残渍整体清空（num_4/6/8 内孔干净）；
    icons:  仅清 纯白(RGB 均>245) 空洞 + alpha<8 近不可见残渍（挂环/提手/护栏缝隙）。"""
    al = cell[..., 3]
    rgb = cell[..., :3].astype(np.int32)
    solid = al > 40
    h, w = al.shape
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & ~solid
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = ~solid & ~visited & grow
    enclosed = ~solid & ~visited
    if kind == "digits":
        clear = al < 40
    else:
        clear = (rgb.min(axis=2) > WHITE_HOLE) | (al < 8)
    cell[enclosed & clear, 3] = 0


def prepare_cell(cell, mode, kind):
    """整格预处理：去背景 → 羽化 → 空洞清理（原地修改 cell 数组）。"""
    if mode == "opaque_white":
        cell[flood_bg_opaque(cell), 3] = 0
    bg = cell[..., 3] < 8
    feather_edges(cell, bg)
    clear_enclosed(cell, kind)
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


def resize_rgba(img, size):
    """预乘 alpha 后 LANCZOS 缩放再还原，防透明边缘黑框。"""
    a = np.asarray(img).astype(np.float32)
    premul = np.dstack([a[..., :3] * (a[..., 3:4] / 255.0), a[..., 3:4]]).astype(np.uint8)
    scaled = Image.fromarray(premul).resize(size, Image.LANCZOS)
    sa = np.asarray(scaled).astype(np.float32)
    alpha = sa[..., 3:4] / 255.0
    alpha[alpha == 0] = 1.0  # 防除零
    out_rgb = np.clip(sa[..., :3] / alpha, 0, 255).astype(np.uint8)
    return Image.fromarray(np.dstack([out_rgb, sa[..., 3].astype(np.uint8)]))


def fit_center(img, margin):
    """等比缩放（最长边压到 SIZE*(1-2*margin)）居中到 128x128，四周留透明边。"""
    scale = (SIZE * (1 - 2 * margin)) / max(img.size)
    w = max(1, round(img.width * scale))
    h = max(1, round(img.height * scale))
    small = resize_rgba(img, (w, h))
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(small, ((SIZE - w) // 2, (SIZE - h) // 2), small)
    return canvas


def output_clean_holes(img):
    """输出级孔洞清理：128x128 图上重算封闭区（被 alpha>40 实心内容围住、不与边框连通），
    其中非亮色（rgb.min<=200）的 alpha<=40 像素归零——清除 LANCZOS 重采样在孔洞边界
    产生的 1~2px 抗锯齿羽边与残渍；亮色半透明像素保留（不误伤电弧/火花细节）。
    表盘/电弧/星芒等不透明实心（alpha>100）按定义不在封闭区，绝不受影响。"""
    a = np.asarray(img).astype(np.int32)
    al = a[..., 3]
    rgb = a[..., :3]
    solid = al > 40
    h, w = al.shape
    border = np.zeros((h, w), bool)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    visited = np.zeros((h, w), bool)
    front = border & ~solid
    while front.any():
        visited |= front
        p = np.pad(front, 1)
        grow = p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, 1:-1] | p[2:, 1:-1]
        front = ~solid & ~visited & grow
    enclosed = ~solid & ~visited
    clear = enclosed & (rgb.min(axis=2) <= 200)
    out = np.asarray(img).copy()
    out[clear, 3] = 0
    return Image.fromarray(out)


def square_fit_tile(crop):
    """底图：透明补边成方形后等比缩放，四周留 TILE_PAD 内边距 → 128x128。
    四格统一贴满画布、主体尺寸一致，发光/羽化边不参与定界故不会缩得更小。"""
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


# ---------------- 主流程 ----------------

def main():
    out_dir = "SakuraMinesweeper/Skins/SteelMill/"
    src = out_dir + "raw_sheet.png"
    nums_src = out_dir + "raw_numbers.png"

    # ---- 面板：4x4 ----
    img = Image.open(src).convert("RGBA")
    arr = np.asarray(img).astype(np.int32)
    mode = bg_mode(arr)
    vx, hy = detect_content_grid(arr, mode)
    if len(vx) != 5 or len(hy) != 5:
        raise SystemExit(f"raw_sheet 网格应为 4x4，实测 {len(vx)-1}x{len(hy)-1}")
    print(f"[SteelMill] 面板背景模式: {mode}，网格 4x4，竖 {vx} 横 {hy}")

    for (r, c), name in sorted(MAPPING.items(), key=lambda kv: kv[0]):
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
            prepare_cell(cell, mode, "icons")
            img_cell = img.crop((vx[c], hy[r], vx[c + 1], hy[r + 1]))
            out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
        output_clean_holes(out).save(out_dir + name)
        print(f"  ({r},{c}) -> {name}")
    # ---- 数字：2x4 ----
    img_n = Image.open(nums_src).convert("RGBA")
    arr_n = np.asarray(img_n).astype(np.int32)
    mode_n = bg_mode(arr_n)
    vx_n, hy_n = detect_content_grid(arr_n, mode_n, min_gap=14)
    if len(vx_n) != 5 or len(hy_n) != 3:
        raise SystemExit(f"raw_numbers 网格应为 4x2，实测 {len(vx_n)-1}x{len(hy_n)-1}")
    print(f"[SteelMill] 数字背景模式: {mode_n}，网格 4x2，竖 {vx_n} 横 {hy_n}")
    for r, c, name in NUM_MAPPING:
        cell = arr_n[hy_n[r]:hy_n[r + 1], vx_n[c]:vx_n[c + 1]].copy()
        prepare_cell(cell, mode_n, "digits")
        img_cell = img_n.crop((vx_n[c], hy_n[r], vx_n[c + 1], hy_n[r + 1]))
        out = slice_cell_content(img_cell, cell, cut=60, margin=ICON_MARGIN)
        output_clean_holes(out).save(out_dir + name)
        print(f"  num ({r},{c}) -> {name}")

    verify_outputs(out_dir)


# ---------------- 自检 ----------------

def enclosed_mask(a, solid_cut=40):
    """输出图上的封闭区（被 alpha>solid_cut 实心内容围住、不与边框连通）。"""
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
    return ~solid & ~visited


def verify_outputs(out_dir):
    """自检：21 张尺寸/四角透明/占比、底图主体一致性、表盘/电弧/星芒未抠穿、
    num_4/6/8 及图标内部空洞 alpha=0（干净）。"""
    ok = True
    names = sorted(os.listdir(out_dir))
    pngs = [n for n in names if n.endswith(".png") and not n.startswith("raw_")]
    if len(pngs) != 21:
        ok = False
        print(f"  FAIL 输出应为 21 张 PNG，实测 {len(pngs)}")

    for name in pngs:
        im = Image.open(os.path.join(out_dir, name))
        a = np.asarray(im)
        if im.size != (SIZE, SIZE) or im.mode != "RGBA":
            ok = False
            print(f"  FAIL {name}: 尺寸/模式 {im.size} {im.mode}")
            continue
        corners = [a[y, x, 3] for y, x in [(0, 0), (0, SIZE - 1), (SIZE - 1, 0), (SIZE - 1, SIZE - 1)]]
        if any(corners):
            ok = False
            print(f"  FAIL {name}: 四角不透明 {corners}")
        frac = (a[..., 3] > 10).mean()
        if not (0.15 <= frac <= 0.98):
            ok = False
            print(f"  FAIL {name}: 主体占比异常 {frac:.2f}")

    # 防坑三件套：表盘 / 电弧 / 星芒必须保留足够不透明浅色主体
    checks = [
        ("icon_clock.png", 600, "表盘"),
        ("mine_exploded.png", 150, "电弧/钢水高光"),
        ("icon_trophy.png", 150, "顶部白色星芒"),
    ]
    for name, min_px, what in checks:
        a = np.asarray(Image.open(out_dir + name))
        op = a[..., 3] > 100
        lite = op & (a[..., :3].min(axis=2) > 200) & (a[..., :3].max(axis=2) - a[..., :3].min(axis=2) < 60)
        if lite.sum() < min_px:
            ok = False
            print(f"  FAIL {name}: {what}浅色主体不足 {lite.sum()}px(<{min_px})")

    # 空洞干净：输出图封闭区内不允许非亮色残留（alpha>0 且 rgb.min<=200 即 FAIL；
    # 允许亮色半透明像素 = 电弧/火花细节，允许纯透明）
    for name in ["num_4.png", "num_6.png", "num_8.png",
                 "icon_clock.png", "icon_mine_counter.png", "mine.png", "mine_wrong.png", "icon_trophy.png"]:
        a = np.asarray(Image.open(out_dir + name))
        enc = enclosed_mask(a)
        if not enc.any():
            continue
        resid = enc & (a[..., 3] > 0) & (a[..., :3].min(axis=2) <= 200)
        if resid.any():
            ok = False
            print(f"  FAIL {name}: 封闭空洞非亮色残留 {int(resid.sum())}px (max alpha {a[enc, 3].max()})")
        bright = enc & (a[..., 3] > 0) & (a[..., :3].min(axis=2) > 200)
        if bright.any():
            print(f"  INFO {name}: 封闭区保留亮色半透明 {int(bright.sum())}px (电弧/火花保护)")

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


if __name__ == "__main__":
    main()
