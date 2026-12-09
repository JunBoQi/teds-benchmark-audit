# -*- coding: utf-8 -*-
"""
Model runner for the Chinese table benchmark.

Calls the configured vision-language models on every image and stores the raw
output plus the parsed scores. Resumable: already-scored items are skipped.

Environment variables
    DASHSCOPE_API_KEY   for Qwen2.5-VL (Alibaba Cloud, OpenAI-compatible mode)
    OPENAI_API_KEY      for GPT-4o
    GEMINI_API_KEY      for Gemini 1.5/2.x

Examples
    python run_models.py --models qwen --limit 8 --dry-run
    python run_models.py --models qwen --conditions clean merged --parallel 4
    python run_models.py --models gpt4o gemini --all

Cost note: at the time of writing, one 800x600 table image costs roughly
0.002-0.01 USD on Qwen2.5-VL and 0.005-0.02 USD on GPT-4o. 480 images with
three prompts is therefore in the range of 10-40 USD.
"""
import os
import re
import io
import json
import time
import base64
import argparse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

from metrics import score

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "results")
RAW = os.path.join(OUT, "raw")
os.makedirs(RAW, exist_ok=True)

SYSTEM = ("You are a precise document parser. You output only the requested "
          "structure, with no explanation, no preamble and no code fences.")

PROMPTS = {
    "p1_html": "Extract the table in this image. Output the result as an HTML "
               "<table> element. Preserve every cell exactly as printed.",
    "p2_markdown": "Convert the table in this image to a Markdown table. "
                   "Output only the table.",
    "p3_merge": "Extract the table in this image as HTML. If two or more cells "
                "are merged, represent the merge with the rowspan and colspan "
                "attributes. Do not repeat merged text in the covered cells.",
    "p4_fewshot": ("You will convert a table image into HTML.\n"
                   "Example output format:\n"
                   "<table><tr><td>姓名</td><td>分数</td></tr>"
                   "<tr><td>张三</td><td>88</td></tr></table>\n"
                   "Now convert the table in the image. Output only the HTML."),
}


# ------------------------------------------------------------------ utils
def b64(path):
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode()


def strip_fences(text):
    text = re.sub(r"```[a-zA-Z]*\n?", "", text)
    return text.replace("```", "").strip()


def extract_html(text):
    m = re.search(r"<table.*?</table>", text, re.S | re.I)
    return m.group(0) if m else None


def extract_md(text):
    lines = [l for l in text.splitlines() if l.strip().startswith("|")]
    return "\n".join(lines) if len(lines) >= 2 else None


def post_json(url, payload, headers, timeout=120):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers=dict({"Content-Type": "application/json"}, **headers))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


# ------------------------------------------------------------------ models
def call_qwen(img_path, prompt, model="qwen2.5-vl-72b-instruct"):
    key = os.environ.get("DASHSCOPE_API_KEY")
    if not key:
        raise RuntimeError("DASHSCOPE_API_KEY not set")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": [
                {"type": "image_url",
                 "image_url": {"url": f"data:image/png;base64,{b64(img_path)}"}},
                {"type": "text", "text": prompt},
            ]},
        ],
        "temperature": 0.0,
        "max_tokens": 3000,
    }
    out = post_json("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                    payload, {"Authorization": f"Bearer {key}"})
    return out["choices"][0]["message"]["content"]


def call_gpt(img_path, prompt, model="gpt-4o"):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY not set")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/png;base64,{b64(img_path)}"}},
            ]},
        ],
        "temperature": 0.0,
        "max_tokens": 3000,
    }
    out = post_json("https://api.openai.com/v1/chat/completions",
                    payload, {"Authorization": f"Bearer {key}"})
    return out["choices"][0]["message"]["content"]


def call_gemini(img_path, prompt, model="gemini-2.0-flash"):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    payload = {"contents": [{"parts": [
        {"text": prompt},
        {"inline_data": {"mime_type": "image/png", "data": b64(img_path)}},
    ]}]}
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent?key={key}")
    out = post_json(url, payload, {})
    return out["candidates"][0]["content"]["parts"][0]["text"]


ADAPTERS = {
    "qwen": call_qwen,
    "gpt4o": call_gpt,
    "gemini": call_gemini,
    "qwen7b": lambda p, q: call_qwen(p, q, "qwen2.5-vl-7b-instruct"),
}


# ------------------------------------------------------------------ driver
def load_manifest():
    with open(os.path.join(DATA, "manifest.json"), encoding="utf-8") as fh:
        return json.load(fh)


def result_path(model, prompt):
    return os.path.join(OUT, f"results_{model}_{prompt}.csv")


def already_done(model, prompt):
    p = result_path(model, prompt)
    if not os.path.exists(p):
        return set()
    done = set()
    import csv
    with open(p, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            done.add(row["id"])
    return done


def run_one(model, prompt_key, item, retries=3):
    img = os.path.join(DATA, item["image"])
    with open(os.path.join(DATA, item["gt"]), encoding="utf-8") as fh:
        gt_html = fh.read()
    last = None
    for attempt in range(retries):
        try:
            raw = ADAPTERS[model](img, PROMPTS[prompt_key])
            text = strip_fences(raw)
            pred_html = extract_html(text)
            pred_md = None if pred_html else extract_md(text)
            sc = score(pred_html=pred_html, pred_md=pred_md, gt_html=gt_html)
            sc.update(id=item["id"], condition=item["condition"],
                      model=model, prompt=prompt_key,
                      format="html" if pred_html else ("markdown" if pred_md else "none"),
                      raw=raw.replace("\n", " ")[:2000])
            return sc
        except Exception as e:            # rate limit, timeout, malformed json
            last = e
            time.sleep(2 ** attempt * 1.5)
    raise RuntimeError(f"{item['id']} failed: {last}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["qwen"])
    ap.add_argument("--prompts", nargs="+", default=list(PROMPTS))
    ap.add_argument("--conditions", nargs="+", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--parallel", type=int, default=4)
    ap.add_argument("--dry-run", action="store_true",
                    help="score a trivial empty prediction to check the plumbing")
    args = ap.parse_args()

    man = load_manifest()
    items = man["items"]
    if args.conditions:
        items = [i for i in items if i["condition"] in args.conditions]
    if args.limit:
        items = items[: args.limit]

    for model in args.models:
        if model not in ADAPTERS:
            print(f"unknown model {model}, skipping")
            continue
        for pk in args.prompts:
            done = already_done(model, pk)
            todo = [i for i in items if i["id"] not in done]
            print(f"{model}/{pk}: {len(done)} done, {len(todo)} to go", flush=True)
            if args.dry_run:
                for it in todo[:3]:
                    print("   would call", it["id"], it["condition"])
                continue
            if not todo:
                continue
            import csv
            path = result_path(model, pk)
            new_file = not os.path.exists(path)
            fields = ["id", "condition", "model", "prompt", "format", "teds",
                      "teds_s", "cell_p", "cell_r", "cell_f1", "content_acc",
                      "n_gt", "n_pred", "raw"]
            with open(path, "a", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=fields)
                if new_file:
                    w.writeheader()
                with ThreadPoolExecutor(max_workers=args.parallel) as ex:
                    futs = {ex.submit(run_one, model, pk, it): it for it in todo}
                    for k, f in enumerate(as_completed(futs), 1):
                        try:
                            w.writerow({key: f.result().get(key) for key in fields})
                            fh.flush()
                        except Exception as e:
                            print("  FAIL", futs[f]["id"], e)
                        if k % 20 == 0:
                            print(f"   {k}/{len(todo)}", flush=True)
    print("done")


if __name__ == "__main__":
    main()
