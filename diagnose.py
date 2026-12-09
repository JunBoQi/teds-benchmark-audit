# -*- coding: utf-8 -*-
"""
Diagnostic experiments on the generated benchmark.

Everything here is computed from the ground-truth tables themselves by
applying controlled corruption operators, so it requires no model calls.

Outputs
  results_diag.csv      metric response per operator and intensity
  dataset_stats.csv     per-condition table statistics
  json/diag.json        aggregate summaries used by the manuscript
"""
import os
import json
import csv
import random
import statistics as st
from collections import defaultdict

from metrics import _TableParser, _place, teds, teds_s, cell_scores, norm_text

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "results")
os.makedirs(OUT, exist_ok=True)

INTENSITIES = [5, 10, 20, 30, 50]
OPS = ["char_error", "cell_blank", "row_drop", "col_drop", "row_dup",
       "span_flatten", "text_scramble", "ocr_text"]


def rows_of(html):
    p = _TableParser()
    p.feed(html or "")
    return [list(r) for r in p.rows]


def grid_of(rows):
    g, nr, nc = _place(rows)
    return g, nr, nc


def clone(rows):
    return [[dict(c) for c in r] for r in rows]


# ---------------------------------------------------------------- operators
def op_char_error(rows, rate, rng):
    out = clone(rows)
    cells = [c for r in out if r for c in r if c["text"].strip()]
    k = max(1, int(len(cells) * rate / 100))
    for c in rng.sample(cells, min(k, len(cells))):
        s = list(c["text"])
        idx = [i for i, ch in enumerate(s) if ch.isdigit()]
        if idx:
            i = rng.choice(idx)
            s[i] = str((int(s[i]) + rng.randint(1, 9)) % 10)
        elif s:
            s[rng.randrange(len(s))] = rng.choice("的一是在不了有和人这中")
        c["text"] = "".join(s)
    return out


def op_cell_blank(rows, rate, rng):
    out = clone(rows)
    cells = [c for r in out if r for c in r if c["text"].strip()]
    k = max(1, int(len(cells) * rate / 100))
    for c in rng.sample(cells, min(k, len(cells))):
        c["text"] = ""
    return out


def _k(n, rate, rng):
    """Stochastic rounding so that small tables still give a smooth curve."""
    exact = n * rate / 100.0
    floor = int(exact)
    return min(n, floor + (1 if rng.random() < exact - floor else 0))


def op_row_drop(rows, rate, rng):
    out = clone(rows)
    n = len(out)
    k = _k(max(0, n - 1), rate, rng)
    if k == 0:
        return out
    drop = set(rng.sample(range(n), min(k, n - 1)))
    return [r for i, r in enumerate(out) if i not in drop]


def op_col_drop(rows, rate, rng):
    out = clone(rows)
    ncol = max((sum(c["cs"] for c in r) for r in out), default=0)
    k = _k(max(0, ncol - 1), rate, rng)
    if k == 0:
        return out
    drop = set(rng.sample(range(ncol), min(k, ncol - 1)))
    new = []
    for r in out:
        acc = []
        col = 0
        for c in r:
            keep_span = sum(1 for j in range(col, col + c["cs"]) if j not in drop)
            if keep_span:
                acc.append(dict(c, cs=keep_span))
            col += c["cs"]
        new.append(acc)
    return new


def op_row_dup(rows, rate, rng):
    out = clone(rows)
    n = len(out)
    k = max(1, _k(n, rate, rng))
    for _ in range(k):
        i = rng.randrange(n)
        out.insert(i, clone([out[i]])[0])
    return out


def op_span_flatten(rows, rate, rng):
    """Expand colspan into separate cells - the classic VLM merge error."""
    out = clone(rows)
    new = []
    for r in out:
        acc = []
        for c in r:
            if c["cs"] > 1:
                acc.append(dict(c, cs=1))
                for _ in range(c["cs"] - 1):
                    acc.append(dict(rs=1, cs=1, text=""))
            else:
                acc.append(c)
        new.append(acc)
    return new


def op_text_scramble(rows, rate, rng):
    out = clone(rows)
    for r in out:
        for c in r:
            if c["text"].strip():
                c["text"] = "".join(rng.choice("0123456789") for _ in c["text"])
    return out


def op_ocr_text(rows, rate, rng):
    """What a text-only OCR pipeline returns: every cell as one line, in reading order."""
    out = []
    for r in rows:
        for c in r:
            if c["text"].strip():
                out.append([dict(rs=1, cs=1, text=c["text"])])
    return out


OPS_FN = dict(ocr_text=op_ocr_text, char_error=op_char_error, cell_blank=op_cell_blank,
              row_drop=op_row_drop, col_drop=op_col_drop,
              row_dup=op_row_dup, span_flatten=op_span_flatten,
              text_scramble=op_text_scramble)


def evaluate(pred_rows, gt_rows):
    pg, _, _ = grid_of(pred_rows)
    gg, _, _ = grid_of(gt_rows)
    r = dict(teds=teds(pg, gg), teds_s=teds_s(pg, gg))
    r.update(cell_scores(pg, gg))
    return r


