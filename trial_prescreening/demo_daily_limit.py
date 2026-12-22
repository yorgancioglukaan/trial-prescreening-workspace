"""Persistent rolling request quota for the public synthetic demo."""

import json
from functools import cache
from math import ceil
from os import getenv
from time import time

from azure.core import MatchConditions
from azure.core.exceptions import (
    ResourceExistsError,
    ResourceModifiedError,
    ResourceNotFoundError,
)
from azure.data.tables import TableClient, UpdateMode
from azure.identity import ManagedIdentityCredential

_DAILY_LIMIT = 1_000
_WINDOW_SECONDS = 24 * 60 * 60
_PARTITION_KEY = "demo"
_ROW_KEY = "daily-quota"


class DailyQuotaUnavailable(RuntimeError):
    """The request could not be counted reliably."""


class DailyRequestLimiter:
    def __init__(self, table: TableClient) -> None:
        self._table = table
        self._blocked_until = 0.0

    def reserve(self) -> int | None:
        """Reserve one request or return the number of seconds until a slot opens."""
        for _ in range(3):
            now = time()
            if now < self._blocked_until:
                return ceil(self._blocked_until - now)

            try:
                saved = self._table.get_entity(_PARTITION_KEY, _ROW_KEY)
            except ResourceNotFoundError:
                try:
                    self._table.create_entity(self._entity([now]))
                except ResourceExistsError:
                    continue
                return None

            timestamps = [
                timestamp
                for timestamp in json.loads(saved["Timestamps"])
                if timestamp > now - _WINDOW_SECONDS
            ]
            if len(timestamps) >= _DAILY_LIMIT:
                self._blocked_until = min(timestamps) + _WINDOW_SECONDS
                return ceil(self._blocked_until - now)

            try:
                self._table.update_entity(
                    self._entity([*timestamps, now]),
                    mode=UpdateMode.REPLACE,
                    etag=saved.metadata["etag"],
                    match_condition=MatchConditions.IfNotModified,
                )
            except ResourceModifiedError:
                continue
            return None

        raise DailyQuotaUnavailable("Could not reserve a request slot")

    @staticmethod
    def _entity(timestamps: list[float]) -> dict[str, str]:
        return {
            "PartitionKey": _PARTITION_KEY,
            "RowKey": _ROW_KEY,
            "Timestamps": json.dumps(timestamps, separators=(",", ":")),
        }


@cache
def configured_daily_limiter() -> DailyRequestLimiter | None:
    endpoint = getenv("DEMO_QUOTA_TABLE_ENDPOINT")
    if not endpoint:
        return None
    credential = ManagedIdentityCredential(client_id=getenv("AZURE_CLIENT_ID"))
    table = TableClient(
        endpoint=endpoint,
        table_name="DemoQuota",
        credential=credential,
        retry_total=0,
        connection_timeout=3,
        read_timeout=3,
    )
    return DailyRequestLimiter(table)
