import random
import subprocess
import sys
from pathlib import Path

import pandas as pd
import numpy as np
import statsmodels.formula.api as smf
from statsmodels.stats.anova import anova_lm
from statsmodels.stats.multicomp import pairwise_tukeyhsd
import parameters

WARMUP = 5

def run(cmd: list[str]) -> str:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def compileList():
    Path("bin").mkdir(exist_ok=True)
    subprocess.run(
        ["gcc", "-O2", "-o", "bin/fs_c", "filesystems/filesystem.c"], check=True
    )
    subprocess.run(
        ["go", "build", "-o", "bin/fs_go", "filesystems/filesystem.go"], check=True
    )


def parse_output(lang: str, output: str) -> tuple[int, list[int]]:
    lines = output.splitlines()
    try:
        size = int(lines[0])
        times_ns = [int(line) for line in lines[1:]]
    except (ValueError, IndexError):
        sys.exit(
            f"error: {lang} printed an unexpected format:\n{output[:200]}\n"
            "expected: <size bytes> on line 1, then one integer ns per line"
        )
    return size, times_ns


def main():
    print("compiling go, c...")
    compileList()

    jobs = [
        (lang, cmd, file)
        for lang, cmd in parameters.COMMANDS.items()
        for file in parameters.FILES
    ]

    print("running functions...")

    rows, run_id = [], 0
    for rep in range(parameters.REPEATS):
            random.shuffle(jobs)
            for lang, cmd, file in jobs:
                path = Path("text_files") / file
                actual = path.stat().st_size
                output = run(cmd + [str(path), str(parameters.ITERATIONS)])
                size, times_ns = parse_output(lang, output)
                if size != actual:
                    print(f"warning: {lang} reported {size} B for {file}, actual {actual} B")
                for trial, ns in enumerate(times_ns):
                    rows.append({
                        "run": run_id, "rep": rep, "language": lang,
                        "file": file, "size": actual,
                        "trial": trial, "time_ns": ns,
                    })
                run_id += 1

    df = pd.DataFrame(rows)
    df["time_us"] = df["time_ns"] / 1e3
    df.to_csv("results.csv", index=False)  # keep raw trials

    # one observation per process run -> independent units
    runs = (df[df["trial"] >= WARMUP].groupby(["run", "language", "file", "size"], as_index=False)["time_us"].median())
    runs["log_time"] = np.log(runs["time_us"])
    runs.to_csv("results_by_run.csv", index=False)

    print(runs.groupby(["language", "size"])["time_us"].describe().round(2))

    model = smf.ols("log_time ~ C(language) * C(size)", data=runs).fit()
    print("\nTwo-way ANOVA on log(median time per run):")
    print(anova_lm(model, typ=2).round(4))

    for size, g in runs.groupby("size"):
           print(f"\nTukey HSD, size={size} B:")
           print(pairwise_tukeyhsd(g["log_time"], g["language"]))


if __name__ == "__main__":
    main()
