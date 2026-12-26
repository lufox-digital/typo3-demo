#!/usr/bin/env python3
"""Print the problems of TYPO3 file logs, fit for a public job log.

    cat var/log/typo3_*.log | python3 scripts/show-log-errors.py

Reads what TYPO3's FileWriter wrote and prints the entries of level warning and
above, the most severe first and equal ones once.

The input can hold secrets: PHP puts the first 15 characters of every string
argument into a stack trace, and an extension can log any context. So a trace is
printed without arguments, of the context only the exception and the address of
the request, and values that look like a credential or an address are masked.
A message is free text: a user name or a secret that looks like a word stays.
"""

from __future__ import annotations

import json
import re
import sys

LEVELS = ["EMERGENCY", "ALERT", "CRITICAL", "ERROR", "WARNING"]
MAX_GROUPS = 40
MAX_FRAMES = 15
MAX_ADDRESSES = 5
MAX_MESSAGE = 1000

HEADER = re.compile(
    r'^(?P<date>[A-Z][a-z]{2}, \d{1,2} [A-Z][a-z]{2} \d{4} \d\d:\d\d:\d\d [+-]\d{4})'
    r' \[(?P<level>[A-Z]+)\] request="(?P<request>[^"\n]*)" component="(?P<component>[^"\n]*)": ',
    re.MULTILINE,
)
# "#3 /path/File.php(12): Class->method(" - the arguments follow. The name of a
# closure holds a method with parentheses itself: "{closure:Class::method():64}".
FRAME = re.compile(r"^#\d+ (?:.+?\(\d+\)|\[internal function\]): (?:[^(]|\(\)(?=:\d))*(?=\()")

# A pattern that starts with a repeated class has a lookbehind for that class.
# Without it, the search starts again at each letter of a long word, which takes
# quadratic time.
MASK = "[masked]"
SECRET_WORD = r"passw|pwd|secret|token|api_?key|session|cookie|authorization|credential|userident"
MASKS = [
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w+/=.~-]+"), rf"\1 {MASK}"),
    (
        re.compile(rf"(?i)(?<![\w-])((?=[\w-]*?(?:{SECRET_WORD}))[\w-]+[\"']?\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&)]+)"),
        rf"\1{MASK}",
    ),
    (re.compile(r"(?i)\b(duplicate entry|value:?) '[^']*'"), rf"\1 '{MASK}'"),
    (re.compile(r"(://)[^/@\s]+@"), rf"\1{MASK}@"),
    (re.compile(r"([?&][^=&?#\s\"']+=)[^&#\s\"']*"), rf"\1{MASK}"),
    (re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), MASK),
    (re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.]*\d)"), MASK),
    (
        re.compile(
            r"(?<![\w:])(?:[0-9a-fA-F:]*::[0-9a-fA-F:.]*|(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4})(?![\w:])"
        ),
        MASK,
    ),
]
# A long run of letters and digits: key, hash, session id, JSON web token.
LONG_RUNS = [
    re.compile(r"(?<![\w+=-])(?=[\w+=-]*\d)(?=[\w+=-]*[A-Za-z])[\w+=-]{20,}"),
    re.compile(r"(?<![\w+/])(?=[\w+/]*\d)(?=[\w+/]*[a-z])(?=[\w+/]*[A-Z])[\w+/]{40,}={0,2}"),
]

# The place of an error, which the patterns for long runs would hide: a file of
# the installation, a compiled Fluid template, a page address made of words.
KEEP = re.compile(
    r"((?<![\w./@+-])/var/www/[\w./@+-]+\.(?:php|html|xlf|ya?ml|typoscript)\b"
    r"|\btemplate_\w*_[0-9a-f]{16}\b"
    r"|(?<![\w+=-])(?:[a-z]+|\d{1,4})(?:-(?:[a-z]+|\d{1,4}))+(?![\w+=-]))"
)


