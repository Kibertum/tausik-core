"""CLI transport for bounded delivery; domain logic stays in delivery_budget."""

from __future__ import annotations

import json
import os

from delivery_budget import bind, create, diagnose, resume, status


def add_delivery_parser(sub):
    parser = sub.add_parser("delivery", help="Durable candidate budget and operation continuity")
    commands = parser.add_subparsers(dest="delivery_command", required=True)
    new = commands.add_parser("create")
    new.add_argument("slug")
    new.add_argument("--review-limit", type=int, required=True)
    new.add_argument("--verify-limit", type=int, required=True)
    new.add_argument("--failure-limit", type=int, default=2)
    new.add_argument("--max-minutes", type=int, default=150)
    child = commands.add_parser("bind")
    child.add_argument("slug")
    child.add_argument("--source", required=True)
    status = commands.add_parser("status")
    status.add_argument("slug")
    observe_parser = commands.add_parser("observe")
    observe_parser.add_argument("slug")
    poll = commands.add_parser("resume")
    poll.add_argument("slug")
    poll.add_argument("operation_id")
    diagnosis = commands.add_parser("diagnose")
    diagnosis.add_argument("slug")
    for field in ("cause", "changed-strategy", "rejected", "next-action"):
        diagnosis.add_argument("--" + field, required=True)
    amendment = commands.add_parser(
        "amend", help="Append a referenced owner budget or time extension"
    )
    amendment.add_argument("slug")
    for field in ("authorization-id", "authorization-ref", "reason"):
        amendment.add_argument("--" + field, required=True)
    amendment.add_argument("--add-verify", type=int, required=True)
    amendment.add_argument("--add-calls", type=int, default=0)
    amendment.add_argument("--add-review", type=int, default=0)
    amendment.add_argument("--max-minutes", type=int, required=True)
    history = commands.add_parser("history", help="Full retained candidate contract and history")
    history.add_argument("candidate_id")


def cmd_delivery(svc, args):
    if (
        args.delivery_command not in {"status", "resume", "history"}
        and os.environ.get("TAUSIK_ENFORCE_EXECUTION_LEASE") == "1"
    ):
        from service_execution_lease import consume_mcp_authorization
        from work_continuity import enforce_continuity_boundary

        arguments = {"slug": args.slug, "action": "delivery." + args.delivery_command}
        lease = consume_mcp_authorization(svc, route="cli_task_mutation", arguments=arguments)
        enforce_continuity_boundary(svc, lease, "cli_task_mutation", arguments)
        with svc.be.transaction():
            previous = getattr(svc, "_authorized_execution_lease", None)
            svc._authorized_execution_lease = lease
            try:
                _cmd_delivery(svc, args)
            finally:
                svc._authorized_execution_lease = previous
        return
    _cmd_delivery(svc, args)


def _cmd_delivery(svc, args):
    result: dict | None
    if args.delivery_command == "history":
        from delivery_projection import history

        result = history(svc, args.candidate_id)
    elif args.delivery_command == "amend":
        from delivery_amendment import amend

        result = amend(
            svc,
            args.slug,
            authorization_id=args.authorization_id,
            authorization_ref=args.authorization_ref,
            reason=args.reason,
            add_verify=args.add_verify,
            add_calls=args.add_calls,
            add_review=args.add_review,
            max_minutes=args.max_minutes,
        )
    elif args.delivery_command == "create":
        result = create(
            svc,
            args.slug,
            review_limit=args.review_limit,
            verify_limit=args.verify_limit,
            failure_limit=args.failure_limit,
            max_minutes=args.max_minutes,
        )
    elif args.delivery_command == "bind":
        result = bind(svc, args.slug, args.source)
    elif args.delivery_command == "resume":
        result = resume(svc, args.slug, args.operation_id)
    elif args.delivery_command == "observe":
        from delivery_observation import observe

        result = observe(svc, args.slug)
    elif args.delivery_command == "diagnose":
        result = diagnose(
            svc,
            args.slug,
            cause=args.cause,
            changed_strategy=args.changed_strategy,
            rejected=args.rejected,
            next_action=args.next_action,
        )
    else:
        result = status(svc, args.slug)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":  # pragma: no cover - exercised by subprocess guard tests
    from cli_entrypoint import refuse_direct_run

    refuse_direct_run(__file__)
