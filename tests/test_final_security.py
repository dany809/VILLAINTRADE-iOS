"""Offline security boundary tests; no provider credentials are used."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vtcore.security import Security, SecurityError, totp_code


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'state.db'
        self.now = 1_800_000_000.0
        self.clock = patch('vtcore.security.time.time', side_effect=lambda: self.now)
        self.clock.start()
        self.security = Security(self.path)
        self.password = 'long unique administrator password'
        self.enrollment = self.security.setup(self.password)

    def tearDown(self):
        self.clock.stop()
        self.tmp.cleanup()

    def two_factor(self):
        session = self.security.login(self.password)
        self.security.enable_totp(session['token'], totp_code(self.enrollment['secret'], int(self.now // 30)))
        self.now += 31
        return self.security.login(self.password, totp_code(self.enrollment['secret'], int(self.now // 30)))

    def test_setup_is_once_and_password_minimum(self):
        with self.assertRaises(SecurityError):
            self.security.setup(self.password)
        with self.assertRaises(SecurityError):
            Security(Path(self.tmp.name) / 'other.db').setup('short')

    def test_password_and_totp_not_plaintext_in_database(self):
        data = self.path.read_bytes()
        self.assertNotIn(self.password.encode(), data)
        self.assertNotIn(self.enrollment['secret'].encode(), data)
        self.assertTrue(self.enrollment['uri'].startswith('otpauth://'))

    def test_password_session_cannot_execute(self):
        session = self.security.login(self.password)
        self.assertFalse(session['two_factor'])
        with self.assertRaises(SecurityError):
            self.security.verify(session['token'], require_2fa=True)

    def test_totp_enrollment_revokes_bootstrap_sessions(self):
        old = self.security.login(self.password)
        self.security.enable_totp(old['token'], totp_code(self.enrollment['secret'], int(self.now // 30)))
        with self.assertRaises(SecurityError):
            self.security.verify(old['token'])
        self.assertTrue(self.security.status()['two_factor_enabled'])

    def test_totp_replay_rejected_after_restart(self):
        session = self.two_factor()
        self.assertTrue(self.security.verify(session['token'], True)['two_factor'])
        restarted = Security(self.path)
        with self.assertRaises(SecurityError):
            restarted.login(self.password, totp_code(self.enrollment['secret'], int(self.now // 30)))

    def test_failed_logins_lock_persistently(self):
        for _ in range(5):
            with self.assertRaises(SecurityError):
                self.security.login('wrong password')
        with self.assertRaisesRegex(SecurityError, 'rate limit'):
            Security(self.path).login(self.password)
        self.now += 901
        self.assertTrue(self.security.login(self.password)['token'])

    def test_sessions_are_hashed_and_restart_persistent(self):
        session = self.security.login(self.password)
        self.assertNotIn(session['token'].encode(), self.path.read_bytes())
        self.assertTrue(Security(self.path).verify(session['token']))

    def test_logout_and_idle_expiry(self):
        session = self.security.login(self.password)
        self.security.logout(session['token'])
        with self.assertRaises(SecurityError):
            self.security.verify(session['token'])
        session = self.security.login(self.password)
        self.now += 1201
        with self.assertRaises(SecurityError):
            self.security.verify(session['token'])

    def test_vault_encrypts_and_can_delete(self):
        self.security.credentials.set('oanda', {'token': 'NEVER_LOG_THIS_SECRET', 'account_id': '123'})
        self.assertNotIn(b'NEVER_LOG_THIS_SECRET', self.path.read_bytes())
        self.assertEqual('NEVER_LOG_THIS_SECRET', Security(self.path).credentials.get('oanda')['token'])
        self.assertEqual(['oanda'], self.security.credentials.names())
        self.security.credentials.delete('oanda')
        self.assertIsNone(self.security.credentials.get('oanda'))

    def test_wallet_signing_secrets_are_rejected(self):
        for key in ('private_key', 'mnemonic', 'seed_phrase', 'recovery_phrase'):
            with self.assertRaises(SecurityError):
                self.security.credentials.set('phantom', {key: 'secret'})

    def test_lost_key_fails_closed(self):
        (self.security.data_dir / 'master.key').unlink()
        with self.assertRaisesRegex(SecurityError, 'key missing'):
            Security(self.path)

    def test_invalid_totp_does_not_enroll(self):
        session = self.security.login(self.password)
        with self.assertRaises(SecurityError):
            self.security.enable_totp(session['token'], 'invalid')
        self.assertFalse(self.security.status()['two_factor_enabled'])

    def test_enrollment_recovery_only_before_confirmation(self):
        session = self.security.login(self.password)
        self.assertEqual(self.enrollment['secret'], self.security.enrollment(session['token'])['secret'])
        enrolled = self.two_factor()
        with self.assertRaises(SecurityError):
            self.security.enrollment(enrolled['token'])

    def test_session_inventory_and_individual_revocation(self):
        session = self.two_factor()
        listing = self.security.sessions(session['token'])
        current = next(s for s in listing if s['current'])
        self.assertTrue(current['active'])
        self.security.revoke_session(session['token'], current['session_id'])
        with self.assertRaises(SecurityError):
            self.security.verify(session['token'])


if __name__ == '__main__':
    unittest.main()
