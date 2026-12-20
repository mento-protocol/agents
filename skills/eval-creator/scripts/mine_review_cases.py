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
import hashlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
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
   commits(first: 100) { totalCount nodes { commit { oid parents(first: 2) { totalCount nodes { oid } } } } }
   reviewThreads(first: 100) { totalCount nodes { isResolved path line originalLine diffSide
     comments(first: 50) { totalCount nodes { author { login __typename } createdAt body originalCommit { oid } } } } } }"""

RUBRIC = """You sort code-review findings into eval labels. Input: one merged pull request, the
review findings posted on its FIRST reviewed commit, the PR author's replies, and the later
diff of each cited path up to the merged head. The net change at the merged head comes first;
a finding whose fix that net change does not contain was not fixed.

For each finding decide:
- verdict: "real-fixed" (a genuine defect whose fix the net change at the merged head
  contains; an author's reply alone is not proof, it only says what to look for),
  "real-unfixed" (genuine, but the net change does not fix it, or the fix was deferred), "not-defect" (the reviewer was wrong,
  the author declined it, or it is a preference), or "unclear" (for example, the reply
  says fixed but the truncated net change neither shows the fix nor rules it out).
- difficulty, only for real findings:
  easy   = visible inside one hunk with no other context (typo, wrong flag, a comment that
           contradicts the code on the same lines);
  medium = needs nearby context in the same file or one obvious caller;
  hard   = needs reasoning across files or sibling implementations, unchanged code the change
           broke, state over time, concurrency or ordering, a trust or security boundary, or an
           edge case reachable only through a non-obvious path.
- root_cause: one sentence naming the mechanism and its consequence, without naming the reviewer.
- duplicate_of: the idx of an EARLIER real-fixed finding with the same root cause (one fix
  resolves both), or null.

For the PR give area: a short kebab-case label for the part of the system it changes.

Return ONLY a JSON object:
{"area": "...", "findings": [{"idx": 0, "verdict": "...", "difficulty": "easy|medium|hard|null",
"root_cause": "...", "duplicate_of": null}], "notes": "at most 200 characters"}"""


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
    # surrogateescape keeps bytes that are not UTF-8 (a Windows-1252 file, an odd path) round-trippable.
    # Text mode would also turn a carriage return inside a line into a line break.
    result = subprocess.run(["git", "--literal-pathspecs", "-C", str(repo_dir), *args], capture_output=True)
    return result.stdout.decode("utf-8", "surrogateescape") if result.returncode == 0 else None


def has_commit(repo_dir, sha):
    return bool(sha) and git(repo_dir, "cat-file", "-e", f"{sha}^{{commit}}") is not None


def paths_changed(repo_dir, base, head):
    out = git(repo_dir, "diff", "-z", "--name-only", f"{base}..{head}")
    return [p for p in (out or "").split("\0") if p]


def commit_paths(repo_dir, sha):
    out = git(repo_dir, "diff-tree", "-z", "-r", "--root", "--no-commit-id", "--name-only", sha)
    return {p for p in (out or "").split("\0") if p}


def git_bytes(repo_dir, *args):
    result = subprocess.run(["git", "--literal-pathspecs", "-C", str(repo_dir), *args], capture_output=True)
    if result.returncode != 0:
        raise MiningError(f"git {' '.join(args)[:200]} failed: "
                          f"{result.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return result.stdout


def file_state(repo_dir, commit, path):
    """The path's (mode, lines) in a commit, or None when no file is there. Lines keep their newline."""
    entry = git_bytes(repo_dir, "ls-tree", "-z", "--full-tree", commit, "--", path)
    if not entry:
        return None
    mode, kind, oid = entry.split(b"\t", 1)[0].split()
    if kind == b"tree":
        return None
    # A submodule has no content here; its commit id stands in for it.
    content = oid if kind == b"commit" else git_bytes(repo_dir, "cat-file", "blob", oid.decode())
    parts = content.split(b"\n")
    return mode, [part + b"\n" for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def changed_ranges(repo_dir, old, new, path):
    """(old start, old end, new start, new end) of each changed run of lines, 0-based, end excluded."""
    diff = git_bytes(repo_dir, "diff", "-U0", "--inter-hunk-context=0", "--text", "--no-color", "--no-ext-diff",
                     "--no-textconv", "--submodule=short", old, new, "--", path)
    ranges = []
    for match in re.finditer(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", diff, re.M):
        old_start, old_len, new_start, new_len = (1 if g is None else int(g) for g in match.groups())
        # git numbers an empty side by the line before it, and any other side by its first line.
        old_start, new_start = old_start - bool(old_len), new_start - bool(new_len)
        ranges.append((old_start, old_start + old_len, new_start, new_start + new_len))
    return ranges


def places(start, end, drift, intact):
    """Where lines start:end stand after drift: the possible new starts at which intact(place) holds.

    An empty range is the point where lines were deleted. When drift inserted or replaced text
    around that point, every point in the new text is possible. When drift overlaps other lines,
    git may have reported a neighbouring change a few lines off, because the blocks share a line.
    Each offset that drift gives is tried first. Only when the lines are whole at none of them
    can they stand in between; a copy of them elsewhere is not the changed place.
    """
    offsets = [0]
    for old_start, old_end, new_start, new_end in drift:
        if start == end and old_start <= start <= old_end:
            return range(new_start, new_end + 1)
        if old_start >= end:
            break
        if old_end <= start:
            offsets = []
        offsets.append(new_end - old_end)
    low, high = max(start + min(offsets), 0), start + max(offsets)
    return ([place for place in sorted({start + n for n in offsets}) if place >= 0 and intact(place)]
            or [place for place in range(low, high + 1) if intact(place)])


def change_of(repo_dir, commit, path):
    """How often each line was added (positive) or removed (negative); None stands for the file itself."""
    before, after = (file_state(repo_dir, c, path) for c in (f"{commit}^", commit))
    counts = collections.Counter([None, *after[1]] if after else [])
    counts.subtract([None, *before[1]] if before else [])
    return {line: n for line, n in counts.items() if n}


def undoes(repo_dir, earlier, later, path):
    """Whether later takes back exactly what earlier changed in path, at the same place.

    Both file contents decide, not the diff text: undo the earlier change in the file that
    later started from, and compare the result with the file that later left. Commits between
    the two may have moved the place, so it is followed through their changes. When the earlier
    commit changed only the file mode, the later one must restore that mode.
    """
    before, after = (file_state(repo_dir, c, path) for c in (f"{earlier}^", earlier))
    start, end = (file_state(repo_dir, c, path) for c in (f"{later}^", later))
    if before == after:
        return False
    if before is None or after is None:
        return start == after and end == before
    if start is None or end is None:
        return False
    if before[1] == after[1]:
        return start[0] == after[0] and end[0] == before[0]
    drift = changed_ranges(repo_dir, earlier, f"{later}^", path)
    # Walk both files together. Each reached point of start has one matching point in end,
    # because every undone change so far shifted end by a fixed number of lines.
    reached, gained = {0}, 0
    for old_start, old_end, new_start, new_end in changed_ranges(repo_dir, f"{earlier}^", earlier, path):
        restored, fixed, following = before[1][old_start:old_end], after[1][new_start:new_end], set()
        for place in places(new_start, new_end, drift,
                            lambda at, fixed=fixed: start[1][at:at + len(fixed)] == fixed):
            at = place + gained
            if end[1][at:at + len(restored)] == restored and any(
                    point <= place and start[1][point:place] == end[1][point + gained:at] for point in reached):
                following.add(place + len(fixed))
        reached, gained = following, gained + len(restored) - len(fixed)
    return any(start[1][point:] == end[1][point + gained:] for point in reached)


def reverted_commits(repo_dir, shas, path):
    """Commits whose change to path a later commit in shas exactly undoes, with those reverts."""
    open_, reverted = [], []
    for sha in shas:
        change = change_of(repo_dir, sha, path)
        inverse = {line: -n for line, n in change.items()}
        # An undo has the inverse line counts, so most pairs need no diff. A commit that changed
        # only the mode has no counts to compare.
        match = next((e for e in open_ if (not e[1] or e[1] == inverse) and undoes(repo_dir, e[0], sha, path)), None)
        if match:
            open_.remove(match)
            reverted += [match[0], sha]
        else:
            open_.append((sha, change))
    return reverted


def hunk_distance(hunk, line):
    """How far the old side of a hunk is from a line of the old file; 0 when the hunk covers it."""
    match = re.match(r"@@ -(\d+)(?:,(\d+))?", hunk)
    first = int(match.group(1))
    last = first + max(int(match.group(2) or 1) - 1, 0)
    return max(first - line, line - last, 0)


GAP, CUT = "[lines left out]\n", " [line cut]\n"
MIN_PART = 300  # characters; a smaller part of one more hunk shows little beyond its header


def trim_hunk(hunk, line, cap):
    """The part of one hunk around an old-file line, and around the text that replaced that line."""
    head, *body = re.findall(r"[^\n]*\n|[^\n]+", hunk)  # splitlines also splits on characters git keeps
    number, at = int(re.match(r"@@ -(\d+)", head).group(1)), 0
    for i, text in enumerate(body):
        if text[0] in " -\n":  # with diff.suppressBlankEmpty an empty context line has no space
            if number > line:
                break
            at, number = i, number + 1
    changes = [i for i, text in enumerate(body) if text[0] in "-+"]
    if changes:  # a line beside the change: the change is what shows the fix
        at = min(changes, key=lambda i: abs(i - at))
    anchors = [at]
    if body and body[at][0] == "-":
        start = end = at
        while start and body[start - 1][0] == "-":
            start -= 1
        while end < len(body) and body[end][0] in "-\\":
            end += 1
        stop = end
        while stop < len(body) and body[stop][0] == "+":
            stop += 1
        if stop > end:  # the same relative position in the added lines
            anchors.append(end + (at - start) * (stop - end) // (end - start))
    total = max(cap - len(head) - 3 * len(GAP), 0)
    shortest = min(len(body[i]) for i in anchors)
    width = max(total - shortest, total // 2) if len(anchors) > 1 else total
    body = [text if len(text) <= width else text[:max(width - len(CUT), 0)] + CUT for text in body]
    # The anchors come first; what is left of the cap shows the lines around them.
    keep = set(anchors)
    share = (total - sum(len(body[i]) for i in anchors)) // len(anchors)
    for anchor in anchors:
        room, low, high = share, anchor - 1, anchor + 1
        while True:
            grown = False
            for i in (high, low):
                if 0 <= i < len(body) and (i in keep or len(body[i]) <= room):
                    room -= 0 if i in keep else len(body[i])
                    keep.add(i)
                    high, low = (high + 1, low) if i == high else (high, low - 1)
                    grown = True
            if not grown:
                break
    out, last = [head], -1
    for i in sorted(keep):
        out += [GAP] * (i != last + 1) + [body[i]]
        last = i
    out += [GAP] * (last < len(body) - 1)
    return "".join(out)[:cap]


def focus_diff(diff, line, cap):
    """Shorten one path's diff to at most cap characters, keeping the hunks nearest to a line of the old file.

    A cut at the top of the file can drop the one hunk that fixed the finding, and the
    classifier then cannot tell whether it was fixed.
    """
    cap = max(cap, 0)
    starts = [m.start() for m in re.finditer(r"^@@ -\d", diff, re.M)]
    if len(diff) <= cap or not starts or line is None:
        return diff[:cap]
    hunks = [diff[a:b] for a, b in zip(starts, starts[1:] + [len(diff)])]
    note = "[{} of {} hunks shown, nearest to line {}; a shown hunk can be shortened]\n"
    room, kept = cap - starts[0] - len(note.format(len(hunks), len(hunks), line)), {}
    if room <= 0:
        return diff[:cap]
    for i in sorted(range(len(hunks)), key=lambda i: hunk_distance(hunks[i], line)):
        if kept and len(hunks[i]) > room < MIN_PART:
            break
        kept[i] = hunks[i] if len(hunks[i]) <= room else trim_hunk(hunks[i], line, room)
        room -= len(kept[i])
        if kept[i] != hunks[i] or room <= 0:
            break
    return diff[:starts[0]] + note.format(len(kept), len(hunks), line) + "".join(kept[i] for i in sorted(kept))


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
        # GraphQL reports an app's login without the "[bot]" suffix that the web UI shows.
        sources[login.lower().removesuffix("[bot]")] = name
    return sources


def case_id(repo, number):
    return f"{repo.replace('/', '-').lower()}-pr{number}"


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
            "side": thread.get("diffSide"), "resolved": thread["isResolved"],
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
    """Return (source name, how the reviewer matched: "named" or "human"), or (None, None).

    The PR author's own threads never count, even when the author is a named source.
    """
    login = (comment["login"] or "").lower()
    if not login or login == (pr_author or "").lower():
        return None, None
    if login in sources:
        return sources[login], "named"
    if human_source and comment["kind"] == "User":
        return human_source, "human"
    return None, None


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
        source, matched = (label_source(first, pr["author"], cfg["sources"], cfg["human_source"])
                           if first else (None, None))
        if not source:
            continue
        severity = severity_of(first["body"], cfg["severity_pattern"])
        # People rarely write a severity badge, so the filter applies to reviewers matched by
        # --label-source, whatever source name they report under.
        if cfg["severities"] and matched == "named" and severity not in cfg["severities"]:
            continue
        labelled.append((idx, thread, first, source, severity))
    if len(labelled) < cfg["min_labels"]:
        return None, "too few labelled threads"
    shas = [c["oid"] for c in pr["commits"]]
    reviewed = [shas.index(item[2]["commit"]) for item in labelled if item[2]["commit"] in shas]
    if not reviewed:
        return None, "reviewed commit not in PR commit list"
    # The earliest reviewed commit in PR order is the change before any fix.
    pos = min(reviewed)
    prefix_head = shas[pos]
    if any(c["parent_count"] != 1 for c in pr["commits"][:pos + 1]):
        return None, "merge commit before the reviewed commit"
    if pos == len(shas) - 1:
        return None, "no commits after the reviewed commit"
    base, final_head = pr["commits"][0]["parents"][0], shas[-1]
    repo_dir = cfg["repo_dir"]
    if not all(has_commit(repo_dir, sha) for sha in (base, prefix_head, final_head)):
        return None, "pinned commit missing from the local clone"
    # Only the PR's own follow-up commits count as fixes: a merge of the base branch after
    # the review can change a path without fixing anything.
    followups = [(c["oid"], commit_paths(repo_dir, c["oid"])) for c in pr["commits"][pos + 1:]
                 if c["parent_count"] == 1]
    size = changed_lines(repo_dir, base, prefix_head)
    if size is None or not cfg["min_lines"] <= size <= cfg["max_lines"]:
        return None, "change size out of range"
    threads, excluded, reverted_on = [], [], {}
    for idx, thread, first, source, severity in labelled:
        if first["commit"] != prefix_head:
            excluded.append({"thread": idx, "label_source": source, "reviewer": first["login"],
                             "severity": severity, "path": thread["path"], "line": thread["line"],
                             "body": first["body"], "excluded_reason": "posted on another commit"})
            continue
        replies = [c["body"][:400] for c in thread["comments"][1:]
                   if pr["author"] and c["login"] == pr["author"]]
        # A fix that a later commit reverted is no fix. When any follow-up change to the path was
        # exactly reverted, which surviving edit fixed the thread is unknown, so the label is
        # dropped. The classifier also gets the net change at the merged head first, so a
        # partial revert shows as unfixed.
        net = git(repo_dir, "diff", f"{prefix_head}..{final_head}", "--", thread["path"]) or ""
        touched = [sha for sha, paths in followups if thread["path"] in paths]
        if net.strip() and thread["path"] not in reverted_on:
            reverted_on[thread["path"]] = reverted_commits(repo_dir, touched, thread["path"])
        reverted = reverted_on[thread["path"]] if net.strip() else []
        fixes = touched if net.strip() and not reverted else []
        row = {"thread": idx, "label_source": source, "reviewer": first["login"], "severity": severity,
               "path": thread["path"], "line": thread["line"], "resolved": thread["resolved"],
               "body": first["body"], "author_replies": replies, "path_touched_later": bool(fixes),
               "fix_commits": fixes, "reverted_commits": reverted}
        if replies and fixes:
            commits = "".join(git(repo_dir, "show", "--format=commit %H", sha, "--", thread["path"]) or ""
                              for sha in fixes)
            title = "Net change from the reviewed commit to the merged head:\n"
            # The net change starts at the reviewed commit, so the thread's line is a line of its old
            # side. A thread on a deleted line counts lines of the base instead and gives no place;
            # a file fetched before the side was recorded does not say which it is.
            line = thread["line"] if thread.get("side") == "RIGHT" else None
            shown = focus_diff(net, line, cfg["diff_cap"] - len(title))
            later = f"{title}{shown}\n"
            if shown == net:
                later += f"Fix commits on this path:\n{commits}"
            row["later_diff"] = later[:cfg["diff_cap"]]
            threads.append(row)
        else:
            row["excluded_reason"] = ("no author reply" if not replies else
                                      "a change to the path was reverted later" if reverted else
                                      "path not changed at the merged head")
            excluded.append(row)
    if len(threads) < cfg["min_labels"]:
        return None, "too few confirmed-and-fixed threads on the reviewed commit"
    files = paths_changed(repo_dir, base, prefix_head)
    return {
        "id": case_id(cfg["repo"], pr["number"]), "pr": pr["number"], "pr_url": pr["url"], "title": pr["title"],
        "base_sha": base, "prefix_head_sha": prefix_head, "final_head_sha": final_head,
        "prefix_changed_lines": size, "files": files, "threads": threads, "excluded_threads": excluded,
        "transcripts": link_transcripts(cfg["repo"], pr["number"], (prefix_head, final_head), cfg["transcripts"]),
    }, None


def link_transcripts(repo, number, heads, index):
    """Match by recorded identifiers only: a head SHA, or a PR number with its repo. Never by text search."""
    if index is None:
        return None
    return [row["ref"] for row in index
            if row.get("head_sha") in heads or (row.get("pr") == number and row.get("repo") == repo)] or None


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
                     f"Later changes to this path (truncated):\n{t['later_diff']}\n")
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
    seen, real = set(), set()
    for f in findings:
        if not isinstance(f, dict):
            raise MiningError("classifier finding is not an object")
        idx = f.get("idx")
        if type(idx) is not int or not 0 <= idx < n_threads or idx in seen:
            raise MiningError(f"classifier finding idx {idx!r} is invalid or repeated")
        seen.add(idx)
        if f.get("verdict") not in VERDICTS:
            raise MiningError(f"classifier verdict {f.get('verdict')!r} is not one of {VERDICTS}")
        if f["verdict"].startswith("real") and f.get("difficulty") not in DIFFICULTIES:
            raise MiningError(f"classifier difficulty {f.get('difficulty')!r} is not one of {DIFFICULTIES}")
        if f["verdict"] == "real-fixed":
            if not isinstance(f.get("root_cause"), str) or not f["root_cause"].strip():
                raise MiningError(f"finding {idx}: a real-fixed finding needs a root_cause")
            real.add(idx)
    for f in findings:
        dup = f.get("duplicate_of")
        if dup is not None and (f["verdict"] != "real-fixed" or type(dup) is not int
                                or dup >= f["idx"] or dup not in real):
            raise MiningError(f"finding {f['idx']}: duplicate_of must name an earlier real-fixed finding")
    if seen != set(range(n_threads)):
        raise MiningError("classifier skipped a finding")
    return obj


def write_atomic(path, text):
    """Write to a temporary file beside path, then os.replace, so a stopped run leaves no partial record."""
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def prompt_digest(prompt):
    return "sha256:" + hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def sendable_prompt(packet):
    """The prompt as valid UTF-8, and how many bytes were replaced.

    build keeps bytes that are not UTF-8 (surrogateescape), so a fix diff of a Windows-1252
    file can carry them. Replace each with U+FFFD once, so the hash and the call see the same text.
    """
    raw = classify_prompt(packet)
    bad = sum(1 for ch in raw if "\udc80" <= ch <= "\udcff")
    text = raw.encode("utf-8", "surrogateescape").decode("utf-8", "replace") if bad else raw
    return text, bad


def load_classification(out_dir, packet, command=None):
    """A saved record counts only if it classified exactly this packet's prompt (and, when given, command)."""
    path = Path(out_dir) / f"{packet['id']}.json"
    if not path.exists():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("status") != "classified" or record.get("prompt_sha256") != prompt_digest(sendable_prompt(packet)[0]):
        return None
    if command is not None and record.get("classifier") != command:
        return None
    return {**record["classification"], "classifier": record.get("classifier")}


def run_bounded(command, prompt, timeout):
    """Run one call in its own process group and kill the whole group on timeout."""
    # Hold SIGTERM and SIGINT until the call is inside the cleanup block below, so a signal that
    # arrives while the classifier starts cannot leave it running. The child gets the old mask.
    held = {signal.SIGTERM, signal.SIGINT}
    old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, held)
    try:
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True,
                                preexec_fn=lambda: signal.pthread_sigmask(signal.SIG_SETMASK, old_mask))
    except OSError as exc:
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
        raise MiningError(f"cannot start the classifier: {exc}") from None
    except BaseException:
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
        raise
    try:
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)  # a held signal is delivered here
        out, err = proc.communicate(prompt.encode("utf-8"), timeout=timeout)
    except BaseException as exc:  # a timeout, Ctrl-C or SIGTERM: never leave the call running
        stop_group(proc)
        if isinstance(exc, subprocess.TimeoutExpired):
            raise MiningError(f"classifier call exceeded {timeout:.0f} s and was stopped") from None
        raise
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def stop_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        # A descendant in its own session still holds the pipes; stop waiting for it.
        for pipe in (proc.stdout, proc.stderr):
            pipe.close()
        proc.wait()


def exit_on_sigterm(signum, frame):
    # SystemExit unwinds through run_bounded, which stops the classifier's process group.
    raise SystemExit(128 + signum)


def cmd_classify(args):
    previous = signal.signal(signal.SIGTERM, exit_on_sigterm)
    try:
        return classify_all(args)
    finally:
        signal.signal(signal.SIGTERM, previous)


def classify_all(args):
    command = shlex.split(args.command)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.budget_seconds
    errors, left = 0, []
    for packet in read_jsonl(args.input):
        if load_classification(out_dir, packet, args.command) is not None:
            continue
        remaining = deadline - time.monotonic()
        if remaining < 1:
            left.append(packet["id"])
            continue
        prompt, replaced = sendable_prompt(packet)
        if replaced:
            print(f"{packet['id']}: replaced {replaced} bytes that are not UTF-8 with U+FFFD", file=sys.stderr)
        try:
            code, out, err = run_bounded(command, prompt, min(args.timeout, remaining))
            if code != 0:
                raise MiningError(f"classifier exited {code}: {err.strip()[:200]}")
            record = {"status": "classified", "classification": parse_classification(out, len(packet["threads"]))}
        except (MiningError, json.JSONDecodeError, OSError, UnicodeError) as exc:
            errors += 1
            record = {"status": "error", "error": str(exc)[:500]}
        record.update(id=packet["id"], prompt_sha256=prompt_digest(prompt), classifier=args.command,
                      replaced_bytes=replaced)
        write_atomic(out_dir / f"{packet['id']}.json", json.dumps(record, indent=1))
        print(packet["id"], record["status"], flush=True)
    print(f"classifier errors: {errors}")
    if left:
        print(f"budget of {args.budget_seconds} s reached; {len(left)} packets not classified: "
              + ", ".join(left), file=sys.stderr)
    return 1 if errors or left else 0


# ---------- select ----------

def draft_case(packet, classification):
    """One ground-truth defect per root cause; a duplicate thread adds its source, not a defect."""
    by_idx = {f["idx"]: f for f in classification["findings"]}
    truth, excluded, defect_of = [], list(packet["excluded_threads"]), {}
    for i, t in enumerate(packet["threads"]):
        f = by_idx[i]
        if f["verdict"] != "real-fixed":
            excluded.append({**{k: v for k, v in t.items() if k != "later_diff"},
                             "excluded_reason": f"classifier verdict {f['verdict']}"})
            continue
        if f.get("duplicate_of") is not None:
            defect = defect_of[f["duplicate_of"]]
            defect["also_threads"].append(t["thread"])
            defect["found_by"] = sorted(set(defect["found_by"]) | {t["label_source"]})
            defect_of[i] = defect
            continue
        defect = {"id": f"D{len(truth) + 1}", "thread": t["thread"], "also_threads": [],
                  "found_by": [t["label_source"]], "severity": t["severity"], "path": t["path"],
                  "line": t["line"], "difficulty_llm": f["difficulty"], "root_cause": f.get("root_cause", ""),
                  "fix_commits": t["fix_commits"],
                  "validation": "author replied; a later PR commit changed the path"}
        truth.append(defect)
        defect_of[i] = defect
    keep = ("id", "pr", "pr_url", "title", "base_sha", "prefix_head_sha", "final_head_sha",
            "prefix_changed_lines", "files", "transcripts", "provenance")
    return {**{k: packet[k] for k in keep}, "area": classification["area"],
            "classifier": classification.get("classifier"), "ground_truth": truth,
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
        classification = load_classification(args.classified_dir, packet)
        if classification is None:
            unclassified.append(pid)
            continue
        case = draft_case(packet, classification)
        difficulty.update(d["difficulty_llm"] for d in case["ground_truth"])
        cases.append(case)
    hard = [c for c in cases if is_hard(c, args.min_labels)]
    hard.sort(key=lambda c: (-sum(d["difficulty_llm"] == "hard" for d in c["ground_truth"]),
                             -len(c["ground_truth"]), -c["prefix_changed_lines"], c["id"]))
    write_jsonl(args.out, hard)
    sources = collections.Counter(source_name(d) for c in hard for d in c["ground_truth"])
    print(f"{len(cases)} classified, {len(unclassified)} unclassified or stale, {len(hard)} hard on the shortlist")
    print(f"  label difficulty across classified packets: {dict(sorted(difficulty.items()))}")
    print(f"  shortlist labels by source: {dict(sorted(sources.items()))}")
    classifiers = sorted({str(c.get("classifier")) for c in cases})
    if len(classifiers) > 1:
        print(f"  warning: the classified packets come from {len(classifiers)} classifier commands: {classifiers}")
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


def source_name(defect):
    """Defects that several sources reported form their own group, such as 'bot-a+bot-b'."""
    return "+".join(defect.get("found_by") or [defect.get("label_source", "unknown")])


GRADE_FIELDS = ("case_id", "version", "trial", "defect_id", "verdict")
PLAN_FIELDS = ("version", "case_id", "trial")


def read_plan(plan, approved):
    """The planned trial grid: one (version, case_id, trial) row per planned trial."""
    planned = set()
    for row in plan:
        missing = [k for k in PLAN_FIELDS if k not in row]
        if missing:
            raise MiningError(f"plan row lacks {', '.join(missing)}: {json.dumps(row)[:200]}")
        if row["case_id"] not in approved:
            raise MiningError(f"plan names {row['case_id']!r}, which is no approved test case")
        key = (row["version"], row["case_id"], row["trial"])
        if key in planned:
            raise MiningError(f"duplicate plan row for {key}")
        planned.add(key)
    if not planned:
        raise MiningError("the plan is empty")
    versions = {v for v, _, _ in planned}
    for version in sorted(versions):
        left_out = sorted(approved - {c for v, c, _ in planned if v == version})
        if left_out:
            raise MiningError(f"the plan leaves {', '.join(left_out)} out of version {version!r}")
    # Pooled recall weights each test case by its trials, so versions must plan equal counts.
    counts = collections.Counter((v, c) for v, c, _ in planned)
    for case in sorted(approved):
        per_version = {v: counts[(v, case)] for v in sorted(versions)}
        if len(set(per_version.values())) > 1:
            raise MiningError(f"versions plan different trial counts for {case}: {per_version}; "
                              "plan the same number per test case")
    return planned


def recall_by_source(cases, grades, plan):
    """Pool one grade per planned trial and defect over the approved test cases.

    The plan fixes the denominator: every planned trial must grade every defect of its test
    case. A cell is incomplete when a planned trial left a defect of that source ungraded,
    including a trial with no grade rows at all. Returns (table, skipped trials).
    """
    approved_cases = [c for c in cases if c.get("status") == "approved"]
    if not approved_cases:
        raise MiningError("no test case has status 'approved'; a person approves the final set first")
    source = {(c["id"], d["id"]): source_name(d) for c in approved_cases for d in c["ground_truth"]}
    defects = collections.defaultdict(set)
    for case_id_, defect_id in source:
        defects[case_id_].add(defect_id)
    planned = read_plan(plan, {c["id"] for c in approved_cases})
    table = collections.defaultdict(lambda: {"points": 0.0, "grades": 0})
    seen, graded_trials = set(), set()
    for g in grades:
        missing = [k for k in GRADE_FIELDS if k not in g]
        if missing:
            raise MiningError(f"grade row lacks {', '.join(missing)}: {json.dumps(g)[:200]}")
        key = (g["case_id"], g["defect_id"])
        if key not in source:
            raise MiningError(f"grade for a defect of no approved test case: {key}")
        if g["verdict"] not in POINTS:
            raise MiningError(f"grade verdict {g['verdict']!r} is not found, partial or missed")
        trial = (g["version"], g["case_id"], g["trial"])
        if trial not in planned:
            raise MiningError(f"grade for a trial the plan does not list: {trial}")
        row = (*trial, g["defect_id"])
        if row in seen:
            raise MiningError(f"duplicate grade for {row}")
        seen.add(row)
        graded_trials.add(trial)
        cell = table[(source[key], g["version"])]
        cell["points"] += POINTS[g["verdict"]]
        cell["grades"] += 1
    out = {}
    for version in {v for v, _, _ in planned}:
        for src in set(source.values()):
            expected = {(v, c, t, d) for v, c, t in planned if v == version
                        for d in defects[c] if source[(c, d)] == src}
            cell = table.get((src, version), {"points": 0.0, "grades": 0})
            out[(src, version)] = {**cell, "ungraded": len(expected - seen)}
    return out, sorted(planned - graded_trials, key=str)


def cmd_by_source(args):
    table, skipped = recall_by_source(read_jsonl(args.cases), read_jsonl(args.grades), read_jsonl(args.plan))
    versions = sorted({v for _, v in table})
    print("| label source | " + " | ".join(versions) + " |")
    print("|---" * (len(versions) + 1) + "|")
    incomplete = False
    for src in sorted({s for s, _ in table}):
        cells = []
        for v in versions:
            cell = table[(src, v)]
            if cell["ungraded"]:
                incomplete = True
                cells.append(f"incomplete: {cell['ungraded']} defects ungraded")
            else:
                cells.append(f"{cell['points']:g}/{cell['grades']} = {cell['points'] / cell['grades']:.0%}"
                             if cell["grades"] else "n/a")
        print(f"| {src} | " + " | ".join(cells) + " |")
    for version, case, trial in skipped:
        print(f"version {version!r} skipped planned trial {trial!r} of {case!r}: no grade rows", file=sys.stderr)
    if incomplete:
        print("a version left a planned defect ungraded; its recall is not comparable", file=sys.stderr)
    return 1 if incomplete else 0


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
    b.add_argument("--severities",
                   help="comma list; when set, keep only named-source threads with one of these badges")
    b.add_argument("--min-labels", type=int, default=2)
    b.add_argument("--min-lines", type=int, default=1)
    b.add_argument("--max-lines", type=int, default=3000)
    b.add_argument("--diff-cap", type=int, default=3500, help="characters of later diff per thread; a longer diff keeps the hunks nearest to the thread's line")
    b.add_argument("--transcripts", help="optional JSONL of {head_sha, ref} or {repo, pr, ref} records")
    b.add_argument("--out", required=True)
    c = sub.add_parser("classify", help="LLM verdict and difficulty per thread")
    c.add_argument("--input", required=True, help="output of build")
    c.add_argument("--command", required=True, help="command that reads the prompt on stdin and prints JSON")
    c.add_argument("--out-dir", required=True)
    c.add_argument("--budget-seconds", type=int, required=True,
                   help="shared limit for all classifier calls in this run; counts toward the approved allowance")
    c.add_argument("--timeout", type=int, default=600, help="limit for one call, within the budget")
    s = sub.add_parser("select", help="shortlist hard test cases")
    s.add_argument("--input", required=True, help="output of build")
    s.add_argument("--classified-dir", required=True)
    s.add_argument("--min-labels", type=int, default=2)
    s.add_argument("--min-hard", type=int, required=True, help="fewest hard test cases the decision needs")
    s.add_argument("--out", required=True)
    g = sub.add_parser("by-source", help="recall split by who posted each label")
    g.add_argument("--cases", required=True, help="test cases; only those with status 'approved' count")
    g.add_argument("--plan", required=True,
                   help="JSONL with one row per planned trial: {version, case_id, trial}")
    g.add_argument("--grades", required=True,
                   help="JSONL with one row per trial and defect: {case_id, version, trial, defect_id, verdict}")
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
