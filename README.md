# How Much Structure Does a TEDS Score Hide? A Controlled Chinese Table Benchmark and a Diagnostic Analysis of the Metric Used to Evaluate Vision-Language Models

**Author:** Junbo Qi (College of Art and Information Engineering, Dalian Polytechnic University)

## About this Repository
This repository hosts the manuscript for a diagnostic audit of the TEDS metric used in table structure recognition. 

* **Manuscript:** [Manuscript_TableBench.docx](./Manuscript_TableBench.docx)

## Abstract
Vision-language models (VLMs) have become the default interface for turning table images into structured data, and their output is almost always summarised by a single number: TEDS. Because TEDS aggregates cell content and cell layout into one scalar, a score alone does not say whether a model failed at reading characters or at reconstructing the grid. 

We generated 480 table images across eight controlled conditions and applied eight corruption operators. With a perfect grid and up to 50% of characters corrupted, TEDS falls to 0.602 while structure-only TEDS (TEDS-S) remains 1.000. Flattening every merge in the corpus costs only 0.014 TEDS. We conclude that TEDS evaluations should report a structure-only score and cell-level F1 alongside the headline number.

**Keywords:** table structure recognition; vision-language models; TEDS; benchmark; evaluation metrics; document intelligence
