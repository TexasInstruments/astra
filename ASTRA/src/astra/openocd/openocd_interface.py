"""
OpenOCD is a Robot Framework keyword library for driving a standalone OpenOCD
invocation directly - independent of `west flash` - for reset/halt/erase/
verify/gdb-server style operations on a target board.

Modeled on astra.automation_header.automation_header.AutomationHeader: board-
level connection config (binary, tcl search paths, config file) is set once
- via SET OPENOCD CONFIG - and held as instance state, so
suites call short keywords (RESET BOARD, HALT BOARD, ...) afterward instead of
repeating every path on every call.

Like astra.west.west_interface.West, this is a standalone
@library(listener='SELF') class that shells out to an external CLI tool via
subprocess (no shared hardware-protocol base class to inherit - OpenOCD talks
to a debug/JTAG probe, not a UART serial port). West and OpenOCD are
deliberately separate libraries: West wraps the `west` meta-tool (build,
flash, twister); OpenOCD wraps direct openocd invocations that stand apart
from any `west flash` runner invocation (independent resets, halts, erases,
memory/register reads, gdb-server sessions). A suite that just needs the
runner's own post-flash reset should rely on `west flash`'s own reset instead
of this library; use OpenOCD for anything beyond that.
"""

import os
import queue
import shlex
import socket
import subprocess
import threading
import time
from types import SimpleNamespace

from robot.api import logger
from robot.api.deco import keyword, library
from robot.api.interfaces import ListenerV3


def _stream_process_output(process, stdout_prefix="", stderr_prefix="[stderr] "):
    """Log a running Popen process's stdout/stderr into the Robot log
    line-by-line AS THE PROCESS RUNS, then block until it exits.

    IMPORTANT: Robot Framework's robot.api.logger only accepts messages
    from a thread literally named "MainThread" (or its own internal
    timeout-watchdog thread) - see
    robot.output.librarylogger.LOGGING_THREADS. Any logger.info() call
    made from another thread is silently dropped (not even an error -
    confirmed via direct reproduction: a logger.info() call from a plain
    background thread never appears in output.xml/log.html at all).
    Because of this, the two reader threads below ONLY read lines off
    their pipe and push them onto a thread-safe queue.Queue - they never
    call logger themselves. This function's caller (always the real
    MainThread, since _run()/_run_tcl_commands() are only ever invoked
    synchronously from a keyword) drains that queue and does the actual
    logging itself, in a polling loop, instead of a single blocking
    process.wait() - that's what makes the live streaming effect real
    rather than a silent no-op.

    Duplicated (not imported) from astra.west.west_interface's identical
    helper - West and OpenOCD are deliberately independent libraries (see
    this module's own docstring), so this small helper is kept local
    rather than introducing a cross-library import for it.

    Args:
        process (subprocess.Popen): already-started process, with
            stdout=PIPE, stderr=PIPE, text=True.
        stdout_prefix (str, optional): prefix for each logged stdout line.
        stderr_prefix (str, optional): prefix for each logged stderr line.

    Returns:
        tuple[str, str]: (full accumulated stdout, full accumulated
            stderr), after the process has exited and both reader threads
            have finished.
    """
    line_queue = queue.Queue()
    stdout_lines, stderr_lines = [], []

    def _read_pipe(pipe, prefix):
        for line in iter(pipe.readline, ""):
            line_queue.put((prefix, line))
        pipe.close()
        line_queue.put(None)  # sentinel: this reader thread is done

    stdout_thread = threading.Thread(target=_read_pipe, args=(process.stdout, stdout_prefix))
    stderr_thread = threading.Thread(target=_read_pipe, args=(process.stderr, stderr_prefix))
    stdout_thread.start()
    stderr_thread.start()

    done_sentinels = 0
    try:
        while done_sentinels < 2:
            item = line_queue.get()
            if item is None:
                done_sentinels += 1
                continue
            prefix, line = item
            (stderr_lines if prefix == stderr_prefix else stdout_lines).append(line)
            logger.info(f"{prefix}{line.rstrip()}")  # safe here - always called on MainThread
    except BaseException:
        # Interrupted (Ctrl-C, a Robot timeout, a failed logger call): do not
        # leave the child running in the background, holding the probe or
        # the build directory.
        process.kill()
        process.wait()
        raise

    stdout_thread.join()
    stderr_thread.join()
    process.wait()
    return "".join(stdout_lines), "".join(stderr_lines)


