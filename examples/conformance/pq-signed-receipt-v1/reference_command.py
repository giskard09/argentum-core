"""The reference verifier of this set as a command: one receipt on stdin, exit 0 = accept.

    python3 run_command.py --command "python3 reference_command.py"

Uses verify_envelope() from verify.py. Needs the `cryptography` package with ML-DSA. A runner who uses this command is running
the vectors' author's implementation, not their own.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import TRUSTED, verify_envelope  # noqa: E402


def main():
    try:
        env = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError:
        return 2
    if not isinstance(env, dict):
        return 2
    verdict, reason = verify_envelope(env, TRUSTED)
    print(reason)
    return 0 if verdict == "accept" else 1


if __name__ == "__main__":
    sys.exit(main())
