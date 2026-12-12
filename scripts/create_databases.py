"""Create isolated application databases on an existing MySQL server."""
import argparse
import re

import pymysql


MODULES = (
    "identity", "customer", "los", "audit", "product_policy", "documents",
    "insurance", "integration_adapter",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--prefix", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", args.prefix):
        parser.error("prefix must be lowercase letters, digits, and underscores")

    connection = pymysql.connect(host=args.host, port=args.port, user=args.user,
                                 password=args.password, autocommit=True,
                                 charset="utf8mb4")
    try:
        with connection.cursor() as cursor:
            for module in MODULES:
                database = f"{args.prefix}_{module}"
                cursor.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{database}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
                print(f"Created or confirmed database: {database}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