@library(listener='SELF')
class OpenOCD(ListenerV3):
    """OpenOCD wraps standalone `openocd` invocations (reset, halt, erase,
    verify, gdb-server, or arbitrary raw TCL commands) as Robot Framework
    keywords, independent of `west flash`.

    keywords:
            SET OPENOCD CONFIG
            RESET BOARD
            HALT BOARD
            RESUME BOARD
            ERASE FLASH
            PROGRAM FILE
            VERIFY IMAGE
            START GDB SERVER
            STOP GDB SERVER
            RUN RAW OPENOCD COMMAND

    Config (binary/search paths/config file) is set once via
    SET OPENOCD CONFIG, then held as instance state for every keyword
    call - mirroring astra.automation_header.automation_header.AutomationHeader's
    SET AUTOMATION HEADER pattern - rather than repeating every path on every
    keyword call the way the older, now-removed West.RESET BOARD VIA OPENOCD
    keyword did.

    Example:
        OpenOCD.SET OPENOCD CONFIG    ${OPENOCD_BIN}    ${OPENOCD_TCL}
        ...    ${BOARD_SUPPORT_DIR}    openocd.cfg
        OpenOCD.RESET BOARD
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False  # Disable automatic keyword generation for robot test cases

    # One instance per suite, so the config set by SET OPENOCD CONFIG in a
    # suite setup survives into every test case of that suite. (With the
    # default TEST scope Robot builds a new instance per test.) Not GLOBAL:
    # Robot hands every alias of a GLOBAL library the same object, and a bench
    # with several boards needs one instance, with its own adapter_serial,
    # per board (Library ... AS board_a / AS board_b).
    ROBOT_LIBRARY_SCOPE = 'SUITE'

    # * --------CLASS METHODS

    def __init__(self):
        """Init function for OpenOCD.

        Takes no arguments. The binary, search paths and board config are
        set afterwards with SET OPENOCD CONFIG and kept on the instance.
        """
        self.openocd_bin = None
        self.openocd_search = None
        self.board_support_dir = None
        self.board_config = None
        self.adapter_serial = None
        self.accepted_exit_codes = (0,)
        self._gdb_server_process = None

    # * --------USER KEYWORD METHODS

    @keyword('SET OPENOCD CONFIG')
    def set_openocd_config(self, openocd_bin: str = None, openocd_search: str = None,
                            board_support_dir: str = None, board_config: str = None,
                            accepted_exit_codes=None, adapter_serial: str = None):
        """Set (or update) the board-level OpenOCD config held by this
        instance. Only non-None arguments overwrite the existing value, so
        this can also be used to change a single field later (e.g. swap
        board_config without re-passing the binary/search paths).

        Usage:

        OpenOCD.SET OPENOCD CONFIG    ${OPENOCD_BIN}    ${OPENOCD_TCL}
        ...    ${BOARD_SUPPORT_DIR}    openocd.cfg

        Args:
            openocd_bin (str, optional): Absolute path to the openocd binary.
            openocd_search (str, optional): Absolute path to the openocd tcl
                search directory.
            board_support_dir (str, optional): Absolute path to the board's
                own support/ directory.
            board_config (str, optional): Board config file name.
            accepted_exit_codes (optional): openocd exit codes treated as
                success, as "0,1", a single number, or a list. Defaults to
                0 only. A real failure (a missing image, an unknown command)
                also exits 1 on the openocd builds tested, so add 1 only if
                your openocd build exits 1 on a successful run.
            adapter_serial (str, optional): serial number of the debug probe
                to use, for a bench with several boards attached (for example
                MG000321). Every keyword of this instance then talks to that
                probe only. Use one library instance per board, for example
                `Library  astra.openocd.openocd_interface.OpenOCD  AS  board_a`.
                Without it openocd takes the first probe it finds.
        """
        logger.info(f"SET OPENOCD CONFIG openocd_bin={openocd_bin} "
                    f"openocd_search={openocd_search} "
                    f"board_support_dir={board_support_dir} board_config={board_config}")
        if openocd_bin is not None:
            self.openocd_bin = openocd_bin
        if openocd_search is not None:
            self.openocd_search = openocd_search
        if board_support_dir is not None:
            self.board_support_dir = board_support_dir
        if board_config is not None:
            self.board_config = board_config
        if adapter_serial is not None:
            self.adapter_serial = str(adapter_serial).strip() or None
        if accepted_exit_codes is not None:
            if isinstance(accepted_exit_codes, str):
                accepted_exit_codes = accepted_exit_codes.replace(",", " ").split()
            elif isinstance(accepted_exit_codes, int):
                accepted_exit_codes = [accepted_exit_codes]
            codes = tuple(int(code) for code in accepted_exit_codes)
            if not codes:
                raise ValueError("accepted_exit_codes needs at least one exit code")
            self.accepted_exit_codes = codes

    @keyword('RESET BOARD')
    def reset_board(self, halt: bool = False):
        """Reset the board via OpenOCD (init; reset [run|halt]; shutdown).

        Usage:

        OpenOCD.RESET BOARD
        OpenOCD.RESET BOARD    halt=True

        Args:
            halt (bool, optional): if True, reset and halt (`reset halt`)
                instead of letting the target run (`reset run`). Defaults to
                False.

        Returns:
            str: captured stdout from the openocd invocation.
        """
        logger.info(f"RESET BOARD halt={halt}")
        reset_cmd = "reset halt" if halt else "reset run"
        return self._run_tcl_commands(f"init; {reset_cmd}; shutdown")

    @keyword('HALT BOARD')
    def halt_board(self):
        """Halt the target (init; halt; shutdown).

        Usage:

        OpenOCD.HALT BOARD

        Returns:
            str: captured stdout from the openocd invocation.
        """
        logger.info("HALT BOARD")
        return self._run_tcl_commands("init; halt; shutdown")

    @keyword('RESUME BOARD')
    def resume_board(self):
        """Resume a halted target (init; resume; shutdown).

        Usage:

        OpenOCD.RESUME BOARD

        Returns:
            str: captured stdout from the openocd invocation.
        """
        logger.info("RESUME BOARD")
        return self._run_tcl_commands("init; resume; shutdown")

    @keyword('ERASE FLASH')
    def erase_flash(self, address: str = None, length: str = None):
        """Mass-erase flash, or erase a specific address range if both
        address and length are given (init; halt; flash erase_address|
        erase_sector; shutdown - uses `flash erase_address` for an explicit
        range, else the target-specific mass-erase via `flash erase_address
        0 0xffffffff` is NOT assumed; pass address/length explicitly for a
        range, or rely on RUN RAW OPENOCD COMMAND for a target-specific mass
        erase command not covered here).

        Usage:

        OpenOCD.ERASE FLASH
        OpenOCD.ERASE FLASH    address=0x0    length=0x1000

        Args:
            address (str, optional): start address (e.g. "0x0"). Required if
                length is given.
            length (str, optional): byte length to erase. Required if
                address is given.

        Returns:
            str: captured stdout from the openocd invocation.
        """
        logger.info(f"ERASE FLASH address={address} length={length}")
        if address and length:
            erase_cmd = f"flash erase_address {address} {length}"
        else:
            erase_cmd = "flash erase_sector 0 0 last"
        return self._run_tcl_commands(f"init; halt; {erase_cmd}; shutdown")

    @keyword('PROGRAM FILE')
    def program_file(self, file_path: str, address: str = None, verify: bool = True,
                      reset_after: bool = True):
        """Program a binary/hex/elf file via OpenOCD `program` command.

        Usage:

        OpenOCD.PROGRAM FILE    ${BUILD_DIR}/zephyr/zephyr.elf
        OpenOCD.PROGRAM FILE    ${BUILD_DIR}/zephyr/zephyr.bin    address=0x0000

        Args:
            file_path (str): Absolute path to the image file (.elf/.hex/.bin).
            address (str, optional): load address, required for raw .bin
                files without embedded address info (e.g. "0x0000").
            verify (bool, optional): append "verify" to the program command.
                Defaults to True.
            reset_after (bool, optional): append "reset" to the program
                command so the target runs after programming. Defaults to
                True.

        Returns:
            str: captured stdout from the openocd invocation.
        """
        logger.info(f"PROGRAM FILE file_path={file_path} address={address} "
                    f"verify={verify} reset_after={reset_after}")
        target = file_path if not address else f"{file_path} {address}"
        flags = " ".join(f for f in ("verify" if verify else "", "reset" if reset_after else "") if f)
        program_cmd = f"program {target} {flags}".strip()
        return self._run_tcl_commands(f"init; {program_cmd}; shutdown")

    @keyword('VERIFY IMAGE')
    def verify_image(self, file_path: str, address: str = None):
        """Verify flash contents against a local image file via OpenOCD
        `verify_image`.

        Usage:

        OpenOCD.VERIFY IMAGE    ${BUILD_DIR}/zephyr/zephyr.elf

        Args:
            file_path (str): Absolute path to the image file to verify
                against.
            address (str, optional): load address, required for raw .bin
                files without embedded address info.

        Returns:
            str: captured stdout from the openocd invocation.
        """
        logger.info(f"VERIFY IMAGE file_path={file_path} address={address}")
        target = file_path if not address else f"{file_path} {address}"
        return self._run_tcl_commands(f"init; halt; verify_image {target}; shutdown")

    @keyword('START GDB SERVER')
    def start_gdb_server(self, gdb_port: int = 3333, telnet_port: int = 4444,
                          tcl_port: int = 6666, extra_args: str = "",
                          startup_timeout: float = 10.0):
        """Start a persistent OpenOCD gdb-server session in the background
        (non-blocking - returns immediately without shutdown, unlike the
        other keywords here). Use STOP GDB SERVER to terminate it.

        Usage:

        OpenOCD.START GDB SERVER
        OpenOCD.START GDB SERVER    gdb_port=3334

        Args:
            gdb_port (int, optional): GDB server port. Defaults to 3333.
            telnet_port (int, optional): telnet server port. Defaults to 4444.
            tcl_port (int, optional): Tcl server port. Defaults to 6666.
            extra_args (str, optional): any additional raw openocd CLI flags,
                space-separated; quote an argument that contains spaces, for
                example -c "adapter serial MG000321". Defaults to "".
            startup_timeout (float, optional): seconds to wait for the gdb
                port to accept connections. Defaults to 10.

        Raises:
            RuntimeError: if openocd_bin/openocd_search/board_config are not
                configured (via SET OPENOCD CONFIG), if openocd exits during
                start-up (for example no probe found), or if the gdb port is
                not accepting connections within startup_timeout. In both
                cases the process is not left running.

        Returns:
            int: PID of the background openocd process, once the gdb port is
                accepting connections.
        """
        logger.info(f"START GDB SERVER gdb_port={gdb_port} telnet_port={telnet_port} "
                    f"tcl_port={tcl_port} extra_args={extra_args}")
        cmd = self._base_cmd()
        cmd.extend(["-c", f"gdb_port {gdb_port}"])
        cmd.extend(["-c", f"telnet_port {telnet_port}"])
        cmd.extend(["-c", f"tcl_port {tcl_port}"])
        if extra_args:
            cmd.extend(shlex.split(extra_args))
        logger.info(f"Starting background gdb-server: {' '.join(cmd)}")
        logger.info(f"argv={cmd}")
        # DEVNULL, not PIPE: nothing reads this process's output, and a full
        # pipe buffer (about 64 KB) would block the gdb-server indefinitely.
        self._gdb_server_process = subprocess.Popen(  # pylint: disable=consider-using-with
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self._wait_for_gdb_port(int(gdb_port), float(startup_timeout))
        return self._gdb_server_process.pid

    def _wait_for_gdb_port(self, gdb_port: int, startup_timeout: float):
        """Block until the gdb server accepts connections, so that a
        debugger started right after START GDB SERVER does not hit a
        server that is not up yet or already dead."""
        process = self._gdb_server_process
        deadline = time.time() + startup_timeout
        while True:
            exit_code = process.poll()
            if exit_code is not None:
                self._gdb_server_process = None
                raise RuntimeError(
                    f"openocd gdb-server exited during start-up (exit {exit_code}). "
                    f"Run RUN RAW OPENOCD COMMAND with 'init; shutdown' to see its output.")
            try:
                with socket.create_connection(("127.0.0.1", gdb_port), timeout=0.5):
                    return
            except OSError:
                pass
            if time.time() > deadline:
                process.kill()
                process.wait()
                self._gdb_server_process = None
                raise RuntimeError(
                    f"openocd gdb-server was not accepting connections on port "
                    f"{gdb_port} after {startup_timeout} s; it has been stopped.")
            time.sleep(0.1)

    def close(self):
        """Library listener hook, called by Robot when the library goes out
        of scope: stop a gdb-server a test left running, so it does not
        keep the probe and its ports after the run."""
        process = self._gdb_server_process
        if process is not None and process.poll() is None:
            logger.info("Stopping the gdb-server left running at the end of the run")
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        self._gdb_server_process = None

    @keyword('STOP GDB SERVER')
    def stop_gdb_server(self):
        """Terminate a gdb-server session previously started with
        START GDB SERVER.

        Usage:

        OpenOCD.STOP GDB SERVER

        Raises:
            AssertionError: if no gdb-server session is currently running.
        """
        logger.info("STOP GDB SERVER")
        process = self._gdb_server_process
        if process is None or process.poll() is not None:
            raise AssertionError("No running gdb-server session to stop")
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            logger.warn("gdb-server did not exit after SIGTERM; sending SIGKILL")
            process.kill()
            process.wait()
        self._gdb_server_process = None

    @keyword('RUN RAW OPENOCD COMMAND')
    def run_raw_openocd_command(self, tcl_commands: str):
        """Escape hatch for any OpenOCD TCL command sequence not covered by
        a named keyword above (e.g. target-specific mass-erase, memory/
        register read, custom scripted sequences) - so this library never
        needs another source edit just to run a new TCL command.

        Usage:

        OpenOCD.RUN RAW OPENOCD COMMAND    init; mdw 0x0 4; shutdown

        Args:
            tcl_commands (str): raw semicolon-separated TCL command sequence,
                passed to openocd via -c.

        Returns:
            str: captured stdout from the openocd invocation.
        """
        logger.info(f"RUN RAW OPENOCD COMMAND tcl_commands={tcl_commands}")
        return self._run_tcl_commands(tcl_commands)

    # * --------PRIVATE METHODS

    def _base_cmd(self):
        """Build the shared openocd argv prefix (binary, search paths,
        config file) from the currently configured instance state.

        Raises:
            RuntimeError: if openocd_bin/openocd_search/board_config are not
                configured (via SET OPENOCD CONFIG).

        Returns:
            list[str]: argv prefix, e.g.
                [openocd_bin, "-s", search, "-s", support_dir, "-f", config]
        """
        if not self.openocd_bin or not self.openocd_search or not self.board_config:
            raise RuntimeError(
                "OpenOCD config not set - call SET OPENOCD CONFIG "
                "(openocd_bin, openocd_search and board_config are required) "
                "before using any other OpenOCD keyword."
            )
        logger.info(
            f"_base_cmd openocd_bin={self.openocd_bin} "
            f"openocd_search={self.openocd_search} "
            f"board_support_dir={self.board_support_dir} "
            f"board_config={self.board_config}"
        )
        cmd = [self.openocd_bin, "-s", self.openocd_search]
        if self.board_support_dir:
            cmd.extend(["-s", self.board_support_dir])
        cmd.extend(["-f", self.board_config])
        if self.adapter_serial:
            cmd.extend(["-c", f"adapter serial {self.adapter_serial}"])
        return cmd

    def _run_tcl_commands(self, tcl_commands: str):
        """Run a blocking openocd invocation with the given raw TCL command
        sequence appended via -c, using the currently configured base
        command (binary/search paths/config file).

        Args:
            tcl_commands (str): raw semicolon-separated TCL command sequence.

        Raises:
            RuntimeError: if the openocd invocation exits with a code that
                is not in accepted_exit_codes (0 unless SET OPENOCD CONFIG
                says otherwise).

        Returns:
            str: captured stdout from the openocd invocation.
        """
        cmd = self._base_cmd()
        cmd.extend(["-c", tcl_commands])
        logger.info(f"Running: {' '.join(cmd)}")
        logger.info(f"argv={cmd}")
        result = self._run(cmd)
        logger.info(
            f"OpenOCD config used - openocd_bin={self.openocd_bin} "
            f"openocd_search={self.openocd_search} "
            f"board_support_dir={self.board_support_dir} "
            f"board_config={self.board_config}"
        )
        logger.info(f"exit_code={result.returncode}")  # stdout/stderr already streamed live by _run
        if result.returncode not in self.accepted_exit_codes:
            raise RuntimeError(
                f"OpenOCD command failed (exit {result.returncode}) for "
                f"commands='{tcl_commands}':\n"
                f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
            )
        return result.stdout

    def _run(self, cmd):
        """Run a command, streaming stdout/stderr into the Robot log
        line-by-line AS THE PROCESS RUNS (not just as one buffered dump
        after it exits), via the module-level _stream_process_output()
        helper - matches astra.west.west_interface.West._run's same
        streaming approach, for the same reason: a blocking openocd
        invocation (flash/verify/program) previously gave zero incremental
        Robot-log visibility until it exited. See _stream_process_output's
        own docstring for why the actual logger.info() calls must happen
        on the main thread, not the reader threads themselves.

        Args:
            cmd (list[str]): Command and args to execute (no shell=True, to
                avoid quoting issues with absolute paths containing spaces).

        Returns:
            SimpleNamespace: drop-in replacement for
                subprocess.CompletedProcess with the same .returncode/
                .stdout/.stderr attributes every caller already reads - the
                full accumulated text is still returned, in addition to
                (not instead of) having already been logged live.
        """
        process = subprocess.Popen(  # pylint: disable=consider-using-with
            cmd,
            env=os.environ.copy(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        stdout_text, stderr_text = _stream_process_output(process)
        return SimpleNamespace(
            returncode=process.returncode,
            stdout=stdout_text,
            stderr=stderr_text,
        )


if __name__ == '__main__':
    # Verification of every OpenOCD keyword. A stand-in "openocd" script in a
    # temporary directory records its arguments and behaves as told by
    # environment variables, so no OpenOCD install or probe is needed.
    # Run with:  python3 openocd_interface.py
    import stat
    import socket
    import sys
    import tempfile

    work_dir = tempfile.mkdtemp()
    args_file = os.path.join(work_dir, "args.txt")
    fake_openocd = os.path.join(work_dir, "fake_openocd")
    with open(fake_openocd, "w", encoding="utf-8") as script:
        script.write(f"""#!{sys.executable}
