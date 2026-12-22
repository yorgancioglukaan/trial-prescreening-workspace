import json
from unittest.mock import Mock

import pytest
from azure.core import MatchConditions
from azure.core.exceptions import ResourceModifiedError
from azure.data.tables import TableClient, TableEntity

from trial_prescreening import demo_daily_limit
from trial_prescreening.demo_daily_limit import (
    DailyQuotaUnavailable,
    DailyRequestLimiter,
)


def _saved(*timestamps: float) -> TableEntity:
    entity = TableEntity(Timestamps=json.dumps(timestamps))
    entity.metadata["etag"] = "current-etag"
    return entity


def test_quota_survives_a_new_limiter_and_releases_expired_slots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 100_000.0
    monkeypatch.setattr(demo_daily_limit, "time", lambda: now)
    monkeypatch.setattr(demo_daily_limit, "_DAILY_LIMIT", 2)
    table = Mock(spec=TableClient)
    table.get_entity.return_value = _saved(now - 86_399, now - 1)

    first = DailyRequestLimiter(table)
    assert first.reserve() == 1
    assert first.reserve() == 1
    assert table.get_entity.call_count == 1
    assert DailyRequestLimiter(table).reserve() == 1
    table.update_entity.assert_not_called()

    now += 1
    assert first.reserve() is None
    assert json.loads(table.update_entity.call_args.args[0]["Timestamps"]) == [
        now - 2,
        now,
    ]
    assert table.update_entity.call_args.kwargs["etag"] == "current-etag"
    assert (
        table.update_entity.call_args.kwargs["match_condition"]
        is MatchConditions.IfNotModified
    )


def test_quota_retries_a_concurrent_update(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo_daily_limit, "time", lambda: 100_000.0)
    monkeypatch.setattr(demo_daily_limit, "_DAILY_LIMIT", 1)
    table = Mock(spec=TableClient)
    table.get_entity.side_effect = [_saved(), _saved(100_000.0)]
    table.update_entity.side_effect = ResourceModifiedError("etag changed")

    assert DailyRequestLimiter(table).reserve() == 86_400
    assert table.get_entity.call_count == 2
    table.update_entity.assert_called_once()


def test_quota_fails_closed_after_repeated_update_conflicts() -> None:
    table = Mock(spec=TableClient)
    table.get_entity.return_value = _saved()
    table.update_entity.side_effect = ResourceModifiedError("etag changed")

    with pytest.raises(DailyQuotaUnavailable):
        DailyRequestLimiter(table).reserve()
