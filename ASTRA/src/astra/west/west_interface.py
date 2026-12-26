"""
West is a Robot Framework keyword library wrapping the Zephyr `west` meta-tool
(build, flash) and `west twister` (test) as named keywords, following the same
convention as astra.network.ethernet_performance.Ping/Iperf: a standalone
@library(listener='SELF') class that shells out to an external CLI tool via
subprocess, rather than inheriting UartInterface (there is no shared hardware
protocol here - west talks to build tooling/runners, not a serial port).

Every keyword takes *args/**kwargs on top of its required core arguments:
kwargs are translated into CLI flags generically (see _kwargs_to_flags), so
any `west build`/`west flash`/`west twister` option - present or added by a
future west/Zephyr release - works immediately without another source edit.
args are appended as raw trailing positional/passthrough tokens (e.g. cmake
args after a literal "--").

Runner-level tooling (e.g. standalone OpenOCD reset/halt/erase, independent of
a `west flash` invocation) intentionally lives in its own library -
astra.openocd.openocd_interface.OpenOCD - not here. West only wraps `west`
itself; suites needing direct OpenOCD control import OpenOCD alongside it,
exactly as they already import astra.uart.dut.Dut for UART verification.
"""

import json
import os
import queue
import subprocess
import threading
from types import SimpleNamespace

