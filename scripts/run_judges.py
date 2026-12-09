"""Run judges over a position file. Safe to stop and restart: finished calls are skipped and failed ones retried.

A judge that replied without a usable answer gets --max-attempts tries in total, then counts as "no answer".
Network and quota errors do not use up attempts.
"""
import argparse, json, pathlib, threading, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from judge_prompt import CONDITIONS
from judges import JUDGES, ask

p = argparse.ArgumentParser()
p.add_argument("positions")
p.add_argument("out")
p.add_argument("--judges", nargs="+", default=list(JUDGES))
p.add_argument("--conditions", nargs="+", default=["base"], choices=list(CONDITIONS))
p.add_argument("--reruns", type=int, default=1, help="repeats of the base condition")
p.add_argument("--parallel", type=int, default=4)
p.add_argument("--max-attempts", type=int, default=2)
p.add_argument("--max-failures", type=int, default=8, help="stop after this many failures in a row (e.g. usage limit)")
a = p.parse_args()

rows = [json.loads(l) for l in open(a.positions)]
out, done = pathlib.Path(a.out), set()
if out.exists():
    key, tries = lambda r: (r["judge"], r["id"], r["condition"], r["run"]), Counter()
    for r in map(json.loads, out.open()):
        if "error" not in r:
            done.add(key(r))
        elif "raw" in r:                            # the judge answered (and was paid for) but the reply was unusable
            tries[key(r)] += 1
    done |= {k for k, n in tries.items() if n >= a.max_attempts}
jobs = [(j, r, c, n) for r in rows for j in a.judges for c in a.conditions for n in range(a.reruns if c == "base" else 1)
        if (j, r["id"], c, n) not in done]
print(f"{len(jobs)} calls to make, {len(done)} already done or given up", flush=True)
lock, streak, stop, t0, n_ok, usd = threading.Lock(), 0, False, time.time(), 0, 0.0


def work(job):
    j, pos, c, n = job
    if stop:
        return None
    return {**ask(j, pos, c), "run": n}


with ThreadPoolExecutor(a.parallel) as ex, out.open("a") as f:
    for k, fut in enumerate(as_completed([ex.submit(work, x) for x in jobs]), 1):
        r = fut.result()
        if r is None:
            continue
        f.write(json.dumps(r) + "\n")
        f.flush()
        if "error" in r:
            streak += 1
            print("FAILED", r["judge"], r["id"], r["condition"], r["error"][:200], flush=True)
            if streak >= a.max_failures:
                stop = True
                print("too many failures in a row, stopping", flush=True)
        else:
            streak, n_ok, usd = 0, n_ok + 1, usd + ((r["usage"] or {}).get("usd_equiv") or r["usage"].get("usd") or 0)
        if k % 25 == 0:
            print(f"{k}/{len(jobs)}  {time.time()-t0:.0f}s", flush=True)
print(f"finished: {n_ok} ok of {len(jobs)}, {time.time()-t0:.0f}s, API cost or equivalent ${usd:.3f}")
