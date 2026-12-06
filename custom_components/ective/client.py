"""Async serial clients for Ective devices."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import contextlib
import logging

from .protocol import (
    REGISTER_STATUS,
    STATUS_REQUEST,
    CsiFramer,
    CsiMode,
    CsiStatus,
    DelimiterFramer,
)

_LOGGER = logging.getLogger(__name__)

BAUDRATE = 9600
DEFAULT_TIMEOUT = 2.0
# Pause after which a pending segment is treated as complete, in case the
# device does not terminate its answer with a delimiter.
SEGMENT_IDLE = 0.15
READ_CHUNK = 128
RECONNECT_DELAY = 5.0

type OpenConnection = Callable[
    [], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]
]


class EctiveError(Exception):
    """Base error."""


class EctiveConnectionError(EctiveError):
    """Serial port could not be opened or was lost."""


class EctiveTimeoutError(EctiveError):
    """No valid answer in time."""


class SerialConnection:
    """Lazily opened serial port that is reopened after errors."""

    def __init__(
        self,
        port: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        open_connection: OpenConnection | None = None,
    ) -> None:
        self.port = port
        self._timeout = timeout
        self._open_connection = open_connection or self._open_serial
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()

    async def _open_serial(
        self,
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        import serial_asyncio_fast  # noqa: PLC0415

        return await serial_asyncio_fast.open_serial_connection(
            url=self.port, baudrate=BAUDRATE
        )

    @property
    def connected(self) -> bool:
        """Return True if the port is open."""
        return self._writer is not None

    async def connect(self) -> None:
        """Open the port if needed."""
        async with self._lock:
            await self._ensure_connected()

    async def close(self) -> None:
        """Close the port."""
        async with self._lock:
            await self._close()

    async def _ensure_connected(self) -> None:
        if self._writer is not None:
            return
        try:
            async with asyncio.timeout(self._timeout):
                self._reader, self._writer = await self._open_connection()
        except (OSError, TimeoutError) as err:
            raise EctiveConnectionError(f"cannot open {self.port}: {err}") from err
        _LOGGER.debug("Opened %s", self.port)

    async def _close(self) -> None:
        writer, self._writer, self._reader = self._writer, None, None
        if writer is None:
            return
        writer.close()
        with contextlib.suppress(OSError):
            await writer.wait_closed()


class EctiveChargerClient(SerialConnection):
    """Polling client for DSC and BB devices."""

    def __init__(self, port: str, *, min_length: int, **kwargs) -> None:
        """Initialize; ``min_length`` is the expected status frame length."""
        super().__init__(port, **kwargs)
        self._min_length = min_length
        self._framer = DelimiterFramer()

    def _accept(self, segment: bytes) -> bool:
        # The length check also rejects an echo of our own request.
        return len(segment) >= self._min_length and segment[0] == REGISTER_STATUS

    async def get_status_frame(self) -> bytes:
        """Request the status and return the raw frame (register byte first)."""
        async with self._lock:
            await self._ensure_connected()
            assert self._reader is not None and self._writer is not None
            self._framer.reset()
            try:
                self._writer.write(STATUS_REQUEST)
                await self._writer.drain()
                async with asyncio.timeout(self._timeout):
                    while True:
                        try:
                            data = await asyncio.wait_for(
                                self._reader.read(READ_CHUNK), SEGMENT_IDLE
                            )
                        except TimeoutError:
                            # Line idle: maybe the answer is not terminated.
                            if self._accept(pending := self._framer.flush()):
                                return pending
                            continue
                        if not data:
                            raise ConnectionError("serial port closed")
                        for segment in self._framer.feed(data):
                            if self._accept(segment):
                                return segment
                            _LOGGER.debug("Ignoring segment %s", segment.hex())
            except TimeoutError as err:
                raise EctiveTimeoutError("no status frame received") from err
            except (OSError, ConnectionError) as err:
                await self._close()
                raise EctiveConnectionError(
                    f"connection to {self.port} lost: {err}"
                ) from err


class CsiBridgeClient(SerialConnection):
    """Push client for the CSI Arduino bridge.

    ``run`` reads frames until cancelled and reconnects on errors. Note: most
    Arduino boards reset when the port is opened, which switches the inverter
    off until a mode is sent again.
    """

    def __init__(self, port: str, **kwargs) -> None:
        """Initialize the client."""
        super().__init__(port, **kwargs)
        self._framer = CsiFramer()

    async def set_mode(self, mode: CsiMode) -> None:
        """Switch the inverter."""
        async with self._lock:
            await self._ensure_connected()
            assert self._writer is not None
            try:
                self._writer.write(bytes((mode,)))
                await self._writer.drain()
            except (OSError, ConnectionError) as err:
                await self._close()
                raise EctiveConnectionError(str(err)) from err

    async def run(
        self,
        on_status: Callable[[CsiStatus], None],
        on_error: Callable[[Exception], None],
        on_connect: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Read frames forever, calling ``on_status`` for each one.

        ``on_connect`` runs as a separate task after every (re)connect, so it
        may wait for the bridge to boot without blocking the reader.
        """
        loop = asyncio.get_running_loop()
        connect_task: asyncio.Task | None = None
        while True:
            try:
                await self.connect()
                reader = self._reader
                assert reader is not None
                if on_connect is not None:
                    connect_task = asyncio.create_task(on_connect())
                while True:
                    data = await reader.read(READ_CHUNK)
                    if not data:
                        raise ConnectionError("serial port closed")
                    for status in self._framer.feed(data, loop.time()):
                        on_status(status)
            except asyncio.CancelledError:
                if connect_task is not None:
                    connect_task.cancel()
                await self.close()
                raise
            except (EctiveError, OSError, ConnectionError) as err:
                _LOGGER.debug("CSI bridge connection error: %s", err)
                if connect_task is not None:
                    connect_task.cancel()
                await self.close()
                on_error(err)
                await asyncio.sleep(RECONNECT_DELAY)