from robot.api import logger
from robot.api.deco import keyword, library
from robot.api.interfaces import ListenerV3
from robot.libraries.BuiltIn import BuiltIn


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
class West(ListenerV3):
    """West wraps the Zephyr `west` meta-tool and `west twister` test runner
    as Robot Framework keywords, to build, flash, and test Zephyr applications
    from a Robot suite without a project-local keyword library.

    keywords:
            SET WEST ENVIRONMENT
            BUILD ZEPHYR APP
            FLASH ZEPHYR APP
            RUN WEST TWISTER
            GENERATE TEST PLAN
            JOIN RUNNER PARAMS

    The west workspace root and the Python venv bin directory are not taken
    by the constructor. Call SET WEST ENVIRONMENT once (for example in a
    Suite Setup); the values are held as instance state and used by every
    later keyword. Any other West keyword fails with a clear error if the
    workspace root has not been set.

    Every build/flash/twister keyword accepts arbitrary **kwargs on top of
    its core required arguments - kwargs become CLI flags generically
    (snake_case key -> --kebab-case flag; single-char key -> short "-x value"
    flag; True -> bare flag; list -> the flag repeated once per item; any
    other value -> "--flag=value"), so new `west` options never require a
    source change here. Positional *args are appended as raw trailing tokens
    (e.g. cmake args after a literal "--" for `west build`). Use
    JOIN RUNNER PARAMS to build a single comma-joined scalar for flags like
    `--west-flash` that want one value, not a repeated flag.

    Example: build and flash a Zephyr app, then verify over UART with
    astra.uart.dut.Dut imported alongside this library in the same suite.
    Standalone OpenOCD control (reset/halt/erase outside of `west flash`)
    lives in astra.openocd.openocd_interface.OpenOCD instead.
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False  # Disable automatic keyword generation for robot test cases

    # One instance for the whole run, so the environment set by
    # SET WEST ENVIRONMENT survives from setup into every test case.
    # (With the default TEST scope Robot builds a new instance per test.)
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'

    # * --------CLASS METHODS

    def __init__(self):
        """Init function for West.

        Takes no arguments. The west workspace root and venv bin directory
        are set afterwards with SET WEST ENVIRONMENT and kept on the instance.
        """
        self.west_workspace_root = None
        self.venv_bin = None

    # * --------USER KEYWORD METHODS

    @keyword('SET WEST ENVIRONMENT')
    def set_west_environment(self, west_workspace_root: str = None,
                             venv_bin: str = None):
        """Set (or update) the west environment held by this instance.

        Only non-None arguments overwrite the existing value, so one field
        can be changed later without repeating the other.

        Usage:

        West.SET WEST ENVIRONMENT    ${WEST_WORKSPACE}    ${VENV_BIN}

        West.SET WEST ENVIRONMENT    venv_bin=${OTHER_VENV_BIN}

        Args:
            west_workspace_root (str, optional): Absolute path to the west
                workspace root. All `west` commands run with this as cwd.
            venv_bin (str, optional): Absolute path to the Python venv's bin/
                directory (containing `west`). It is prepended to PATH for the
                subprocess, because Robot itself may not run inside the venv.
                When never set, `west` is looked up on the existing PATH.

        Raises:
            AssertionError: if a given path is empty or is not an existing
                directory.
        """
        logger.info(f"SET WEST ENVIRONMENT west_workspace_root={west_workspace_root} "
                    f"venv_bin={venv_bin}")
        for name, value in (("west_workspace_root", west_workspace_root),
                            ("venv_bin", venv_bin)):
            if value is not None:
                assert value and os.path.isdir(value), (
                    f"{name} must be an existing directory, got: {value!r}")
        if west_workspace_root is not None:
            self.west_workspace_root = west_workspace_root
        if venv_bin is not None:
            self.venv_bin = venv_bin

    @keyword('BUILD ZEPHYR APP')
    def build_zephyr_app(self, board: str, app_path: str, build_dir: str,
                          *cmake_args, **kwargs):
        """Build a Zephyr application for the given board via `west build`.

        Any `west build` option (present or future - target, pristine,
        snippet, shield, extra-conf, build-opt, cmake-opt, domain,
        test-item, sysbuild, force, cmake-only, dry-run, ...) is passed as a
        keyword argument and translated generically into a CLI flag - see
        _kwargs_to_flags. Trailing positional cmake_args (if any) are
        appended after a literal "--", matching `west build`'s own
        `-- [cmake_opt ...]` syntax.

        Usage:

        West.BUILD ZEPHYR APP    ${BOARD}    ${APP_PATH}    ${BUILD_DIR}

        West.BUILD ZEPHYR APP    ${BOARD}    ${APP_PATH}    ${BUILD_DIR}
        ...    pristine=always    shield=x_nucleo_iks01a3
        ...    extra_conf=overlay-uart.conf

        West.BUILD ZEPHYR APP    ${BOARD}    ${APP_PATH}    ${BUILD_DIR}
        ...    -DCONFIG_FOO=y    sysbuild=${True}
        # Robot passes "-DCONFIG_FOO=y" as a named argument; BUILD ZEPHYR APP
        # collects every "-D..." argument and appends it after "--".

        Args:
            board (str): Board target name, e.g. "my_board"
            app_path (str): Absolute path to the Zephyr app/test directory
            build_dir (str): Build directory (relative to the west workspace
                root, or absolute)
            *cmake_args: raw trailing cmake arguments, appended after a
                literal "--" (e.g. "-DCONFIG_FOO=y").
            **kwargs: any `west build` option, translated to a CLI flag via
                _kwargs_to_flags (e.g. pristine="always" -> --pristine
                always; force=True -> --force; shield=["a","b"] ->
                --shield a --shield b).

        Raises:
            RuntimeError: if `west build` exits non-zero; message includes
                captured stdout/stderr so Robot reports a real keyword FAILURE.

        Returns:
            str: captured stdout from `west build` on success.
        """
        logger.info(f"BUILD ZEPHYR APP board={board} app_path={app_path} "
                    f"build_dir={build_dir} cmake_args={cmake_args} kwargs={kwargs}")
        cmd = [
            "west", "build",
            "-b", board,
            app_path,
            "--build-dir", build_dir,
        ]
        # Robot Framework splits "-DNAME=value" on the "=", so it arrives as a
        # named argument (key "-DNAME", value "value") and lands in kwargs, not in
        # cmake_args. Put those back together as raw cmake arguments, after any
        # positional ones, instead of turning them into a bogus "---DNAME" flag.
        cmake_args = list(cmake_args)
        for key in [k for k in kwargs if str(k).startswith("-D")]:
            cmake_args.append(f"{key}={kwargs.pop(key)}")

        cmd.extend(self._kwargs_to_flags(kwargs))
        if cmake_args:
            cmd.append("--")
            cmd.extend(str(a) for a in cmake_args)

        logger.info(f"Running: {' '.join(cmd)} (cwd={self.west_workspace_root})")
        result = self._run(cmd)
        logger.info(f"exit_code={result.returncode}")  # stdout/stderr already streamed live by _run
        if result.returncode != 0:
            raise RuntimeError(
                f"west build failed (exit {result.returncode}) for board={board}, "
                f"app_path={app_path}, build_dir={build_dir}:\n"
                f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
            )
        return result.stdout

    @keyword('FLASH ZEPHYR APP')
    def flash_zephyr_app(self, build_dir: str, **kwargs):
        """Flash a previously built Zephyr application via `west flash`.

        Any `west flash` or runner-specific option (openocd_bin/
        openocd_search/config for the openocd runner, or whatever a
        different runner such as jlink/pyocd needs) is passed as a keyword
        argument and translated generically into a CLI flag - see
        _kwargs_to_flags. This keyword makes no assumption about which
        runner is in use.

        Usage:

        West.FLASH ZEPHYR APP    ${BUILD_DIR}    runner=openocd
        ...    openocd_bin=${OPENOCD_BIN}    openocd_search=${OPENOCD_TCL}
        ...    config=openocd.cfg

        West.FLASH ZEPHYR APP    ${BUILD_DIR}    runner=jlink
        ...    tool_opt=-SelectEmuBySN 1234

        Args:
            build_dir (str): Build directory used for the prior build
                (relative to the west workspace root, or absolute)
            **kwargs: any `west flash` or runner-specific option, translated
                to a CLI flag via _kwargs_to_flags (e.g. runner="openocd" ->
                --runner openocd; openocd_bin="/x" -> --openocd-bin /x -
                note underscores become hyphens, so pass openocd_search for
                --openocd-search, config for --config, etc; snake_case
                openocd_bin maps to --openocd-bin, NOT --openocd - pass
                openocd="/x" directly if the literal --openocd flag is
                needed).

        Raises:
            RuntimeError: if `west flash` exits non-zero; message includes
                captured stdout/stderr so Robot reports a real keyword FAILURE.

        Returns:
            str: captured stdout from `west flash` on success.
        """
        logger.info(f"FLASH ZEPHYR APP build_dir={build_dir} kwargs={kwargs}")
        cmd = ["west", "flash", "--build-dir", build_dir]
        cmd.extend(self._kwargs_to_flags(kwargs))

        logger.info(f"Running: {' '.join(cmd)} (cwd={self.west_workspace_root})")
        result = self._run(cmd)
        logger.info(f"exit_code={result.returncode}")  # stdout/stderr already streamed live by _run
        if result.returncode != 0:
            raise RuntimeError(
                f"west flash failed (exit {result.returncode}) for build_dir={build_dir}:\n"
                f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
            )
        return result.stdout

    @keyword('RUN WEST TWISTER')
    def run_west_twister(self, outdir: str = None, **kwargs):
        """Run `west twister` and report Twister's own pass/fail verdict,
        reading it back from `twister.json` in `outdir` once the process
        exits.

        This keyword lets Twister own build+flash+verify for a given test
        (the "Twister-owns-everything" flow), as a separate, explicit
        alternative to BUILD ZEPHYR APP + FLASH ZEPHYR APP + a UART expect
        keyword (the "Robot-owns-everything" flow) - callers choose whichever
        matches the pipeline they are building.

        `west twister` has a very large CLI surface (dozens of flags for
        coverage, footprint, quarantine, sanitizers, device-testing, etc.) -
        every option is passed as a keyword argument and translated
        generically into a CLI flag via _kwargs_to_flags, so this keyword
        never needs a source edit to support a new flag.

        Usage:

        West.RUN WEST TWISTER    ${OUTDIR}    platform=${BOARD}
        ...    test_dir=tests/${BOARD}/uart_test    device_testing=${True}
        ...    hardware_map=${HW_MAP}    west_runner=openocd

        West.RUN WEST TWISTER    ${OUTDIR}    test_dir=tests/foo
        ...    tag=sanity    exclude_tag=slow    jobs=4

        West.RUN WEST TWISTER    platform=${BOARD}
        ...    test_dir=tests/foo    device_testing=${True}
        # outdir omitted - defaults to "<Robot ${OUTPUT_DIR}>/twister", so
        # twister.json/twister.log/twister.xml/twister_report.xml/
        # twister_suite_report.xml land inside the same results folder as
        # this suite's own log.html/report.html/output.xml.

        Args:
            outdir (str, optional): Twister output directory, passed via
                --outdir - this keyword reads "<outdir>/twister.json" back
                to determine the verdict. If omitted (None), defaults to
                "<Robot's ${OUTPUT_DIR}>/twister" so Twister's output is
                co-located with this suite's own Robot output - pass an
                explicit value only when a different location is needed
                (e.g. to keep two Twister runs in the same suite from
                colliding, or to reuse a prior run's build artifacts).
            **kwargs: any `west twister` option, translated to a CLI flag via
                _kwargs_to_flags (e.g. platform="my_board" ->
                --platform my_board; platform=["a","b"] -> --platform a
                --platform b; device_testing=True -> --device-testing;
                test_dir="tests/foo" -> --test-dir tests/foo - twister's own
                flag is -T/--testsuite-root; pass testsuite_root=... if that
                exact flag name is required by a future twister version).

        Raises:
            RuntimeError: if `west twister` exits non-zero, or twister.json
                cannot be read/parsed afterward.

        Returns:
            list[dict]: parsed contents of twister.json's "testsuites" list,
                so callers can inspect individual testcase status/execution_time.
        """
        outdir = outdir or self._default_outdir("twister")
        logger.info(f"RUN WEST TWISTER outdir={outdir} kwargs={kwargs}")
        cmd = ["west", "twister", "--outdir", outdir]
        cmd.extend(self._kwargs_to_flags(kwargs))

        logger.info(f"Running: {' '.join(cmd)} (cwd={self.west_workspace_root})")
        result = self._run(cmd)
        logger.info(f"exit_code={result.returncode}")  # stdout/stderr already streamed live by _run
        if result.returncode != 0:
            logger.warn(
                f"west twister exited non-zero ({result.returncode}) - "
                f"checking twister.json for per-testcase detail before failing."
            )

        twister_json_path = os.path.join(outdir, "twister.json")
        try:
            with open(twister_json_path, "r", encoding="utf-8") as f:
                twister_data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"west twister finished (exit {result.returncode}) but "
                f"{twister_json_path} could not be read: {exc}\n"
                f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
            ) from exc

        if result.returncode != 0:
            failed = self._failed_testcases(twister_data)
            failed_text = ("Failed testcases:\n  " + "\n  ".join(failed) + "\n") if failed else ""
            raise RuntimeError(
                f"west twister failed (exit {result.returncode}) for outdir={outdir}, "
                f"kwargs={kwargs}:\n"
                f"{failed_text}"
                f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
            )
        return twister_data.get("testsuites", [])

    @staticmethod
    def _failed_testcases(twister_data: dict) -> list:
        """List the testcases in twister.json that neither passed nor were
        skipped or filtered, as "identifier: status (reason)" lines. A suite
        that failed without any testcase entry is listed by its own name."""
        ok_states = {"passed", "skipped", "filtered", "not run"}
        lines = []
        for suite in twister_data.get("testsuites", []):
            cases = suite.get("testcases") or []
            for case in cases:
                status = str(case.get("status", "")).lower()
                if status not in ok_states:
                    reason = case.get("reason")
                    lines.append(f"{case.get('identifier', suite.get('name'))}: "
                                 f"{status or 'unknown'}" + (f" ({reason})" if reason else ""))
            if not cases and str(suite.get("status", "")).lower() not in ok_states:
                lines.append(f"{suite.get('name')}: {suite.get('status')}"
                             + (f" ({suite['reason']})" if suite.get("reason") else ""))
        return lines

    @keyword('GENERATE TEST PLAN')
    def generate_test_plan(self, outdir: str = None, **kwargs):
        """Generate Twister's test plan only, via `west twister --dry-run`,
        without building, flashing, or running anything - reads the result
        back from `testplan.json` in `outdir`.

        Use this when you only need to know which testsuites/platforms
        Twister would select for a given filter set (tags, platform,
        test_dir, etc.) - e.g. to sanity-check filtering logic, or to feed
        a generated plan into a separate process - without paying the cost
        of an actual build. If you need Twister to actually build/flash/run
        and report a verdict, use RUN WEST TWISTER instead.

        Usage:

        West.GENERATE TEST PLAN    ${OUTDIR}    platform=${BOARD}
        ...    test_dir=tests/${BOARD}/uart_test

        West.GENERATE TEST PLAN    ${OUTDIR}    tag=sanity    exclude_tag=slow

        West.GENERATE TEST PLAN    platform=${BOARD}    test_dir=tests/foo
        # outdir omitted - defaults to "<Robot ${OUTPUT_DIR}>/twister_dryrun"
        # (a different subfolder than RUN WEST TWISTER's default, so a
        # suite calling both doesn't have one overwrite the other's output).

        Args:
            outdir (str, optional): Twister output directory, passed via
                --outdir - this keyword reads "<outdir>/testplan.json" back.
                If omitted (None), defaults to
                "<Robot's ${OUTPUT_DIR}>/twister_dryrun".
            **kwargs: any `west twister` filtering/selection option,
                translated to a CLI flag via _kwargs_to_flags (same
                translation as RUN WEST TWISTER). --dry-run is always
                added automatically; passing dry_run explicitly is
                unnecessary but harmless.

        Raises:
            RuntimeError: if `west twister --dry-run` exits non-zero, or
                testplan.json cannot be read/parsed afterward.

        Returns:
            list[dict]: parsed contents of testplan.json's "testsuites"
                list (selected testsuites/platforms, no run results since
                nothing was built or executed).
        """
        outdir = outdir or self._default_outdir("twister_dryrun")
        logger.info(f"GENERATE TEST PLAN outdir={outdir} kwargs={kwargs}")
        cmd = ["west", "twister", "--outdir", outdir, "--dry-run"]
        cmd.extend(self._kwargs_to_flags(kwargs))

        logger.info(f"Running: {' '.join(cmd)} (cwd={self.west_workspace_root})")
        result = self._run(cmd)
        logger.info(f"exit_code={result.returncode}")  # stdout/stderr already streamed live by _run
        if result.returncode != 0:
            raise RuntimeError(
                f"west twister --dry-run failed (exit {result.returncode}) for "
                f"outdir={outdir}, kwargs={kwargs}:\n"
                f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
            )

        testplan_json_path = os.path.join(outdir, "testplan.json")
        try:
            with open(testplan_json_path, "r", encoding="utf-8") as f:
                testplan_data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"west twister --dry-run finished (exit {result.returncode}) but "
                f"{testplan_json_path} could not be read: {exc}\n"
                f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
            ) from exc
        return testplan_data.get("testsuites", [])

    # * --------PRIVATE METHODS

    @staticmethod
    def _kwargs_to_flags(kwargs):
        """Translate a Robot-keyword kwargs dict into a generic CLI argv
        fragment, so any current or future `west` option works without a
        source edit here:

        - key "foo_bar" -> flag "--foo-bar" (snake_case -> kebab-case)
        - value True -> bare flag ("--foo-bar")
        - value False/None -> omitted entirely
        - value a list/tuple -> the flag repeated once per item, each as a
          single "--foo-bar=item" token (matches how `west build --shield a
          --shield b` etc. accept multiple values)
        - any other value -> a single "--foo-bar=value" token

        Long-flag scalar values are emitted as one "--flag=value" token (not
        two separate "--flag" "value" tokens) because some west/twister
        long options use argparse nargs='?' (an optional value - e.g.
        --west-flash), where a space-separated value is ambiguous and can be
        silently swallowed or misparsed. The "=" form is unambiguous for
        every long option, including plain single-value ones, so it is used
        unconditionally rather than only for the options known to need it.

        A single-character key ("p", "b", "s", ...) is treated as a short
        flag ("-p") instead of "--p", so callers can use either style
        (platform=... or p=...) depending on which reads better in a suite.
        Short-flag values are emitted as TWO argv tokens ("-s", "value"),
        matching real argparse short-option convention (confirmed against
        `west twister -s <testsuite.id>` used throughout dual-board parallel
        validation this project) - unlike long flags, short options do not
        support "=value" joining in general, so joining them would be wrong
        rather than merely unnecessary.

        A list/tuple value - for either short or long flags - repeats the
        flag once per item (matches how `west build --shield a --shield b`
        or openocd runner_params' repeatable `--cmd-pre-init` accept
        multiple values). This is NOT the same thing as a single flag that
        wants a comma-joined value (e.g. `--west-flash`) - callers needing
        comma-joined semantics must pre-join the string themselves (see
        join_runner_params below) and pass it as a plain scalar, not a list.

        Args:
            kwargs (dict): keyword arguments as received by a keyword method.

        Returns:
            list[str]: argv fragment to extend a command list with.
        """
        args = []
        for key, value in kwargs.items():
            if str(key).startswith("-"):
                raise ValueError(
                    f"'{key}' is not a valid option name. Only BUILD ZEPHYR APP "
                    f"accepts raw cmake arguments such as -DNAME=value; write "
                    f"options as snake_case names (for example pristine=always)."
                )
            is_short = len(key) == 1
            flag = f"-{key}" if is_short else f"--{key.replace('_', '-')}"
            if value is None or value is False:
                continue
            if value is True:
                args.append(flag)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    if is_short:
                        args.extend([flag, str(item)])
                    else:
                        args.append(f"{flag}={item}")
            else:
                if is_short:
                    args.extend([flag, str(value)])
                else:
                    args.append(f"{flag}={value}")
        return args

    @staticmethod
    @keyword('JOIN RUNNER PARAMS')
    def join_runner_params(*parts):
        """Comma-join a list of runner-param fragments into the single
        scalar string a flag like `--west-flash` expects (west's own
        comma-separated internal syntax, e.g.
        "--openocd=/x,--openocd-search=/y,--config=openocd.cfg").

        Use this instead of passing a list for `west_flash=[...]` -
        _kwargs_to_flags' list handling REPEATS a flag once per item (correct
        for genuinely repeatable flags like `-X`/`--testsuite-root`/
        `--cmd-pre-init`), which is NOT what `--west-flash` wants: west
        parses --west-flash's own value as a single comma-separated string
        and would silently misparse (or simply ignore all but the last) a
        repeated-flag form.

        Usage:

        ${WEST_FLASH}=    West.JOIN RUNNER PARAMS
        ...    --openocd=${OPENOCD_BIN}    --openocd-search=${OPENOCD_TCL}
        ...    --config=openocd.cfg
        West.FLASH ZEPHYR APP    ${BUILD_DIR}    runner=openocd
        ...    west_flash=${WEST_FLASH}

        Args:
            *parts (str): pre-formatted "--flag=value" fragments (or any
                plain strings) to comma-join, in order, as separate
                positional arguments (varargs - not a single list arg - so
                this reads naturally from a Robot keyword call).

        Returns:
            str: the comma-joined scalar, ready to pass as a single kwarg
                value (e.g. west_flash=...) - never pass this result inside
                a list.
        """
        return ",".join(str(p) for p in parts)

    @staticmethod
    def _default_outdir(subfolder):
        """Resolve a default Twister --outdir nested under Robot's own
        ${OUTPUT_DIR} (the directory `robot --outputdir ...` writes
        log.html/report.html/output.xml into), so a Twister run's own
        output (twister.json/twister.log/twister.xml/twister_report.xml/
        twister_suite_report.xml, or testplan.json for a dry-run) lands
        inside the same results folder as this suite's own Robot output,
        without the caller needing to type "${OUTPUT_DIR}/..." explicitly
        every time.

        Args:
            subfolder (str): fixed subfolder name under ${OUTPUT_DIR} - use
                a different value per caller (e.g. "twister" vs
                "twister_dryrun") so RUN WEST TWISTER and GENERATE TEST PLAN
                don't collide if a single suite calls both.

        Returns:
            str: "<Robot's ${OUTPUT_DIR}>/<subfolder>".
        """
        output_dir = BuiltIn().get_variable_value("${OUTPUT_DIR}")
        return os.path.join(output_dir, subfolder)

    def _run(self, cmd):
        """Run a command with cwd=west_workspace_root and PATH prefixed with
        the venv's bin directory, streaming stdout/stderr into the Robot
        log line-by-line AS THE PROCESS RUNS (not just as one buffered dump
        after it exits), via the module-level _stream_process_output()
        helper - directly useful for a long `west twister --jobs 2` run
        (50-90s in this project's own validation), where a fully buffered
        subprocess.run() previously gave zero incremental Robot-log
        visibility until the whole process finished. See
        _stream_process_output's own docstring for why the actual
        logger.info() calls must happen on the main thread, not the
        reader threads themselves.

        NOTE: `west`/`west twister` is itself a Python CLI, which
        block-buffers its own stdout when not attached to a tty (confirmed
        via direct testing: without PYTHONUNBUFFERED, every line prints at
        once right before exit, defeating streaming entirely) - setting
        PYTHONUNBUFFERED=1 below fixes that for west's own print()/logging
        calls. This does NOT make `west twister`'s internal build/flash
        progress-bar updates ("Total complete: X/Y ...") appear
        incrementally - those are refreshed via carriage-return in Twister's
        own code for an interactive tty and simply aren't emitted as
        separate lines at all when piped, regardless of buffering - so a
        long multi-minute build/flash phase will still show as one gap
        between the "Adding tasks to the queue" line and the final summary.
        Early setup/config lines and the final summary/results DO now
        stream incrementally; the step in between is a genuine Twister-side
        limitation, not something fixable from this wrapper.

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
        self._require_environment()
        logger.info(f"argv={cmd} cwd={self.west_workspace_root} "
                    f"venv_bin={self.venv_bin}")
        env = os.environ.copy()
        if self.venv_bin:
            env["PATH"] = self.venv_bin + os.pathsep + env.get("PATH", "")
        env["PYTHONUNBUFFERED"] = "1"
        process = subprocess.Popen(  # pylint: disable=consider-using-with
            cmd,
            cwd=self.west_workspace_root,
            env=env,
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

    def _require_environment(self):
        """Fail early if SET WEST ENVIRONMENT has not provided a workspace root.

        Raises:
            RuntimeError: if west_workspace_root is not set.
        """
        if not self.west_workspace_root:
            raise RuntimeError(
                "West environment not set - call SET WEST ENVIRONMENT "
                "(west_workspace_root is required) before any other West keyword."
            )


if __name__ == '__main__':
    # Verification of every West keyword and of the argument translation. The
    # command runner is replaced by a recorder, so no west or Zephyr install is
    # needed. Two checks run keywords through Robot Framework itself, because
    # Robot splits "name=value" arguments before they reach the library.
    # Run with:  python3 west_interface.py
    import sys
    import tempfile
    from types import SimpleNamespace

    from robot.api import TestSuite

    work_dir = tempfile.mkdtemp()
    venv_dir = tempfile.mkdtemp()
    recorded = []
    reply = {"returncode": 0, "stdout": "ok", "stderr": ""}

    def record_run(self, cmd):
        """Stand-in for West._run: remember the command, return a canned reply."""
        recorded.append(list(cmd))
        return SimpleNamespace(**reply)

    West._run = record_run
    West._default_outdir = staticmethod(lambda subfolder: os.path.join(work_dir, subfolder))

    west = West()
    assert west.west_workspace_root is None and west.venv_bin is None
    print("[PASS] a new West has no environment set")

    # The environment is required before any keyword runs a command
    try:
        west._require_environment()
        raise RuntimeError("expected RuntimeError without an environment")
    except RuntimeError as err:
        assert "SET WEST ENVIRONMENT" in str(err), err
    print("[PASS] the environment check names SET WEST ENVIRONMENT")

    # SET WEST ENVIRONMENT
    west.set_west_environment(work_dir, venv_dir)
    assert (west.west_workspace_root, west.venv_bin) == (work_dir, venv_dir)
    west.set_west_environment(venv_bin=work_dir)
    assert west.west_workspace_root == work_dir and west.venv_bin == work_dir
    west.set_west_environment(venv_bin=venv_dir)
    try:
        west.set_west_environment("/no/such/directory")
        raise RuntimeError("expected AssertionError for a missing directory")
    except AssertionError:
        pass
    print("[PASS] SET WEST ENVIRONMENT stores values, updates one field, rejects a missing directory")

    # _kwargs_to_flags
    flags = West._kwargs_to_flags
    assert flags({}) == []
    assert flags({"pristine": "always"}) == ["--pristine=always"]
    assert flags({"extra_conf": "a.conf"}) == ["--extra-conf=a.conf"]
    assert flags({"force": True}) == ["--force"]
    assert flags({"force": False, "other": None}) == []
    assert flags({"shield": ["a", "b"]}) == ["--shield=a", "--shield=b"]
    assert flags({"s": "id"}) == ["-s", "id"]
    assert flags({"s": ["id1", "id2"]}) == ["-s", "id1", "-s", "id2"]
    assert flags({"X": True}) == ["-X"]
    print("[PASS] _kwargs_to_flags: long, short, boolean, list, False and None")
    for bad_key in ("-DCONFIG_FOO", "--pristine"):
        try:
            flags({bad_key: "y"})
            raise RuntimeError("expected ValueError for a key starting with a dash")
        except ValueError as err:
            assert bad_key in str(err), err
    print("[PASS] _kwargs_to_flags refuses names starting with a dash")

    # JOIN RUNNER PARAMS
    assert West.join_runner_params("--a=1", "--b=2") == "--a=1,--b=2"
    assert West.join_runner_params("only") == "only"
    print("[PASS] JOIN RUNNER PARAMS joins its arguments with commas")

    # BUILD ZEPHYR APP
    recorded.clear()
    assert west.build_zephyr_app("b", "app", "out") == "ok"
    assert recorded[-1] == ["west", "build", "-b", "b", "app", "--build-dir", "out"]
    west.build_zephyr_app("b", "app", "out", "-DCONFIG_A=y", pristine="always")
    assert recorded[-1] == ["west", "build", "-b", "b", "app", "--build-dir", "out",
                            "--pristine=always", "--", "-DCONFIG_A=y"]
    print("[PASS] BUILD ZEPHYR APP builds the command, with positional cmake arguments after --")
    west.build_zephyr_app("b", "app", "out", **{"-DCONFIG_B": "n", "-DCONFIG_C": "1", "force": True})
    assert recorded[-1] == ["west", "build", "-b", "b", "app", "--build-dir", "out",
                            "--force", "--", "-DCONFIG_B=n", "-DCONFIG_C=1"], recorded[-1]
    print("[PASS] BUILD ZEPHYR APP collects -D arguments that arrive as named arguments")
    west.build_zephyr_app("b", "app", "out", "-DFIRST=1", **{"-DSECOND": "2"})
    assert recorded[-1][-3:] == ["--", "-DFIRST=1", "-DSECOND=2"]
    print("[PASS] BUILD ZEPHYR APP keeps positional cmake arguments first")
    reply.update(returncode=2, stderr="boom")
    try:
        west.build_zephyr_app("b", "app", "out")
        raise RuntimeError("expected RuntimeError for a failed build")
    except RuntimeError as err:
        assert "west build failed (exit 2)" in str(err) and "boom" in str(err), err
    reply.update(returncode=0, stderr="")
    print("[PASS] BUILD ZEPHYR APP raises with the output when west build fails")

    # The same call made by Robot Framework itself
    def robot_command(*arguments):
        # Run as a script, this file is the module "__main__", but Robot imports
        # the library by name: that is a second copy of the class. Patch the one
        # Robot uses.
        import importlib
        robot_west = importlib.import_module("astra.west.west_interface").West
        seen = {}

        def robot_record(self, cmd):
            seen["cmd"] = list(cmd)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        real_run = robot_west._run
        robot_west._run = robot_record
        try:
            suite = TestSuite("probe")
            suite.resource.imports.library("astra.west.west_interface.West")
            test = suite.tests.create("probe")
            test.body.create_keyword("Set West Environment", args=[work_dir])
            test.body.create_keyword("Build Zephyr App", args=list(arguments))
            outcome = suite.run(output=None, log=None, report=None, stdout=None)
        finally:
            robot_west._run = real_run
        return outcome.suite.status, seen.get("cmd")

    status, command = robot_command("b", "app", "out", "-DCONFIG_FOO=y", "-DCONFIG_BAR=n",
                                    "pristine=always")
    assert status == "PASS", status
    assert command[-3:] == ["--", "-DCONFIG_FOO=y", "-DCONFIG_BAR=n"], command
    assert "--pristine=always" in command and not any(a.startswith("---") for a in command)
    print("[PASS] through Robot Framework, -DNAME=value reaches west after --")

    # FLASH ZEPHYR APP
    recorded.clear()
    assert west.flash_zephyr_app("out", runner="openocd") == "ok"
    assert recorded[-1][:2] == ["west", "flash"] and "--runner=openocd" in recorded[-1]
    assert "out" in recorded[-1][2:] or any("out" in part for part in recorded[-1])
    try:
        west.flash_zephyr_app("out", **{"-DNOPE": "1"})
        raise RuntimeError("expected ValueError: cmake arguments are not flash options")
    except ValueError:
        pass
    reply.update(returncode=1)
    try:
        west.flash_zephyr_app("out")
        raise RuntimeError("expected RuntimeError for a failed flash")
    except RuntimeError as err:
        assert "west flash failed (exit 1)" in str(err), err
    reply.update(returncode=0)
    print("[PASS] FLASH ZEPHYR APP builds the command, rejects -D arguments and reports failure")

    # RUN WEST TWISTER and GENERATE TEST PLAN read the json file back
    twister_dir = os.path.join(work_dir, "tw")
    os.makedirs(twister_dir)
    with open(os.path.join(twister_dir, "twister.json"), "w", encoding="utf-8") as handle:
        json.dump({"testsuites": [{"name": "suite_a", "status": "passed"}]}, handle)
    assert west.run_west_twister(twister_dir, platform="b", jobs=2) == [
        {"name": "suite_a", "status": "passed"}]
    assert recorded[-1][:4] == ["west", "twister", "--outdir", twister_dir]
    assert "--platform=b" in recorded[-1] and "--jobs=2" in recorded[-1]
    print("[PASS] RUN WEST TWISTER returns the testsuites from twister.json")
    reply.update(returncode=1)
    try:
        west.run_west_twister(twister_dir)
        raise RuntimeError("expected RuntimeError for a failed twister run")
    except RuntimeError as err:
        assert "west twister failed (exit 1)" in str(err), err
    with open(os.path.join(twister_dir, "twister.json"), "w", encoding="utf-8") as handle:
        json.dump({"testsuites": [{"name": "suite_a", "status": "failed", "testcases": [
            {"identifier": "suite_a.ok", "status": "passed"},
            {"identifier": "suite_a.bad", "status": "failed", "reason": "assert hit"}]}]},
                  handle)
    try:
        west.run_west_twister(twister_dir)
        raise RuntimeError("expected RuntimeError for a failed twister run")
    except RuntimeError as err:
        assert "suite_a.bad: failed (assert hit)" in str(err), err
        assert "suite_a.ok" not in str(err), err
    print("[PASS] RUN WEST TWISTER names the failed testcases in its error")
    reply.update(returncode=0)
    try:
        west.run_west_twister(os.path.join(work_dir, "empty_outdir"))
        raise RuntimeError("expected RuntimeError for a missing twister.json")
    except RuntimeError as err:
        assert "could not be read" in str(err), err
    print("[PASS] RUN WEST TWISTER reports a failed run and a missing twister.json")
    default_dir = os.path.join(work_dir, "twister")
    os.makedirs(default_dir)
    with open(os.path.join(default_dir, "twister.json"), "w", encoding="utf-8") as handle:
        json.dump({"testsuites": []}, handle)
    assert west.run_west_twister() == [] and recorded[-1][3] == default_dir
    print("[PASS] RUN WEST TWISTER defaults the output directory under the Robot output directory")

    plan_dir = os.path.join(work_dir, "twister_dryrun")
    os.makedirs(plan_dir)
    with open(os.path.join(plan_dir, "testplan.json"), "w", encoding="utf-8") as handle:
        json.dump({"testsuites": [{"name": "planned"}]}, handle)
    assert west.generate_test_plan() == [{"name": "planned"}]
    assert "--dry-run" in recorded[-1] and recorded[-1][3] == plan_dir
    print("[PASS] GENERATE TEST PLAN adds --dry-run and returns the planned testsuites")

    # an interrupted keyword does not leave the child process running
    class Interrupted(Exception):
        pass
    real_info = logger.info

    def interrupting_info(message, *args, **kwargs):
        if "child started" in str(message):
            raise Interrupted()
        real_info(message, *args, **kwargs)
    child = subprocess.Popen(  # pylint: disable=consider-using-with
        [sys.executable, "-c", "import time; print('child started', flush=True); time.sleep(60)"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    logger.info = interrupting_info
    try:
        _stream_process_output(child)
        raise RuntimeError("expected the interruption to propagate")
    except Interrupted:
        pass
    finally:
        logger.info = real_info
    assert child.poll() is not None
    print("[PASS] an interrupted keyword kills the west process it started")

    print("\nAll West checks passed")
