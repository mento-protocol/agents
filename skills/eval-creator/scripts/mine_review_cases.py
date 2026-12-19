"""Mine code-review test cases from merged pull requests.

A review thread that the PR author answered, and whose path a later commit in
the same PR changed, is treated as a known defect. Each mined test case pins the
base commit, the first reviewed commit (the change before the fix) and the
merged head. The steps are separate so a person can inspect each output:

  fetch     read merged PRs, review threads and commits through `gh` (read-only)
  build     join the threads with a local clone; pin commits; drop unusable PRs
  classify  ask an LLM command for each thread's verdict and difficulty
  select    shortlist hard test cases for a person to pick; never pad with easy ones
  by-source split saved grades by who posted each label

Only `fetch` uses the network and only `classify` calls a model. See
references/mining.md for the method and its limits.
"""
import argparse
import collections
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

VERDICTS = ("real-fixed", "real-unfixed", "not-defect", "unclear")
DIFFICULTIES = ("easy", "medium", "hard")
BODY_CAP = 1500
SEARCH_CAP = 1000

SEARCH_QUERY = """query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 50, after: $after) {
    issueCount pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { number } } } }"""

PR_FRAGMENT = """
 pr%(n)d: pullRequest(number: %(n)d) { number title url mergedAt author { login }
   commits(first: 250) { totalCount nodes { commit { oid parents(first: 2) { totalCount nodes { oid } } } } }
   reviewThreads(first: 100) { totalCount nodes { isResolved path line originalLine
     comments(first: 50) { totalCount nodes { author { login __typename } createdAt body originalCommit { oid } } } } } }"""

RUBRIC = """You sort code-review findings into eval labels. Input: one merged pull request, the
review findings posted on its FIRST reviewed commit, the PR author's replies, and the later
diff of each cited path up to the merged head.

For each finding decide:
- verdict: "real-fixed" (a genuine defect that the later diff or a reply shows was fixed),
  "real-unfixed" (genuine, but not fixed or deferred), "not-defect" (the reviewer was wrong,
  the author declined it, or it is a preference), or "unclear".
- difficulty, only for real findings:
  easy   = visible inside one hunk with no other context (typo, wrong flag, a comment that
           contradicts the code on the same lines);
  medium = needs nearby context in the same file or one obvious caller;
  hard   = needs reasoning across files or sibling implementations, unchanged code the change
           broke, state over time, concurrency or ordering, a trust or security boundary, or an
           edge case reachable only through a non-obvious path.
- root_cause: one sentence naming the mechanism and its consequence, without naming the reviewer.

For the PR give area: a short kebab-case label for the part of the system it changes.

Return ONLY a JSON object:
{"area": "...", "findings": [{"idx": 0, "verdict": "...", "difficulty": "easy|medium|hard|null",
"root_cause": "..."}], "notes": "at most 200 characters"}"""


class MiningError(Exception):
    pass


# ---------- shared helpers ----------

def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")


