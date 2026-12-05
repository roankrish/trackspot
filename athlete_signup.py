"""Email verification links for athlete registration."""
import hashlib
import re
import secrets
import time


LINK_LIFETIME = 24 * 60 * 60
REQUEST_WINDOW = 60 * 60
RESEND_DELAY = 60


def issue(db, email, address, demo=False):
    now = int(time.time())
    db.execute('DELETE FROM athlete_signup_links WHERE expires <= ?', (now,))
    if db.execute('SELECT 1 FROM users WHERE email = ?', (email,)).fetchone():
        if demo:
            raise ValueError('This demo email already has an account. Sign in or use a different .test email.')
        return None
    recent = now - REQUEST_WINDOW
    count, last = db.execute('SELECT COUNT(*), MAX(created) FROM athlete_signup_links '
                             'WHERE email = ? AND created > ?', (email, recent)).fetchone()
    if count >= 5:
        if demo:
            raise ValueError('Too many links for this demo email. Try another .test email or wait an hour.')
        return None
    if not demo and last is not None and now - last < RESEND_DELAY:
        return None
    count = db.execute('SELECT COUNT(*) FROM athlete_signup_links WHERE address = ? AND created > ?',
                       (address, recent)).fetchone()[0]
    if count >= 30:
        if demo:
            raise ValueError('The demo signup limit has been reached. Try again in an hour.')
        return None

    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    db.execute('INSERT INTO athlete_signup_links (digest, email, address, created, expires) VALUES (?, ?, ?, ?, ?)',
               (digest, email, address, now, now + LINK_LIFETIME))
    return token


def verified_address(db, token):
    if isinstance(token, str) and re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        digest = hashlib.sha256(token.encode()).hexdigest()
        row = db.execute('SELECT email FROM athlete_signup_links WHERE digest = ? AND expires > ? '
                         'AND NOT EXISTS (SELECT 1 FROM users WHERE email = athlete_signup_links.email)',
                         (digest, int(time.time()))).fetchone()
        if row:
            return row['email']
    raise ValueError('This verification link is invalid or has expired. Request a new link from athlete sign-up.')
