"""Run-local identifiers, shared document lookup, and Worker work reports."""
import hashlib
import json
import re


def round_id(prefix, worker, number, attempt):
    suffix = f"-a{attempt}" if attempt > 1 else ""
    return f"{prefix}-{number}-{worker}{suffix}"


def literature_records(literature):
    records = {}
    for paper in literature.get("papers", []):
        if not isinstance(paper, dict):
            continue
        # The archived identifier stays pinned to the inspected version.
        identity = next((paper.get(k) for k in ("arxiv_id", "url", "identifier") if paper.get(k)),
                        [paper.get("title"), paper.get("authors"), paper.get("year")])
        fingerprint = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:16]
        key = f"LIT-{fingerprint}"
        records[key] = {**paper, "legacy_id": paper.get("id"), "id": key}
    return records


def statement_index(record):
    return {key: record[key] for key in ("id", "scope", "statement", "dependencies") if key in record}


def literature_index(literature, records):
    return {
        "synthesis": literature.get("synthesis", ""),
        "open_questions": literature.get("open_questions", ""),
        "papers": [{key: paper[key] for key in ("id", "legacy_id", "title", "authors", "year", "identifier",
                                                "url", "access") if key in paper}
                   for paper in records.values()],
    }


class RecordLookup:
    def __init__(self, facts, premises, papers, previous, archived_submission=None):
        self.records = {**facts, **premises, **papers}
        if previous:
            self.records[previous["id"]] = previous
        self.aliases = {p["legacy_id"]: p["id"] for p in papers.values() if p.get("legacy_id")}
        self.archived_submission = archived_submission

    def resolve(self, key):
        name, separator, part = key.partition(":")
        name = self.aliases.get(name, name)
        record = self.records.get(name)
        if record is None and name.startswith("S-") and self.archived_submission:
            record = self.archived_submission(name)
        if record is None or (separator and part not in ("argument", "replay") and not part.startswith("P-")):
            raise ValueError(f"当前记录快照中没有 {key}。")
        canonical = name + (separator + part if separator else "")
        if part.startswith("P-"):
            for block in proof_sources(record.get("argument", "")):
                if block["id"] == part:
                    return {"id": canonical, "source_id": name, "proof_id": part, "text": block["text"]}
            raise ValueError(f"当前归档中 {name} 没有证明段 {part}。")
        if separator:
            data = record.get(part)
            if not data:
                raise ValueError(f"当前归档中 {name} 没有 {part}。")
            result = {"id": canonical, "source_id": name, part: data}
            if part == "replay":
                result.update({k: v for k, v in record.items() if k in (
                    "replay_command", "replay_commands", "replay_version", "replay_status",
                    "replay_assertion_map", "execution_status")})
            return result
        # Source code is explicitly fetched by ID:replay, even in a full fact lookup.
        return {k: v for k, v in record.items() if not k.startswith("replay") and k != "execution_status"}

    def artifact_sources(self, references, submission_id, own_replay):
        if not isinstance(references, list) or any(not isinstance(ref, str) for ref in references):
            raise ValueError("artifact_refs 应为记录 ID 列表。")
        materials = {}
        for ref in references:
            if ref == f"{submission_id}:replay" and own_replay:
                record = {"id": ref, "source_id": submission_id, **own_replay}
            else:
                record = self.resolve(ref)
                if not record.get("replay"):
                    raise ValueError(f"重放引用 {ref} 应带 :replay 并能定位到源码。")
            if not has_replay_command(record):
                raise ValueError(f"重放材料 {ref} 缺少运行说明，请随稿提供完整源码和命令，或提交可独立人工核对的推导。")
            materials[record["id"]] = record
        return list(materials.values())


def has_replay_command(record):
    for key in ("replay_command", "replay_commands"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return True
        if isinstance(value, list) and any(isinstance(command, str) and command.strip() for command in value):
            return True
    return False


def workload(response, report_id):
    raw = response.get("workload")
    if raw is None and response.get("outcome") is None:
        return {"id": report_id, "kind": "legacy", "size": "unspecified"}
    if not isinstance(raw, dict):
        raise ValueError("请提供 workload 对象。")
    kind, size = raw.get("kind"), raw.get("size")
    if kind not in ("exploration", "lemma", "multi_step", "certificate", "target") or size not in ("small", "medium", "large"):
        raise ValueError("workload 的 kind 或 size 无效。")
    if response.get("outcome") == "progress" and kind != "exploration":
        raise ValueError("探索进展的 workload.kind 应为 exploration。")
    fields = {}
    for key in ("summary", "next_step"):
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"workload 缺少 {key}。")
        fields[key] = value.strip()
    return {"id": report_id, "kind": kind, "size": size, **fields}


def review_route(candidate, report, source_count, dependencies):
    if candidate is None:
        return "none", "探索进展已归档，等待形成可核验的结论。"
    if (report["kind"] == "lemma" and report["size"] == "small"
            and candidate["scope"] == "partial" and len(candidate["statement"]) + len(candidate["argument"]) <= 4000
            and source_count <= 12 and len(dependencies) <= 2
            and sum(len(row.get("argument", "")) + len(row.get("statement", "")) for row in dependencies) <= 8000
            and not candidate.get("replay") and not candidate.get("artifact_refs")):
        return "direct", "局部引理的原文和依赖较短，交由独立验证器一次完整核验。"
    return "dag", "保留逐项核验、依赖闭包和独立整体审查。"


def proof_sources(argument):
    """Named Markdown sections keep their source IDs when other sections move."""
    blocks = []
    current = None
    used = set()
    for number, line in enumerate(argument.splitlines(), 1):
        marker = re.fullmatch(r"#{2,6}\s+\[(P-[A-Za-z0-9_-]{1,48})\](?:\s+.*)?", line)
        if marker:
            key = marker[1]
            if key.casefold() in used:
                raise ValueError(f"证明段 ID 重复：{key}。")
            used.add(key.casefold())
            current = {"id": key, "text": line}
            blocks.append(current)
        elif current is not None:
            current["text"] += "\n" + line
        elif line.strip():
            blocks.append({"id": f"L{number}", "text": line})
    for block in blocks:
        if block["id"].startswith("P-"):
            block["text"] = block["text"].rstrip("\n")
    return blocks
