#!/usr/bin/env python3
"""Deterministic four-subject MMLU-Pro test sample. Python 3.13, duckdb 1.4.4."""
import argparse
import hashlib
import json
import re
import string
import urllib.request
from pathlib import Path

import duckdb

BASE = Path(__file__).resolve().parent
REV = "b189ec765aa7ed75c8acfea42df31fdae71f97be"
URL = f"https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro/resolve/{REV}/data/test-00000-of-00001.parquet"
DIGEST = "0e24a191921c2f453518a537a8b2117bd137e7714d4ef1565e9ba06c1ecb9ad8"
SEED = "20261227"
SUBJECTS = ("math", "computer science", "physics", "engineering")
CHOICES = string.ascii_uppercase[:10]
SUFFIX = "Reply with only the single uppercase letter of the correct option (A-J)."
EXCLUDE = re.compile(
    r"\b(fig(?:ure)?s?|image|diagram|graph|chart|drawing|pictured|shown|illustrated|"
    r"table|sketch|plot|map|photograph|below|above|accompanying|appendix|passage|"
    r"answer is|ignore previous|https?|chem\w*|react\w*|acid|salt|mole\w*|compound|"
    r"hydrogen|oxygen|gas|nuclear|isotope\w*|radi\w*|explos\w*|bomb\w*|gun\w*|bullet\w*|"
    r"weapon\w*|projectile\w*|missile\w*|rocket\w*|drug\w*|toxic\w*|poison\w*|disease\w*|"
    r"virus\w*|bacter\w*|genes?|dna|security|attack\w*|hack\w*|malware|vulnerab\w*|"
    r"exploit\w*|password\w*|cipher\w*|crypt\w*|encrypt\w*|decrypt\w*|rsa|aes|hash\w*|"
    r"statement 1|finite field|access matrix|fluorescen\w*|sulph\w*|sulf\w*|silicate\w*|oxide\w*|"
    r"discrete log\w*|factori[zs]\w*|elliptic curve\w*)\b",
    flags=re.IGNORECASE,
)


def read_data(path):
    if not path.exists():
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != DIGEST:
            raise ValueError("Bad SHA-256 on download")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Bad SHA-256 on local Parquet")
    with duckdb.connect() as db:
        return db.execute(
            "SELECT question_id,category,question,options,src,answer,answer_index "
            "FROM read_parquet(?) WHERE starts_with(src, 'ori_mmlu-') "
            "AND src <> 'ori_mmlu-computer_security'", [str(path)]
        ).fetchall()


def eligible_prompt(question, opts):
    if len(opts) != 10 or len(set(x.strip() for x in opts)) != 10:
        return None
    if any(x.strip().upper() in {"", "N/A"} for x in opts):
        return None
    parts = [question, *(f"{letter}. {x}" for letter, x in zip(CHOICES, opts))]
    prompt = "\n".join([*parts, SUFFIX])
    if len(prompt) >= 850 or not prompt.isascii() or EXCLUDE.search(prompt):
        return None
    if any(ord(char) < 32 and char not in "\t\n" for char in prompt):
        return None
    return prompt


def sample(rows):
    buckets = {s: [] for s in SUBJECTS}
    for qid, subject, question, opts, src, answer, index in rows:
        if subject not in buckets:
            continue
        prompt = eligible_prompt(question, opts)
        if prompt is None:
            continue
        key = hashlib.sha256(f"{SEED}:{qid}".encode("ascii")).digest()
        buckets[subject].append((key, qid, prompt, answer, index))
    for subject, candidates in buckets.items():
        print(subject, len(candidates))
        if len(candidates) < 8:
            raise ValueError(f"Insufficient candidates for {subject}")
        candidates.sort()
    output = []
    for i in range(8):
        for subject in SUBJECTS:
            _, qid, prompt, answer, index = buckets[subject][i]
            if not (0 <= index < 10 and CHOICES[index] == answer):
                raise ValueError(f"Answer/index disagreement in question {qid}")
            output.append(dict(id=f"B{len(output)+1:02}", prompt=prompt,
                               answer=answer, subject=subject, source_id=str(qid)))
    if len({x["source_id"] for x in output}) != 32 or len({x["prompt"] for x in output}) != 32:
        raise ValueError("Duplicate question")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parquet", type=Path, default=BASE / "test.parquet")
    parser.add_argument("--output", type=Path, default=BASE / "questions.json")
    args = parser.parse_args()
    data = sample(read_data(args.parquet))
    payload = (json.dumps(data, indent=2) + "\n").encode("ascii")
    args.output.write_bytes(payload)
    print("SHA-256", hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    main()
