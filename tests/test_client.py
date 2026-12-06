"""Tests for the Ective clients with a fake serial transport."""

import asyncio

import pytest

from custom_components.ective import client as client_module
from custom_components.ective.client import (
    CsiBridgeClient,
    EctiveChargerClient,
    EctiveConnectionError,
    EctiveTimeoutError,
)
from custom_components.ective.protocol import (
    DSC_STATUS_LENGTH,
    STATUS_REQUEST,
    CsiMode,
)

STATUS = b"\xe2" + bytes(range(1, DSC_STATUS_LENGTH))


class FakePort:
    """Fake serial device."""

    def __init__(self) -> None:
        self.reader: asyncio.StreamReader | None = None
        self.written: list[bytes] = []
        self.answer: bytes | None = None
        self.echo = False
        self.closed = 0

    async def open(self):
        self.reader = asyncio.StreamReader()
        return self.reader, FakeWriter(self)

    def handle(self, data: bytes) -> None:
        self.written.append(data)
        if self.echo:
            self.reader.feed_data(data)
        if self.answer is not None:
            self.reader.feed_data(self.answer)


class FakeWriter:
    def __init__(self, port: FakePort) -> None:
        self._port = port

    def write(self, data: bytes) -> None:
        self._port.handle(data)

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self._port.closed += 1

    async def wait_closed(self) -> None:
        return None


@pytest.fixture
def port() -> FakePort:
    return FakePort()


def charger(port: FakePort) -> EctiveChargerClient:
    return EctiveChargerClient(
        "/dev/null",
        min_length=DSC_STATUS_LENGTH,
        timeout=0.5,
        open_connection=port.open,
    )


async def test_terminated_answer(port) -> None:
    port.echo = True  # echo "E2 02 E4" must be ignored
    port.answer = b"\xff" + STATUS + b"\xff"
    client = charger(port)
    assert await client.get_status_frame() == STATUS
    assert port.written == [STATUS_REQUEST]


async def test_unterminated_answer(port) -> None:
    port.answer = b"\xff" + STATUS
    assert await charger(port).get_status_frame() == STATUS


async def test_short_answer_times_out(port) -> None:
    port.answer = b"\xff\xe2\x00\x01\xff"
    with pytest.raises(EctiveTimeoutError):
        await charger(port).get_status_frame()


async def test_eof_reconnects(port) -> None:
    client = charger(port)
    port.answer = b"\xff" + STATUS + b"\xff"
    await client.get_status_frame()
    port.reader.feed_eof()
    port.answer = None
    with pytest.raises(EctiveConnectionError):
        await client.get_status_frame()
    assert not client.connected
    port.answer = b"\xff" + STATUS + b"\xff"
    assert await client.get_status_frame() == STATUS


async def test_csi_bridge_run_and_set_mode(port) -> None:
    client = CsiBridgeClient("/dev/null", timeout=0.5, open_connection=port.open)
    received = []
    errors = []
    task = asyncio.create_task(client.run(received.append, errors.append))
    await asyncio.sleep(0.01)
    port.reader.feed_data(bytes([1, 8, 0, 100]))
    await asyncio.sleep(0.01)
    await client.set_mode(CsiMode.ECO)
    assert port.written == [b"\x02"]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [s.mode for s in received] == [CsiMode.UPS]
    assert received[0].load_raw == 100
    assert errors == []
    assert not client.connected


async def test_csi_bridge_reports_errors(port, monkeypatch) -> None:
    monkeypatch.setattr(client_module, "RECONNECT_DELAY", 0.01)
    client = CsiBridgeClient("/dev/null", timeout=0.5, open_connection=port.open)
    errors = []
    task = asyncio.create_task(client.run(lambda s: None, errors.append))
    await asyncio.sleep(0.01)
    port.reader.feed_eof()
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(errors) == 1
    assert isinstance(errors[0], ConnectionError)


async def test_csi_bridge_on_connect_runs_after_each_connect(port, monkeypatch) -> None:
    monkeypatch.setattr(client_module, "RECONNECT_DELAY", 0.01)
    client = CsiBridgeClient("/dev/null", timeout=0.5, open_connection=port.open)
    connects = []
    received = []

    async def on_connect() -> None:
        connects.append(1)
        await asyncio.sleep(0.02)  # e.g. waiting for the Arduino to boot
        await client.set_mode(CsiMode.UPS)

    task = asyncio.create_task(client.run(received.append, lambda e: None, on_connect))
    await asyncio.sleep(0.005)
    # Frames are read while on_connect is still waiting.
    port.reader.feed_data(bytes([0, 0, 0, 0]))
    await asyncio.sleep(0.005)
    assert len(received) == 1
    await asyncio.sleep(0.03)
    assert port.written == [b"\x01"]
    port.reader.feed_eof()  # bridge lost -> reconnect -> on_connect again
    await asyncio.sleep(0.06)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(connects) == 2
    assert port.written == [b"\x01", b"\x01"]
