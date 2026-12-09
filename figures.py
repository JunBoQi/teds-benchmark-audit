# -*- coding: utf-8 -*-
"""Figures for the table-structure benchmark paper."""
import os
import csv
import json
from collections import defaultdict

from charts import Canvas

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
FIG = os.path.join(HERE, "figures")
os.makedirs(FIG, exist_ok=True)

C = {"char_error": "#1F3A5F", "cell_blank": "#B3541E", "row_drop": "#2E7D5B",
     "col_drop": "#8B5E9E", "row_dup": "#C9A227", "span_flatten": "#7A7A7A",
     "text_scramble": "#A03030", "ocr_text": "#3C7A9E"}


def load_diag():
    rows = []
    with open(os.path.join(RES, "results_diag.csv"), encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            for k in ("teds", "teds_s", "cell_f1", "content"):
                r[k] = float(r[k])
            r["intensity"] = int(r["intensity"])
            rows.append(r)
    return rows


def fig_curves(rows):
    ops = ["char_error", "cell_blank", "row_drop", "col_drop", "row_dup"]
    cv = Canvas(980, 520)
    cv.axes((0, 55), (0.45, 1.02), [0, 10, 20, 30, 40, 50], [0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
            "Cells corrupted (% of table)", "TEDS",
            yfmt="{:.2f}", xfmt="{:.0f}",
            title="TEDS falls smoothly with cell-level corruption")
    cv.d.line([cv.X(0, (0, 55)), cv.Y(1.0, (0.45, 1.02)), cv.X(55, (0, 55)), cv.Y(1.0, (0.45, 1.02))],
              fill=(220, 220, 220), width=1)
    for op in ops:
        pts = sorted((r["intensity"], r["teds"]) for r in rows if r["operator"] == op)
        xs = [0] + [p[0] for p in pts]
        ys = [1.0] + [p[1] for p in pts]
        cv.line(xs, ys, (0, 55), (0.45, 1.02), C[op], width=2)
        cv.markers(xs[1:], ys[1:], (0, 55), (0.45, 1.02), C[op], r=3)
    cv.legend([(o.replace("_", " "), C[o], False) for o in ops], "br")
    cv.finish(os.path.join(FIG, "fig1_teds_curve.png"), 980, 520)


def fig_split(rows):
    """TEDS vs TEDS-S for pure content corruption."""
    pts = sorted((r["intensity"], r["teds"], r["teds_s"])
                 for r in rows if r["operator"] == "char_error")
    cv = Canvas(760, 500)
    cv.axes((0, 55), (0.5, 1.0), [0, 10, 20, 30, 40, 50], [0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
            "Cells with a corrupted character (%)", "Score",
            yfmt="{:.2f}", xfmt="{:.0f}",
            title="Structure is perfect, yet TEDS drops to 0.60")
    cv.line([0] + [p[0] for p in pts], [1.0] + [p[1] for p in pts],
            (0, 55), (0.5, 1.0), "#1F3A5F", width=2)
    cv.markers([p[0] for p in pts], [p[1] for p in pts], (0, 55), (0.5, 1.0), "#1F3A5F", r=3)
    cv.line([0, 50], [1.0, 1.0], (0, 55), (0.5, 1.0), "#2E7D5B", width=2, dash=True)
    cv.legend([("TEDS", "#1F3A5F", False), ("TEDS-S (structure only)", "#2E7D5B", True)], "bl")
    cv.finish(os.path.join(FIG, "fig2_teds_vs_tedss.png"), 760, 500)


def fig_reference(rows):
    """Anchor points a reader can compare a reported TEDS against."""
    anchors = [("perfect\noutput", 1.000, "#2E7D5B")]
    for op, lab, col in [("span_flatten", "all merges\nflattened", "#7A7A7A"),
                         ("row_dup", "one extra\nrow", "#C9A227"),
                         ("ocr_text", "text only,\nno structure", "#3C7A9E"),
                         ("text_scramble", "perfect structure,\nwrong text", "#A03030")]:
        rs = [r for r in rows if r["operator"] == op]
        v = min(rs, key=lambda r: r["intensity"])["teds"]
        anchors.append((lab, v, col))
    anchors.append(("empty\noutput", 0.027, "#555555"))

    cv = Canvas(980, 480)
    cv.axes((0, len(anchors)), (0.0, 1.05), [], [0, 0.2, 0.4, 0.6, 0.8, 1.0],
            "", "TEDS", yfmt="{:.1f}",
            title="What different failure modes score on this benchmark")
    l, t, r, b = cv.box
    slot = (r - l) / len(anchors)
    base = cv.Y(0, (0, 1.05))
    for i, (lab, v, col) in enumerate(anchors):
        cx = l + slot * (i + 0.5)
        cv.d.rectangle([cx - slot * 0.26, cv.Y(v, (0, 1.05)), cx + slot * 0.26, base], fill=col)
        cv.d.text((cx, cv.Y(v, (0, 1.05)) - 16), f"{v:.2f}", font=None or cv.d.text and
                  __import__("charts")._font(12 * 3), fill="black", anchor="mb")
        for k, line in enumerate(lab.split("\n")):
            cv.d.text((cx, b + (12 + k * 14) * 3), line,
                      font=__import__("charts")._font(9 * 3), fill="black", anchor="mt")
    cv.finish(os.path.join(FIG, "fig3_anchors.png"), 980, 480)


def fig_composition():
    stats = []
    with open(os.path.join(RES, "dataset_stats.csv"), encoding="utf-8") as fh:
        stats = list(csv.DictReader(fh))
    cv = Canvas(980, 460)
    labels = [s["condition"] for s in stats]
    cells = [float(s["cells"]) for s in stats]
    cv.axes((0, len(stats)), (0, 120), [], [0, 20, 40, 60, 80, 100, 120],
            "", "Mean cells per table", yfmt="{:.0f}",
            title="Benchmark composition: eight controlled conditions")
    l, t, r, b = cv.box
    slot = (r - l) / len(stats)
    base = cv.Y(0, (0, 120))
    for i, s in enumerate(stats):
        cx = l + slot * (i + 0.5)
        v = float(s["cells"])
        cv.d.rectangle([cx - slot * 0.28, cv.Y(v, (0, 120)), cx + slot * 0.28, base],
                       fill="#1F3A5F")
        cv.d.text((cx, cv.Y(v, (0, 120)) - 14), f"{v:.0f}",
                  font=__import__("charts")._font(10 * 3), fill="black", anchor="mb")
        cv.d.text((cx, b + 12 * 3), s["condition"],
                  font=__import__("charts")._font(9 * 3), fill="black", anchor="mt")
        cv.d.text((cx, b + 26 * 3), f"{s['rows']}x{s['cols']}",
                  font=__import__("charts")._font(8 * 3), fill=(0x66, 0x66, 0x66), anchor="mt")
    cv.finish(os.path.join(FIG, "fig4_composition.png"), 980, 460)


if __name__ == "__main__":
    rows = load_diag()
    fig_curves(rows)
    fig_split(rows)
    fig_reference(rows)
    fig_composition()
    print("figures written to", FIG)
