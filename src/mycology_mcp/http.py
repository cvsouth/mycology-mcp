"""What the clients for each source share."""

from importlib.metadata import version
from types import TracebackType
from typing import Any, Self

import anyio
import httpx2
from mcp.server.mcpserver.exceptions import ToolError

USER_AGENT = f"mycology-mcp/{version('mycology-mcp')} (+https://github.com/cvsouth/mycology-mcp)"
# Neither source publishes a limit. This keeps a long list of names from arriving all at once.
REQUESTS_AT_ONCE = 4


class Source:
    """A web API. Its failures become errors the assistant can read, which name the source."""

    name: str
    base_url: str

    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._http = httpx2.AsyncClient(
            base_url=self.base_url,
            headers={"User-Agent": USER_AGENT},
            timeout=30,
            transport=transport,
        )
        self._limiter = anyio.CapacityLimiter(REQUESTS_AT_ONCE)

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
        try:
            async with self._limiter:
                response = await self._http.get(path, params=params)
        except httpx2.TimeoutException as error:
            raise ToolError(f"{self.name} took too long to answer. Try again.") from error
        except httpx2.RequestError as error:
            raise ToolError(f"Could not reach {self.name} ({type(error).__name__}).") from error
        if response.status_code == 429:
            raise ToolError(f"{self.name} is limiting requests. Wait a minute, then try again.")
        if response.is_error:
            raise ToolError(f"{self.name} refused the request ({response.status_code}).")
        return response