def mask(text: str) -> str:
    for pattern, replacement in MASKS:
        text = pattern.sub(replacement, text)
    # Every second part is one that KEEP matched.
    parts = KEEP.split(text)
    for pattern in LONG_RUNS:
        parts[::2] = [pattern.sub(MASK, part) for part in parts[::2]]
    return "".join(parts)


def split_context(body: str) -> tuple[str, dict | None]:
    """The message and the context, which FileWriter appends as "- {JSON}"."""
    start = body.find("- {")
    while start != -1:
        try:
            context = json.loads(body[start + 2 :])
        except ValueError:
            start = body.find("- {", start + 1)
            continue
        return body[:start].rstrip(), context
    if "- {" in body:
        # Not readable as a context, so nothing says which part is one.
        return body[: body.find("- {")].rstrip() + " [context not readable, left out]", None
    return body.rstrip(" -\n"), None


def exception_lines(exception: str) -> list[str]:
    """Class, message and place of each exception of the chain, and its frames without arguments."""
    lines, in_trace, frames = [], False, 0
    for line in exception.split("\n"):
        if line == "Stack trace:":
            in_trace, frames = True, 0
        elif in_trace and re.match(r"Next [\w\\]+: ", line):
            in_trace = False
            lines.append(mask(line))
        elif not in_trace:
            if line:
                lines.append(mask(line))
        elif frame := FRAME.match(line):
            # Any other line of a trace is the rest of an argument with a line break.
            frames += 1
            if frames <= MAX_FRAMES:
                lines.append("  " + frame.group())
            elif frames == MAX_FRAMES + 1:
                lines.append("  ... further frames left out")
    return lines


def entries(log: str) -> list[dict]:
    headers = list(HEADER.finditer(log))
    result = []
    for header, following in zip(headers, [*headers[1:], None]):
        entry = header.groupdict()
        entry["body"] = log[header.end() : following.start() if following else len(log)]
        result.append(entry)
    return result


def report(log: str) -> list[str]:
    found = entries(log)
    if not found:
        return ["No TYPO3 log entry in the input; the log is empty or could not be read."]

    groups: dict[tuple, dict] = {}
    for entry in found:
        if entry["level"] not in LEVELS:
            continue
        message, context = split_context(entry["body"])
        context = context if isinstance(context, dict) else {}
        message = mask(message)
        exception = context.get("exception")
        exception = exception_lines(exception) if isinstance(exception, str) else []
        causes = [line for line in exception if not line.startswith("  ")]
        key = (entry["level"], entry["component"], re.sub(r"\d+", "0", "\n".join([message, *causes])))
        group = groups.setdefault(key, {**entry, "message": message, "exception": exception, "count": 0, "addresses": []})
        group["count"] += 1
        address = context.get("request_url")
        if isinstance(address, str) and mask(address) not in group["addresses"]:
            group["addresses"].append(mask(address))

    problems = sum(group["count"] for group in groups.values())
    lines = [f"{len(found)} log entries, {problems} of level warning and above, {len(groups)} different ones."]
    ordered = sorted(groups.values(), key=lambda group: LEVELS.index(group["level"]))
    for group in ordered[:MAX_GROUPS]:
        times = f" ({group['count']} times, first one shown)" if group["count"] > 1 else ""
        lines.append(f"[{group['level']}] {group['date']} request={group['request']} {group['component']}{times}")
        content = group["message"][:MAX_MESSAGE].split("\n")
        content += [f"address: {address}" for address in group["addresses"][:MAX_ADDRESSES]]
        content += group["exception"]
        # The bar keeps GitHub from reading a logged "::error::" as a command.
        lines += ["  | " + re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", line)[:MAX_MESSAGE] for line in content]
    if len(ordered) > MAX_GROUPS:
        lines.append(f"{len(ordered) - MAX_GROUPS} less severe ones left out.")
    return lines


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    print("\n".join(report(sys.stdin.read())))