def main():
    with open(os.path.join(DATA, "manifest.json"), encoding="utf-8") as fh:
        man = json.load(fh)

    # ---------------- dataset statistics
    stats = defaultdict(list)
    for it in [i for i in man["items"]
               if os.path.exists(os.path.join(DATA, i["gt"]))]:
        with open(os.path.join(DATA, it["gt"]), encoding="utf-8") as fh:
            html = fh.read()
        rows = rows_of(html)
        g, nr, nc = grid_of(rows)
        n_cells = sum(1 for v in g.values() if v)
        n_spans = sum(1 for v in g.values() if v and (v["rs"] > 1 or v["cs"] > 1))
        import PIL.Image as I
        w, h = I.open(os.path.join(DATA, it["image"])).size
        stats[it["condition"]].append(
            dict(rows=nr, cols=nc, cells=n_cells, spans=n_spans,
                 w=w, h=h, px=w * h))

    stat_rows = []
    for cond in man["conditions"]:
        s = stats[cond]
        stat_rows.append(dict(
            condition=cond, n=len(s),
            rows=round(st.mean(x["rows"] for x in s), 2),
            cols=round(st.mean(x["cols"] for x in s), 2),
            cells=round(st.mean(x["cells"] for x in s), 1),
            spans=round(st.mean(x["spans"] for x in s), 2),
            width=round(st.mean(x["w"] for x in s)),
            height=round(st.mean(x["h"] for x in s)),
        ))
    with open(os.path.join(OUT, "dataset_stats.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(stat_rows[0].keys()))
        w.writeheader()
        w.writerows(stat_rows)
    for r in stat_rows:
        print(r)

    # ---------------- corruption response
    have = [it for it in man["items"]
            if os.path.exists(os.path.join(DATA, it["image"]))]
    sample = have[::6] if len(have) >= 24 else have   # sample keeps runtime sane
    print(f"images present: {len(have)} of {len(man['items'])}")
    print(f"\ncorruption sweep over {len(sample)} tables x {len(OPS)} operators")

    recs = []
    base = []
    for it in sample:
        with open(os.path.join(DATA, it["gt"]), encoding="utf-8") as fh:
            gt_rows = rows_of(fh.read())
        r = evaluate(gt_rows, gt_rows)
        base.append(r)

    for op in OPS:
        if op in ("span_flatten", "text_scramble", "ocr_text"):
            intensities = [100]
        else:
            intensities = INTENSITIES
        for inten in intensities:
            vals = []
            for k, it in enumerate(sample):
                rng = random.Random(hash((op, inten, it["id"])) & 0xFFFF)
                with open(os.path.join(DATA, it["gt"]), encoding="utf-8") as fh:
                    gt_rows = rows_of(fh.read())
                pred = OPS_FN[op](gt_rows, inten, rng)
                vals.append(evaluate(pred, gt_rows))
            rec = dict(operator=op, intensity=inten,
                       teds=st.mean(v["teds"] for v in vals),
                       teds_s=st.mean(v["teds_s"] for v in vals),
                       cell_f1=st.mean(v["cell_f1"] for v in vals),
                       content=st.mean(v["content_acc"] for v in vals))
            recs.append(rec)
            print(f"  {op:14s} {inten:3d}%  TEDS={rec['teds']:.3f} "
                  f"TEDS-S={rec['teds_s']:.3f} cellF1={rec['cell_f1']:.3f} "
                  f"content={rec['content']:.3f}", flush=True)

    with open(os.path.join(OUT, "results_diag.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(recs[0].keys()))
        w.writeheader()
        w.writerows(recs)

    # ---------------- TEDS floor as a function of table size
    floor = []
    for it in [i for i in man["items"]
               if os.path.exists(os.path.join(DATA, i["gt"]))]:
        with open(os.path.join(DATA, it["gt"]), encoding="utf-8") as fh:
            rows = rows_of(fh.read())
        g, _, _ = grid_of(rows)
        n_nodes = sum(1 for v in g.values() if v) + 1 + len([1 for r in rows])
        # empty prediction: single "table" node
        nt = n_nodes
        floor.append(dict(cells=sum(1 for v in g.values() if v), nodes=nt,
                          teds_empty=(1.0 - (nt - 1) / nt)))
    floor.sort(key=lambda x: x["nodes"])
    with open(os.path.join(OUT, "teds_floor.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["cells", "nodes", "teds_empty"])
        w.writeheader()
        w.writerows(floor)

    summary = dict(
        n_tables=len(man["items"]),
        conditions=man["conditions"],
        baseline_teds=st.mean(b["teds"] for b in base),
        mean_cells=st.mean(x["cells"] for x in stat_rows),
        mean_spans=st.mean(x["spans"] for x in stat_rows),
        teds_empty_mean=st.mean(x["teds_empty"] for x in floor),
        teds_empty_min=min(x["teds_empty"] for x in floor),
        teds_empty_max=max(x["teds_empty"] for x in floor),
    )
    with open(os.path.join(OUT, "diag.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)
    print("\n", summary)


if __name__ == "__main__":
    main()
