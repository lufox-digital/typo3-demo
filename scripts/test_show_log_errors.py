#!/usr/bin/env python3
"""Tests of scripts/show-log-errors.py: python3 scripts/test_show_log_errors.py"""

from __future__ import annotations

import importlib.util
import json
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("show_log_errors", SCRIPTS / "show-log-errors.py")
show = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(show)

# Written by TYPO3 14.3 for an exception that a middleware threw during the
# sitemap crawl of a local stack. Frames 2 to 15 are cut.
CRITICAL = r'''Sat, 26 Dec 2026 16:11:35 +0100 [CRITICAL] request="9c3a8784afedb" component="TYPO3.CMS.Core.Error.DebugExceptionHandler": Core: Exception handler (WEB: BE): RuntimeException, code #1766760000, file /var/www/packages/netresearch-demo-site/Classes/Middleware/SocialWebhookTestReceiver.php, line 65: Forced failure to test the log output (mail probe@example.org, client 192.0.2.7, key a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4)- RuntimeException: Forced failure to test the log output (mail probe@example.org, client 192.0.2.7, key a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4), in file /var/www/packages/netresearch-demo-site/Classes/Middleware/SocialWebhookTestReceiver.php:65 - {"mode":"WEB","application_mode":"BE","exception_class":"RuntimeException","exception_code":1766760000,"file":"/var/www/packages/netresearch-demo-site/Classes/Middleware/SocialWebhookTestReceiver.php","line":65,"message":"Forced failure to test the log output (mail probe@example.org, client 192.0.2.7, key a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4)","request_url":"https://localhost/de/kontakt","request_user_agent":"curl/8.24.0","exception":"RuntimeException: Forced failure to test the log output (mail probe@example.org, client 192.0.2.7, key a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4) in /var/www/packages/netresearch-demo-site/Classes/Middleware/SocialWebhookTestReceiver.php:65\nStack trace:\n#0 /var/www/packages/netresearch-demo-site/Classes/Middleware/SocialWebhookTestReceiver.php(66): Netresearch\\DemoSite\\Middleware\\SocialWebhookTestReceiver::{closure:Netresearch\\DemoSite\\Middleware\\SocialWebhookTestReceiver::process():64}('Short-Secret-1')\n#1 /var/www/vendor/typo3/cms-core/Classes/Http/MiddlewareDispatcher.php(162): Netresearch\\DemoSite\\Middleware\\SocialWebhookTestReceiver->process(Object(TYPO3\\CMS\\Core\\Http\\ServerRequest), Object(Psr\\Http\\Server\\RequestHandlerInterface@anonymous))\n#16 /var/www/public/index.php(33): {closure:/var/www/public/index.php:16}()\n#17 {main}"}
'''
DEBUG = r'''Sat, 26 Dec 2026 16:05:56 +0100 [DEBUG] request="b63a93081f2cd" component="Lochmueller.Index.EventListener.LogIndexEventListener": Execute Lochmueller\Index\Event\StartIndexProcessEvent - {"site":"default","technology":"database","uri":null}
'''
WARNING = r'''Sat, 26 Dec 2026 16:05:27 +0100 [WARNING] request="e02002cf9910f" component="TYPO3.CMS.Core.Localization.LanguagePackService": Requesting https://localize.typo3.org/xliff/a/i/ai_bots_love_markdown-l10n/ai_bots_love_markdown-l10n-de.zip was not successful, got status code 404 (Not Found) - {"request":"https://localize.typo3.org/xliff/a/i/ai_bots_love_markdown-l10n/ai_bots_love_markdown-l10n-de.zip","status":404,"reason":"Not Found"}
'''


def entry(message: str, context: dict | None = None, level: str = "ERROR") -> str:
    data = "- " + json.dumps(context) if context else ""
    return f'Sat, 26 Dec 2026 16:00:00 +0100 [{level}] request="0a" component="Vendor.Thing": {message} {data}\n'


