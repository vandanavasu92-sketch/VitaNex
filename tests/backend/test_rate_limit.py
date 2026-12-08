import unittest
from fastapi import HTTPException
from backend.auth.rate_limit import AuthLimiter


class AuthLimiterTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.limiter = AuthLimiter(clock=lambda: self.now)

    def blocked(self, client, action):
        with self.assertRaises(HTTPException) as ctx:
            self.limiter.check(client, action)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertGreater(int(ctx.exception.headers['Retry-After']), 0)

    def test_login_limit_and_expiry(self):
        for _ in range(10):
            self.limiter.check('a', 'login')
        self.blocked('a', 'login')
        self.limiter.check('b', 'login')
        self.now = 60
        self.limiter.check('a', 'login')

    def test_registration_limit_and_expiry(self):
        for _ in range(5):
            self.limiter.check('a', 'registration')
        self.blocked('a', 'registration')
        self.limiter.check('a', 'login')
        self.now = 3600
        self.limiter.check('a', 'registration')

    def test_global_registration_limit(self):
        for i in range(100):
            self.limiter.check(str(i), 'registration')
        self.blocked('new', 'registration')
        self.now = 3600
        self.limiter.check('new', 'registration')

    def test_capacity_bound(self):
        self.limiter = AuthLimiter(clock=lambda: self.now, max_keys=1)
        self.limiter.check('a', 'login')
        self.blocked('b', 'login')


if __name__ == '__main__':
    unittest.main()
