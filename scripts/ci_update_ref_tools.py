#!python
"""Shared helpers of the ci_update_ref_* scripts.

The CI runs several jobs in parallel, each hitting the GitHub REST API: under load the API occasionally answers
with a 5xx code (or drops the connection) although nothing is wrong on our side, and a retry is enough. Every REST
request of the ci_update_ref_* scripts therefore goes through `request()`, which retries such failures a
parametrized number of times with an exponential sleep between attempts. `retry()` is the generic loop behind it
(also used for the git push of the build script). checkPRInfoBeforeBuild.py, shared with the regular CI,
uses the same wrapper.

Defaults (overridable per call, or globally through the environment):
  CI_UPDATE_REF_RETRIES      number of retries after the first attempt (default 5)
  CI_UPDATE_REF_RETRY_DELAY  sleep before the first retry in seconds, doubled at each retry (default 2)
"""
import os
import random
import time

import requests

API = "https://api.github.com"

DEFAULT_RETRIES = int(os.environ.get("CI_UPDATE_REF_RETRIES", 5))
DEFAULT_DELAY = float(os.environ.get("CI_UPDATE_REF_RETRY_DELAY", 2))
MAX_DELAY = 60.0  # cap of one sleep, in seconds
JITTER = 1.0  # random extra sleep (0..JITTER s) so that parallel jobs do not retry in lockstep


def backoff_delay(attempt, base_delay=DEFAULT_DELAY, max_delay=MAX_DELAY):
    """Sleep duration before retry number `attempt` (1-based): base_delay * 2**(attempt-1), capped, plus jitter."""
    return min(base_delay * 2 ** (attempt - 1), max_delay) + random.uniform(0, JITTER)


def retry(func, retries=DEFAULT_RETRIES, base_delay=DEFAULT_DELAY, retry_on=None, retry_on_exception=(),
          what="operation"):
    """Call `func()` up to `retries + 1` times with an exponential sleep between attempts.

    - retry_on(result) -> bool: when it returns True the result is considered transient and the call is retried;
    - retry_on_exception: exception types that are caught and retried.
    Returns the first result not flagged by `retry_on`, or the last result once the retries are exhausted. An
    exception raised by the last attempt is propagated.
    """
    for attempt in range(retries + 1):
        try:
            result = func()
        except retry_on_exception as e:
            if attempt == retries:
                raise
            reason = f"{type(e).__name__}: {e}"
        else:
            if retry_on is None or not retry_on(result) or attempt == retries:
                return result
            reason = f"HTTP {result.status_code}" if hasattr(result, "status_code") else str(result)
        delay = backoff_delay(attempt + 1, base_delay)
        print(f"{what} failed ({reason}), retry {attempt + 1}/{retries} in {delay:.1f}s")
        time.sleep(delay)
    return result  # unreachable: kept for readability


def is_server_error(response):
    return response.status_code >= 500


def request(method, url, retries=DEFAULT_RETRIES, base_delay=DEFAULT_DELAY, timeout=60, **kwargs):
    """`requests.request` retried on 5xx answers and on connection errors/timeouts (exponential sleep).

    Any other answer (2xx, 4xx) is returned as is on the first attempt. After the retries are exhausted the last
    5xx response is returned (the caller handles the status code as usual) or the last connection error is raised.
    """
    return retry(lambda: requests.request(method, url, timeout=timeout, **kwargs),
                 retries=retries, base_delay=base_delay, retry_on=is_server_error,
                 retry_on_exception=(requests.ConnectionError, requests.Timeout),
                 what=f"{method} {url}")


def get(url, **kwargs):
    return request("GET", url, **kwargs)


def post(url, **kwargs):
    return request("POST", url, **kwargs)


def api(method, path, headers, **kwargs):
    """REST request on the GitHub API: `path` is relative to https://api.github.com."""
    return request(method, f"{API}/{path}", headers=headers, **kwargs)

