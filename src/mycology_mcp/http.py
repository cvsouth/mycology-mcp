"""What the clients for each source share."""

from collections.abc import Awaitable, Callable, Sequence
from importlib.metadata import version
from types import TracebackType
from typing import Any, Self, TypeVar

import anyio
import httpx2
from mcp.server.mcpserver.exceptions import ToolError

USER_AGENT = f"mycology-mcp/{version('mycology-mcp')} (+https://github.com/cvsouth/mycology-mcp)"

T = TypeVar("T")
# How long to leave a source alone when it asks for fewer requests, before one more try.
RETRY_SECONDS = 5.0


class Source:
    """A web API. Its failures become errors the assistant can read, which name the source."""

    name: str
    base_url: str
    # Most publish no limit. This keeps a long list of names from arriving all at once.
    requests_at_once = 4
    seconds_between_requests = 0.0

    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._http = httpx2.AsyncClient(
            base_url=self.base_url,
            headers={"User-Agent": USER_AGENT},
            timeout=60,
            follow_redirects=True,
            transport=transport,
        )
        self._limiter = anyio.CapacityLimiter(self.requests_at_once)
        self._turn = anyio.Lock()
        self._next_start = 0.0

    async def __aenter__(self) -> Self:
        await self._http.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._http.__aexit__(exc_type, exc, traceback)

    async def get(self, path: str, **params: Any) -> httpx2.Response:
        response = await self._send(path, params)
        if response.status_code == 429:
            await anyio.sleep(RETRY_SECONDS)
            response = await self._send(path, params)
        if response.status_code == 429:
            raise ToolError(f"{self.name} is limiting requests. Wait a minute, then try again.")
        if response.is_error:
            raise ToolError(f"{self.name} refused the request ({response.status_code}).")
        return response

    async def _send(self, path: str, params: dict[str, Any]) -> httpx2.Response:
        try:
            async with self._limiter:
                async with self._turn:
                    await anyio.sleep_until(self._next_start)
                    self._next_start = anyio.current_time() + self.seconds_between_requests
                return await self._http.get(path, params=params)
        except httpx2.TimeoutException as error:
            raise ToolError(f"{self.name} took too long to answer. Try again.") from error
        except httpx2.RequestError as error:
            raise ToolError(f"Could not reach {self.name} ({type(error).__name__}).") from error

    async def get_json(self, path: str, **params: Any) -> Any:
        response = await self.get(path, **params)
        try:
            return response.json()
        except ValueError as error:
            raise self.unreadable() from error

    def unreadable(self) -> ToolError:
        return ToolError(f"{self.name} gave an answer this server cannot read.")


async def gather(calls: Sequence[Callable[[], Awaitable[T]]]) -> list[T]:
    """The results of `calls`, made at the same time, in order. The first ToolError stops them."""
    results: dict[int, T] = {}
    failures: list[ToolError] = []

    async def run(position: int, call: Callable[[], Awaitable[T]]) -> None:
        try:
            results[position] = await call()
        except ToolError as error:
            # Raised here, it would leave the task group inside an ExceptionGroup.
            failures.append(error)
            tasks.cancel_scope.cancel()

    async with anyio.create_task_group() as tasks:
        for position, call in enumerate(calls):
            tasks.start_soon(run, position, call)
    if failures:
        raise failures[0]
    return [results[position] for position in range(len(calls))]