def git(repo_dir, *args):
    result = subprocess.run(["git", "-C", str(repo_dir), *args], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def has_commit(repo_dir, sha):
    return bool(sha) and git(repo_dir, "cat-file", "-e", f"{sha}^{{commit}}") is not None


def changed_lines(repo_dir, base, head):
    out = git(repo_dir, "diff", "--numstat", f"{base}..{head}")
    if out is None:
        return None
    total = 0
    for line in out.splitlines():
        added, deleted, _ = line.split("\t", 2)
        total += sum(int(x) for x in (added, deleted) if x.isdigit())
    return total


def parse_label_sources(values):
    sources = {}
    for value in values or []:
        login, sep, name = value.partition("=")
        if not sep or not login or not name:
            raise MiningError(f"--label-source {value!r}: expected LOGIN=SOURCE")
        sources[login.lower()] = name
    return sources


def case_id(repo, number):
    return f"{repo.split('/')[-1].lower()}-pr{number}"


# ---------- fetch ----------

def gh_graphql(query, variables):
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        if value is not None:
            cmd += ["-f", f"{key}={value}"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise MiningError(f"gh api graphql failed: {result.stderr.strip()[:300]}")
    data = json.loads(result.stdout)
    if data.get("errors"):
        raise MiningError(f"GraphQL errors: {json.dumps(data['errors'])[:300]}")
    return data["data"]


def search_merged(repo, since, until, graphql):
    query = f"repo:{repo} is:pr is:merged merged:{since}..{until}"
    numbers, after, count = [], None, 0
    while True:
        page = graphql(SEARCH_QUERY, {"q": query, "after": after})["search"]
        count = page["issueCount"]
        if count > SEARCH_CAP:
            raise MiningError(f"{count} merged PRs match, but search returns at most {SEARCH_CAP}; narrow the window")
        numbers += [n["number"] for n in page["nodes"] if n and "number" in n]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    return numbers, count


def fetch_prs(repo, numbers, graphql, batch=10):
    owner, name = repo.split("/", 1)
    prs = []
    for start in range(0, len(numbers), batch):
        chunk = numbers[start:start + batch]
        query = ("query { repository(owner: %s, name: %s) {" % (json.dumps(owner), json.dumps(name))
                 + "".join(PR_FRAGMENT % {"n": n} for n in chunk) + " } }")
        repository = graphql(query, {})["repository"]
        for key in sorted(repository, key=lambda k: int(k[2:])):
            if repository[key]:
                prs.append(normalize_pr(repository[key]))
    return prs


def normalize_pr(raw):
    commits = raw["commits"]
    threads = raw["reviewThreads"]
    truncated = commits["totalCount"] > len(commits["nodes"]) or threads["totalCount"] > len(threads["nodes"])
    out_threads = []
    for thread in threads["nodes"]:
        comments = thread["comments"]
        truncated = truncated or comments["totalCount"] > len(comments["nodes"])
        out_threads.append({
            "path": thread["path"], "line": thread["originalLine"] or thread["line"],
            "resolved": thread["isResolved"],
            "comments": [{"login": (c["author"] or {}).get("login"), "kind": (c["author"] or {}).get("__typename"),
                          "at": c["createdAt"], "body": (c["body"] or "")[:BODY_CAP],
                          "commit": (c.get("originalCommit") or {}).get("oid")} for c in comments["nodes"]],
        })
    return {
        "number": raw["number"], "title": raw["title"], "url": raw["url"], "merged_at": raw["mergedAt"],
        "author": (raw["author"] or {}).get("login"), "truncated": truncated,
        "commits": [{"oid": n["commit"]["oid"], "parents": [p["oid"] for p in n["commit"]["parents"]["nodes"]],
                     "parent_count": n["commit"]["parents"]["totalCount"]} for n in commits["nodes"]],
        "threads": out_threads,
    }


def cmd_fetch(args, graphql=gh_graphql):
    numbers, _ = search_merged(args.repo, args.since, args.until, graphql)
    prs = fetch_prs(args.repo, numbers, graphql)
    meta = {"repo": args.repo, "since": args.since, "until": args.until, "prs": len(prs)}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({"meta": meta, "prs": prs}, indent=1), encoding="utf-8")
    print(f"fetched {len(prs)} merged PRs from {args.repo} ({args.since}..{args.until})")
    return 0


# ---------- build ----------

def label_source(comment, pr_author, sources, human_source):
    login = (comment["login"] or "").lower()
    if login in sources:
        return sources[login]
    if human_source and comment["kind"] == "User" and login and login != (pr_author or "").lower():
        return human_source
    return None


def severity_of(body, pattern):
    match = re.search(pattern, body[:200]) if pattern else None
    return match.group(0) if match else None


def build_packet(pr, cfg):
    """Return (packet, None) or (None, reason) for one fetched PR."""
    if pr["truncated"]:
        return None, "API lists truncated"
    labelled = []
    for idx, thread in enumerate(pr["threads"]):
        first = thread["comments"][0] if thread["comments"] else None
        source = first and label_source(first, pr["author"], cfg["sources"], cfg["human_source"])
        if not source:
            continue
        severity = severity_of(first["body"], cfg["severity_pattern"])
        if cfg["severities"] and severity not in cfg["severities"]:
            continue
        labelled.append((idx, thread, first, source, severity))
    if len(labelled) < cfg["min_labels"]:
        return None, "too few labelled threads"
    labelled.sort(key=lambda item: item[2]["at"])
    prefix_head = labelled[0][2]["commit"]
    shas = [c["oid"] for c in pr["commits"]]
    if prefix_head not in shas:
        return None, "reviewed commit not in PR commit list"
    pos = shas.index(prefix_head)
    if any(c["parent_count"] != 1 for c in pr["commits"][:pos + 1]):
        return None, "merge commit before the reviewed commit"
    if pos == len(shas) - 1:
        return None, "no commits after the reviewed commit"
    base, final_head = pr["commits"][0]["parents"][0], shas[-1]
    repo_dir = cfg["repo_dir"]
    if not all(has_commit(repo_dir, sha) for sha in (base, prefix_head, final_head)):
        return None, "pinned commit missing from the local clone"
    size = changed_lines(repo_dir, base, prefix_head)
    if size is None or not cfg["min_lines"] <= size <= cfg["max_lines"]:
        return None, "change size out of range"
    threads, excluded = [], []
    for idx, thread, first, source, severity in labelled:
        if first["commit"] != prefix_head:
            continue
        replies = [c["body"][:400] for c in thread["comments"][1:] if c["login"] == pr["author"]]
        later = git(repo_dir, "diff", f"{prefix_head}..{final_head}", "--", thread["path"]) or ""
        row = {"thread": idx, "label_source": source, "reviewer": first["login"], "severity": severity,
               "path": thread["path"], "line": thread["line"], "resolved": thread["resolved"],
               "body": first["body"], "author_replies": replies, "path_touched_later": bool(later.strip())}
        if replies and row["path_touched_later"]:
            row["later_diff"] = later[:cfg["diff_cap"]]
            threads.append(row)
        else:
            row["excluded_reason"] = "no author reply" if not replies else "path not changed later"
            excluded.append(row)
    if len(threads) < cfg["min_labels"]:
        return None, "too few confirmed-and-fixed threads on the reviewed commit"
    files = (git(repo_dir, "diff", "--name-only", f"{base}..{prefix_head}") or "").split()
    return {
        "id": case_id(cfg["repo"], pr["number"]), "pr": pr["number"], "pr_url": pr["url"], "title": pr["title"],
        "base_sha": base, "prefix_head_sha": prefix_head, "final_head_sha": final_head,
        "prefix_changed_lines": size, "files": files, "threads": threads, "excluded_threads": excluded,
        "transcripts": link_transcripts(pr["number"], (prefix_head, final_head), cfg["transcripts"]),
    }, None


def link_transcripts(number, heads, index):
    """Match by recorded identifiers only (PR number or head SHA); never by text search."""
    if index is None:
        return None
    return [row["ref"] for row in index if row.get("pr") == number or row.get("head_sha") in heads] or None


def cmd_build(args):
    fetched = json.loads(Path(args.input).read_text(encoding="utf-8"))
    sources = parse_label_sources(args.label_source)
    if not sources and not args.human_source:
        raise MiningError("name at least one --label-source LOGIN=SOURCE or --human-source")
    cfg = {"repo": fetched["meta"]["repo"], "repo_dir": args.repo_dir, "sources": sources,
           "human_source": args.human_source, "severity_pattern": args.severity_pattern,
           "severities": set(args.severities.split(",")) if args.severities else None,
           "min_labels": args.min_labels, "min_lines": args.min_lines, "max_lines": args.max_lines,
           "diff_cap": args.diff_cap, "transcripts": read_jsonl(args.transcripts) if args.transcripts else None}
    packets, funnel = [], collections.Counter()
    for pr in fetched["prs"]:
        packet, reason = build_packet(pr, cfg)
        funnel[reason or "kept"] += 1
        if packet:
            packet["provenance"] = {**fetched["meta"], "label_sources": sorted(set(sources.values())
                                    | ({args.human_source} if args.human_source else set()))}
            packets.append(packet)
    write_jsonl(args.out, packets)
    print(f"{len(fetched['prs'])} PRs -> {len(packets)} packets")
    for reason, n in funnel.most_common():
        print(f"  {n:5d}  {reason}")
    if cfg["transcripts"] is not None:
        print(f"  transcripts linked for {sum(1 for p in packets if p['transcripts'])} of {len(packets)}")
    return 0


# ---------- classify ----------

def classify_prompt(packet):
    parts = [RUBRIC, f"\n\nPR #{packet['pr']}: {packet['title']}\nFiles: {', '.join(packet['files'][:40])}\n"
             f"Changed lines before the fix: {packet['prefix_changed_lines']}\n"]
    for i, t in enumerate(packet["threads"]):
        parts.append(f"\n### Finding {i} ({t['severity'] or 'no severity'}) {t['path']}:{t['line']}\n{t['body']}\n"
                     f"Author replies: {json.dumps(t['author_replies'])[:900]}\n"
                     f"Later diff of this path (truncated):\n{t['later_diff']}\n")
    return "".join(parts)


def parse_classification(stdout, n_threads):
    text = stdout.strip()
    try:
        envelope = json.loads(text)
        if isinstance(envelope, dict) and isinstance(envelope.get("result"), str):
            text = envelope["result"]
        elif isinstance(envelope, dict) and "findings" in envelope:
            return check_classification(envelope, n_threads)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    if start < 0:
        raise MiningError("classifier output has no JSON object")
    obj, _ = json.JSONDecoder().raw_decode(text[start:])
    return check_classification(obj, n_threads)


def check_classification(obj, n_threads):
    findings = obj.get("findings")
    if not isinstance(obj.get("area"), str) or not isinstance(findings, list):
        raise MiningError("classifier output needs 'area' and 'findings'")
    seen = set()
    for f in findings:
        idx = f.get("idx")
        if not isinstance(idx, int) or not 0 <= idx < n_threads or idx in seen:
            raise MiningError(f"classifier finding idx {idx!r} is invalid or repeated")
        seen.add(idx)
        if f.get("verdict") not in VERDICTS:
            raise MiningError(f"classifier verdict {f.get('verdict')!r} is not one of {VERDICTS}")
        if f["verdict"].startswith("real") and f.get("difficulty") not in DIFFICULTIES:
            raise MiningError(f"classifier difficulty {f.get('difficulty')!r} is not one of {DIFFICULTIES}")
    if seen != set(range(n_threads)):
        raise MiningError("classifier skipped a finding")
    return obj


def cmd_classify(args):
    command = shlex.split(args.command)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    errors = 0
    for packet in read_jsonl(args.input):
        dst = out_dir / f"{packet['id']}.json"
        if dst.exists() and json.loads(dst.read_text(encoding="utf-8")).get("status") == "classified":
            continue
        try:
            result = subprocess.run(command, input=classify_prompt(packet), capture_output=True, text=True,
                                    timeout=args.timeout)
            if result.returncode != 0:
                raise MiningError(f"classifier exited {result.returncode}: {result.stderr.strip()[:200]}")
            record = {"status": "classified", "classification": parse_classification(result.stdout,
                                                                                     len(packet["threads"]))}
        except (MiningError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            errors += 1
            record = {"status": "error", "error": str(exc)[:500]}
        record["id"] = packet["id"]
        dst.write_text(json.dumps(record, indent=1), encoding="utf-8")
        print(packet["id"], record["status"], flush=True)
    print(f"classifier errors: {errors}")
    return 1 if errors else 0


# ---------- select ----------

def draft_case(packet, classification):
    by_idx = {f["idx"]: f for f in classification["findings"]}
    truth, excluded = [], list(packet["excluded_threads"])
    for i, t in enumerate(packet["threads"]):
        f = by_idx[i]
        if f["verdict"] != "real-fixed":
            excluded.append({**{k: v for k, v in t.items() if k != "later_diff"},
                             "excluded_reason": f"classifier verdict {f['verdict']}"})
            continue
        truth.append({"id": f"D{len(truth) + 1}", "thread": t["thread"], "label_source": t["label_source"],
                      "severity": t["severity"], "path": t["path"], "line": t["line"],
                      "difficulty_llm": f["difficulty"], "root_cause": f.get("root_cause", ""),
                      "validation": "author replied; a later commit changed the path"})
    keep = ("id", "pr", "pr_url", "title", "base_sha", "prefix_head_sha", "final_head_sha",
            "prefix_changed_lines", "files", "transcripts", "provenance")
    return {**{k: packet[k] for k in keep}, "area": classification["area"], "ground_truth": truth,
            "excluded_threads": [{k: v for k, v in t.items() if k != "later_diff"} for t in excluded],
            "labels": "partial", "status": "proposed"}


def is_hard(case, min_labels):
    """At least min_labels real defects, two of them medium or hard, one of them hard."""
    levels = [d["difficulty_llm"] for d in case["ground_truth"]]
    return (len(levels) >= min_labels and "hard" in levels
            and sum(level in ("medium", "hard") for level in levels) >= 2)


def cmd_select(args):
    packets = {p["id"]: p for p in read_jsonl(args.input)}
    cases, unclassified, difficulty = [], [], collections.Counter()
    for pid, packet in packets.items():
        path = Path(args.classified_dir) / f"{pid}.json"
        record = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if record.get("status") != "classified":
            unclassified.append(pid)
            continue
        case = draft_case(packet, record["classification"])
        difficulty.update(d["difficulty_llm"] for d in case["ground_truth"])
        cases.append(case)
    hard = [c for c in cases if is_hard(c, args.min_labels)]
    hard.sort(key=lambda c: (-sum(d["difficulty_llm"] == "hard" for d in c["ground_truth"]),
                             -len(c["ground_truth"]), -c["prefix_changed_lines"], c["id"]))
    write_jsonl(args.out, hard)
    sources = collections.Counter(d["label_source"] for c in hard for d in c["ground_truth"])
    print(f"{len(cases)} classified, {len(unclassified)} unclassified, {len(hard)} hard on the shortlist")
    print(f"  label difficulty across classified packets: {dict(sorted(difficulty.items()))}")
    print(f"  shortlist labels by source: {dict(sorted(sources.items()))}")
    if len(sources) == 1:
        print("  warning: every shortlist label comes from one source; recall measures agreement with it")
    if len(hard) < args.min_hard:
        print(f"only {len(hard)} hard test cases, below --min-hard {args.min_hard}. Do not pad the set with "
              "easy ones: widen the window, add label sources, or lower the threshold as a recorded decision.",
              file=sys.stderr)
        return 3
    print(f"shortlist written to {args.out}; a person picks the final set and sets status to 'approved'")
    return 0


# ---------- by-source ----------

POINTS = {"found": 1.0, "partial": 0.5, "missed": 0.0}


def recall_by_source(cases, grades):
    source = {(c["id"], d["id"]): d["label_source"] for c in cases for d in c["ground_truth"]}
    table = collections.defaultdict(lambda: [0.0, 0])
    for g in grades:
        key = (g["case_id"], g["defect_id"])
        if key not in source:
            raise MiningError(f"grade for unknown defect {key}")
        if g["verdict"] not in POINTS:
            raise MiningError(f"grade verdict {g['verdict']!r} is not found, partial or missed")
        cell = table[(source[key], g["version"])]
        cell[0] += POINTS[g["verdict"]]
        cell[1] += 1
    return {k: tuple(v) for k, v in table.items()}


def cmd_by_source(args):
    table = recall_by_source(read_jsonl(args.cases), read_jsonl(args.grades))
    versions = sorted({v for _, v in table})
    print("| label source | " + " | ".join(versions) + " |")
    print("|---" * (len(versions) + 1) + "|")
    for src in sorted({s for s, _ in table}):
        cells = []
        for v in versions:
            points, n = table.get((src, v), (0.0, 0))
            cells.append(f"{points:g}/{n} = {points / n:.0%}" if n else "n/a")
        print(f"| {src} | " + " | ".join(cells) + " |")
    return 0


# ---------- CLI ----------

def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="read merged PRs, threads and commits with gh (read-only)")
    f.add_argument("--repo", required=True, help="owner/name")
    f.add_argument("--since", required=True, help="first merge date, YYYY-MM-DD")
    f.add_argument("--until", required=True, help="last merge date, YYYY-MM-DD")
    f.add_argument("--out", required=True)
    b = sub.add_parser("build", help="pin commits and keep confirmed, later-fixed threads")
    b.add_argument("--input", required=True, help="output of fetch")
    b.add_argument("--repo-dir", required=True, help="local clone with the PR commits fetched")
    b.add_argument("--label-source", action="append", metavar="LOGIN=SOURCE",
                   help="reviewer login whose threads count as labels, and the source name to report")
    b.add_argument("--human-source", help="also count threads from human reviewers other than the author")
    b.add_argument("--severity-pattern", default=r"\bP[0-3]\b", help="regex for a severity badge")
    b.add_argument("--severities", help="comma list; when set, keep only threads with one of these badges")
    b.add_argument("--min-labels", type=int, default=2)
    b.add_argument("--min-lines", type=int, default=1)
    b.add_argument("--max-lines", type=int, default=3000)
    b.add_argument("--diff-cap", type=int, default=3500, help="characters of later diff per thread")
    b.add_argument("--transcripts", help="optional JSONL of {pr|head_sha, ref} records")
    b.add_argument("--out", required=True)
    c = sub.add_parser("classify", help="LLM verdict and difficulty per thread")
    c.add_argument("--input", required=True, help="output of build")
    c.add_argument("--command", required=True, help="command that reads the prompt on stdin and prints JSON")
    c.add_argument("--out-dir", required=True)
    c.add_argument("--timeout", type=int, default=600)
    s = sub.add_parser("select", help="shortlist hard test cases")
    s.add_argument("--input", required=True, help="output of build")
    s.add_argument("--classified-dir", required=True)
    s.add_argument("--min-labels", type=int, default=2)
    s.add_argument("--min-hard", type=int, required=True, help="fewest hard test cases the decision needs")
    s.add_argument("--out", required=True)
    g = sub.add_parser("by-source", help="recall split by who posted each label")
    g.add_argument("--cases", required=True)
    g.add_argument("--grades", required=True, help="JSONL of {case_id, version, defect_id, verdict}")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    handler = {"fetch": cmd_fetch, "build": cmd_build, "classify": cmd_classify,
               "select": cmd_select, "by-source": cmd_by_source}[args.cmd]
    try:
        return handler(args)
    except MiningError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
