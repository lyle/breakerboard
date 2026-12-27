"""Decide whether a tested main commit can produce a release.

Prepared versions are published only from the exact commit that passed Checks.
The auto-patch path is held throughout a beta series, including manual dispatch.
"""
import argparse
import re

STABLE = re.compile(r"\d+\.\d+\.\d+")
BETA = re.compile(r"(\d+\.\d+\.\d+)-beta\.([1-9]\d*)")


def release_mode(current: str, last: str, event: str, tested: bool,
                 changed: bool, message: str) -> str:
    last = last.removeprefix("v")
    if event == "workflow_run" and not tested:
        return "hold"
    if event == "workflow_run":
        beta = "[publish beta]" in message.lower()
        stable = "[publish stable]" in message.lower()
        if beta and stable:
            raise ValueError("Conflicting release markers")
        if beta:
            match = BETA.fullmatch(current)
            if not match:
                raise ValueError("Beta marker requires a prepared beta manifest")
            previous = BETA.fullmatch(last)
            if previous:
                if match[1] != previous[1] or int(match[2]) < int(previous[2]):
                    raise ValueError("Beta must stay in the active series and not go backwards")
            elif STABLE.fullmatch(last):
                if tuple(map(int, match[1].split("."))) <= tuple(map(int, last.split("."))):
                    raise ValueError("Beta must be newer than the last stable release")
            return "beta"
        if stable:
            previous = BETA.fullmatch(last)
            if not STABLE.fullmatch(current) or not previous or current != previous[1]:
                raise ValueError("Stable marker requires a prepared matching stable version")
            return "stable"
    if BETA.fullmatch(current) or BETA.fullmatch(last):
        return "hold"
    if event == "workflow_dispatch":
        return "bump"
    if not changed or "[skip release]" in message.lower():
        return "hold"
    return "bump"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--current", required=True)
    parser.add_argument("--last", default="")
    parser.add_argument("--event", required=True)
    parser.add_argument("--tested", choices=["true", "false"], required=True)
    parser.add_argument("--changed", choices=["true", "false"], required=True)
    parser.add_argument("--message", default="")
    args = parser.parse_args()
    print(release_mode(args.current, args.last, args.event,
                       args.tested == "true", args.changed == "true", args.message))


if __name__ == "__main__":
    main()
