#!/usr/bin/env python3
"""Check security.txt (RFC 9116) and fail before it expires.

An expired file tells a reporter not to trust its contents, so the check fails
--min-days before the date in Expires. Run it from anywhere:

    python3 scripts/check-security-txt.py

That reads docker/web/security.txt, the file the image serves. With --url it
reads the text a server sent from standard input, and also checks that a
Canonical line names that URL:

    url=https://typo3-demo.lufox.de/.well-known/security.txt
    curl -fsS "$url" | python3 scripts/check-security-txt.py --url "$url"

To renew, set Expires to a date less than one year ahead.
--today replaces the current date, to see what the check will say on that day.

Exit status: 0 valid, 1 not valid, 2 the text cannot be read.
Standard library only.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "docker" / "web" / "security.txt"
HTTPS = "https://"


def fields(text: str) -> dict[str, list[str]]:
    """Field values by lower-case name; comments and blank lines are skipped."""
    found: dict[str, list[str]] = {}
    for line in text.splitlines():
        name, colon, value = line.partition(":")
        if colon and not line.startswith("#"):
            found.setdefault(name.strip().lower(), []).append(value.strip())
    return found


def check_fields(found: dict[str, list[str]], url: str | None) -> list[str]:
    errors = []
    for name in ("contact", "expires", "preferred-languages", "canonical"):
        count = len(found.get(name, []))
        if count == 0:
            errors.append(f"the field {name} is missing")
        elif count > 1 and name in ("expires", "preferred-languages"):
            errors.append(f"the field {name} occurs {count} times, allowed is once")
    errors += [
        f"Contact is not a mailto:, https:// or tel: URI: {contact}"
        for contact in found.get("contact", [])
        if not contact.startswith(("mailto:", HTTPS, "tel:"))
    ]
    canonical = found.get("canonical", [])
    errors += [
        f"Canonical is not an https:// URL: {address}"
        for address in canonical
        if not address.startswith(HTTPS)
    ]
    if url and canonical and url not in canonical:
        errors.append(f"no Canonical line names {url}")
    return errors


def check_expires(value: str, now: datetime, min_days: int) -> str | None:
    """What is wrong with the date, or None."""
    try:
        expires = datetime.fromisoformat(value)
    except ValueError:
        return f"Expires is not an RFC 3339 date: {value}"
    if expires.tzinfo is None:
        return f"Expires has no time zone: {value}"
    if expires <= now:
        return f"expired on {expires.date()}"
    if expires - now < timedelta(days=min_days):
        return f"expires on {expires.date()}, in {(expires - now).days} days; renew it"
    if expires - now > timedelta(days=366):
        return f"Expires is more than one year ahead: {expires.date()}"
    return None


def check(text: str, now: datetime, min_days: int, url: str | None) -> list[str]:
    found = fields(text)
    dates = [check_expires(value, now, min_days) for value in found.get("expires", [])]
    return check_fields(found, url) + [error for error in dates if error]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="check standard input, served at this URL")
    parser.add_argument("--min-days", type=int, default=30, metavar="N")
    parser.add_argument("--today", type=date.fromisoformat, metavar="YYYY-MM-DD")
    args = parser.parse_args()

    now = datetime.now(UTC)
    if args.today:
        now = datetime(args.today.year, args.today.month, args.today.day, tzinfo=UTC)
    where = args.url or str(SOURCE)
    try:
        text = sys.stdin.read() if args.url else SOURCE.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"{where}: cannot be read: {error}", file=sys.stderr)
        return 2

    errors = check(text, now, args.min_days, args.url)
    for error in errors:
        print(f"{where}: {error}", file=sys.stderr)
    if not errors:
        print(f"{where}: valid, expires {fields(text)['expires'][0]}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
