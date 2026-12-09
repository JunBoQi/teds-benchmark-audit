# How much structure does a TEDS score hide?

A controlled Chinese table benchmark, and a diagnostic study of the metric the field
uses to evaluate vision-language models on table parsing.

> **Status.** Manuscript in preparation. This work has not yet been peer reviewed. The repository is published so that the claims can be checked and the analysis re-run before submission.

## Result

Corrupt characters in a reference table without touching the grid. TEDS-S, which
scores structure only, stays at **1.000**; TEDS falls to **0.602** at 50% of cells
corrupted. A pure recognition failure is therefore indistinguishable from a
structural one.

| Failure mode | TEDS |
|---|---|
| Perfect output | 1.000 |
| Every merged cell flattened | 0.986 |
| One extra row | 0.875 |
| Text only, no structure (classical OCR) | 0.396 |
| Perfect grid, randomised text | 0.199 |
| Empty response | 0.027 |

## Reproduce

```bash
pip install -r requirements.txt
python gen_benchmark.py --per-condition 60     # 480 images + HTML ground truth
python diagnose.py                             # the corruption study
python figures.py
```

The generator is deterministic given its seed, so the full corpus is reproduced
exactly. Only a 48-image stratified sample is committed, to keep the repository
small; `diagnose.py` runs on whatever subset is present.

An empty response does not score zero: the root node still matches, so the floor is
one over the number of nodes and depends on table size.

## Extending to models

`run_models.py` provides adapters for an OpenAI-compatible vision endpoint and is
resumable. **No model results are included**, because the account used during
development ran out of credit mid-experiment. The paper's claims about the metric do
not depend on them.

## Layout

```
gen_benchmark.py  the generator: cell model -> image + exact HTML reference
metrics.py        TEDS, TEDS-S, cell F1, content accuracy; HTML and Markdown parsers
diagnose.py       dataset statistics and the eight-operator corruption study
figures.py        the figures
run_models.py     adapters and driver for vision-language models
data/             manifest, 48 sample images and their references
results/          the corruption sweep, dataset statistics, the TEDS floor
manuscript/       the manuscript
```

## Limitations

The benchmark is synthetic: tables rendered from a cell model, with exact references.
That is an advantage for the corruption study and not a substitute for a
human-annotated evaluation set. The vocabulary covers eight genres and is narrow.

## Citation and license

See `CITATION.cff`. Code is MIT; generated images and references are CC BY 4.0.
