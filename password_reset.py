"""Short-lived password reset codes and account email delivery."""
from dataclasses import dataclass
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
import hmac
import logging
import os
import secrets
import smtplib
import ssl
import time


CODE_LIFETIME = 10 * 60
RESEND_DELAY = 60
MAX_ATTEMPTS = 5
REQUEST_WINDOW = 60 * 60
MAX_ACCOUNT_REQUESTS = 5
MAX_CLIENT_REQUESTS = 30
CODE_KEY = secrets.token_bytes(32)


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS password_resets (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      nonce TEXT NOT NULL, digest TEXT NOT NULL, expires INTEGER NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS password_reset_requests (
      address TEXT NOT NULL, user_id INTEGER, created INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS password_reset_requests_created ON password_reset_requests(created);
    CREATE INDEX IF NOT EXISTS password_reset_requests_address ON password_reset_requests(address);
    CREATE INDEX IF NOT EXISTS password_reset_requests_user ON password_reset_requests(user_id);
    """)


def digest(user_id, nonce, code):
    return hmac.digest(CODE_KEY, f'{user_id}:{nonce}:{code}'.encode(), 'sha256').hex()


def issue(db, email, address):
    now = int(time.time())
    db.execute('DELETE FROM password_reset_requests WHERE created <= ?', (now - REQUEST_WINDOW,))
    requests = db.execute('SELECT COUNT(*) FROM password_reset_requests WHERE address = ?', (address,)).fetchone()[0]
    if requests >= MAX_CLIENT_REQUESTS:
        return None

    user = db.execute('SELECT id FROM users WHERE email = ?', (email,)).fetchone()
    if user:
        count, latest = db.execute('SELECT COUNT(*), MAX(created) FROM password_reset_requests WHERE user_id = ?',
                                   (user['id'],)).fetchone()
        if count < MAX_ACCOUNT_REQUESTS and (latest is None or now - latest >= RESEND_DELAY):
            code = f'{secrets.randbelow(1_000_000):06d}'
            nonce = secrets.token_hex(16)
            db.execute('INSERT INTO password_resets (user_id, nonce, digest, expires) VALUES (?, ?, ?, ?) '
                       'ON CONFLICT (user_id) DO UPDATE SET nonce = excluded.nonce, digest = excluded.digest, '
                       'expires = excluded.expires, attempts = 0',
                       (user['id'], nonce, digest(user['id'], nonce, code), now + CODE_LIFETIME))
            db.execute('INSERT INTO password_reset_requests VALUES (?, ?, ?)', (address, user['id'], now))
            return code

    db.execute('INSERT INTO password_reset_requests VALUES (?, NULL, ?)', (address, now))
    return None


def consume(db, email, code):
    reset = db.execute('SELECT r.* FROM password_resets r JOIN users u ON u.id = r.user_id '
                       'WHERE u.email = ? AND r.expires > ? AND r.attempts < ?',
                       (email, int(time.time()), MAX_ATTEMPTS)).fetchone()
    if reset is None:
        return None
    user_id = reset['user_id']
    if not hmac.compare_digest(digest(user_id, reset['nonce'], code), reset['digest']):
        db.execute('UPDATE password_resets SET attempts = attempts + 1 WHERE user_id = ?', (user_id,))
        return None
    db.execute('DELETE FROM password_resets WHERE user_id = ?', (user_id,))
    return user_id


@dataclass(frozen=True)
class SMTPSettings:
    host: str
    port: int
    sender: str
    username: str
    password: str

    @classmethod
    def from_environment(cls):
        host = os.environ.get('TRACKSPOT_SMTP_HOST', '').strip()
        if not host:
            return None
        sender = os.environ.get('TRACKSPOT_SMTP_FROM', '').strip()
        try:
            sender = Address(addr_spec=sender).addr_spec
            port = int(os.environ.get('TRACKSPOT_SMTP_PORT') or 587)
            if not 1 <= port <= 65535:
                raise ValueError
        except (ValueError, MessageError, IndexError):
            raise ValueError('Set TRACKSPOT_SMTP_FROM to an email address and TRACKSPOT_SMTP_PORT to a valid port.') from None
        username = os.environ.get('TRACKSPOT_SMTP_USERNAME', '')
        password = os.environ.get('TRACKSPOT_SMTP_PASSWORD', '')
        if bool(username) != bool(password):
            raise ValueError('Set both TRACKSPOT_SMTP_USERNAME and TRACKSPOT_SMTP_PASSWORD for SMTP authentication.')
        return cls(host, port, sender, username, password)

    def send(self, email, code):
        self.send_message(email, 'Your TrackSpot password reset code',
                          f'Your TrackSpot password reset code is {code}.\n\n'
                          f'It expires in {CODE_LIFETIME // 60} minutes and can be used once.\n'
                          'If you did not request a password reset, you can ignore this email.\n')

    def send_verification(self, email, link):
        self.send_message(email, 'Verify your TrackSpot email address',
                          'Open this link to verify your email and finish creating your athlete account.\n\n'
                          f'{link}\n\n'
                          'The link works once and expires in 24 hours. '
                          'If you did not request an athlete account, you can ignore this email.\n')

    def send_message(self, email, subject, body):
        try:
            recipient = Address(addr_spec=email).addr_spec
            message = EmailMessage()
            message['Subject'] = subject
            message['From'] = self.sender
            message['To'] = recipient
            message.set_content(body)
            context = ssl.create_default_context()
            if self.port == 465:
                connection = smtplib.SMTP_SSL(self.host, self.port, context=context, timeout=10)
            else:
                connection = smtplib.SMTP(self.host, self.port, timeout=10)
            with connection as smtp:
                if self.port != 465:
                    smtp.starttls(context=context)
                if self.username:
                    smtp.login(self.username, self.password)
                smtp.send_message(message, from_addr=self.sender, to_addrs=[recipient])
        except (OSError, smtplib.SMTPException, ValueError, MessageError, IndexError) as error:
            logging.warning('TrackSpot email delivery failed (%s).', type(error).__name__)
