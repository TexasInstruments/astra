"""
UartInterface is responsible for the handling of Serial Communication
between devices over UART. It creates the Serial object and closes the
connection with proper exception handling.
"""
import re
import sys
import time
import uuid
import serial
import pexpect
from typing import Optional

# pexpect can watch a serial port through its file descriptor on Linux and
# macOS. A Windows COM port has no file descriptor, so there the port is read
# through _SerialSpawn (below), which offers the calls this module uses.
if sys.platform != "win32":
    from pexpect import fdpexpect

from robot.api.deco import keyword
from robot.api import logger

# Module-level constants for UART configuration defaults and valid values.
DEFAULT_BAUDRATE: int = 115200
DEFAULT_BYTESIZE: int = 8
DEFAULT_PARITY: str = "N"
DEFAULT_STOPBITS: int = 1
DEFAULT_TIMEOUT: float = 5.0
POST_COMMAND_SETTLE_SECONDS: float = 0.2

VALID_BYTESIZES = {5, 6, 7, 8}
VALID_PARITIES = {"N", "E", "O", "M", "S"}
VALID_STOPBITS = {1, 1.5, 2}


class _SerialSpawn:
    """The part of ``pexpect.fdpexpect.fdspawn`` that UartInterface uses, over
    a pyserial port, for Windows where a COM port has no file descriptor.

    It keeps its own receive buffer, like pexpect, so text that arrives with a
    match is not lost, and ``pexpect.EOF`` / ``pexpect.TIMEOUT`` are accepted
    in a pattern list in the same way. ``expect`` takes regular expressions,
    ``expect_exact`` plain strings.
    """

    crlf = b"\r\n"
    _POLL_SECONDS = 0.01
    _DEFAULT_TIMEOUT = 30.0

    def __init__(self, serial_obj: serial.Serial):
        self._serial = serial_obj
        self.buffer = b""
        self.before = b""
        self.after = b""
        self.match = None

    def sendline(self, text: str = "") -> int:
        """Send text and a newline. Returns the number of bytes written."""
        data = (text + "\n").encode("utf-8")
        written = self._serial.write(data)
        return len(data) if written is None else written

    def expect(self, patterns, timeout=-1) -> int:
        """Wait for one of the regular expressions; return the index of the match."""
        return self._expect(patterns, timeout, exact=False)

    def expect_exact(self, patterns, timeout=-1) -> int:
        """Wait for one of the plain strings; return the index of the match."""
        return self._expect(patterns, timeout, exact=True)

    def isalive(self) -> bool:
        """True while the serial port is open."""
        return bool(self._serial.is_open)

    def close(self) -> None:
        """Nothing to do: the serial port is closed by UartInterface."""

    def _expect(self, patterns, timeout, exact: bool) -> int:
        if not isinstance(patterns, list):
            patterns = [patterns]
        # as in pexpect: -1 is the default timeout, None waits without a limit
        if timeout == -1:
            timeout = self._DEFAULT_TIMEOUT
        deadline = None if timeout is None else time.time() + timeout

        compiled = []
        for pattern in patterns:
            if isinstance(pattern, type) and issubclass(pattern, Exception):
                compiled.append(pattern)  # pexpect.EOF or pexpect.TIMEOUT
            elif hasattr(pattern, "search"):
                compiled.append(pattern)  # an already compiled regular expression
            else:
                raw = pattern.encode("utf-8") if isinstance(pattern, str) else pattern
                compiled.append(re.compile(re.escape(raw) if exact else raw))

        while True:
            waiting = self._serial.in_waiting
            if waiting:
                self.buffer += self._serial.read(waiting)
            for index, pattern in enumerate(compiled):
                if isinstance(pattern, type):
                    continue
                found = pattern.search(self.buffer)
                if found:
                    self.before = self.buffer[:found.start()]
                    self.after = self.buffer[found.start():found.end()]
                    self.match = found
                    self.buffer = self.buffer[found.end():]
                    return index
            if deadline is not None and time.time() >= deadline:
                # like pexpect: what was read so far stays in the buffer
                self.before = self.buffer
                self.after = b""
                self.match = None
                if pexpect.TIMEOUT in compiled:
                    return compiled.index(pexpect.TIMEOUT)
                raise pexpect.TIMEOUT(f"Timeout exceeded while waiting for {patterns!r}")
            time.sleep(self._POLL_SECONDS)


