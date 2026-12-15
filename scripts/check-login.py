#!/usr/bin/env python3
"""Log in to a running instance with a password and check the answer of TYPO3.

Sends the login form the way a browser does and fails unless the result is the
expected one. A page that is neither a logged-in page nor the login form with
its error message, for example the one for too many attempts, fails as well: it
says nothing about the password.

Usage: LOGIN_PASSWORD=... check-login.py <base URL> <path of the login page>
           <user name> accepted|refused [CA file]

Standard library only. Exit status 1 if the result is not the expected one.
"""

from __future__ import annotations

import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.cookiejar import CookieJar, DefaultCookiePolicy


class LoginForm(HTMLParser):
    """Collect the fields and the target of the form that has a password field."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.action = ""
        self.fields: dict[str, str] = {}
        self._open: tuple[str, dict[str, str], bool] | None = None
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "form":
            self._open = (values.get("action", ""), {}, False)
        elif tag == "input" and self._open:
            action, fields, password = self._open
            if values.get("name") and values.get("type") not in {"checkbox", "radio", "submit"}:
                fields[values["name"]] = values.get("value", "")
            self._open = (action, fields, password or values.get("type") == "password")

    def handle_endtag(self, tag: str) -> None:
        if tag == "form" and self._open:
            action, fields, password = self._open
            if password and not self.fields:
                self.action, self.fields = action, fields
            self._open = None


def same_host_path(url: str, page: str = "/") -> str:
    parts = urllib.parse.urlsplit(urllib.parse.urljoin("https://host" + page, url))
    return parts.path + (f"?{parts.query}" if parts.query else "")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


class Browser:
    def __init__(self, base: str, ca_file: str | None) -> None:
        self.base = base.rstrip("/")
        # TYPO3 takes every request for https behind its proxy, so it marks its
        # cookies as secure also when the container is asked directly over http.
        cookies = CookieJar(DefaultCookiePolicy(secure_protocols=("http", "https")))
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cookies),
            urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca_file)),
            NoRedirect(),
        )
        self.referer = "https://" + urllib.parse.urlsplit(self.base).netloc

    def open(self, path: str, data: dict[str, str] | None = None, referer: str = "/") -> tuple[int, str, str]:
        """Return the status, the page and the path that a redirect names."""
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        request = urllib.request.Request(self.base + path, body, {"Referer": self.referer + referer})
        try:
            with self.opener.open(request, timeout=60) as answer:
                return answer.status, answer.read().decode("utf-8", "replace"), ""
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8", "replace"), same_host_path(error.headers.get("Location", ""))


def login(browser: Browser, path: str, user: str, password: str) -> str:
    """Return "accepted", "refused" or a description of an unexpected answer."""
    status, page, _ = browser.open(path)
    form = LoginForm(page)
    if status != 200 or not form.fields:
        return f"no login form on {path} (status {status})"
    backend = "userident" in form.fields
    fields = form.fields | ({"username": user, "p_field": password, "userident": password} if backend else {"user": user, "pass": password})
    status, page, location = browser.open(same_host_path(form.action, path), fields, path)
    if backend and status in {302, 303}:
        # The module menu exists only for a user who is logged in.
        status, page, _ = browser.open(location, referer=path)
        return "accepted" if status == 200 and "modulemenu" in page else f"redirect, but no backend (status {status})"
    if not backend and status in {200, 302, 303}:
        status, page, _ = browser.open(path, referer=path)
        if status == 200 and 'value="logout"' in page:
            return "accepted"
        return "refused" if status == 200 and LoginForm(page).fields else f"unexpected page (status {status})"
    if status == 200 and "t3-login-error" in page and LoginForm(page).fields:
        return "refused"
    return f"unexpected answer (status {status})"


def main(argv: list[str]) -> int:
    if len(argv) not in {5, 6} or argv[4] not in {"accepted", "refused"}:
        print(__doc__, file=sys.stderr)
        return 2
    base, path, user, expected = argv[1:5]
    result = login(Browser(base, argv[5] if len(argv) == 6 else None), path, user, os.environ.get("LOGIN_PASSWORD", ""))
    ok = result == expected
    print(f"{'ok: ' if ok else '::error::'}login of {user} on {path}: {result}, expected {expected}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
