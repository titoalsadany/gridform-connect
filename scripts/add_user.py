"""Create a local account directly in the database, e.g. a short demo password the sign-up form refuses.

Usage: python scripts/add_user.py tito 12345 [data/studies.sqlite3]
Local use only: anyone who can run this already has the database file.
"""
import os
import sys

from gridform.accounts import AccountStore


def main(argv):
    if len(argv) not in (3, 4):
        print(__doc__.strip())
        return 2
    path = argv[3] if len(argv) == 4 else os.environ.get('GRIDFORM_DB', 'data/studies.sqlite3')
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    if AccountStore(path).register(argv[1], argv[2]) is None:
        print(f'The user "{argv[1]}" already exists in {path}.')
        return 0
    print(f'Created the user "{argv[1]}" in {path}.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
