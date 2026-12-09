# -*- coding: utf-8 -*-
"""
Chinese printed-table benchmark generator (v2).

A single cell model drives both the rendered image and the HTML ground truth,
so the two can never drift apart.

Usage:  python gen_benchmark.py [--per-condition 60]
"""
import io
import os
import json
import math
import random
import argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
FONT_DIR = r"C:\Windows\Fonts"
FONT_CANDIDATES = ["msyh.ttc", "simhei.ttf", "simsun.ttc", "simkai.ttf"]

SURNAMES = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
GIVEN = "伟芳娜秀英敏静丽强磊洋艳勇军杰娟涛明超秀兰霞平刚桂英"

NUM_WORDS = ["编号", "序号", "单位", "数量", "金额", "备注", "日期", "部门",
             "类别", "状态", "负责人", "小计", "合计", "平均值"]

DOMAINS = {
    "grades": dict(
        titles=["学生成绩表", "期末成绩汇总", "班级成绩登记"],
        cols=["姓名", "语文", "数学", "英语", "总分", "名次"],
        row=lambda: [random.choice(SURNAMES) + random.choice(GIVEN),
                     str(random.randint(55, 100)), str(random.randint(55, 100)),
                     str(random.randint(55, 100)), str(random.randint(170, 300)),
                     str(random.randint(1, 45))]),
    "inventory": dict(
        titles=["商品库存表", "仓库盘点单", "物料库存明细"],
        cols=["商品编码", "品名", "规格", "库存", "单价", "金额"],
        row=lambda: [f"SKU{random.randint(10000, 99999)}",
                     random.choice(["螺母", "垫片", "轴承", "电缆", "胶带", "阀门"]),
                     random.choice(["M6", "M8", "DN25", "10A", "50mm"]),
                     str(random.randint(0, 900)), f"{random.uniform(1, 300):.2f}",
                     f"{random.uniform(10, 9000):.2f}"]),
    "attendance": dict(
        titles=["员工考勤表", "月度出勤统计", "刷卡记录汇总"],
        cols=["工号", "姓名", "应出勤", "实出勤", "请假", "迟到"],
        row=lambda: [f"E{random.randint(1000, 9999)}",
                     random.choice(SURNAMES) + random.choice(GIVEN),
                     "22", str(random.randint(15, 22)), str(random.randint(0, 5)),
                     str(random.randint(0, 4))]),
    "utility": dict(
        titles=["水电缴费单", "物业费用清单", "能源消耗台账"],
        cols=["户号", "用水量", "水费", "用电量", "电费", "合计"],
        row=lambda: [f"A{random.randint(100, 999)}",
                     f"{random.uniform(1, 30):.1f}", f"{random.uniform(2, 90):.2f}",
                     f"{random.uniform(30, 600):.1f}", f"{random.uniform(15, 400):.2f}",
                     f"{random.uniform(20, 480):.2f}"]),
    "library": dict(
        titles=["图书借阅登记表", "馆藏借还记录", "读者借阅清单"],
        cols=["借书证号", "书名", "借出日期", "应还日期", "状态"],
        row=lambda: [f"L{random.randint(10000, 99999)}",
                     random.choice(["数据结构", "高等数学", "大学英语", "算法导论",
                                    "操作系统", "计算机网络", "线性代数"]),
                     f"2026-{random.randint(1, 9):02d}-{random.randint(1, 28):02d}",
                     f"2026-{random.randint(10, 12):02d}-{random.randint(1, 28):02d}",
                     random.choice(["在借", "已还", "逾期"])]),
    "menu": dict(
        titles=["食堂菜单价格表", "本周供餐计划", "菜品价目表"],
        cols=["窗口", "菜品", "规格", "单价"],
        row=lambda: [f"{random.randint(1, 12)}号",
                     random.choice(["红烧肉", "番茄蛋", "宫保鸡丁", "青菜", "米饭", "汤"]),
                     random.choice(["小份", "中份", "大份"]),
                     f"{random.uniform(2, 25):.2f}"]),
    "scores": dict(
        titles=["竞赛得分表", "评审打分汇总", "答辩评分记录"],
        cols=["参赛队", "评委一", "评委二", "评委三", "平均分", "奖项"],
        row=lambda: [f"第{random.randint(1, 30)}队",
                     f"{random.uniform(60, 99):.1f}", f"{random.uniform(60, 99):.1f}",
                     f"{random.uniform(60, 99):.1f}", f"{random.uniform(60, 99):.1f}",
                     random.choice(["一等", "二等", "三等", "优秀"])]),
    "maintenance": dict(
        titles=["设备检修记录表", "维护保养台账", "巡检登记表"],
        cols=["设备编号", "位置", "检修项", "结果", "负责人"],
        row=lambda: [f"D{random.randint(1000, 9999)}",
                     f"{random.randint(1, 9)}号楼{random.randint(1, 5)}层",
                     random.choice(["润滑", "紧固", "除尘", "更换滤芯", "绝缘测试"]),
                     random.choice(["合格", "待修", "已处理"]),
                     random.choice(SURNAMES) + random.choice(GIVEN)]),
}

