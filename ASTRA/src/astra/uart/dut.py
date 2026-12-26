"""
Flasher file for the Uart Interface.

Inherits the UartInterface class to enable usage of the UART interface to
flash files onto a DUT. Uses XModem1k protocol to flash the file and enable
automation headers.
"""
from hashlib import md5
from typing import Any, Optional

from xmodem import XMODEM1k
from robot.api import logger
from robot.api.deco import keyword, library

from astra.uart.uart_interface import UartInterface

DEFAULT_FLASH_TIMEOUT: int = 10  # seconds the XModem sender waits for each response
XMODEM_RETRY_COUNT: int = 10


@library
class Dut(UartInterface):
    """DUT class that inherits UartInterface to work with UART for flashing
    files onto the DUT.

    Each Dut() instance is independent, so multiple UART ports can be held
    at the same time for multiple DUTs.
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    # Disable automatic keyword generation for robot test cases
    ROBOT_AUTO_KEYWORDS = False

    # * ---------USER KEYWORD METHODS

    @keyword('FLASH THROUGH UART')
    def flash_through_uart(
        self, file_path: str, timeout: int = DEFAULT_FLASH_TIMEOUT
    ) -> Any:
        """Flash the DUT with a file using UART.

        Waits for the DUT to signal readiness (expects "CCCC"), then sends
        the file using the XModem1k protocol.

        Args:
            file_path (str): Path to the file to flash, including extension.
            timeout (int, optional): Seconds the XModem sender waits for the
                DUT's response to each packet before it retries. This is not
                a limit on the whole transfer. Defaults to 10.

        Returns:
            Any: Status of the upload from XMODEM1k.send().

        Raises:
            AssertionError: If file_path is empty or the connection is not
                established.
            FileNotFoundError: If the file does not exist.

        Usage:
            DUT.FLASH THROUGH UART  |   /home/app.tifs  |   2
                -- Flashes "/home/app.tifs" onto the DUT, waiting up to 2 seconds for each response

            DUT.FLASH THROUGH UART  |   ${TIFS_FILE_PATH}
                -- Flashes the file in ${TIFS_FILE_PATH} waiting up to 10 seconds for each
                   response (default)
        """
        assert file_path and isinstance(file_path, str), (
            "file_path must be a non-empty string"
        )
        assert isinstance(timeout, int) and timeout > 0, (
            "timeout must be a positive integer (seconds)"
        )

        # setup {_connect} and teardown {_disconnect} inherited from parent
        self.expect_string_at_uart_port("CCCC", timeout=float(timeout))
        flash_status = self._send_file_with_xmodem(
            file_path=file_path, timeout=timeout
        )
        logger.info("flash status = " + str(flash_status))
        return flash_status

    @keyword('SEND FILE THROUGH UART')
    def send_file_through_uart(
        self, file_path: str, timeout: int = DEFAULT_FLASH_TIMEOUT
    ) -> str:
        """Send a file through UART using the XModem1k protocol.

        Args:
            file_path (str): Path to the file to send, including extension.
            timeout (int, optional): Seconds the XModem sender waits for the
                DUT's response to each packet before it retries. This is not
                a limit on the whole transfer. Defaults to 10.

        Returns:
            str: MD5 hash of the file path (unchanged; see GET FILE CHECKSUM
            for the checksum of the file contents).

        Raises:
            AssertionError: If file_path is empty.
            FileNotFoundError: If the file does not exist.

        Usage:
            DUT.SEND FILE THROUGH UART  |   /home/app.tifs  |   2
                -- Sends "/home/app.tifs" to the DUT, waiting up to 2 seconds for each response

            DUT.SEND FILE THROUGH UART  |   ${TIFS_FILE_PATH}
                -- Sends the file in ${TIFS_FILE_PATH} waiting up to 10 seconds for each
                   response (default)
        """
        assert file_path and isinstance(file_path, str), (
            "file_path must be a non-empty string"
        )
        assert isinstance(timeout, int) and timeout > 0, (
            "timeout must be a positive integer (seconds)"
        )

        # setup {_connect} and teardown {_disconnect} inherited from parent
        flash_status = self._send_file_with_xmodem(
            file_path=file_path, timeout=timeout
        )
        logger.info("flash status = " + str(flash_status))
        return md5(file_path.encode()).hexdigest()

    @keyword('GET FILE CHECKSUM')
    def get_file_checksum(self, file_path: str) -> str:
        """Return the MD5 checksum of a file's contents.

        SEND FILE THROUGH UART keeps its existing return value, so use this
        keyword when the checksum of the file itself is needed.

        Args:
            file_path (str): Path to the file, including extension.

        Returns:
            str: MD5 hash of the file contents, in hexadecimal.

        Raises:
            AssertionError: If file_path is empty.
            FileNotFoundError: If the file does not exist.

        Usage:
            DUT.GET FILE CHECKSUM  |   ${TIFS_FILE_PATH}
        """
        assert file_path and isinstance(file_path, str), (
            "file_path must be a non-empty string"
        )
        file_md5 = md5()
        with open(file_path, "rb") as file:
            for chunk in iter(lambda: file.read(8192), b""):
                file_md5.update(chunk)
        return file_md5.hexdigest()

    # * --------CLASS METHODS

    def __init__(self) -> None:
        """Initialize the Dut object by delegating to UartInterface."""
        super().__init__()

    # * --------PRIVATE METHODS

    def _send_file_with_xmodem(
        self, file_path: str, timeout: Optional[int] = None
    ) -> Any:
        """Send a file using the XModem1k protocol.

        Args:
            file_path (str): Path to the file to send, including extension.
            timeout (int, optional): Wait time in seconds before the
                flasher checks for a response. Defaults to None.

        Returns:
            Any: Status of the upload from XMODEM1k.send().

        Raises:
            FileNotFoundError: If the file does not exist.
            AssertionError: If the serial connection is not open.
        """
        assert self.serial_conn_obj and self.serial_conn_obj.isOpen(), (
            "Serial connection is not open"
        )

        with open(file_path, "rb") as file:

            def getc(size: int, timeout: int = 1) -> Optional[bytes]:
                """Get function used by Xmodem to read an object.

                Args:
                    size (int): Size of the packet to read.
                    timeout (int, optional): Timeout in seconds to read
                        the connection. Defaults to 1.

                Returns:
                    Optional[bytes]: The data read, or None if unavailable.
                """
                # Return data from the serial object, or None if none
                return self.serial_conn_obj.read(size) or None

            def putc(data: bytes, timeout: int = 1) -> int:
                """Put function used by the Xmodem protocol to send an
                object.

                Args:
                    data (bytes): Packet data to send.
                    timeout (int, optional): Timeout value for the
                        connection. Defaults to 1.

                Returns:
                    int: Number of bytes written.
                """
                # Return the serial object after writing the data
                return self.serial_conn_obj.write(data)

            xmodem = XMODEM1k(getc=getc, putc=putc)
            status_xmodem = xmodem.send(
                file, quiet=True, timeout=timeout, retry=XMODEM_RETRY_COUNT
            )

        return status_xmodem


if __name__ == '__main__':
    # Verification of the Dut keywords using a virtual serial port pair
    # (socat), with an XModem receiver thread playing the DUT bootloader.
    # No hardware is needed.
    # Run with:  python3 dut.py
    import hashlib
    import os
    import subprocess
    import tempfile
    import threading
    import time

    import serial

    work_dir = tempfile.mkdtemp()
    dut_side = os.path.join(work_dir, "dut_side")
    board_side = os.path.join(work_dir, "board_side")
    socat = subprocess.Popen(
        ["socat", f"pty,raw,echo=0,link={dut_side}", f"pty,raw,echo=0,link={board_side}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if os.path.exists(dut_side) and os.path.exists(board_side):
            break
        time.sleep(0.1)
    assert os.path.exists(dut_side) and os.path.exists(board_side), "socat failed"

    def receive_file(received_path: str, results: dict) -> None:
        """Act as the board: receive one XModem1k transfer into received_path."""
        board = serial.Serial(board_side, timeout=1)

        def getc(size, timeout=1):
            return board.read(size) or None

        def putc(data, timeout=1):
            return board.write(data)

        with open(received_path, "wb") as received:
            results["bytes"] = XMODEM1k(getc=getc, putc=putc).recv(received, quiet=True)
        board.close()

    dut = Dut()
    assert dut.connect_flag is False
    print("[PASS] Dut() starts disconnected and is not a singleton")
    assert Dut() is not dut
    print("[PASS] two Dut() calls give independent objects")

    dut.connect_to_uart_port(dut_side)
    assert dut.connect_flag is True

    # Test file: more than one 1 KiB XModem block and more than one hash chunk
    payload = bytes(range(256)) * 100
    source_path = os.path.join(work_dir, "image.bin")
    with open(source_path, "wb") as source:
        source.write(payload)

    # SEND FILE THROUGH UART: transfer arrives intact, return value unchanged
    received_path = os.path.join(work_dir, "received.bin")
    results = {}
    receiver = threading.Thread(target=receive_file, args=(received_path, results))
    receiver.start()
    returned = dut.send_file_through_uart(source_path, 1)
    receiver.join(timeout=60)
    with open(received_path, "rb") as received:
        received_data = received.read()
    assert received_data[:len(payload)] == payload, "transferred data differs"
    print("[PASS] SEND FILE THROUGH UART transfers the file over XModem1k")
    assert returned == hashlib.md5(source_path.encode()).hexdigest(), returned
    print("[PASS] SEND FILE THROUGH UART return value is unchanged")

    # GET FILE CHECKSUM: hash of the contents, read in chunks
    assert dut.get_file_checksum(source_path) == hashlib.md5(payload).hexdigest()
    print("[PASS] GET FILE CHECKSUM matches hashlib for a multi-chunk file")
    with open(source_path, "wb") as source:
        source.write(b"changed contents")
    assert dut.get_file_checksum(source_path) == hashlib.md5(b"changed contents").hexdigest()
    print("[PASS] GET FILE CHECKSUM changes when the contents change")
    for bad_path, expected_error in (("", AssertionError),
                                     (os.path.join(work_dir, "missing.bin"), FileNotFoundError)):
        try:
            dut.get_file_checksum(bad_path)
            raise RuntimeError("expected an error")
        except expected_error:
            print(f"[PASS] GET FILE CHECKSUM raises {expected_error.__name__}")

    # SEND FILE THROUGH UART: input validation
    for bad_args in ((("",), "empty path"), ((source_path, 0), "zero timeout")):
        try:
            dut.send_file_through_uart(*bad_args[0])
            raise RuntimeError(f"expected AssertionError for {bad_args[1]}")
        except AssertionError:
            print(f"[PASS] SEND FILE THROUGH UART rejects {bad_args[1]}")
    try:
        dut.send_file_through_uart(os.path.join(work_dir, "missing.bin"))
        raise RuntimeError("expected FileNotFoundError")
    except FileNotFoundError:
        print("[PASS] SEND FILE THROUGH UART raises FileNotFoundError for a missing file")

    # FLASH THROUGH UART: waits for the board's "CCCC" prompt, then sends the file
    flash_path = os.path.join(work_dir, "flash_received.bin")

    def board_with_prompt() -> None:
        """Board that announces readiness with CCCC, then receives the file."""
        time.sleep(1)
        prompt = serial.Serial(board_side, timeout=1)
        prompt.write(b"CCCC")
        prompt.flush()
        prompt.close()
        receive_file(flash_path, {})

    receiver = threading.Thread(target=board_with_prompt)
    receiver.start()
    flash_status = dut.flash_through_uart(source_path, 1)
    receiver.join(timeout=60)
    with open(flash_path, "rb") as flashed:
        assert flashed.read()[:len(b"changed contents")] == b"changed contents"
    assert flash_status is True, flash_status
    print("[PASS] FLASH THROUGH UART waits for CCCC and sends the file")

    # The CCCC wait uses the timeout passed to FLASH THROUGH UART, not the default
    seen = {}
    original_expect = dut.expect_string_at_uart_port
    dut.expect_string_at_uart_port = lambda text, timeout=None, **kw: seen.update(timeout=timeout)
    original_send = dut._send_file_with_xmodem
    dut._send_file_with_xmodem = lambda file_path, timeout=None: True
    dut.flash_through_uart(source_path, 77)
    dut.expect_string_at_uart_port = original_expect
    dut._send_file_with_xmodem = original_send
    assert seen["timeout"] == 77.0, seen
    print("[PASS] FLASH THROUGH UART waits for CCCC for the timeout it was given")

    dut.disconnect_from_uart_port(dut_side)
    assert dut.connect_flag is False
    print("[PASS] DISCONNECT FROM UART PORT closes the port")
    socat.terminate()
    socat.wait()
    print("\nAll Dut checks passed")
