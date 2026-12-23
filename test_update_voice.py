"""Offline regression checks for the public feed and rule sets."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import update_voice as voice


STAMP = "2025-01-01T00:00:00+00:00"
NEXT = "2025-01-02T00:00:00+00:00"
HOSTS = [f"1.0.0.{n}/32" for n in range(1, 11)]


def feed(items=HOSTS, stamp=STAMP):
    return json.dumps({
        "creationTime": stamp,
        "prefixes": [{"ipv4Prefix": x} for x in items],
    }).encode()


class PublicRules(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sample.list"
        self.before = voice.render(*voice.parse_feed(feed()))
        self.path.write_bytes(self.before)

    def reject(self, data):
        with self.assertRaises(ValueError):
            voice.update(data, self.path)
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_order_and_idempotence(self):
        self.assertFalse(voice.update(feed(reversed(HOSTS)), self.path))
        self.assertEqual(self.path.read_bytes(), self.before)
        self.assertIn(b"IP-CIDR,1.0.0.2/32,no-resolve", self.before.splitlines())

    def test_small_change(self):
        changed = feed(HOSTS[:-1] + ["1.0.0.99/32"], NEXT)
        self.assertTrue(voice.update(changed, self.path))
        self.assertEqual(voice.parse_rules(self.path.read_bytes()), voice.parse_feed(changed))

    def test_timestamp_checks(self):
        self.reject(feed(HOSTS[:-1]))
        self.reject(feed(stamp="2024-12-31T23:59:59Z"))
        self.reject(feed(stamp="2025-03-01"))
        self.reject(feed(stamp=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat()))

    def test_empty_or_oversized_change(self):
        self.reject(feed([], NEXT))
        self.reject(feed(HOSTS[3:], NEXT))
        self.reject(feed(HOSTS + ["1.0.1.1/32", "1.0.1.2/32", "1.0.1.3/32"], NEXT))

    def test_invalid_prefix(self):
        for bad in ("0.0.0.0/0", "1.0.0.0/24", "10.0.0.1/32", "127.0.0.1/32",
                    "224.1.0.1/32", "2001:db8::/32", 42, HOSTS[0], "1.1.1.1/32\nFINAL,DIRECT"):
            with self.subTest(bad=bad):
                self.reject(feed(HOSTS + [bad], NEXT))

    def test_invalid_document(self):
        for bad in (b"<html>blocked</html>", b"[]", b'{"prefixes": []}',
                    b'{"creationTime":"2025-01-02T00:00:00Z","prefixes":[{"ipv6Prefix":"::/0"}]}',
                    feed().replace(b'"prefixes"', b'"prefixes": [], "prefixes"')):
            with self.subTest(bad=bad):
                self.reject(bad)

    def test_update_requires_usable_baseline(self):
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):
            voice.update(feed(), self.path)
        self.path.write_bytes(b"")
        with self.assertRaises(ValueError):
            voice.update(feed(), self.path)
        self.assertEqual(self.path.read_bytes(), b"")

    def test_interrupted_write_preserves_last_success(self):
        with patch.object(voice.os, "replace", side_effect=OSError("write failure")):
            with self.assertRaises(OSError):
                voice.update(feed(HOSTS[1:], NEXT), self.path)
        self.assertEqual(self.path.read_bytes(), self.before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_published_list(self):
        _, rules = voice.parse_rules(voice.TARGET.read_bytes())
        self.assertGreater(len(rules), 0)

    def test_video_hosts(self):
        def read(name):
            return [line for line in (voice.TARGET.parent / name).read_text().splitlines()
                    if line.strip() and not line.startswith("#")]
        self.assertEqual(read("Apple-VOD.list"), [
            "DOMAIN,vod-ap-aoc.tv.apple.com", "DOMAIN,vod-ak-aoc.tv.apple.com",
        ])
        apple = read("Apple-TV.list")
        self.assertEqual(len(set(apple)), len(apple))
        self.assertIn("DOMAIN-SUFFIX,tv.apple.com", apple)
        self.assertTrue(all(row.count(",") == 1 and row.startswith(("DOMAIN,", "DOMAIN-SUFFIX,"))
                            for row in apple))
