# -*- coding: utf-8 -*-
"""
Evaluation metrics for table structure recognition.

Implements:
  * TEDS / TEDS-S  - tree edit distance between the HTML trees of prediction
                     and ground truth (Zhang-Shasha), normalised by tree size.
  * Cell P/R/F1    - exact (row, col, rowspan, colspan) match on the grid.
  * Content acc.   - normalised string match on structurally matched cells.

The parser accepts HTML and Markdown (the two formats VLMs emit in practice)
and reduces both to the same grid representation.
"""
import re
import unicodedata
from html.parser import HTMLParser


# ------------------------------------------------------------------ text
def norm_text(s):
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    s = s.replace("\u3000", " ")
    s = re.sub(r"\s+", "", s)
    return s.strip().lower()


# ------------------------------------------------------------------ HTML
class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []            # list of list of dict
        self._cur_row = None
        self._cur_cell = None
        self._buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self._cur_row = []
        elif tag in ("td", "th"):
            self._cur_cell = dict(
                rs=int(a.get("rowspan") or 1),
                cs=int(a.get("colspan") or 1),
                text="",
            )
            self._buf = []
        elif tag == "br" and self._cur_cell is not None:
            self._buf.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cur_cell is not None:
            self._cur_cell["text"] = "".join(self._buf)
            if self._cur_row is None:
                self._cur_row = []
            self._cur_row.append(self._cur_cell)
            self._cur_cell = None
        elif tag == "tr" and self._cur_row is not None:
            self.rows.append(self._cur_row)
            self._cur_row = None

    def handle_data(self, data):
        if self._cur_cell is not None:
            self._buf.append(data)


def parse_html_table(html):
    p = _TableParser()
    p.feed(html or "")
    return _place(p.rows)


def parse_markdown_table(md):
    """Parse the first Markdown pipe table in a string."""
    if not md:
        return {}, 0, 0
    lines = [l.strip() for l in md.splitlines() if l.strip()]
    blocks = []
    cur = []
    for l in lines:
        if l.startswith("|") and l.count("|") >= 2:
            cur.append(l)
        else:
            if len(cur) >= 2:
                blocks.append(cur)
            cur = []
    if len(cur) >= 2:
        blocks.append(cur)
    if not blocks:
        return {}, 0, 0
    rows = []
    for l in blocks[0]:
        if re.fullmatch(r"\|?[\s:\-|]+\|?", l) and "-" in l:
            continue
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        rows.append([dict(rs=1, cs=1, text=c) for c in cells])
    return _place(rows)


def _place(rows):
    """Rows of cells -> grid dict {(r,c): cell} plus (nrows, ncols)."""
    grid = {}
    r = 0
    maxc = 0
    for row in rows:
        c = 0
        for cell in row:
            while (r, c) in grid:
                c += 1
            rs = max(1, int(cell.get("rs", 1)))
            cs = max(1, int(cell.get("cs", 1)))
            cell = dict(cell, r=r, c=c, rs=rs, cs=cs,
                        text=norm_text(cell.get("text", "")))
            grid[(r, c)] = cell
            for k in range(rs):
                for j in range(cs):
                    if (k, j) != (0, 0):
                        grid.setdefault((r + k, c + j), None)
            c += cs
            maxc = max(maxc, c)
        r += 1
    nrows = r
    ncols = maxc
    # recompute ncols from occupancy
    if grid:
        ncols = max(c for (_, c) in grid.keys()) + 1
    return grid, nrows, ncols


# ------------------------------------------------------------------ tree
def build_tree(grid):
    """table -> tr -> td, post-order numbering as required by Zhang-Shasha."""
    nodes = [None]          # 1-based
    children = {}
    label = {}

    def add(lab):
        nodes.append(None)
        i = len(nodes) - 1
        label[i] = lab
        children[i] = []
        return i

    root = add(("table",))
    nrows = max((r for r, _ in grid.keys()), default=-1) + 1
    ncols = max((c for _, c in grid.keys()), default=-1) + 1
    anchors = {(cell["r"], cell["c"]): cell for cell in grid.values() if cell}
    for r in range(nrows):
        tr = add(("tr",))
        children[root].append(tr)
        for c in range(ncols):
            cell = anchors.get((r, c))
            if cell is None:
                continue
            td = add(("td", cell["rs"], cell["cs"], cell["text"]))
            children[tr].append(td)

    # post-order
    order = []
    leftmost = {}

    def dfs(n, stack):
        leftmost[n] = len(order)
        for ch in children[n]:
            dfs(ch, stack)
        order.append(n)

    dfs(root, [])
    post = {node: i + 1 for i, node in enumerate(order)}
    n = len(order)
    lm = [0] * (n + 1)
    lab = [None] * (n + 1)
    for node, i in post.items():
        lm[i] = leftmost[node] + 1
        lab[i] = label[node]
    # parent chain is implicit; keyroots = nodes with no left-sibling ancestor
    keyroots = {}
    for node, i in post.items():
        keyroots[lm[i]] = i
    return dict(n=n, lm=lm, lab=lab, keyroots=sorted(keyroots.values()))


