"""Persistent local staff account. No plaintext password storage or env fallback."""
import argparse
import getpass
import hashlib
import hmac
from pathlib import Path
import secrets
import sqlite3
from contextlib import closing

DB = Path(__file__).resolve().parents[1] / 'data' / 'database' / 'medcall_staff.db'
USER = 'secretariat'

class AuthUnavailable(Exception):
    pass

def derive(password, salt):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**17,
                          r=8, p=1, dklen=32, maxmem=256*1024*1024)

def provision(password, *, reset=False, db=None):
    db = Path(db) if db is not None else DB
    if not 16 <= len(password) <= 256 or not password.strip():
        raise ValueError('Choisissez un mot de passe de 16 à 256 caractères.')
    db.parent.mkdir(parents=True, exist_ok=True)
    salt = secrets.token_bytes(32)
    digest = derive(password, salt)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute('CREATE TABLE IF NOT EXISTS staff_account (id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL, salt BLOB NOT NULL, digest BLOB NOT NULL)')
        if conn.execute('SELECT 1 FROM staff_account WHERE id=1').fetchone() and not reset:
            raise ValueError('Compte déjà créé. Utilisez --reset pour changer le mot de passe.')
        conn.execute('INSERT INTO staff_account VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET username=excluded.username,salt=excluded.salt,digest=excluded.digest', (USER,salt,digest))

def verify(username, password, *, db=None):
    db = Path(db) if db is not None else DB
    try:
        with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro', uri=True)) as conn:
            row = conn.execute('SELECT username,salt,digest FROM staff_account WHERE id=1').fetchone()
        if not row or row[0] != USER or not isinstance(row[1],bytes) or len(row[1])!=32 or not isinstance(row[2],bytes) or len(row[2])!=32:
            raise AuthUnavailable('Compte professionnel non configuré ou invalide.')
        good_user = hmac.compare_digest(username.encode('utf-8'),row[0].encode('utf-8'))
        good_pass = hmac.compare_digest(derive(password,row[1]),row[2])
        return good_user and good_pass
    except (sqlite3.Error, OSError, ValueError, TypeError, MemoryError) as exc:
        raise AuthUnavailable('Compte professionnel indisponible.') from exc

def main():
    parser = argparse.ArgumentParser(description='Configurer le compte local du secrétariat, serveur arrêté.')
    parser.add_argument('--reset', action='store_true', help='Remplacer explicitement le mot de passe existant')
    args = parser.parse_args()
    if DB.exists() and not args.reset:
        print('Base du compte déjà présente. Pour changer le mot de passe : --reset. Aucun changement.')
        return 1
    if args.reset and input('Serveur arrêté ? Confirmer la réinitialisation (oui) : ').strip().lower() != 'oui':
        return 1
    print('Identifiant :', USER)
    password = getpass.getpass('Mot de passe (16 caractères minimum) : ')
    if password != getpass.getpass('Confirmer le mot de passe : '):
        print('Les mots de passe ne correspondent pas. Aucun changement.')
        return 1
    try:
        provision(password, reset=args.reset)
    except (ValueError, sqlite3.Error, OSError, MemoryError) as exc:
        print('Configuration impossible :', str(exc))
        return 1
    print('Compte configuré. Aucun mot de passe en clair enregistré.')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