CONDITIONS = ["clean", "dense", "merged", "multiheader", "rotated", "noisy",
              "blurry", "jpeg"]


class Table:
    """Cell model: every visible cell knows its anchor and span."""

    def __init__(self, nrows, ncols, title):
        self.nrows, self.ncols, self.title = nrows, ncols, title
        self.cells = []          # dict(r, c, rs, cs, text)
        self.occupied = set()

    def add(self, r, c, text, rs=1, cs=1):
        for k in range(rs):
            for j in range(cs):
                self.occupied.add((r + k, c + j))
        self.cells.append(dict(r=r, c=c, rs=rs, cs=cs, text=str(text)))

    def fill(self):
        return len(self.occupied) == self.nrows * self.ncols


def build_table(condition):
    dom = random.choice(list(DOMAINS))
    spec = DOMAINS[dom]
    title = random.choice(spec["titles"])

    if condition == "dense":
        ncol, nrow = random.randint(10, 14), random.randint(6, 10)
    elif condition == "multiheader":
        ncol, nrow = random.randint(4, 6), random.randint(3, 8)
    elif condition == "merged":
        ncol, nrow = random.randint(3, 6), random.randint(4, 8)
    else:
        ncol, nrow = random.randint(3, 6), random.randint(3, 8)

    cols = spec["cols"][:ncol]
    while len(cols) < ncol:
        cols.append(f"{random.choice(NUM_WORDS)}{len(cols) + 1}")

    body = []
    for _ in range(nrow):
        row = spec["row"]()[:ncol]
        while len(row) < ncol:
            row.append(str(random.randint(0, 999)))
        body.append(row)

    two_level = (condition == "multiheader" and ncol >= 4)
    n_head = 2 if two_level else 1
    t = Table(n_head + nrow, ncol, title)

    if two_level:
        groups = 2 if ncol < 8 else 3
        per = math.ceil(ncol / groups)
        c = 0
        g = 0
        while c < ncol:
            span = min(per, ncol - c)
            t.add(0, c, f"第{g + 1}组", 1, span)
            c += span
            g += 1
        for c in range(ncol):
            t.add(1, c, f"{random.choice(NUM_WORDS)}{c + 1}")
    else:
        for c in range(ncol):
            t.add(0, c, cols[c])

    for r in range(nrow):
        for c in range(ncol):
            t.add(n_head + r, c, body[r][c])

    if condition == "merged":
        # merge the first column over 2-3 consecutive body rows, twice
        r = n_head
        done = 0
        while r < n_head + nrow - 1 and done < 2:
            span = min(random.randint(2, 3), n_head + nrow - r)
            orig = next((x["text"] for x in t.cells if x["c"] == 0 and x["r"] == r), "")
            t.cells = [x for x in t.cells
                       if not (x["c"] == 0 and r <= x["r"] < r + span)]
            for k in range(span):
                t.occupied.discard((r + k, 0))
            t.add(r, 0, orig or f"批次{r}", span, 1)
            r += span
            done += 1
    return t


def to_html(t):
    grid = {}
    for x in t.cells:
        grid[(x["r"], x["c"])] = x
    out = ["<table>"]
    for r in range(t.nrows):
        out.append("<tr>")
        for c in range(t.ncols):
            x = grid.get((r, c))
            if x is None:
                continue
            a = ""
            if x["rs"] > 1:
                a += f' rowspan="{x["rs"]}"'
            if x["cs"] > 1:
                a += f' colspan="{x["cs"]}"'
            safe = x["text"].replace("&", "&amp;").replace("<", "&lt;")
            out.append(f"<td{a}>{safe}</td>")
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def get_font(size):
    for name in FONT_CANDIDATES:
        p = os.path.join(FONT_DIR, name)
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    raise RuntimeError("CJK font not found")