def _delta(a, b, structure_only):
    if a[0] != b[0]:
        return 1
    if a[0] == "td":
        if a[1] != b[1] or a[2] != b[2]:
            return 1
        if structure_only:
            return 0
        return 0 if a[3] == b[3] else 1
    return 0


def tree_edit_distance(t1, t2, structure_only=False):
    n1, n2 = t1["n"], t2["n"]
    if n1 == 0:
        return n2
    if n2 == 0:
        return n1
    td = [[0] * (n2 + 1) for _ in range(n1 + 1)]
    fd = [[0] * (n2 + 1) for _ in range(n1 + 1)]
    for i in t1["keyroots"]:
        li = t1["lm"][i]
        for j in t2["keyroots"]:
            lj = t2["lm"][j]
            fd[li - 1][lj - 1] = 0
            for di in range(li, i + 1):
                fd[di][lj - 1] = fd[di - 1][lj - 1] + 1
            for dj in range(lj, j + 1):
                fd[li - 1][dj] = fd[li - 1][dj - 1] + 1
            for di in range(li, i + 1):
                for dj in range(lj, j + 1):
                    if t1["lm"][di] == li and t2["lm"][dj] == lj:
                        fd[di][dj] = min(
                            fd[di - 1][dj] + 1,
                            fd[di][dj - 1] + 1,
                            fd[di - 1][dj - 1] + _delta(t1["lab"][di], t2["lab"][dj], structure_only),
                        )
                        td[di][dj] = fd[di][dj]
                    else:
                        fd[di][dj] = min(
                            fd[di - 1][dj] + 1,
                            fd[di][dj - 1] + 1,
                            fd[t1["lm"][di] - 1][t2["lm"][dj] - 1] + td[di][dj],
                        )
    return td[n1][n2]


def teds(pred_grid, gt_grid):
    t1, t2 = build_tree(gt_grid), build_tree(pred_grid)
    d = tree_edit_distance(t1, t2)
    return max(0.0, 1.0 - d / max(t1["n"], t2["n"]))


def teds_s(pred_grid, gt_grid):
    t1, t2 = build_tree(gt_grid), build_tree(pred_grid)
    d = tree_edit_distance(t1, t2, structure_only=True)
    return max(0.0, 1.0 - d / max(t1["n"], t2["n"]))


def cell_scores(pred_grid, gt_grid):
    """Exact structural match on (r,c,rs,cs); content checked on matches."""
    gt_cells = {k: v for k, v in gt_grid.items() if v}
    pr_cells = {k: v for k, v in pred_grid.items() if v}
    tp = 0
    content_ok = 0
    for k, g in gt_cells.items():
        p = pr_cells.get(k)
        if p is not None and p["rs"] == g["rs"] and p["cs"] == g["cs"]:
            tp += 1
            if p["text"] == g["text"]:
                content_ok += 1
    prec = tp / max(len(pr_cells), 1)
    rec = tp / max(len(gt_cells), 1)
    f1 = 2 * prec * rec / max(prec + rec, 1e-9)
    return dict(cell_p=prec, cell_r=rec, cell_f1=f1,
                content_acc=content_ok / max(tp, 1),
                n_gt=len(gt_cells), n_pred=len(pr_cells))


def score(pred_html=None, pred_md=None, gt_html=None):
    gt_grid, _, _ = parse_html_table(gt_html)
    if pred_html:
        pg, _, _ = parse_html_table(pred_html)
    elif pred_md:
        pg, _, _ = parse_markdown_table(pred_md)
    else:
        pg, _, _ = {}, 0, 0
    out = dict(teds=teds(pg, gt_grid), teds_s=teds_s(pg, gt_grid))
    out.update(cell_scores(pg, gt_grid))
    return out