class ShowLogErrorsTest(unittest.TestCase):
    def report(self, log: str) -> str:
        return "\n".join(show.report(log))

    def test_the_exception_of_a_failed_request_comes_first(self) -> None:
        lines = show.report(DEBUG * 200 + WARNING + CRITICAL + DEBUG * 200)
        self.assertEqual("402 log entries, 2 of level warning and above, 2 different ones.", lines[0])
        self.assertIn("[CRITICAL]", lines[1])
        text = "\n".join(lines)
        self.assertIn("RuntimeException, code #1766760000", text)
        self.assertIn("  | address: https://localhost/de/kontakt", lines)
        self.assertIn("SocialWebhookTestReceiver.php(66): ", text)
        self.assertIn("  |   #1 /var/www/vendor/typo3/cms-core/Classes/Http/MiddlewareDispatcher.php(162): ", text)
        self.assertIn("got status code 404 (Not Found)", text)
        self.assertNotIn("StartIndexProcessEvent", text)

    def test_the_trace_has_no_arguments(self) -> None:
        self.assertIn("'Short-Secret-1'", CRITICAL)
        self.assertNotIn("Short-Secret", self.report(CRITICAL))
        trace = "E: m in /a.php:1\nStack trace:\n#0 /a.php(1): A->b('one\ntwo) c(', Array)\n#1 [internal function]: c('x')\n#2 {main}"
        self.assertEqual(
            ["E: m in /a.php:1", "  #0 /a.php(1): A->b", "  #1 [internal function]: c"], show.exception_lines(trace)
        )

    def test_a_frame_without_an_end_is_read_in_linear_time(self) -> None:
        # With two ways to read a closure's name, 30 of them would take minutes.
        self.assertIsNone(show.FRAME.match("#9 a(9): " + "{closure:}" * 5000))

    def test_a_long_word_is_masked_in_linear_time(self) -> None:
        # Quadratic time would take minutes for each of them.
        for word in ("a", "a-", "token", "token-", "?", "?a", "a.", "a+", "/var/www/", "1.", "f:", "template_", "a1/"):
            with self.subTest(word):
                started = time.process_time()
                show.mask(word * (200_000 // len(word)))
                self.assertLess(time.process_time() - started, 5)

    def test_the_name_of_a_nested_closure_is_kept(self) -> None:
        # From a Fluid template that the crawl rendered.
        name = "#12 /a.php(217): template_Image_html_09de0b6335252e91->{closure:{closure:template_Image_html_09de0b6335252e91::render():34}:106}"
        self.assertEqual(["E: m", "  " + name], show.exception_lines(f"E: m\nStack trace:\n{name}(Array, 'x')"))
        for name in ("{closure}", "foo", "include", "A@anonymous->b"):
            with self.subTest(name):
                self.assertEqual(f"#1 a(9): {name}", show.FRAME.match(f"#1 a(9): {name}('x():1')").group())
                self.assertEqual(f"#1 a(9): {name}", show.FRAME.match(f"#1 a(9): {name}()").group())

    def test_a_previous_exception_is_shown(self) -> None:
        chain = "A: first in /a.php:1\nStack trace:\n#0 {main}\n\nNext B\\C: second in /b.php:2\nStack trace:\n#0 {main}"
        self.assertEqual(["A: first in /a.php:1", "Next B\\C: second in /b.php:2"], show.exception_lines(chain))

    def test_values_that_look_like_a_secret_or_an_address_are_masked(self) -> None:
        for value, text in {
            "probe@example.org": "mail probe@example.org",
            "192.0.2.7": "client 192.0.2.7, server",
            "2001:db8::7": "client 2001:db8::7, server",
            "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4": "key a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4",
            "short1": "password=short1",
            "short2": '{"api_key":"short2"}',
            "short3": "Cookie: short3",
            "short4": "Authorization: Bearer short4",
            "short5": "GET /login?user=short5&x=1",
            "short6": "https://name:short6@host/path",
            "short7": "Duplicate entry 'short7' for key 'username'",
            "0b1c2d3e-4f50-4617-8829-3a4b5c6d7e8f": "run 0b1c2d3e-4f50-4617-8829-3a4b5c6d7e8f",
            "Ab1/": "value " + "Ab1/Cd2+" * 6,
        }.items():
            with self.subTest(text):
                output = self.report(entry(text))
                self.assertNotIn(value, output)
                self.assertIn(show.MASK, output)

    def test_ordinary_text_is_not_masked(self) -> None:
        for text in (
            "RuntimeException, code #1766760000, file /var/www/vendor/typo3/cms-core/Classes/Http/RequestHandler.php, line 42",
            "Call to undefined method TYPO3\\CMS\\Core\\Http\\Application::handle() at 16:05:27",
            "Table 'typo3.tx_nrvault_secret' doesn't exist",
            "code #1772564387, file /var/www/vendor/typo3fluid/fluid/src/View/TemplatePaths.php, line 532",
            "Fluid parse error in template template_Default_0123456789abcdef, line 1 at character 1",
            "https://localhost/de/pages/2-columns-offset-right",
        ):
            with self.subTest(text):
                self.assertEqual(text, show.mask(text))

    def test_the_values_of_the_context_are_left_out(self) -> None:
        output = self.report(entry("Login failed", {"username": "visitor", "headers": {"x": "header-value"}}))
        self.assertIn("Login failed", output)
        self.assertNotIn("visitor", output)
        self.assertNotIn("header-value", output)

    def test_a_context_that_cannot_be_read_is_left_out(self) -> None:
        output = self.report(entry("Login failed").rstrip() + ' - {"username":"visitor", cut')
        self.assertIn("Login failed [context not readable, left out]", output)
        self.assertNotIn("visitor", output)

    def test_equal_entries_are_shown_once_with_their_number(self) -> None:
        output = self.report("".join(entry(f"Document page:{n} failed") for n in range(88)))
        self.assertIn("(88 times, first one shown)", output)
        self.assertEqual(1, output.count("Document page"))

    def test_equal_messages_with_different_exceptions_are_both_shown(self) -> None:
        def failed(cause: str, line: int) -> str:
            return entry("Request failed", {"exception": f"{cause} in /a.php:{line}\nStack trace:\n#0 {{main}}"})

        output = self.report(
            failed("RuntimeException: database unavailable", 1)
            + failed("RuntimeException: permission denied", 1)
            + failed("LogicException: permission denied", 1)
            + failed("RuntimeException: database unavailable", 2)
        )
        self.assertIn("4 log entries, 4 of level warning and above, 3 different ones.", output)
        self.assertIn("  | RuntimeException: database unavailable", output)
        self.assertIn("  | RuntimeException: permission denied", output)
        self.assertIn("  | LogicException: permission denied", output)
        self.assertEqual(1, output.count("(2 times, first one shown)"))

    def test_a_logged_workflow_command_does_not_start_a_line(self) -> None:
        output = self.report(entry("first\n::error::second"))
        self.assertIn("::error::second", output)
        self.assertFalse([line for line in output.split("\n") if line.lstrip().startswith("::")])

    def test_an_empty_input_is_not_a_log_without_problems(self) -> None:
        self.assertIn("could not be read", self.report(""))
        self.assertIn("1 log entries, 0 of level warning", self.report(DEBUG))


if __name__ == "__main__":
    unittest.main()
