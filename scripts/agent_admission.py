"""Local owner CLI for future compute-queue admission of one registered agent.

Run only in the authorized backend environment. Does not terminate processes,
revoke credentials or cancel in-flight requests. No automatic release.
"""
import argparse
import json
import os

from app.background_admission import AgentAdmission


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "hold", "release"))
    parser.add_argument("agent")
    parser.add_argument("--reason")
    parser.add_argument("--expected-generation", type=int)
    args = parser.parse_args()
    if args.action != "status" and (not args.reason or args.expected_generation is None):
        parser.error("Explicit reason and observed generation required")
    control = AgentAdmission(os.getenv("ORQEVIA_COMPUTE_QUEUE_DB", "/data/compute-queue.db"))
    if args.action == "status":
        report = control.agent_state(args.agent)
    else:
        report = control.set_agent_held(args.agent, args.action == "hold",
                                       expected_generation=args.expected_generation,
                                       actor="OWNER_LOCAL_CLI", reason=args.reason)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
