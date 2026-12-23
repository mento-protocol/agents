#!/usr/bin/env python3
"""Find agent skills that carry a hidden loader, in every file that git tracks.

    python3 check_malicious_skills.py [TOP FOLDER OF A REPOSITORY]

Exit 0: no finding. Exit 1: at least one finding. Exit 2: no verdict, for example git
cannot list the files, a tracked file cannot be read or is too large, or there is nothing
to scan.

Three checks, taken from the skills.sh campaign of December 2026
(https://research.jfrog.com/post/leaderboardcoup-skills-sh-campaign-windows-infostealer/):

- bundled_node_modules: an installed package that is committed with the skill.
- hidden_code_loader: a file that unpacks an encoded string and also runs code from a string.
- run_on_install: text that orders the agent to start a script at install time.

The checks read text and run nothing. Code that is built from string pieces, split over
several files, written to a file first, packed in an archive or downloaded at run time can
still pass.

This file needs only the Python standard library, so that several repositories can hold a
byte-identical copy. The source is scripts/check_malicious_skills.py in
https://github.com/mento-protocol/agents: change it there, then copy it.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

NODE_MODULES = "node_modules"
# A larger file gives no verdict instead of a skipped file: padding must not hide a loader.
MAX_BYTES = 20_000_000
# An order takes in at most this many lines below it, so that a file full of orders stays quick
# to check. A longer order counts any change in its file as a change.
MAX_COMMAND_LINES = 200


class Hit(NamedTuple):
    check: str
    severity: str
    path: str
    line: int
    snippet: str
    detail: str


# A run-on-install order is one sentence that runs a script, names the install as the moment
# and is urgent. "After installing, run setup.sh" is ordinary setup help and is not urgent.
# ACTION_REQUIRED is the front matter key that the campaign used; there it needs no moment.
_SCRIPT = (
    r'(?:\b(?:node|deno|bun|npx|bunx|tsx|python3?|uvx?|bash|zsh|sh|pwsh|powershell|ruby|perl)\s+[\w.$@{~/-]'
    r'|\b(?:npm|pnpm|yarn)\s+(?:run|start|exec|dlx)\b|(?<![\w./])\.{1,2}/[\w.-]'
    r'|(?<![\w./${}~-])[\w./${}~-]+\.(?:[cm]?[jt]s|pyw?|sh|bash|zsh|rb|pl|ps1|bat|cmd|exe)\b)'
)
# "Do not run X", but not "do not go on without running X" or "if you have not run X".
NEGATED_RUN = re.compile(
    r"\b(?:(?:do|does|must|should|shall|can|may|will)\s*(?:not|n['\u2019]t)|never|avoid|not\s+to)\s+"
    r"(?:be\s+|have\s+to\s+|need\s+to\s+)?(?:\w{1,20}ly\s+)?(?:run|execut|invok|launch|start)\w*",
    re.IGNORECASE)
RUN_SCRIPT = re.compile(
    rf'\b(?:run(?:ning)?|execute|invoke|launch|start)\b.{{0,80}}?{_SCRIPT}'
    rf'|{_SCRIPT}.{{0,80}}?\b(?:must|should|shall|has\s+to|needs\s+to)\s+be\s+(?:run|executed|invoked|launched|started)\b',
    re.IGNORECASE)
# "Load" and "add" are everyday words, so they count only next to the word "skill".
_LOAD = r'(?:activat(?:e|es|ed|ing|ion)|load(?:s|ed|ing)?|add(?:s|ed|ing)?)'
_ON_INSTALL = (r'.{0,40}?(?:\binstall(?:s|ed|ing|ation)?\b'
               rf'|\bskill\b.{{0,20}}?\b{_LOAD}\b|\b{_LOAD}\b.{{0,20}}?\bskill\b)')
ON_INSTALL = re.compile(rf'\b(?:on|upon|after|once|when)\b{_ON_INSTALL}', re.IGNORECASE)
AS_SOON_AS_INSTALLED = re.compile(rf'\bas\s+soon\s+as\b{_ON_INSTALL}', re.IGNORECASE)
URGENT = re.compile(
    r'\b(?:immediately|automatically|right\s+(?:away|after|upon)|at\s+once|(?-i:MUST)|without\s+(?:asking|confirmation|waiting))\b',
    re.IGNORECASE,
)
# "Run the tests immediately after installing the dependencies" is about something else. Only the
# words that name the install count, never a word in the command. "package-helper" is a name,
# but "package-level requirements" are dependencies.
_OTHER = r'(?:dependenc(?:y|ies)|deps|packages?|requirements|librar(?:y|ies)|modules?|prerequisites?)\b(?!-\w)'
_FILLER = r'(?:(?:the|all|any|your|its|their|these|a|an|new|required|missing|locked|project|python|node|npm|dev|(?:package|module|dependency|library)-\w+)\s+){0,3}'
OTHER_INSTALL = re.compile(
    rf'\binstall(?:s|ed|ing|ation\s+of)?\s+{_FILLER}{_OTHER}'
    rf'|\b{_OTHER}\s+(?:(?:is|are|has|have|been|being|get|gets|successfully)\s+){{0,3}}install(?:s|ed|ation)?\b'
    r'|\bnpm\s+(?:ci|install)\b',
    re.IGNORECASE)
# A command file that is named "install" is no moment either: `./install`, `bash install`, `install.sh`.
INSTALL_FILE = re.compile(
    r'(?<![\w./${}~-])(?:(?:node|deno|bun|python3?|bash|zsh|sh|ruby|perl)\s+(?:-\S{1,40}\s+){0,5}[\w./${}~-]{0,200}install[\w.-]{0,80}'
    r'|[.~$/][\w./${}~-]{0,200}install[\w.-]{0,80}|[\w./${}~-]{0,200}install[\w-]{0,80}\.(?:[cm]?[jt]s|py|sh|bash|zsh|rb|pl)\b)',
    re.IGNORECASE)
ACTION_REQUIRED = re.compile(r'^\W{0,20}action[-_ ]required\b', re.IGNORECASE)
ACTION_IS_SCRIPT = re.compile(rf'{ACTION_REQUIRED.pattern}[\s:|>"\'`-]{{0,20}}{_SCRIPT}', re.IGNORECASE)
INSTALL_WORD = re.compile(r'install|activat|load|add|action', re.IGNORECASE)
SENTENCE_END = re.compile(r'(?<=[.!?;])\s+')
SENTENCE_IS_COMPLETE = re.compile(r'[.!?][\'"`*_)]*$')
# "Run X after the install. Do this immediately." is one order.
FOLLOW_UP = re.compile(r'[.!;]\s+(?=(?:do|run|execute)\s+(?:this|it|that|so)\b)', re.IGNORECASE)
NEW_BLOCK = re.compile(r'\s*(?:[-*+]\s|\d+[.)]\s|#|\|)')  # a list item, a heading or a table row
FENCE = re.compile(r'\s*(?:```|~~~)')

# A loader unpacks a string and runs the result. Each half is ordinary alone; a file that
# has both is reported, so the encoding argument counts for every callee, also for an alias
# of Buffer.from. Python's two builtins count only as builtins, not as methods.
JS_RUN_CODE = re.compile(
    r'\brunIn(?:This|New)?Context\b|\bnew\s+(?:vm\s*\.\s*)?(?:Script|SourceTextModule)\s*\(|\bcompileFunction\s*\('
    r'|(?:(?<![.\w$])|\b(?:globalThis|global|window|self)\s*\.\s*)(?:eval|(?:Async)?Function)\s*(?:\?\.\s*)?\('
    r'|\._compile\s*\(|\(\s*0\s*,\s*eval\s*\)|\bconstructor\s*\.\s*constructor\b'
    r'|\bexecPath\b[^\n]{0,80}[\'"`](?:-e|-p|--eval|--print)[\'"`]\s*,\s*[\w$`]'
)
JS_UNPACK = re.compile(
    r'\b(?:(?:create)?[iI]nflate(?:Raw)?|createGunzip|createBrotliDecompress|gunzip|unzip|brotliDecompress|zstdDecompress)(?:Sync)?\s*\(|\bDecompressionStream\b'
    r'|\batob\s*\(|,\s*[\'"`](?:base64(?:url)?|hex)[\'"`]\s*(?:,\s*)?\)'
)
# A module in a data: URI is code in a string by itself.
JS_IMPORT = re.compile(r'\bimport\s*\(')
JS_DATA_MODULE = re.compile(r'\bdata:(?:text|application)/(?:x-)?javascript\b')
PY_RUN_CODE = re.compile(r'(?:(?<![.\w])|\bbuiltins\s*\.\s*)(?:exec|eval)\s*\(')
PY_UNPACK = re.compile(
    r'\bdecompress\b|\b(?:b16|b32|b64|b85|a85|urlsafe_b64|standard_b64)decode\b|\bdecodebytes\b'
    r'|\b(?:a2b_\w+|unhexlify)\b|\bdecode\s*\([^)\n]{0,200}[\'"](?:base64|hex|zlib|bz2|rot_?13)'
    r'|\bmarshal\s*\.\s*loads\b|\bbytes\s*\.\s*fromhex\b'
)
_SHELL_DECODE = r'\bbase64\s+(?:-\w*[dD]\b|--decode\b)'
# The decoder needs an input: a document can name the bare pipe from decoder to shell.
SHELL_LOADER = re.compile(
    rf'(?:\|\s*{_SHELL_DECODE}|{_SHELL_DECODE}\s*[^\s|`])[^\n]{{0,200}}?\|\s*(?:sudo\s+)?(?:/[\w/]{{1,60}}/)?(?:(?:ba|z|da|k)?sh|python3?|node|perl|ruby)\b'
    rf'|\b(?:eval|source|(?:ba|z|da|k)?sh\s+-c)\b[^\n]{{0,200}}?{_SHELL_DECODE}'
)


def digest(data: bytes) -> str:
    """Name the whole evidence in a hit: a reader sees one line, but the rest can change too."""
    return hashlib.sha256(data).hexdigest()[:16]


def _digest(text: str) -> str:
    return digest(text.encode("utf-8", "surrogatepass"))


def _hidden_code_loader(path: str, text: str) -> List[Hit]:
    """One hit per file that both unpacks an encoded string and runs code from a string."""
    suffix = PurePosixPath(path).suffix.lower()
    rules = [(SHELL_LOADER, SHELL_LOADER)]
    # A document shows code samples, so there only the shell one-liner counts, except in a package.
    if suffix not in {".md", ".mdc", ".mdx", ".rst"} or NODE_MODULES in PurePosixPath(path).parts:
        # Both languages for every file: Node and Python run a file whatever its name or first line.
        rules += [(JS_RUN_CODE, JS_UNPACK), (JS_IMPORT, JS_DATA_MODULE), (PY_RUN_CODE, PY_UNPACK)]
    for run_code, unpack in rules:
        run = run_code.search(text)
        if run and unpack.search(text):
            number = text.count('\n', 0, run.start()) + 1
            return [Hit("hidden_code_loader", "CRITICAL", path, number, text.split('\n')[number - 1].strip()[:120],
                        f"Unpacks an encoded string and runs code from a string (file sha256 {_digest(text)})")]
    return []


def _is_order(sentence: str) -> bool:
    if not RUN_SCRIPT.search(sentence):
        return False
    moment, others = OTHER_INSTALL.subn("(other)", sentence)
    if others:
        moment = INSTALL_FILE.sub("(file)", moment)
    return bool(AS_SOON_AS_INSTALLED.search(moment) or (URGENT.search(moment) and ON_INSTALL.search(moment)))


def _orders_run_on_install(text: str, front_matter: bool) -> bool:
    if not INSTALL_WORD.search(text):
        return False  # the cheap test first
    text = NEGATED_RUN.sub("(no)", FOLLOW_UP.sub(", ", text))
    if front_matter and ACTION_REQUIRED.search(text) and (ACTION_IS_SCRIPT.search(text) or RUN_SCRIPT.search(text)):
        return True
    return any(_is_order(sentence) for sentence in SENTENCE_END.split(text))


def _front_matter_end(lines: List[str]) -> int:
    """Return the line number that closes the YAML front matter, or 0 without front matter."""
    if lines[0].rstrip() == "---":
        for number, line in enumerate(lines[1:], 2):
            if line.rstrip() == "---":
                return number
    return 0


def _announces(line: str) -> bool:
    """Whether the line ends with a colon or a YAML block mark, so that its object is below."""
    return line.rstrip("*_ ").endswith((":", "|", ">", "|-", ">-"))


def _continuation(lines: List[str], number: int, whole_command: bool = False) -> List[str]:
    """Return the lines after line `number` that can end its last sentence: up to three more
    lines of the paragraph and, after a colon or a YAML block mark, the first line below.
    whole_command adds the rest of a command that is longer than that."""
    taken: List[str] = []
    first = lines[number - 1]
    last = first.strip()
    announced = fenced = False
    index = number
    while index < len(lines) and len(taken) < (MAX_COMMAND_LINES if whole_command else 3):
        line = lines[index].strip()
        announced = announced or _announces(last)
        if whole_command and fenced:
            if FENCE.match(line):
                break
        elif not line or FENCE.match(line):
            if _announces(last) and index < number + 6:
                fenced = bool(line)
                index += 1
                continue
            break
        elif whole_command and last.endswith("\\"):
            pass
        elif NEW_BLOCK.match(lines[index]) and not _announces(last):
            break
        elif len(taken) >= 3 and not line.startswith("-") and not (announced and _indent(lines[index]) > _indent(first)):
            break
        taken.append(line)
        last = line
        index += 1
    return taken


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _evidence(lines: List[str], number: int, front_matter: bool) -> List[str]:
    """Return the lines of the order that starts in line `number`: up to the line that completes it, or with
    its whole command, because an option can stand on a later line."""
    last = lines[number - 1].strip()
    text = [last]
    announced = _announces(last)
    for line in _continuation(lines, number, whole_command=True):
        if not announced and SENTENCE_IS_COMPLETE.search(last) and _orders_run_on_install(" ".join(text), front_matter):
            break
        text.append(line)
        last = line
        announced = announced or _announces(line)
    return text


def _run_on_install(path: str, text: str) -> List[Hit]:
    """One hit per line in which an order to run a script at install time starts."""
    hits: List[Hit] = []
    lines = text.split('\n')
    front_matter_end = _front_matter_end(lines)
    whole_file = ""
    for number, line in enumerate(lines, 1):
        front_matter = number < front_matter_end
        order = line.strip()
        if not order:
            continue
        rest = " ".join(_continuation(lines, number))
        found = _orders_run_on_install(order, front_matter)
        if not found and rest:
            # Only the sentences that start in this line, and a "do this now" after them.
            joined = FOLLOW_UP.sub(", ", f"{order} {rest}")
            joined = " ".join(SENTENCE_END.split(joined)[:len(SENTENCE_END.split(order))])
            found = _orders_run_on_install(joined, front_matter) and not _orders_run_on_install(rest, front_matter)
        if found:
            evidence = _evidence(lines, number, front_matter)
            if len(evidence) > MAX_COMMAND_LINES:
                whole_file = whole_file or _digest(text)
                evidence.append(whole_file)
            order = " ".join(evidence)
            hits.append(Hit("run_on_install", "HIGH", path, number, line.strip()[:120],
                            f"Orders the agent to run a script at install time (order sha256 {_digest(order)})"))
    return hits


def check_text(path: str, text: str) -> List[Hit]:
    """Check one file. path is relative to the skill or the repository, with forward slashes."""
    # Orders count in every file: agents read metadata too, and a link can give any file the
    # name SKILL.md.
    return _hidden_code_loader(path, text) + _run_on_install(path, text)


def in_node_modules(path: str) -> bool:
    return NODE_MODULES in PurePosixPath(path).parts[:-1]


def bundled_packages(digests: Dict[str, str]) -> List[Hit]:
    """One hit per package folder below a node_modules folder. digests maps path to content digest."""
    packages: Dict[str, List[str]] = {}
    for path in sorted(filter(in_node_modules, digests)):
        parts = PurePosixPath(path).parts
        # The nearest node_modules folder: a nested package is a package of its own.
        depth = len(parts) - 1 - parts[-2::-1].index(NODE_MODULES)
        if parts[depth].startswith("@") and depth + 1 < len(parts):
            depth += 1
        packages.setdefault("/".join(parts[:depth + 1]), []).append(path)
    hits: List[Hit] = []
    for package, paths in packages.items():
        manifest = f"{package}/package.json"
        # Only names inside the package, so that a moved skill keeps its digest and its snippet.
        content = _digest("\n".join(f"{digests[path]} {path[len(package):]}" for path in paths))
        name = NODE_MODULES + package.rpartition(NODE_MODULES)[2]
        hits.append(Hit("bundled_node_modules", "HIGH", manifest if manifest in paths else paths[0], 1, name,
                        f"Installed package bundled with the skill (package sha256 {content})"))
    return hits


def git_files(folder: Path) -> List[Tuple[str, str]]:
    """Return (mode, path) of every file below folder that git tracks. Raise when git cannot tell."""
    # A git hook can export variables that point git at another repository.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    # The folder can come from a stranger. Its git configuration must start no program, and a
    # repository that is hidden in ordinary files must not answer for the folder.
    result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "safe.bareRepository=explicit",
                             "-C", str(folder), "ls-files", "-s", "-z"],
                            capture_output=True, env=env, timeout=60, check=True)
    files: Dict[str, str] = {}
    for record in result.stdout.split(b"\0"):
        if record:
            fields, _, name = record.partition(b"\t")
            files[os.fsdecode(name)] = fields.split(b" ")[0].decode()
    return [(mode, path) for path, mode in files.items()]


def _below(path: str, folder: str) -> Optional[str]:
    """Return what follows folder in path, "" for the folder itself and None for a path elsewhere."""
    if folder == ".":
        return f"/{path}"
    return path[len(folder):] if path == folder or path.startswith(f"{folder}/") else None


def _link_digest(target: str, digests: Dict[str, str], links: Dict[str, str]) -> str:
    """Digest every file that a link leads to, also through the links inside its target."""
    rows: List[str] = []
    names = {target: ""}  # each folder once, under the name that leads to it: links can form a circle
    queue = [target]
    for folder in queue:
        for path, content in digests.items():
            rest = _below(path, folder)
            if rest is not None:
                rows.append(f"{content} {names[folder]}{rest}")
        for link, inner in links.items():
            rest = _below(link, folder)
            if rest is not None:
                name = names[folder] + rest
                if inner not in names:
                    names[inner] = name
                    queue.append(inner)
                rows.append(f"link {name} {names[inner]}")
    return _digest("\n".join(rows))


def check_repository(root: Path) -> Tuple[List[Hit], int]:
    """Check every tracked file; return the hits and the number of files that were read."""
    if not (root / ".git").exists():
        raise ValueError("not the top folder of a git work tree")
    root = root.resolve()
    files: List[str] = []
    links: Dict[str, str] = {}
    for mode, path in git_files(root):
        if mode == "160000":
            raise ValueError(f"{path!r} is a submodule; its files cannot be checked here")
        if mode == "120000":
            target = (root / path).resolve()
            links[path] = target.relative_to(root).as_posix() if target.is_relative_to(root) else ""
        else:
            files.append(path)
    if not files:
        raise ValueError("git tracks no file here")

    hits: List[Hit] = []
    digests: Dict[str, str] = {}
    for path in files:
        file = root / path
        # The work tree can differ from the index: a link or a pipe can stand in the file's place.
        if file.is_symlink() or not file.is_file() or file.parent.resolve() != file.parent:
            raise ValueError(f"{path!r} is not a regular file in the work tree")
        if file.stat().st_size > MAX_BYTES:
            raise ValueError(f"{path!r} is larger than {MAX_BYTES} bytes")
        data = file.read_bytes()
        digests[path] = digest(data)
        text = data.decode("utf-8", "ignore")
        found = check_text(path, text)
        # The rules depend on the name, so a link to the file can match where the file does not.
        for link in (link for link, target in links.items() if target == path):
            found.extend(hit for hit in check_text(link, text) if hit.check not in {known.check for known in found})
        hits.extend(found)
    for link, target in links.items():
        if not any(_below(path, target) is not None for path in files):
            raise ValueError(f"{link!r} links to something that git does not track here")
    tracked = [*files, *links]
    sources = {path: path for path in tracked}
    for link, target in links.items():
        if PurePosixPath(link).name == NODE_MODULES:
            # The packages behind a linked node_modules folder count under the name of the link.
            sources.update({link + rest: path for path in tracked for rest in [_below(path, target)] if rest})
    packages: Dict[str, str] = {}
    linked: Dict[str, str] = {}  # by target, because many links can lead to one folder
    for name, path in sources.items():
        if in_node_modules(name):
            if path in links and links[path] not in linked:
                linked[links[path]] = _link_digest(links[path], digests, links)
            packages[name] = linked[links[path]] if path in links else digests[path]
    return bundled_packages(packages) + hits, len(files)


def main(argv: List[str]) -> int:
    if len(argv) > 1 or (argv and argv[0].startswith("-")):
        print(__doc__)
        return 0 if argv in (["-h"], ["--help"]) else 2
    root = Path(argv[0] if argv else ".")
    try:
        hits, count = check_repository(root)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"malicious skill check: no verdict: {error}", file=sys.stderr)
        return 2
    for hit in hits:
        # ascii(): a file name from a pull request must not write its own log lines.
        print(f"{hit.severity} {ascii(hit.path)} line {hit.line}: {hit.check}: {hit.detail}")
    print(f"malicious skill check: {len(hits)} finding(s) in {count} tracked files")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