import os, signal, sys, time
with open({args_file!r}, "w") as record:
    record.write("\\n".join(sys.argv[1:]))
mode = os.environ.get("FAKE_OPENOCD_MODE", "ok")
print("fake openocd output")
if mode == "exit1":
    sys.exit(1)
if mode == "fail":
    print("Error: no probe found", file=sys.stderr)
    sys.exit(2)
if mode == "noport":
    time.sleep(60)
if mode in ("chatty", "stubborn"):
    import socket
    gdb_port = [int(a.split()[1]) for a in sys.argv if a.startswith("gdb_port ")]
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", gdb_port[0] if gdb_port else 3333))
    listener.listen(5)
    if mode == "stubborn":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    for _ in range(2000):
        sys.stdout.write("x" * 200 + "\\n")
        sys.stdout.flush()
    open({os.path.join(work_dir, "finished_writing")!r}, "w").write("done")
    time.sleep(60)
""")
    os.chmod(fake_openocd, os.stat(fake_openocd).st_mode | stat.S_IEXEC)

    def recorded_args() -> list:
        with open(args_file, encoding="utf-8") as recorded:
            return recorded.read().split("\n")

    openocd = OpenOCD()
    assert openocd.openocd_bin is None and openocd._gdb_server_process is None
    print("[PASS] a new OpenOCD has no config and no gdb-server process")

    # The config is required before any other keyword
    for call, args in ((openocd.reset_board, ()), (openocd.halt_board, ()),
                       (openocd.run_raw_openocd_command, ("init",)),
                       (openocd.start_gdb_server, ())):
        try:
            call(*args)
            raise RuntimeError("expected RuntimeError without a config")
        except RuntimeError as err:
            assert "SET OPENOCD CONFIG" in str(err), err
    print("[PASS] keywords raise a clear error before SET OPENOCD CONFIG")

    # SET OPENOCD CONFIG stores values and only overwrites non-None ones
    openocd.set_openocd_config(fake_openocd, "/search", "/support", "board.cfg")
    assert (openocd.openocd_bin, openocd.openocd_search) == (fake_openocd, "/search")
    assert (openocd.board_support_dir, openocd.board_config) == ("/support", "board.cfg")
    openocd.set_openocd_config(board_config="other.cfg")
    assert openocd.board_config == "other.cfg" and openocd.openocd_search == "/search"
    openocd.set_openocd_config(board_config="board.cfg")
    print("[PASS] SET OPENOCD CONFIG stores values and updates one field at a time")

    base = ["-s", "/search", "-s", "/support", "-f", "board.cfg", "-c"]

    # Command keywords build the right command line
    assert "fake openocd output" in openocd.reset_board()
    assert recorded_args() == base + ["init; reset run; shutdown"], recorded_args()
    openocd.reset_board(True)
    assert recorded_args()[-1] == "init; reset halt; shutdown"
    print("[PASS] RESET BOARD runs or halts the target")
    openocd.halt_board()
    assert recorded_args()[-1] == "init; halt; shutdown"
    print("[PASS] HALT BOARD")
    openocd.resume_board()
    assert recorded_args()[-1] == "init; resume; shutdown"
    print("[PASS] RESUME BOARD")
    openocd.erase_flash()
    assert recorded_args()[-1] == "init; halt; flash erase_sector 0 0 last; shutdown"
    openocd.erase_flash("0x0", "0x1000")
    assert recorded_args()[-1] == "init; halt; flash erase_address 0x0 0x1000; shutdown"
    print("[PASS] ERASE FLASH erases everything or an address range")
    openocd.program_file("/tmp/app.elf")
    assert recorded_args()[-1] == "init; program /tmp/app.elf verify reset; shutdown"
    openocd.program_file("/tmp/app.bin", "0x0", False, False)
    assert recorded_args()[-1] == "init; program /tmp/app.bin 0x0; shutdown"
    print("[PASS] PROGRAM FILE builds the program command with its options")
    openocd.verify_image("/tmp/app.elf", "0x100")
    assert recorded_args()[-1] == "init; halt; verify_image /tmp/app.elf 0x100; shutdown"
    print("[PASS] VERIFY IMAGE")
    openocd.run_raw_openocd_command("init; mdw 0x0 4; shutdown")
    assert recorded_args()[-1] == "init; mdw 0x0 4; shutdown"
    print("[PASS] RUN RAW OPENOCD COMMAND passes the commands through")

    # Without a board support directory there is only one -s
    plain = OpenOCD()
    plain.set_openocd_config(fake_openocd, "/search", None, "board.cfg")
    plain.halt_board()
    assert recorded_args()[:5] == ["-s", "/search", "-f", "board.cfg", "-c"], recorded_args()
    print("[PASS] the board support directory is optional")

    # Exit codes: only 0 by default, others raise with the output
    os.environ["FAKE_OPENOCD_MODE"] = "exit1"
    try:
        openocd.halt_board()
        raise RuntimeError("expected RuntimeError for exit code 1")
    except RuntimeError as err:
        assert "exit 1" in str(err), err
    print("[PASS] exit code 1 raises by default")
    for value in ("0,1", "1 0", [0, 1], (0, 1)):
        openocd.set_openocd_config(accepted_exit_codes=value)
        assert openocd.accepted_exit_codes == (0, 1) or openocd.accepted_exit_codes == (1, 0)
        openocd.halt_board()
    openocd.set_openocd_config(accepted_exit_codes=1)
    assert openocd.accepted_exit_codes == (1,)
    try:
        openocd.set_openocd_config(accepted_exit_codes=[])
        raise RuntimeError("expected ValueError for an empty list")
    except ValueError:
        pass
    openocd.set_openocd_config(accepted_exit_codes="0,1")
    print("[PASS] SET OPENOCD CONFIG accepted_exit_codes lets exit code 1 pass")
    os.environ["FAKE_OPENOCD_MODE"] = "fail"
    try:
        openocd.halt_board()
        raise RuntimeError("expected RuntimeError for exit code 2")
    except RuntimeError as err:
        assert "exit 2" in str(err) and "no probe found" in str(err), err
        print("[PASS] exit code 2 raises and includes the openocd output")
    openocd.set_openocd_config(accepted_exit_codes="0")

    # STOP GDB SERVER with nothing running
    try:
        openocd.stop_gdb_server()
        raise RuntimeError("expected AssertionError with no gdb-server")
    except AssertionError as err:
        assert "No running gdb-server" in str(err), err
    print("[PASS] STOP GDB SERVER raises when no gdb-server is running")

    # START GDB SERVER with a chatty server: it must not block on a full pipe
    os.environ["FAKE_OPENOCD_MODE"] = "chatty"
    os.remove(args_file)
    pid = openocd.start_gdb_server(3334, 4445, 6667, "-d0")
    assert isinstance(pid, int) and pid == openocd._gdb_server_process.pid
    for _ in range(50):  # the server writes its arguments as it starts
        if os.path.exists(args_file):
            break
        time.sleep(0.1)
    time.sleep(0.3)
    started_args = recorded_args()
    assert {"gdb_port 3334", "telnet_port 4445", "tcl_port 6667", "-d0"} <= set(started_args), started_args
    print("[PASS] START GDB SERVER starts the process with the given ports")
    finished = os.path.join(work_dir, "finished_writing")
    for _ in range(50):
        if os.path.exists(finished):
            break
        time.sleep(0.1)
    assert os.path.exists(finished), "gdb-server blocked writing to a full pipe"
    print("[PASS] START GDB SERVER does not block on 400 KB of server output")
    openocd.stop_gdb_server()
    assert openocd._gdb_server_process is None
    print("[PASS] STOP GDB SERVER stops the server")

    # STOP GDB SERVER with a server that ignores SIGTERM: killed after the timeout
    os.remove(finished)
    os.environ["FAKE_OPENOCD_MODE"] = "stubborn"
    openocd.start_gdb_server()
    stubborn = openocd._gdb_server_process
    time.sleep(1)
    started_at = time.time()
    openocd.stop_gdb_server()
    assert stubborn.poll() is not None
    assert 4 < time.time() - started_at < 15
    print("[PASS] STOP GDB SERVER kills a server that ignores SIGTERM")

    # adapter_serial selects the probe, one instance per board
    board_a, board_b = OpenOCD(), OpenOCD()
    board_a.set_openocd_config(fake_openocd, "/search", None, "board.cfg", adapter_serial="SER_A")
    board_b.set_openocd_config(fake_openocd, "/search", None, "board.cfg", adapter_serial=" SER_B ")
    os.environ["FAKE_OPENOCD_MODE"] = "ok"
    board_a.halt_board()
    assert recorded_args()[:7] == ["-s", "/search", "-f", "board.cfg", "-c", "adapter serial SER_A", "-c"], recorded_args()
    board_b.reset_board()
    assert "adapter serial SER_B" in recorded_args() and "adapter serial SER_A" not in recorded_args()
    assert OpenOCD().adapter_serial is None
    board_a.set_openocd_config(adapter_serial="")
    assert board_a.adapter_serial is None
    print("[PASS] adapter_serial selects the probe for each OpenOCD instance")

    # extra_args keeps a quoted argument together
    os.environ["FAKE_OPENOCD_MODE"] = "chatty"
    openocd.start_gdb_server(3338, extra_args='-c "adapter serial X1"')
    for _ in range(50):
        if "adapter serial X1" in recorded_args():
            break
        time.sleep(0.1)
    assert "adapter serial X1" in recorded_args(), recorded_args()
    openocd.stop_gdb_server()
    print("[PASS] START GDB SERVER keeps a quoted extra argument together")

    # START GDB SERVER returns only once the gdb port accepts connections
    os.environ["FAKE_OPENOCD_MODE"] = "chatty"
    openocd.start_gdb_server(3335)
    with socket.create_connection(("127.0.0.1", 3335), timeout=2):
        pass
    print("[PASS] START GDB SERVER returns with the gdb port accepting connections")

    # The close hook stops a server left running at the end of the run
    left_running = openocd._gdb_server_process
    openocd.close()
    assert left_running.poll() is not None and openocd._gdb_server_process is None
    openocd.close()  # nothing running: harmless
    print("[PASS] the library close hook stops a gdb-server left running")

    # openocd dying during start-up is reported, with no process left behind
    os.environ["FAKE_OPENOCD_MODE"] = "fail"
    try:
        openocd.start_gdb_server(3336)
        raise RuntimeError("expected RuntimeError for a server that exits")
    except RuntimeError as err:
        assert "exited during start-up (exit 2)" in str(err), err
    assert openocd._gdb_server_process is None
    print("[PASS] START GDB SERVER reports openocd exiting during start-up")

    # a server that never opens the port is stopped after startup_timeout
    os.environ["FAKE_OPENOCD_MODE"] = "noport"
    try:
        openocd.start_gdb_server(3337, startup_timeout=1)
        raise RuntimeError("expected RuntimeError for a port that never opens")
    except RuntimeError as err:
        assert "not accepting connections on port 3337" in str(err), err
    assert openocd._gdb_server_process is None
    print("[PASS] START GDB SERVER gives up and stops a server whose port never opens")

    # an interrupted keyword does not leave the child process running
    class Interrupted(Exception):
        pass
    real_info = logger.info
    spawned = []

    def interrupting_info(message, *args, **kwargs):
        if "fake openocd output" in str(message):
            raise Interrupted()
        real_info(message, *args, **kwargs)
    os.environ["FAKE_OPENOCD_MODE"] = "noport"
    real_popen = subprocess.Popen

    def recording_popen(*args, **kwargs):
        spawned.append(real_popen(*args, **kwargs))
        return spawned[-1]
    subprocess.Popen, logger.info = recording_popen, interrupting_info
    try:
        openocd.reset_board()
        raise RuntimeError("expected the interruption to propagate")
    except Interrupted:
        pass
    finally:
        subprocess.Popen, logger.info = real_popen, real_info
    assert spawned and spawned[0].poll() is not None
    print("[PASS] an interrupted keyword kills the openocd it started")

    print("\nAll OpenOCD checks passed")
