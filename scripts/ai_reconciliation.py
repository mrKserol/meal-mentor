"""Offline maintenance. Run via python -m scripts.ai_reconciliation against an explicitly selected database."""

import argparse
from datetime import datetime
import json
import os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list")
    resolve = sub.add_parser("resolve")
    resolve.add_argument("user_id", type=int)
    resolve.add_argument("operation")
    resolve.add_argument("outcome", choices=("accepted", "rejected"))
    resolve.add_argument("--actor-id", type=int, required=True)
    resolve.add_argument("--attempt-count", type=int, required=True)
    resolve.add_argument(
        "--evidence", required=True, help="Verified provider case reference, no private text"
    )
    resolve.add_argument("--worker-stopped", action="store_true", required=True)
    args = parser.parse_args()
    if not os.environ.get("DATABASE_URL"):
        parser.error("Select DATABASE_URL explicitly")

    from app.db.models import AIReservation
    from app.db.session import SessionLocal
    from app.services.ai_quota import reconcile

    with SessionLocal() as db:
        if args.action == "list":
            rows = db.query(AIReservation).filter(AIReservation.status.in_(("unknown", "pending")))
            for row in rows.order_by(AIReservation.created_at):
                print(
                    json.dumps(
                        dict(
                            user_id=row.user_id,
                            operation=row.operation,
                            status=row.status,
                            age_seconds=int((datetime.utcnow() - row.created_at).total_seconds()),
                            attempts=row.attempts,
                            periods=row.periods,
                        )
                    )
                )
        else:
            reconcile(
                db,
                args.user_id,
                args.operation,
                actor_id=args.actor_id,
                outcome=args.outcome,
                expected_attempts=args.attempt_count,
                evidence=args.evidence,
            )


if __name__ == "__main__":
    main()
