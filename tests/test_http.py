from itertools import pairwise

import anyio
import httpx2
import pytest

from mycology_mcp.http import Source

pytestmark = pytest.mark.anyio


class Slow(Source):
    name = "Slow"
    base_url = "https://example.com"
    seconds_between_requests = 0.05


async def test_requests_made_at_once_are_spaced_out() -> None:
    starts: list[float] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        starts.append(anyio.current_time())
        return httpx2.Response(200)

    async with Slow(httpx2.MockTransport(answer)) as slow, anyio.create_task_group() as tasks:
        for _ in range(5):
            tasks.start_soon(slow.get, "/")

    assert len(starts) == 5
    for earlier, later in pairwise(starts):
        assert later - earlier >= 0.045