class UartInterface:  # pylint: disable = too-many-instance-attributes
    """UART Interface class to define all the interface of the UART interface.

    Uses Xmodem CRC protocol (backward compatible with xmodem) to send
    data through serial communication.

    Attributes:
        port_init_status (bool): Whether the port parameters have been set.
        connect_flag (bool): Whether a port is currently connected.
        serial_conn_obj (serial.Serial | None): The underlying serial object.
        file_descriptor_process (fdpexpect.fdspawn | None): The pexpect
            file descriptor wrapper around the serial object.
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    # Disable automatic keyword generation for robot test cases
    ROBOT_AUTO_KEYWORDS = False

    # Each library instance owns one UART connection. SUITE scope gives every
    # import or alias its own instance (DUT_1 and DUT_2 are different objects,
    # so they can hold two ports at the same time) and keeps that instance for
    # all tests of the suite, so a connection made in Suite Setup is still open
    # in the tests. The keywords act on the port this instance connected last.
    ROBOT_LIBRARY_SCOPE = 'SUITE'

    # * ---------USER KEYWORD METHODS

    @keyword('LOG UART PORT')
    def log_uart_port(self, port: Optional[str] = None) -> str:
        """Log the output from a particular port.

        When port is omitted, logs from the currently connected port
        (self.port). When provided, uses the given port name in the log
        output while reading from the current connection.

        Args:
            port (str, optional): Label used in the log line. It does not
                choose the port to read: the port this instance connected
                last (self.port) is always read. Defaults to self.port.

        Returns:
            str: Logs collected from the connected port.

        Raises:
            AssertionError: If no port is connected.

        Usage:
            LOG UART PORT

                -- Collects and logs the output to the report.

                -- Port to log on should be connected beforehand.
                -- Use the following to connect to a port:
                    "CONNECT TO UART PORT   |   /dev/ttyUSB0"
                            -> connects to /dev/ttyUSB0

            LOG UART PORT   |   /dev/ttyUSB1
                -- logs output, labeling it as /dev/ttyUSB1
        """
        assert self.port_init_status, "No port connected"

        log_port = port if port else self.port

        lines = ""
        while True:
            status = self.file_descriptor_process.expect(
                [
                    self.file_descriptor_process.crlf,
                    pexpect.EOF,
                    pexpect.TIMEOUT,
                ],
                timeout=0.5,
            )
            if status:
                break
            lines = (
                lines
                + self.file_descriptor_process.before.decode()
                + self.file_descriptor_process.crlf.decode()
            )
        logger.info(f"[{log_port}] {lines}")
        return lines

    @keyword('CONNECT TO UART PORT')
    # pylint:disable = too-many-arguments
    def connect_to_uart_port(
        self,
        port: str,
        baudrate: int = DEFAULT_BAUDRATE,
        bytesize: int = DEFAULT_BYTESIZE,
        parity: str = DEFAULT_PARITY,
        stopbits: int = DEFAULT_STOPBITS,
        xonxoff: bool = False,
        rtscts: bool = False,
    ) -> None:
        """Connect to the specified UART port using the xmodem protocol.

        Args:
            port (str): Port name (e.g. /dev/ttyUSB0).
            baudrate (int, optional): Baud rate. Defaults to 115200.
            bytesize (int, optional): Bytesize. Must be 5, 6, 7, or 8.
                Defaults to 8.
            parity (str, optional): Parity. Must be one of N, E, O, M, S.
                Defaults to "N".
            stopbits (int, optional): Number of stop bits. Must be 1, 1.5,
                or 2. Defaults to 1.
            xonxoff (bool, optional): Enable XON/XOFF flow control.
                Defaults to False.
            rtscts (bool, optional): Enable RTS/CTS flow control.
                Defaults to False.

        Raises:
            AssertionError: If port is empty, any serial parameter is
                invalid, or both xonxoff and rtscts are enabled.

        Usage:
            CONNECT TO UART PORT   |   /dev/ttyUSB0
                -- connects to serial uart port /dev/ttyUSB0

            CONNECT TO UART PORT    |   ${PORT}
                -- connects to port defined in ${PORT}

            CONNECT TO UART PORT    |   /dev/ttyUSB1   |   9600
                -- connects to /dev/ttyUSB1 at baud rate 9600
        """
        assert port and isinstance(port, str), (
            "Port name must be a non-empty string"
        )
        assert isinstance(baudrate, int) and baudrate > 0, (
            "Baudrate must be a positive integer"
        )
        assert bytesize in VALID_BYTESIZES, (
            f"Bytesize must be one of {sorted(VALID_BYTESIZES)}"
        )
        assert parity in VALID_PARITIES, (
            f"Parity must be one of {sorted(VALID_PARITIES)}"
        )
        assert stopbits in VALID_STOPBITS, (
            f"Stopbits must be one of {sorted(VALID_STOPBITS)}"
        )

        logger.info(f"The uart port to be connected to is {port}")

        # Release any previously connected port before connecting a new one,
        # so the same UartInterface instance can be reused for a different DUT.
        if self.connect_flag:
            self._disconnect_uart_port()

        self.port = port
        self.set_uart_port(
            self.port, baudrate, bytesize, parity, stopbits, xonxoff, rtscts
        )

        assert self.port_init_status, "Port not initialised"

        self._connect_uart_port()
        self.connect_flag = True

    @keyword('DISCONNECT FROM UART PORT')
    def disconnect_from_uart_port(self, port: str) -> None:
        """Disconnect the serial port and release the resource.

        Args:
            port (str): Port to disconnect and free. It must be the port this
                instance is connected to, so that with several DUTs a wrong
                port name cannot close another connection by mistake. An
                instance that is not connected has nothing to close, and the
                call does nothing.

        Raises:
            AssertionError: If this instance is connected to a different
                port than the one given.

        Usage:
           DISCONNECT FROM UART PORT    |   /dev/ttyUSB0
                -- disconnects from serial uart port /dev/ttyUSB0

            DISCONNECT FROM UART PORT    |   ${PORT}
                -- disconnects from serial uart port defined in ${PORT}
        """
        logger.info(f"The uart port to be disconnected to is {port}")
        logger.console(f"The uart port to be disconnected to is {port}")
        if self.connect_flag:
            assert port == self.port, (
                f"This instance is connected to '{self.port}', not '{port}'. "
                f"Refusing to disconnect it."
            )
        self._disconnect_uart_port()
        self.connect_flag = False

    @keyword('SET UART PORT')
    # pylint:disable = too-many-arguments
    def set_uart_port(
        self,
        port: str,
        baudrate: int = DEFAULT_BAUDRATE,
        bytesize: int = DEFAULT_BYTESIZE,
        parity: str = DEFAULT_PARITY,
        stopbits: int = DEFAULT_STOPBITS,
        xonxoff: bool = False,
        rtscts: bool = False,
    ) -> None:
        """Set UART serial port characteristics.

        Args:
            port (str): Port name (default as per bench file).
            baudrate (int, optional): Baud rate. Defaults to 115200.
            bytesize (int, optional): Bytesize. Defaults to 8.
            parity (str, optional): Parity. Defaults to "N".
            stopbits (int, optional): Number of stop bits. Defaults to 1.
            xonxoff (bool, optional): Flow control xonoff. Defaults to False.
            rtscts (bool, optional): Flow control rtscts. Defaults to False.

        Raises:
            AssertionError: If both xonxoff and rtscts are enabled; at most
                one flow-control mode can be used.

        Usage:
            SET UART PORT   |   ${PORT}
                    -- set to uart port ${PORT}

            SET UART PORT   |   /dev/ttyUSB0    |   9600    |   8
                    -- set /dev/ttyUSB0 to baud rate 9600 with 8 bytesize
                    -- rest values are taken as defaults
        """
        self.port = port
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits

        if xonxoff and rtscts:
            raise AssertionError(
                "xonxoff and rtscts cannot both be enabled"
            )

        self.xonxoff = xonxoff
        self.rtscts = rtscts
        self.port_init_status = True

    @keyword('EXPECT STRING AT UART PORT')
    def expect_string_at_uart_port(
        self,
        expected_string: str,
        timeout: float = DEFAULT_TIMEOUT,
        exact_match: bool = False,
    ) -> Optional[str]:
        """Check for the expected string at the UART port.

        By default performs regex pattern matching. Use exact_match=True
        for literal string matching.

        Args:
            expected_string (str): The string to expect.
            timeout (float, optional): Timeout in seconds.
                Defaults to 5.0.
            exact_match (bool, optional): If True, performs exact string
                matching. If False (default), performs regex pattern
                matching.

        Returns:
            Optional[str]: The decoded log if the expected string is found,
            or None if expected_string is None.

        Raises:
            AssertionError: If the connection is not established.
            TimeoutError: If the expected string is not found within
                the timeout.

        Usage:
            EXPECT STRING AT UART PORT  |   "All tests passes"
                -- search for literal 'All tests passes' within 5 seconds

            EXPECT STRING AT UART PORT  |   "hello world"  |   30
                -- search for literal 'hello world' within 30 seconds
        """
        logger.info(f"The expected string at the uart port is {expected_string}")
        logger.console(f"The expected string at the uart port is {expected_string}")

        if expected_string is None:
            return None

        assert self.connect_flag, (
            "Connection error, check if port connect command is given"
        )

        status = False
        if exact_match:
            status = self.file_descriptor_process.expect_exact(
                [expected_string, pexpect.TIMEOUT], timeout=timeout
            )
        else:
            status = self.file_descriptor_process.expect(
                [expected_string, pexpect.TIMEOUT], timeout=timeout
            )
        logger.info("Expect string status = " + str(status))

        if status == 1:
            # Timeout occurred
            log = self.file_descriptor_process.before
            self.serial_conn_obj.flush()

            # Attempt decoding the log
            try:
                log_decoded = log.decode("utf-8")
            except UnicodeDecodeError as exc:
                logger.error(
                    f"UnicodeDecodeError: {exc}. "
                    "Attempting to decode with 'replace'."
                )
                log_decoded = log.decode("utf-8", errors="replace")

            logger.info(log_decoded)
            raise TimeoutError("Timeout occurred")

        if status == 0:
            # Successful match
            log = (
                self.file_descriptor_process.before
                + self.file_descriptor_process.after
            )
            self.serial_conn_obj.flush()

            # Attempt decoding the log
            try:
                log_decoded = log.decode("utf-8")
            except UnicodeDecodeError as exc:
                logger.info(
                    f"UnicodeDecodeError: {exc}. "
                    "Attempting to decode with 'replace'."
                )
                log_decoded = log.decode("utf-8", errors="replace")

            logger.info(log_decoded)
            return log_decoded

        return None

    @keyword('SEND COMMAND AND VERIFY')
    def send_command_and_verify(
        self,
        command_string: str,
        check_string: Optional[str] = None,
        timeout: Optional[float] = None,
        exact_match: bool = False,
    ) -> Optional[str]:
        """Send a command through the UART serial port and verify the log.

        Uses xmodem CRC protocol (backward compatible with xmodem) over
        the serial communication.

        Args:
            command_string (str): Command to send to the specific port.
            check_string (str, optional): String to verify in the response.
                Defaults to None. When None, the command is sent without
                waiting for a response (send-only mode).
            timeout (float, optional): Timeout in seconds for checking.
                When None, DEFAULT_TIMEOUT is used, the same as EXPECT
                STRING AT UART PORT. Defaults to None.
            exact_match (bool, optional): If True, performs exact string
                matching. If False (default), performs regex pattern
                matching.

        Returns:
            Optional[str]: The expected log if check_string is provided,
            or None in send-only mode.

        Raises:
            AssertionError: If there is a connection issue.

        Usage:
            SEND COMMAND AND VERIFY |   auto power on   |   DUT ON  |   50
                -- sends auto power on through uart
                    checks for DUT ON string while waiting for 50 s

            SEND COMMAND AND VERIFY |   auto power on
                -- sends auto power through uart
        """
        logger.info(
            f"The command string sent to the uart port is {command_string}"
        )
        logger.console(
            f"The command string sent to the uart port is {command_string}"
        )
        logger.info(
            f"The check string to be verified at uart port is {check_string}"
        )
        logger.console(
            f"The check string to be verified at uart port is {check_string}"
        )

        assert self.connect_flag and self.port_init_status, (
            "Connection error: check if port connect command "
            "and/or port initialisation command is given"
        )

        self.serial_conn_obj.reset_input_buffer()
        self.file_descriptor_process.buffer = b""
        command_sent_status = self.file_descriptor_process.sendline(
            command_string
        )
        logger.info("Number of characters sent = " + str(command_sent_status))

        # When check_string is None, this is a send-only operation:
        # nothing is expected back from the DUT, so skip the expect step.
        if check_string is None:
            time.sleep(POST_COMMAND_SETTLE_SECONDS)
            return None

        # Passing None on to pexpect would wait forever for a string that never
        # arrives, so fall back to the same default as EXPECT STRING AT UART PORT.
        if timeout is None:
            timeout = DEFAULT_TIMEOUT
        expected_log = self.expect_string_at_uart_port(
            check_string, timeout, exact_match=exact_match
        )
        # Sleep to let the command take effect on the DUT.
        time.sleep(POST_COMMAND_SETTLE_SECONDS)
        return expected_log

    @keyword('SEND LINUX COMMAND AND VERIFY')
    def send_linux_command_and_verify(
            self, command_string: str, check_string: str = None,
            timeout: float = 10.0, expected_exit_code: int = 0,
            temp_dir: str = '/tmp'):
        """Send a linux command through the uart serial port, verify its output
        and its exit code.

        The command output (stdout and stderr) and its exit code are redirected to
        temporary files on the target, then printed back between unique markers.
        This keeps the captured output free of any other console noise (kernel
        messages etc.) and the exit code exact. The temporary files are removed.

        NOTE: The target is expected to have a POSIX shell with 'cat', 'printf', 'rm'
              and a writable 'temp_dir'. The command runs in the current shell, so
              'cd' and 'export' keep their effect.
        NOTE: Function sleeps for 0.2s to let the command take effect

        Args:
            @param command_string (str): Linux command to send to the specific port
            @param check_string (str): String (regex) expected in the command output.
                        Defaults to None (output is not checked)
            @param timeout (float): Timeout (s) for the command to finish. Defaults to 10.0
            @param expected_exit_code (int): Expected exit code of the command. Defaults to 0
            @param temp_dir (str): Writable directory on the target for the temporary
                        files. Defaults to /tmp

        Returns:
            str: Output of the command

        Raises:
            Assertion Error: Connection issue, check string not found in the output
                or exit code differs from the expected exit code
            TimeoutError: Command did not finish within the timeout

        Usage:
            SEND LINUX COMMAND AND VERIFY   |   ls /tmp   |   hello   |   5
                -- sends ls /tmp, checks for 'hello' in the output and exit code 0

            SEND LINUX COMMAND AND VERIFY   |   grep -q foo file   |   expected_exit_code=1
                -- sends the command and passes only if the exit code is 1
        """
        expected_exit_code = int(expected_exit_code)
        timeout = float(timeout) if timeout is not None else 10.0

        logger.info(f"The linux command sent to the uart port is {command_string}")
        logger.console(f"The linux command sent to the uart port is {command_string}")
        logger.info(f"The check string to be verified at uart port is {check_string}")
        logger.info(f"The expected exit code is {expected_exit_code}")
        if not self.connect_flag or not self.port_init_status:
            raise AssertionError("Connection error, check if port connect command"
                                 + " and/or port initialisation command is given")

        token = uuid.uuid4().hex[:8]
        out_file = f"{temp_dir}/astra_{token}.out"
        rc_file = f"{temp_dir}/astra_{token}.rc"
        begin_marker = f"ASTRA_BEGIN_{token}"
        # The echoed command line only has 'ASTRA_BEGIN_%s' / 'ASTRA_RC_%s:%s', so
        # only the real printf output matches the markers with the token.
        self.serial_conn_obj.reset_input_buffer()
        self.file_descriptor_process.buffer = b''
        # Command goes in a brace group on its own lines, so a trailing '&' or
        # '#' comment in the command cannot break the wrapper.
        self.file_descriptor_process.sendline(f"{{ {command_string}")
        self.file_descriptor_process.sendline(
            f"}} > {out_file} 2>&1; echo $? > {rc_file}; "
            f"printf 'ASTRA_BEGIN_%s\\n' {token}; cat {out_file}; "
            f"printf 'ASTRA_RC_%s:%s\\n' {token} \"$(cat {rc_file})\"; "
            f"rm -f {out_file} {rc_file}")

        status = self.file_descriptor_process.expect(
            [f"ASTRA_RC_{token}:(\\d+)", pexpect.TIMEOUT], timeout=timeout)
        if status == 1:
            logger.info(self.file_descriptor_process.before.decode("utf-8", errors="replace"))
            raise TimeoutError(
                f"Timeout occurred while waiting for command to finish: {command_string}")

        raw = self.file_descriptor_process.before.decode("utf-8", errors="replace")
        exit_code = int(self.file_descriptor_process.match.group(1))
        self.serial_conn_obj.flush()

        # Keep only what is printed after the begin marker; drop ANSI codes and CRs
        raw = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw).replace("\r", "")
        output = raw.split(begin_marker + "\n", 1)[-1]
        logger.info(output)
        logger.info(f"Exit code of the command = {exit_code}")

        if check_string and not re.search(check_string, output):
            raise AssertionError(
                f"Check string '{check_string}' not found in the output of: {command_string}")
        if exit_code != expected_exit_code:
            raise AssertionError(
                f"Exit code {exit_code} does not match expected exit code "
                f"{expected_exit_code} for: {command_string}")

        # sleep for 0.2 seconds to let the command take effect
        time.sleep(0.2)
        return output

    # * ---------CLASS METHODS

    def __init__(self) -> None:
        """Initialize the UartInterface object."""
        self.port_init_status = False
        self.connect_flag = False
        self.serial_conn_obj = None

        self.port = None
        self.baudrate = None
        self.bytesize = None
        self.parity = None
        self.stopbits = None
        self.xonxoff = None
        self.rtscts = None

        self.file_descriptor_process = None

    def __del__(self) -> None:
        """Destructor for UartInterface class.

        Disconnects and releases resources for future use. Wrapped in a
        try/except so that a teardown error during garbage collection
        cannot propagate and crash the interpreter.
        """
        try:
            self.port_init_status = False
            # Disconnect before clearing connect_flag:
            # _disconnect_uart_port() returns early (leaving the port
            # open) when connect_flag is False.
            self._disconnect_uart_port()
            self.connect_flag = False
        except Exception:
            pass

    # * ---------PRIVATE METHODS

    def _connect_uart_port(self) -> None:
        """Connect to the UART serial port.

        Creates a serial descriptor object and connection object to
        communicate with the port.

        Raises:
            AssertionError: If the port is not initialised.
        """
        assert self.port_init_status, "PORT not initialised"
        self.serial_conn_obj = self._create_serial_object()

        # Create file descriptor process
        self.file_descriptor_process = self._create_file_discreptor_process(
            self.serial_conn_obj
        )

    def _create_serial_object(self) -> serial.Serial:
        """Create a serial object for serial UART communication.

        Raises:
            AssertionError: If the port is not initialised.

        Returns:
            serial.Serial: The configured serial port object.
        """
        assert self.port_init_status, "PORT not initialised"

        serial_object = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=self.bytesize,
            parity=self.parity,
            stopbits=self.stopbits,
            timeout=None,
            xonxoff=self.xonxoff,
            rtscts=self.rtscts,
        )

        return serial_object

    def _create_file_discreptor_process(
        self, serial_object: serial.Serial
    ):
        """Create a file descriptor process to link the serial object
        for logging data.

        Args:
            serial_object (serial.Serial): Serial port information.

        Returns:
            pexpect.fdpexpect.fdspawn on Linux and macOS, or _SerialSpawn on
            Windows, which offers the same calls.
        """
        if sys.platform == "win32":
            return _SerialSpawn(serial_object)
        return fdpexpect.fdspawn(serial_object)

    def _disconnect_uart_port(self) -> None:
        """Disconnect the serial object and file descriptor process.

        Raises:
            Exception: If an error occurs while closing the port.
        """
        if not self.connect_flag:
            return

        try:
            if self.serial_conn_obj and self.serial_conn_obj.is_open:
                self.serial_conn_obj.close()  # closes the file descriptor
            self.serial_conn_obj = None

            # The pexpect handle shares that file descriptor, so it must not
            # close it again: the number can already belong to the next port.
            # The handle is dropped instead of closed.
            self.file_descriptor_process = None

            self.connect_flag = False

        except Exception as exc:
            raise exc


if __name__ == '__main__':
    # Verification of the UartInterface keywords using a virtual serial port
    # pair (socat). No hardware is needed.
    # Run with:  python3 uart_interface.py
    import os
    import subprocess
    import tempfile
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

    uart = UartInterface()
    assert uart.connect_flag is False
    print("[PASS] UartInterface() starts disconnected")

    # SET UART PORT: every flow-control combination
    uart.set_uart_port(dut_side)
    assert uart.xonxoff is False and uart.rtscts is False
    print("[PASS] SET UART PORT accepts no flow control")
    uart.set_uart_port(dut_side, 115200, 8, "N", 1, True, False)
    assert uart.xonxoff is True and uart.rtscts is False
    print("[PASS] SET UART PORT accepts xonxoff alone")
    uart.set_uart_port(dut_side, 115200, 8, "N", 1, False, True)
    assert uart.xonxoff is False and uart.rtscts is True
    print("[PASS] SET UART PORT accepts rtscts alone")
    try:
        uart.set_uart_port(dut_side, 115200, 8, "N", 1, True, True)
        raise RuntimeError("expected AssertionError when both are enabled")
    except AssertionError as err:
        assert "cannot both be enabled" in str(err), err
        print("[PASS] SET UART PORT rejects xonxoff and rtscts together")

    # CONNECT TO UART PORT applies the same rule and connects with valid settings
    try:
        uart.connect_to_uart_port(dut_side, xonxoff=True, rtscts=True)
        raise RuntimeError("expected AssertionError when both are enabled")
    except AssertionError:
        print("[PASS] CONNECT TO UART PORT rejects xonxoff and rtscts together")
    uart.connect_to_uart_port(dut_side, 115200, 8, "N", 1, True, False)
    assert uart.connect_flag is True
    print("[PASS] CONNECT TO UART PORT connects with xonxoff alone")
    uart.disconnect_from_uart_port(dut_side)
    assert uart.connect_flag is False
    print("[PASS] DISCONNECT FROM UART PORT closes the port")

    # EXPECT STRING AT UART PORT and SEND COMMAND AND VERIFY round trip
    uart.connect_to_uart_port(dut_side)
    board = serial.Serial(board_side, timeout=1)
    board.write(b"boot complete\r\n")
    board.flush()
    uart.expect_string_at_uart_port("boot complete", timeout=5)
    print("[PASS] EXPECT STRING AT UART PORT matches board output")

    # SEND COMMAND AND VERIFY with no timeout falls back to DEFAULT_TIMEOUT
    # instead of waiting forever for a string that never arrives
    started = time.time()
    try:
        uart.send_command_and_verify("echo hi", "never-arrives", None)
        raise RuntimeError("expected a timeout failure")
    except RuntimeError as err:
        assert "expected a timeout" not in str(err), err
    except Exception:  # pexpect timeout or the library's own failure
        pass
    assert time.time() - started < DEFAULT_TIMEOUT + 5
    print("[PASS] SEND COMMAND AND VERIFY with timeout=None gives up after DEFAULT_TIMEOUT")
    board.close()

    # DISCONNECT FROM UART PORT refuses a port this instance does not hold
    try:
        uart.disconnect_from_uart_port("/dev/some_other_port")
        raise RuntimeError("expected AssertionError for the wrong port")
    except AssertionError as err:
        assert "Refusing to disconnect" in str(err), err
    assert uart.connect_flag is True and uart.port == dut_side
    print("[PASS] DISCONNECT FROM UART PORT refuses a different port and keeps the connection")
    uart.disconnect_from_uart_port(dut_side)
    assert uart.connect_flag is False
    idle = UartInterface()
    idle.disconnect_from_uart_port("/dev/anything")
    assert idle.port != "/dev/anything"
    print("[PASS] DISCONNECT FROM UART PORT does nothing on an instance that is not connected")

    # SEND LINUX COMMAND AND VERIFY against a real shell on the board side of
    # the virtual port, so the command wrapper, markers and exit code are
    # exercised for real.
    try:
        idle.send_linux_command_and_verify("true")
        raise RuntimeError("expected AssertionError for an unconnected instance")
    except AssertionError as err:
        assert "Connection error" in str(err), err
    print("[PASS] SEND LINUX COMMAND AND VERIFY refuses an unconnected instance")

    board_fd = os.open(board_side, os.O_RDWR)
    shell_dir = os.path.join(work_dir, "shell_cwd")
    os.makedirs(shell_dir)
    board_shell = subprocess.Popen(
        ["sh"], stdin=board_fd, stdout=board_fd, stderr=board_fd, cwd=work_dir)
    uart.connect_to_uart_port(dut_side)

    out = uart.send_linux_command_and_verify("echo hello; echo oops 1>&2", "hello", 10)
    assert "hello" in out and "oops" in out and "ASTRA_" not in out, out
    print("[PASS] SEND LINUX COMMAND AND VERIFY returns stdout and stderr of the command")

    out = uart.send_linux_command_and_verify("echo noise-free")
    assert out.strip() == "noise-free", repr(out)
    print("[PASS] SEND LINUX COMMAND AND VERIFY returns only the command output")

    uart.send_linux_command_and_verify("test -f /nonexistent", expected_exit_code=1)
    print("[PASS] SEND LINUX COMMAND AND VERIFY passes when the exit code is the expected one")

    try:
        uart.send_linux_command_and_verify("exit_code_two() { return 2; }; exit_code_two")
        raise RuntimeError("expected AssertionError for a wrong exit code")
    except AssertionError as err:
        assert "Exit code 2 does not match expected exit code 0" in str(err), err
    print("[PASS] SEND LINUX COMMAND AND VERIFY fails on an unexpected exit code")

    try:
        uart.send_linux_command_and_verify("echo hello", "goodbye")
        raise RuntimeError("expected AssertionError for a missing check string")
    except AssertionError as err:
        assert "goodbye" in str(err), err
    print("[PASS] SEND LINUX COMMAND AND VERIFY fails when the check string is missing")

    uart.send_linux_command_and_verify(f"cd {shell_dir}")
    out = uart.send_linux_command_and_verify("pwd", shell_dir)
    assert out.strip() == shell_dir, out
    print("[PASS] SEND LINUX COMMAND AND VERIFY runs in the current shell (cd keeps its effect)")

    uart.send_linux_command_and_verify("echo with comment  # trailing comment", "with comment")
    uart.send_linux_command_and_verify("echo in background &", "in background")
    print("[PASS] SEND LINUX COMMAND AND VERIFY survives a trailing comment and a trailing &")

    out = uart.send_linux_command_and_verify("echo to-file", temp_dir=shell_dir)
    assert "to-file" in out and not [f for f in os.listdir(shell_dir) if f.startswith("astra_")]
    print("[PASS] SEND LINUX COMMAND AND VERIFY uses temp_dir and removes its temporary files")

    started = time.time()
    try:
        uart.send_linux_command_and_verify("sleep 30", timeout=2)
        raise RuntimeError("expected TimeoutError for a command that does not finish")
    except TimeoutError as err:
        assert "sleep 30" in str(err), err
    assert time.time() - started < 10
    print("[PASS] SEND LINUX COMMAND AND VERIFY raises TimeoutError for a command that hangs")

    board_shell.kill()
    board_shell.wait()
    os.close(board_fd)
    uart.disconnect_from_uart_port(dut_side)

    # _SerialSpawn (the Windows replacement for fdspawn) is checked against
    # pexpect's own fdspawn on the same input, so both must give the same answer.
    from pexpect import fdpexpect  # imported here as it is not loaded on Windows

    def spawn_results(make_spawn) -> dict:
        port = serial.Serial(dut_side, timeout=1)
        port.reset_input_buffer()
        spawn = make_spawn(port)
        board_port = serial.Serial(board_side, timeout=1)

        def feed(data: bytes):
            board_port.write(data)
            board_port.flush()
            time.sleep(0.3)

        results = {}
        feed(b"boot ok\r\nlogin: ")
        results["regex"] = (spawn.expect([r"log\w+:", pexpect.TIMEOUT], timeout=3),
                            spawn.before, spawn.after)
        feed(b"a.b\r\nc[1]\r\n")
        results["exact"] = (spawn.expect_exact(["a.b", pexpect.TIMEOUT], timeout=3),
                            spawn.before, spawn.after)
        results["exact brackets"] = (spawn.expect_exact(["c[1]", pexpect.TIMEOUT], timeout=3),
                                     spawn.before, spawn.after)
        results["timeout"] = (spawn.expect(["never", pexpect.TIMEOUT], timeout=0.5),
                              spawn.before, spawn.buffer)
        feed(b"first\r\nsecond\r\nlast")
        lines = []
        while True:  # the loop that ends LOG UART PORT
            status = spawn.expect([spawn.crlf, pexpect.EOF, pexpect.TIMEOUT], timeout=0.5)
            if status:
                break
            lines.append(spawn.before)
        results["crlf loop"] = lines
        feed(b"RC:42\r\n")
        spawn.expect(r"RC:(\d+)", timeout=3)
        results["group"] = spawn.match.group(1)
        results["sendline"] = spawn.sendline("hello")
        time.sleep(0.2)
        results["received"] = board_port.read(board_port.in_waiting)
        results["alive"] = spawn.isalive()
        spawn.buffer = b""
        board_port.close()
        port.close()
        return results

    from_pexpect = spawn_results(fdpexpect.fdspawn)
    from_serial_spawn = spawn_results(_SerialSpawn)
    assert from_serial_spawn == from_pexpect, (from_serial_spawn, from_pexpect)
    print("[PASS] _SerialSpawn gives the same answers as pexpect's fdspawn")

    port = serial.Serial(dut_side, timeout=1)
    try:
        _SerialSpawn(port).expect(["never"], timeout=0.3)
        raise RuntimeError("expected pexpect.TIMEOUT without a TIMEOUT pattern")
    except pexpect.TIMEOUT:
        print("[PASS] _SerialSpawn raises pexpect.TIMEOUT when no TIMEOUT pattern is given")
    port.close()

    # The whole UartInterface on the Windows code path: the factory returns
    # _SerialSpawn and a connection can send, expect and close.
    import unittest.mock
    with unittest.mock.patch.object(sys, "platform", "win32"):
        windows_uart = UartInterface()
        windows_uart.connect_to_uart_port(dut_side)
        assert isinstance(windows_uart.file_descriptor_process, _SerialSpawn)
        board_port = serial.Serial(board_side, timeout=1)
        board_port.write(b"windows ready\r\n")
        board_port.flush()
        windows_uart.expect_string_at_uart_port("windows ready", timeout=5)
        windows_uart.send_command_and_verify("ping", None)
        assert board_port.read(5) == b"ping\n"
        board_port.close()
        windows_uart.disconnect_from_uart_port(dut_side)
        assert windows_uart.connect_flag is False
    print("[PASS] UartInterface connects, expects, sends and disconnects through _SerialSpawn")

    # Two instances (two aliases in Robot) hold two ports at the same time and
    # each keyword acts only on its own port.
    assert UartInterface.ROBOT_LIBRARY_SCOPE == 'SUITE'
    pair_two_dut = os.path.join(work_dir, "dut_side_2")
    pair_two_board = os.path.join(work_dir, "board_side_2")
    socat_two = subprocess.Popen(
        ["socat", f"pty,raw,echo=0,link={pair_two_dut}", f"pty,raw,echo=0,link={pair_two_board}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if os.path.exists(pair_two_dut) and os.path.exists(pair_two_board):
            break
        time.sleep(0.1)
    assert os.path.exists(pair_two_dut) and os.path.exists(pair_two_board), "second socat failed"

    dut_1, dut_2 = UartInterface(), UartInterface()
    dut_1.connect_to_uart_port(dut_side)
    dut_2.connect_to_uart_port(pair_two_dut)
    assert dut_1.connect_flag and dut_2.connect_flag
    assert dut_1.port == dut_side and dut_2.port == pair_two_dut
    print("[PASS] two instances stay connected to two ports at the same time")

    board_1 = serial.Serial(board_side, timeout=1)
    board_2 = serial.Serial(pair_two_board, timeout=1)
    board_1.write(b"from port one\r\n")
    board_2.write(b"from port two\r\n")
    board_1.flush()
    board_2.flush()
    dut_1.expect_string_at_uart_port("from port one", timeout=5)
    dut_2.expect_string_at_uart_port("from port two", timeout=5)
    print("[PASS] each instance expects the text of its own port")

    dut_1.send_command_and_verify("cmd-one")
    dut_2.send_command_and_verify("cmd-two")
    assert board_1.read(8) == b"cmd-one\n" and board_2.read(8) == b"cmd-two\n"
    assert not board_1.in_waiting and not board_2.in_waiting
    print("[PASS] SEND COMMAND AND VERIFY reaches only the port of the instance that sent it")

    board_1.write(b"log one\r\n")
    board_2.write(b"log two\r\n")
    board_1.flush()
    board_2.flush()
    time.sleep(0.3)
    log_1, log_2 = dut_1.log_uart_port(), dut_2.log_uart_port()
    assert "log one" in log_1 and "log two" not in log_1, log_1
    assert "log two" in log_2 and "log one" not in log_2, log_2
    print("[PASS] LOG UART PORT returns only the text of its own port")

    dut_1.disconnect_from_uart_port(dut_side)
    assert dut_1.connect_flag is False and dut_2.connect_flag is True
    board_2.write(b"still alive\r\n")
    board_2.flush()
    dut_2.expect_string_at_uart_port("still alive", timeout=5)
    print("[PASS] disconnecting one instance leaves the other one working")

    dut_2.connect_to_uart_port(dut_side)
    assert dut_2.port == dut_side
    dut_2.disconnect_from_uart_port(dut_side)
    assert dut_2.file_descriptor_process is None and dut_2.serial_conn_obj is None
    print("[PASS] disconnecting drops the old connection objects")

    # Reconnect on the same instance: a stale handle from the first connection
    # must not touch the new port, even if it is closed late.
    board_3 = serial.Serial(board_side, timeout=1)
    dut_3 = UartInterface()
    dut_3.connect_to_uart_port(dut_side)
    stale = dut_3.file_descriptor_process
    dut_3.disconnect_from_uart_port(dut_side)
    dut_3.connect_to_uart_port(pair_two_dut)
    assert dut_3.file_descriptor_process is not stale
    board_2.write(b"after reconnect\r\n")
    board_2.flush()
    dut_3.expect_string_at_uart_port("after reconnect", timeout=5)
    os.fstat(dut_3.serial_conn_obj.fileno())
    print("[PASS] a reconnect on the same instance gets a fresh handle and reads its own port")
    dut_3.disconnect_from_uart_port(pair_two_dut)
    board_3.close()
    board_1.close()
    board_2.close()
    socat_two.terminate()
    socat_two.wait()
    print("[PASS] one instance connecting twice replaces its first port")

    socat.terminate()
    socat.wait()
    print("\nAll UartInterface checks passed")
