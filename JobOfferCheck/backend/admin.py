"""Local operator commands, never exposed over HTTP."""

import argparse
import getpass
import re
from sqlalchemy import select
from backend import storage as st
from backend.records import RIGHTS, NewAccount, create_account


def main():
    cli = argparse.ArgumentParser()
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("migrate")
    commands.add_parser("first-run")
    commands.add_parser("create-admin").add_argument("name")
    args = cli.parse_args()
    engine = st.database()
    with engine.begin() as db:
        if args.action == "migrate":
            for row in db.execute(select(st.ledger).order_by(st.ledger.c.version)):
                print(row.version, row.name, row.applied_at)
            return
        if args.action == "first-run":
            if db.scalar(select(st.accounts.c.id).limit(1)):
                return
            args.name = (
                "owner-" + re.sub("[^a-z0-9_.-]", "", getpass.getuser().casefold())[:14]
            )
        issued = create_account(
            db,
            NewAccount(
                name=args.name, role="admin", permissions=sorted(RIGHTS["admin"])
            ),
            dict(name="system", id=None, role="admin"),
        )
    print("Administrator", args.name)
    print("Store this personal key securely. It is displayed once.")
    print(issued["key"])


if __name__ == "__main__":
    main()
