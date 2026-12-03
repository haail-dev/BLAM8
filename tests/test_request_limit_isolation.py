"""Independent request scenarios retain the real within-scenario limiter."""
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app import security


@pytest.mark.parametrize("scenario", ["first", "second"])
def test_fresh_scenario_still_rejects_excess_requests(monkeypatch, scenario):
    monkeypatch.setattr(security.settings, "rate_limit_enabled", True)
    request = Request({"type": "http", "headers": [], "client": ("testclient", 123)})
    # Deliberately identical key/address in both cases: the fixture must isolate
    # them, without changing rate_limit or disabling its 429 response.
    limit = security.rate_limit("synthetic-scenario", 2, 60)
    assert not security._BUCKETS
    limit(request)
    limit(request)
    with pytest.raises(HTTPException) as exc:
        limit(request)
    assert exc.value.status_code == 429
    assert security.count_hits("synthetic-scenario", request, 60) == 2
