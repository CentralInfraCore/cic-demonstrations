# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""python3 -I -m ociprov --catalog FILE --state-dir DIR --ctl-token-file FILE [--api H:P] [--ctl H:P] [--tls-cert F --tls-key F]"""
import argparse
import json
import sys
import time

from .mock import Mock, MOCK_VERSION
from .server import Running


def addr(s):
    h, p = s.rsplit(":", 1)
    return h, int(p)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ociprov")
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--ctl-token-file", required=True)
    ap.add_argument("--api", default="127.0.0.1:0")
    ap.add_argument("--ctl", default="127.0.0.1:0")
    ap.add_argument("--tls-cert")
    ap.add_argument("--tls-key")
    ap.add_argument("--seed", default="0")
    ap.add_argument("--expected-host")
    a = ap.parse_args(argv)
    with open(a.ctl_token_file) as f:
        token = f.read().strip()
    if not token:
        sys.exit("empty control token")
    tls = (a.tls_cert, a.tls_key) if a.tls_cert and a.tls_key else None
    m = Mock(a.catalog, a.state_dir, seed=a.seed, expected_host=a.expected_host)
    r = Running(m, addr(a.api), addr(a.ctl), token, tls).start()
    ap_, cp_ = r.ports()
    print(json.dumps({"ready": True, "mock_version": MOCK_VERSION, "api_port": ap_, "ctl_port": cp_, "tls": bool(tls), "catalog_digest": m.catalog.digest()}), flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        r.stop()


if __name__ == "__main__":
    main()
