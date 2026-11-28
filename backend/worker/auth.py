"""Dashboard accounts: scrypt password hashes, hashed session tokens, rate-limited login with lockout.

Only the dashboard server talks to these endpoints (with the worker token); browsers never do.
CLI for bootstrapping the first admin (prints a one-time password to the operator's terminal):
  docker compose exec worker python -m auth create <username> admin
"""
import base64, hashlib, hmac, secrets, sys

N, R, P = 2 ** 15, 8, 1                 # scrypt cost (~64 MB, ~0.1 s per check)
SESSION_DAYS = 7
MAX_FAILS_USER, MAX_FAILS_IP, WINDOW_MIN = 5, 20, 15


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=N, r=R, p=P, maxmem=128 * 1024 * 1024, dklen=32)
    return f"scrypt${N}${R}${P}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), maxmem=128 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:
        return False


DUMMY_HASH = hash_password(secrets.token_urlsafe(16))  # equalizes timing for unknown usernames


def password_problem(pw: str):
    """None if acceptable, else a reason. Length beats complexity rules."""
    if len(pw) < 12:
        return "Use at least 12 characters."
    if len(pw) > 256:
        return "Use at most 256 characters."
    if pw.lower() in ("password1234", "123456789012", "qwertyuiopas"):
        return "That password is too common."
    return None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def temp_password() -> str:
    return secrets.token_urlsafe(12)  # ~16 chars, shown once


def locked_out(c, username, ip):
    fails_user = c.execute("SELECT count(*) FROM login_attempts WHERE username=%s AND NOT success AND at > now() - make_interval(mins => %s)",
                           (username, WINDOW_MIN)).fetchone()[0]
    fails_ip = c.execute("SELECT count(*) FROM login_attempts WHERE ip=%s AND NOT success AND at > now() - make_interval(mins => %s)",
                         (ip, WINDOW_MIN)).fetchone()[0]
    return fails_user >= MAX_FAILS_USER or fails_ip >= MAX_FAILS_IP


def login(c, username, password, ip, user_agent):
    """Returns (token, user) or raises ValueError with a safe, generic message."""
    username = (username or "").strip().lower()
    if locked_out(c, username, ip):
        c.execute("INSERT INTO login_attempts (username, ip, success) VALUES (%s,%s,false)", (username, ip))
        raise ValueError("Too many failed attempts. Try again in 15 minutes.")
    row = c.execute("SELECT id, password_hash, role, active, must_change FROM users WHERE username=%s", (username,)).fetchone()
    ok = verify_password(password or "", row[1] if row else DUMMY_HASH) and row is not None and row[3]
    c.execute("INSERT INTO login_attempts (username, ip, success) VALUES (%s,%s,%s)", (username, ip, ok))
    if not ok:
        raise ValueError("Wrong username or password.")
    token = secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions (token_hash, user_id, expires_at, ip, user_agent) VALUES (%s,%s,now() + make_interval(days => %s),%s,%s)",
              (token_hash(token), row[0], SESSION_DAYS, ip, (user_agent or "")[:300]))
    c.execute("UPDATE users SET last_login=now() WHERE id=%s", (row[0],))
    return token, {"id": row[0], "username": username, "role": row[2], "must_change": row[4]}


def session_user(c, token):
    if not token:
        return None
    row = c.execute("SELECT u.id, u.username, u.role, u.must_change FROM sessions s JOIN users u ON u.id=s.user_id "
                    "WHERE s.token_hash=%s AND s.expires_at > now() AND u.active", (token_hash(token),)).fetchone()
    return dict(zip(["id", "username", "role", "must_change"], row)) if row else None


def main(argv):
    import os, psycopg
    if len(argv) != 4 or argv[1] != "create" or argv[3] not in ("admin", "reviewer"):
        sys.exit("usage: python -m auth create <username> admin|reviewer")
    pw = temp_password()
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("INSERT INTO users (username, password_hash, role) VALUES (%s,%s,%s)", (argv[2].lower(), hash_password(pw), argv[3]))
    print(f"Created {argv[3]} '{argv[2].lower()}'. One-time password (change it after first login): {pw}")


if __name__ == "__main__":
    main(sys.argv)
