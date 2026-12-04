#!/usr/bin/env python3
"""Trigger a GitHub repository_dispatch event.

Example:
    python trigger_dispatch.py \
        --repo sofa-framework/PerformanceRegression \
        --event-type "Launch perf test from SOFA commit" \
        --payload '{"branch": "master", "commit_hash": "abc123"}'

The token is read from --token, or else from the ACTION_TRIGGER_TOKEN environment
variable (preferred, so it does not appear in shell history / process list).
The payload can be a JSON string or "@path/to/file.json".
"""
import argparse
import json
import os
import sys

import requests


def load_payload(raw: str) -> dict:
    """Parse the payload from a JSON string or from a file (prefixed with @)."""
    if raw.startswith("@"):
        with open(raw[1:], encoding="utf-8") as f:
            return json.load(f)
    return json.loads(raw)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--token", default=os.environ.get("ACTION_TRIGGER_TOKEN"),
                        help="GitHub token (default: $ACTION_TRIGGER_TOKEN)")
    parser.add_argument("--repo", required=True,
                        help="Target repository as 'owner/name'")
    parser.add_argument("--event-type", required=True,
                        help="repository_dispatch event_type")
    parser.add_argument("--payload", default="{}",
                        help="client_payload as a JSON string, or @file.json (default: {})")
    args = parser.parse_args()

    if not args.token:
        parser.error("a token is required (--token or ACTION_TRIGGER_TOKEN env variable)")
    if args.repo.count("/") != 1:
        parser.error("--repo must be of the form 'owner/name'")
    return args


def main() -> int:
    args = parse_args()

    try:
        client_payload = load_payload(args.payload)
    except (json.JSONDecodeError, OSError) as exc:
        print(f"Invalid payload: {exc}", file=sys.stderr)
        return 2

    response = requests.post(
        f"https://api.github.com/repos/{args.repo}/dispatches",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {args.token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={"event_type": args.event_type, "client_payload": client_payload},
        timeout=30,
    )

    if response.status_code == 204:
        print(f"Dispatch '{args.event_type}' sent to {args.repo}.")
        return 0

    print(f"Request failed ({response.status_code}): {response.text}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
