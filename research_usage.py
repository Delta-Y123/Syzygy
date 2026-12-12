"""Read Responses usage already saved in Syzygy runs. Makes no API requests."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path


def requests_in(run):
    seen = set()
    for path in sorted((run / "checkpoints").glob("*/stream-*.json")):
        try:
            capture = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # An atomic replacement can happen while a live run is being read.
            continue
        role = capture.get("role") or path.parent.name
        attempts = [dict(attempt) for attempt in capture.get("requests", [])]
        response = capture.get("response_id")
        if isinstance(capture.get("usage"), dict) and not any(
                a.get("response_id") == response and isinstance(a.get("usage"), dict) for a in attempts):
            match = next((a for a in reversed(attempts) if response and a.get("response_id") == response), None)
            if match is not None:
                match["usage"] = capture["usage"]
            else:
                attempts.append({"response_id": response, "model": capture.get("model"),
                                 "usage": capture["usage"], "status": capture.get("terminal_status"),
                                 "incomplete_details": capture.get("incomplete_details")})
        if not attempts:
            attempts.append({"response_id": response, "model": capture.get("model"),
                             "status": capture.get("terminal_status"),
                             "incomplete_details": capture.get("incomplete_details")})
        for row in attempts:
            identity = row.get("provider"), row.get("response_id")
            if identity[1] and identity in seen:
                continue
            if identity[1]:
                seen.add(identity)
            yield {**row, "role": role}


def totals(requests):
    sums, counts, statuses = Counter(), Counter(), Counter()
    count = 0
    for row in requests:
        count += 1
        statuses[row.get("status") or "unknown"] += 1
        usage = row.get("usage") or {}
        inputs = usage.get("input_tokens")
        outputs = usage.get("output_tokens")
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens")
        reasoning = (usage.get("output_tokens_details") or {}).get("reasoning_tokens")
        fresh = inputs - cached if type(inputs) is int and type(cached) is int and 0 <= cached <= inputs else None
        for metric, value in (("input", inputs), ("cached_input", cached), ("fresh_input", fresh),
                              ("output", outputs), ("reasoning", reasoning)):
            if type(value) is int and value >= 0:
                sums[metric] += value
                counts[metric] += 1
        if (row.get("incomplete_details") or {}).get("reason") == "max_output_tokens":
            statuses["max_output_tokens"] += 1
    return {"requests": count, "statuses": dict(statuses), "tokens": dict(sums), "reported_by": dict(counts)}


def report(runs, compare=False):
    profiles, matched = defaultdict(list), defaultdict(list)
    for run in runs:
        for row in requests_in(run):
            backend = row.get("provider"), row.get("model")
            profiles[(run.name, row["role"], *backend, row.get("effort"))].append(row)
            if compare and all(backend) and row.get("input_id"):
                matched[(*backend, row["input_id"])].append(row)
    result = {"profiles": [{"run": run, "role": role, "provider": provider, "model": model, "effort": effort,
                             **totals(rows)} for (run, role, provider, model, effort), rows in profiles.items()]}
    if compare:
        comparisons = []
        for (provider, model, input_id), rows in matched.items():
            if len(rows) < 2:
                continue
            by_effort = defaultdict(list)
            for row in rows:
                by_effort[(row.get("effort"), row.get("output_limit"))].append(row)
            comparisons.append({"input_id": input_id, "provider": provider, "model": model,
                                "results": [{"effort": effort, "output_limit": limit, **totals(calls)}
                                            for (effort, limit), calls in by_effort.items()]})
        result["same_input_comparisons"] = comparisons
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--compare", action="store_true", help="Include repeated inputs on the same endpoint and model.")
    args = parser.parse_args()
    for run in args.runs:
        if not (run / "checkpoints").is_dir():
            parser.error(f"Run has no checkpoints: {run}")
    print(json.dumps(report(args.runs, args.compare), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