def text_w(draw, text, font):
    if not text:
        return 0
    b = draw.textbbox((0, 0), text, font=font)
    return b[2] - b[0]


def render(t, condition):
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    fs = 14 if condition == "dense" else 24

    for _ in range(12):
        font = get_font(fs)
        pad = max(6, int(fs * 0.55))
        col_w = [max(fs * 2.2, fs * 1.4) for _ in range(t.ncols)]
        for x in t.cells:
            need = (text_w(probe, x["text"], font) + 2 * pad) / x["cs"]
            if need > col_w[x["c"]]:
                col_w[x["c"]] = need
        total = sum(col_w) + 2 * pad
        if total <= 1500 or fs <= 11:
            break
        fs -= 1

    cell_h = int(fs * 1.95)
    title_font = get_font(max(14, int(fs * 1.15)))
    top = pad + int(fs * 1.9)
    W = int(sum(col_w) + 2 * pad)
    H = int(top + t.nrows * cell_h + pad)

    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((W / 2, pad), t.title, font=title_font, fill=(0, 0, 0), anchor="mt")

    xs = [pad]
    for w in col_w:
        xs.append(xs[-1] + w)
    y0 = top

    def rect_of(x):
        x1 = xs[x["c"]]
        x2 = xs[min(x["c"] + x["cs"], t.ncols)]
        y1 = y0 + x["r"] * cell_h
        y2 = y0 + min(x["r"] + x["rs"], t.nrows) * cell_h
        return x1, y1, x2, y2

    # Borders are drawn per cell so that merged cells carry no internal rules.
    for x in t.cells:
        x1, y1, x2, y2 = rect_of(x)
        d.rectangle([x1, y1, x2, y2], outline=(0, 0, 0), width=2)
    d.rectangle([pad, y0, xs[-1], y0 + t.nrows * cell_h], outline=(0, 0, 0), width=3)

    for x in t.cells:
        x1, y1, x2, y2 = rect_of(x)
        size = fs
        while size > 8:
            f2 = get_font(size)
            if text_w(d, x["text"], f2) <= (x2 - x1) - 6:
                break
            size -= 1
        f2 = get_font(size)
        d.text(((x1 + x2) / 2, (y1 + y2) / 2), x["text"], font=f2,
               fill=(0, 0, 0), anchor="mm")
    return img


def degrade(img, condition, rng):
    if condition == "rotated":
        ang = rng.choice([-1, 1]) * rng.uniform(2.5, 7.0)
        img = img.rotate(ang, expand=True, fillcolor=(255, 255, 255),
                         resample=Image.BICUBIC)
    elif condition == "noisy":
        arr = np.asarray(img).astype(np.int16)
        rs = np.random.default_rng(rng.randint(0, 1 << 30))
        arr = arr + rs.normal(0, 14, arr.shape)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    elif condition == "blurry":
        w, h = img.size
        img = img.resize((max(1, w // 3), max(1, h // 3)), Image.BILINEAR)
        img = img.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.5))
    elif condition == "jpeg":
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=20)
        buf.seek(0)
        img = Image.open(buf).convert("RGB")
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-condition", type=int, default=60)
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    random.seed(args.seed)
    img_dir = os.path.join(OUT, "images")
    gt_dir = os.path.join(OUT, "gt")
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(gt_dir, exist_ok=True)

    manifest = []
    for ci, cond in enumerate(CONDITIONS):
        for i in range(args.per_condition):
            random.seed(args.seed * 1000 + ci * 7919 + i)
            t = build_table(cond)
            assert t.fill(), f"cell model not complete for {cond}"
            img = render(t, cond)
            img = degrade(img, cond, random.Random(i))
            sid = f"{cond}_{i:03d}"
            img.save(os.path.join(img_dir, sid + ".png"))
            with open(os.path.join(gt_dir, sid + ".html"), "w", encoding="utf-8") as fh:
                fh.write(to_html(t))
            manifest.append(dict(id=sid, condition=cond,
                                 n_rows=t.nrows, n_cols=t.ncols,
                                 n_cells=len(t.cells),
                                 image=f"images/{sid}.png", gt=f"gt/{sid}.html"))
        print(f"{cond:12s} {args.per_condition} written", flush=True)

    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(n=len(manifest), conditions=CONDITIONS, items=manifest),
                  fh, ensure_ascii=False, indent=1)
    print("total:", len(manifest))


if __name__ == "__main__":
    main()
