"""Compare two collections of tools/localrun.py and list every value that differs.

usage: python3 tools/compare_runs.py <before> <after> [--json report.json]

Each input is either the text that localrun.py prints (any version, 1.13.x included: save it with
`... localrun.py > run-1.13.txt`) or the JSON it writes with OUT=<file> (1.14.0 and later). Objects are matched by
object type and name, which both formats carry.

Every difference is listed, in three groups:
  moves     values that change between any two collections of the same NSX (ages, durations, counters, rates,
            API call counts, clock offsets): listed, not a finding. A key that only one run has is never here;
  added     what 1.14.0 adds on purpose (the properties replication_source and rtep_api);
  CHECK     everything else: objects, metrics or properties that only one run has, or a value that differs.
Exit code: 0 when the CHECK group is empty, 1 otherwise, 2 when an input cannot be read.
"""
import ast
import json
import re
import sys
from typing import Any, Dict, Tuple

Run = Dict[Tuple[str, str], Dict[str, Dict[str, Any]]]

# metric and property keys whose value moves between two collections of the same NSX
MOVES = re.compile(r"(^collection\||_age_hours$|_minutes$|minutes_since|seconds_established|^totals\||^rates\||"
                   r"_per_(s|min|hour)$|_drop_pct$|messages_(in|out)$|clock_|_skew_|gm_rtt|sync_queue_used_pct|"
                   r"full_sync_duration_s|password_days_left|cert_min_days|days_to_expiry|hit_count|uptime|"
                   r"availability_pct|changes_detected|recent_changes|last_change|^capacity\||_cpu_pct$|_memory_pct$|"
                   r"memory_used_pct|_pool_peak_pct|disk_fullest_pct|^alarms\||^failed_calls$)")
ADDED = {"replication_source", "rtep_api"}  # new in 1.14.0
SINGULAR = {"metrics": "metric", "properties": "property", "events": "event"}


def load(path: str) -> Run:
    text = open(path, encoding="utf-8").read()
    try:
        doc = json.loads(text)
    except ValueError:
        return from_text(text)
    run: Run = {}
    for o in doc.get("result", []):
        key = (o["key"]["objectKind"], o["key"]["name"])
        run[key] = {"metrics": {x["key"]: x.get("numberValue") for x in o.get("metrics", [])},
                    "properties": {x["key"]: x.get("stringValue", x.get("numberValue")) for x in o.get("properties", [])},
                    "events": {e.get("message"): e.get("criticality") for e in o.get("events", [])}}
    return run


def from_text(text: str) -> Run:
    """The printed form of localrun.py: "[kind] name", then "  metrics: {...}", "  props: {...}", "  EVENT c message"."""
    run: Run = {}
    cur = None
    for line in text.splitlines():
        m = re.match(r"^\[([A-Za-z0-9_]+)\] (.*)$", line)
        if m:
            cur = run.setdefault((m.group(1), m.group(2)), {"metrics": {}, "properties": {}, "events": {}})
            continue
        if cur is None:
            continue
        if line.startswith("  metrics: "):
            cur["metrics"] = ast.literal_eval(line[len("  metrics: "):])
        elif line.startswith("  props: "):
            cur["properties"] = ast.literal_eval(line[len("  props: "):])
        elif line.startswith("  EVENT "):
            crit, _, message = line[len("  EVENT "):].partition(" ")
            cur["events"][message] = crit
    if not run:
        raise ValueError("no object found: is this the output of tools/localrun.py?")
    return run


def compare(before: Run, after: Run):
    groups = {"moves": [], "added": [], "CHECK": []}
    for key in sorted(set(before) | set(after)):
        kind, name = key
        if key not in after:
            groups["CHECK"].append(f"{kind} {name!r}: object only in the first run")
            continue
        if key not in before:
            groups["CHECK"].append(f"{kind} {name!r}: object only in the second run")
            continue
        for part in ("metrics", "properties", "events"):
            a, b = before[key][part], after[key][part]
            for k in sorted(set(a) | set(b), key=str):
                if a.get(k) == b.get(k) and (k in a) == (k in b):
                    continue
                what = f"{kind} {name!r} {SINGULAR[part]} {k}: " + (
                    f"{a.get(k)!r} -> {b.get(k)!r}" if k in a and k in b else
                    f"only in the first run ({a.get(k)!r})" if k in a else f"only in the second run ({b.get(k)!r})")
                if part == "properties" and k in ADDED:
                    groups["added"].append(what)
                elif part != "events" and k in a and k in b and MOVES.search(str(k)):  # a value that moves
                    groups["moves"].append(what)
                else:
                    groups["CHECK"].append(what)
    return groups


def main(argv):
    args = list(argv[1:])
    report = None
    if "--json" in args:
        i = args.index("--json")
        if i + 1 >= len(args):
            print("--json needs a file name", file=sys.stderr)
            return 2
        report = args[i + 1]
        del args[i:i + 2]
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        before, after = load(args[0]), load(args[1])
    except (OSError, ValueError, SyntaxError) as e:
        print(f"cannot read the inputs: {e}", file=sys.stderr)
        return 2
    groups = compare(before, after)
    print(f"objects: {len(before)} in {args[0]}, {len(after)} in {args[1]}")
    for g in ("CHECK", "added", "moves"):
        print(f"\n== {g}: {len(groups[g])}")
        for line in groups[g]:
            print("  " + line)
    if report:
        with open(report, "w") as fd:
            json.dump(groups, fd, indent=1)
    return 1 if groups["CHECK"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
