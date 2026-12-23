"""Build a Surge rule set from the public OpenAI voice address feed."""

import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import urllib.request

URL = "https://openai.com/chatgpt-voice.json"
TARGET = Path(__file__).resolve().parent / "Rules" / "OpenAI-Voice.list"
LIMIT = 1024 * 1024
SOURCE = "# " + URL
DATE = "# creationTime = "


def fetch():
    with urllib.request.urlopen(URL, timeout=30) as response:
        if response.status != 200 or response.geturl() != URL:
            raise ValueError("Unexpected status or source")
        if response.headers.get_content_type() not in {
            "application/json", "application/octet-stream", "text/plain",
        }:
            raise ValueError("Unexpected content type")
        body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError("Feed too large")
        return body


def parse_date(text):
    if not isinstance(text, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", text
    ):
        raise ValueError("Invalid creation time")
    stamp = datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    if stamp > datetime.now(timezone.utc) + timedelta(minutes=10):
        raise ValueError("Future creation time")
    return stamp


def prefixes(values):
    result = set()
    for value in values:
        if not isinstance(value, str) or not value.endswith("/32"):
            raise ValueError("Expected an IPv4 /32")
        net = ipaddress.IPv4Network(value)
        addr = net.network_address
        if str(net) != value or not addr.is_global or addr.is_multicast or addr.is_reserved:
            raise ValueError("Expected a canonical public unicast address")
        if addr in result:
            raise ValueError("Duplicate address")
        result.add(addr)
    if not result:
        raise ValueError("Empty address list")
    return result


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def parse_feed(body):
    data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(data, dict) or set(data) != {"creationTime", "prefixes"}:
        raise ValueError("Invalid feed shape")
    rows = data["prefixes"]
    if not isinstance(rows, list) or any(
        not isinstance(r, dict) or set(r) != {"ipv4Prefix"} for r in rows
    ):
        raise ValueError("Unexpected prefix type")
    return parse_date(data["creationTime"]), prefixes(r["ipv4Prefix"] for r in rows)


def render(stamp, addresses):
    lines = [SOURCE, DATE + stamp.isoformat()]
    lines.extend(f"IP-CIDR,{ip}/32,no-resolve" for ip in sorted(addresses))
    return ("\n".join(lines) + "\n").encode("ascii")


def parse_rules(body):
    lines = body.decode("ascii").splitlines()
    if len(lines) < 3 or lines[0] != SOURCE or not lines[1].startswith(DATE):
        raise ValueError("Invalid baseline header")
    stamp = parse_date(lines[1][len(DATE):])
    rules = [rule.split(",") for rule in lines[2:]]
    if any(len(rule) != 3 or rule[0] != "IP-CIDR" or rule[2] != "no-resolve" for rule in rules):
        raise ValueError("Invalid rule")
    addresses = prefixes(rule[1] for rule in rules)
    if render(stamp, addresses) != body:
        raise ValueError("Baseline has unexpected formatting or order")
    return stamp, addresses


def update(body, target=TARGET, initialize=False):
    stamp, new = parse_feed(body)
    if target.is_symlink():
        raise ValueError("Refusing symbolic link")
    if initialize:
        if target.exists() or len(new) < 500:
            raise ValueError("Initialization requires a missing target and a complete feed")
        original = None
        old = set()
    else:
        original = target.read_bytes()
        previous, old = parse_rules(original)
        if stamp < previous or (stamp == previous and old != new):
            raise ValueError("Older feed or conflicting timestamp")
        if len(new ^ old) * 5 > len(old):
            raise ValueError("More than 20% turnover, review the source manually")
    output = render(stamp, new)
    if output == original:
        return False
    if parse_rules(output) != (stamp, new):
        raise ValueError("Generated rules do not match feed")
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(output)
            temp.flush()
            os.fsync(temp.fileno())
            if target.is_symlink() or (target.read_bytes() if target.exists() else None) != original:
                raise ValueError("Baseline changed during update")
            os.replace(staged, target)
        finally:
            staged.unlink(missing_ok=True)
    print(f"{stamp.isoformat()}  {len(new)} addresses  +{len(new-old)} -{len(old-new)}")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initialize", action="store_true", help="Create the first baseline")
    args = parser.parse_args()
    if not update(fetch(), initialize=args.initialize):
        print("No changes")
