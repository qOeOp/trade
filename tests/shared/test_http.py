import http.client
import io
from types import SimpleNamespace
import unittest

from shared.http import body_length, trusted


def request(*lines: str):
    """A handler as far as body_length and trusted read it: the headers parsed from `lines`."""
    raw = "".join(f"{line}\r\n" for line in lines) + "\r\n"
    return SimpleNamespace(headers=http.client.parse_headers(io.BytesIO(raw.encode("latin-1"))))


class BodyLengthTests(unittest.TestCase):
    def test_one_plain_length_or_none_is_read(self):
        self.assertEqual(body_length(request("Content-Length: 42")), 42)
        self.assertEqual(body_length(request()), 0)

    def test_a_body_framed_any_other_way_is_refused(self):
        for lines in (("Transfer-Encoding: chunked",), ("Transfer-Encoding: chunked", "Content-Length: 2"),
                      ("Content-Length: 2", "Content-Length: 100"), ("Content-Length: 2", "Content-Length: 2"),
                      ("Content-Length: -1",), ("Content-Length: 1_0",), ("Content-Length: 1" + "0" * 18,)):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                body_length(request(*lines))


class TrustedTests(unittest.TestCase):
    def test_one_named_host_from_an_admitted_site_is_trusted(self):
        self.assertTrue(trusted(request("Host: a", "Sec-Fetch-Site: same-origin"), {"a"}, ("cross-site",)))
        self.assertTrue(trusted(request("Host: a"), {"a"}, ("cross-site",)))

    def test_a_second_host_or_site_header_never_hides_the_first(self):
        for lines in (("Host: a", "Host: b"), ("Host: a", "Host: a"), (),
                      ("Host: a", "Sec-Fetch-Site: same-origin", "Sec-Fetch-Site: cross-site"),
                      ("Host: a", "Sec-Fetch-Site: cross-site", "Sec-Fetch-Site: same-origin")):
            with self.subTest(lines=lines):
                self.assertFalse(trusted(request(*lines), {"a"}, ("cross-site",)))

    def test_a_request_line_without_a_version_has_no_headers_and_is_not_trusted(self):
        """http.server reads no headers then and leaves a plain dict (#7008)."""
        self.assertFalse(trusted(SimpleNamespace(headers={}), {"a"}, ("cross-site",)))


if __name__ == "__main__":
    unittest.main()
