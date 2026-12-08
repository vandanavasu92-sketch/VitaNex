"""Bounded, process-local abuse protection for public authentication."""
import os
from collections import deque
from math import ceil
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request


class AuthLimiter:
    def __init__(self, clock=monotonic, max_keys=10000):
        self.clock = clock
        self.max_keys = max_keys
        self.buckets = {}
        self.lock = Lock()

    def check(self, client, action):
        rules = [(('login', client), 10, 60)] if action == 'login' else [
            (('registration', client), 5, 3600),
            (('registration_global', ''), 100, 3600),
        ]
        with self.lock:
            now = self.clock()
            for key, (window, hits) in list(self.buckets.items()):
                while hits and hits[0] <= now - window:
                    hits.popleft()
                if not hits:
                    del self.buckets[key]
            for key, limit, window in rules:
                if key in self.buckets:
                    hits = self.buckets[key][1]
                    if len(hits) >= limit:
                        self.reject(max(1, ceil(hits[0] + window - now)))
            if len(self.buckets) + sum(key not in self.buckets for key, _, _ in rules) > self.max_keys:
                self.reject(60)
            for key, _, window in rules:
                self.buckets.setdefault(key, (window, deque()))[1].append(now)

    @staticmethod
    def reject(seconds):
        raise HTTPException(status_code=429, detail='Too many requests. Please try again later.',
                            headers={'Retry-After': str(seconds)})


limiter = AuthLimiter()


def check_auth_limit(request: Request, action: str):
    if os.getenv('VITANEX_RATE_LIMIT_ENABLED', 'false').lower() != 'true':
        return
    # Use the ASGI client address, not untrusted forwarding headers.
    client = request.client.host if request.client else 'unknown'
    limiter.check(client, action)
