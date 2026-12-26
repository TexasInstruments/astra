# ASTRA 3.0.0 Release Notes

Changes since 2.0.0. Each item lists the pull request it came from.

## Installing

ASTRA 3.0.0 needs Python 3.14 or newer. A plain `pip install astra` installs only what the keyword libraries need to run: Robot Framework, pyserial, pexpect, xmodem, py4j and requests. Optional features are extras:

| Extra | Adds | Libraries that need it |
|---|---|---|
| `reports` | numpy, matplotlib, openpyxl | `HistogramLibrary`, `excel_reporter` |
| `audio` | `reports` + scipy, sounddevice | `audio_processing`, `octacapture` (also needs PortAudio and an ASIO driver, which pip cannot install) |
| `vision` | numpy, opencv-python | `image_comparator` |
| `saleae` | logic2-automation | `saleae_drv` |

Example: `pip install "astra[audio,vision]"`. Importing a library whose extra is missing fails with `ModuleNotFoundError` naming the package.

What changed from 2.0.0:
- **VS Code replaces RIDE as the test editor.** ASTRA no longer installs or starts RIDE (and so no longer installs wxPython, which has no Python 3.14 wheel). Neither is needed to run tests. Write test cases in VS Code with the RobotCode extension. The `astra` command now opens the current folder (or the path you give) in VS Code, needs the `code` command on your PATH, and only suggests the extension install, it never installs anything. RIDE users can keep using RIDE by installing it themselves (`pip install robotframework-ride`).
- **Removed unused dependencies:** jira, python-dotenv, PyYAML, robotframework-dependencylibrary and robotframework-sshlibrary. No ASTRA code imports them. A suite that uses `SSHLibrary` or `DependencyLibrary` itself must now install it.
- **Looser pins:** `robotframework>=7.3.2,<8` instead of exactly 7.3.2, and numpy only in the extras (`>=2.3.2`, the first release with a Python 3.14 wheel).
- `requirements.txt` is a single line that installs this package; `pyproject.toml` is the only place dependencies are listed.

## UART

- **Multiple DUT UART ports at the same time (PR #36).**
  - `Dut` is no longer a singleton. Each `Dut()` is an independent instance, so one test run can hold several UART ports.
  - `CONNECT TO UART PORT` accepts per-port `baudrate`, `bytesize`, `parity`, `stopbits`, `xonxoff` and `rtscts`. All are optional and default to the previous behaviour (115200 8N1).
  - `EXPECT STRING AT UART PORT` and `SEND COMMAND AND VERIFY` accept `exact_match` (default `False`, regex matching as before).
  - `SEND COMMAND AND VERIFY` with no `check_string` sends the command and returns without waiting.
  - `LOG UART PORT` accepts an optional `port` label.
  - Connecting an instance that is already connected closes the old port first.
  - Fix: the destructor now closes the serial port. Previously it cleared the connected flag first, so the port stayed open.
  - Input validation (port name, baudrate, bytesize, parity, stopbits) raises `AssertionError`.
  - Type hints and docstrings on the public methods.
- **Windows serial ports (PR #28).** `UartInterface` now runs on Windows. A COM port has no file descriptor, so `pexpect.fdpexpect` cannot be used there; a small `_SerialSpawn` class in `uart_interface.py` offers the same calls over pyserial (`expect`, `expect_exact`, `sendline`, `before`, `after`, `match`). Linux and macOS keep using `fdpexpect` and are unchanged. It was checked against pexpect on Linux, scenario by scenario, and by running the whole UART self-check through the Windows path, but not yet on a real Windows machine with a COM port.
- **Downloads on Windows (PR #28).** `DOWNLOAD` uses `curl.exe` on Windows, where wget is not normally installed, and wget everywhere else. curl runs without a shell and reports its own exit status and meaning (for example `curl exit status 7: Failed to connect`). A proxy set with `SET DOWNLOAD PROXY` or the `proxy` argument is passed to curl explicitly, because curl does not read every proxy variable wget does and skips the proxy for loopback addresses. Checked with the real curl against a local server on Linux, not yet on Windows.
- **`FLASH THROUGH UART` timeout (PR #28).** The wait for the board's `CCCC` prompt now uses the `timeout` you pass. It used the default wait before, so a long `timeout` only applied to the file transfer.
- **`SEND LINUX COMMAND AND VERIFY` keyword (PR #35).** Runs a command on a Linux console and checks its output and exit code, separate from kernel console noise.

## Zephyr

- **West and OpenOCD keyword libraries (PR #34).** Robot keyword libraries for `west` and standalone OpenOCD, live-streamed logging, a default Twister output directory, and a fix for short-flag parsing.
- `West` and `OpenOCD` constructors take no arguments and no longer carry personal default paths. Set the environment with the new `SET WEST ENVIRONMENT` keyword (`west_workspace_root`, `venv_bin`, both optional) or the existing `SET OPENOCD CONFIG`. Values are kept on the instance. `West` uses `GLOBAL` scope and `OpenOCD` uses `SUITE` scope, so the setting persists across tests, and both raise a clear error if the environment is not set.
- Hardcoded local paths removed from code and examples (TIDL scratch log now in the temp dir, `TIDL_ROOT` env var for the demo, unused DSS constants emptied).
- `UartInterface` now declares `ROBOT_LIBRARY_SCOPE = 'GLOBAL'`, so Robot builds each UART library once per run instead of once per test case.

## Reporting

- **`HistogramLibrary` (PR #29).** `SAVE HISTOGRAM FROM FILE` reads comma-separated latency histogram data (`x, y` per line) and saves it as a PNG scatter plot. It draws with matplotlib's `Figure` directly, so it needs no display and keeps no global plotting state, and a malformed line is reported with its line number. `matplotlib` is a new dependency.
- **`JiraTestCaseManager` (PR #29).** Keywords to create and update JIRA test cases (`CREATE JIRA TEST CASE`, `UPDATE JIRA SUMMARY`, `UPDATE JIRA LABELS`, and others) and to keep them in step with the Robot files that implement them (`UPDATE ROBOT FILE WITH JIRA ID`, `ADD TAGS SECTION TO ROBOT FILE`, `UPDATE JIRA DESCRIPTION FROM ROBOT FILE`). The library holds no values specific to one JIRA server. The project, issue type, priority, reporter, platform field and platform options are set with the new `SET JIRA TEST CASE CONFIG` keyword or a JSON file named in `JIRA_TEST_CASE_CONFIG`, and a field that is not set is not sent. The connection comes from `JiraUtils` (`JIRA_BASE_URL`, `JIRA_USER_ID`, `JIRA_API_KEY`). Differences from the pull request as submitted: `ADD TAGS SECTION TO ROBOT FILE` put `[Tags]` above the test name, which broke the file, and now puts it directly below; an unknown platform raises an error instead of being filed under another platform; failed updates record JIRA's answer in `GET LAST ERROR`; `CREATE JIRA TEST CASE` raises `RuntimeError`, and fails with a message until a project is configured; no instance is created on import. Checked against a local stand-in for the JIRA API, not a real JIRA server.
- **Jira default address.** `JiraUtils` no longer defaults to a company-internal Jira. Without `JIRA_BASE_URL` (or `SET JIRA BASE URL`) it uses the placeholder `https://jira.example.com/rest/api/2/`, so set your own server address.
- **IMPORTANT: the KPI library is renamed and no longer has a built-in address.** `astra.utils.push_kpi_restapi_2_timatrix` is now `astra.utils.kpi_dashboard_publisher`. The class is still `KpiTemplateManager`. The old module name no longer imports, so change the `Library` line in your suites:

  ```
  # before
  Library    astra.utils.push_kpi_restapi_2_timatrix.KpiTemplateManager
  # after
  Library    astra.utils.kpi_dashboard_publisher.KpiTemplateManager
  ```

  - New keyword `Send Test Data To Dashboard` (same arguments as before). `Push To TI Matrix` still works as a deprecated alias.
  - The company-internal server address that used to be the default is gone. Set the dashboard address with `Set API Endpoint`, or with the environment variable `ASTRA_KPI_ENDPOINT`. A suite that never set one and relied on the old default now stops with an error that names both ways to set it.
  - The KPI JSON file is chosen at run time with `Set Template File` or `Set Template Data`, as before.

## Network

- **Windows and macOS (PR #28).** `PING DUT` uses the Windows `ping` flags (`-n`, `-l`, and `-S` with the local IP address in `interface_name`) on Windows; Linux is unchanged. `IPerf3` looks for `libiperf.dll` on Windows and `libiperf.dylib` on macOS when the library is not found by name; `libiperf.so.0` stays the Linux default. Checked by building the command lines and library names for each platform, not yet on a Windows machine.

## Security and bug fixes (from PR #31, reviewed one by one)

- **Jira credentials moved out of source.** `JiraUtils` no longer embeds a user ID and API key. It reads `JIRA_USER_ID`, `JIRA_API_KEY` and optionally `JIRA_BASE_URL` from the environment. Suites that relied on the embedded key must set these variables. `JIRA UPDATE USER ID` and `JIRA UPDATE API KEY` now rebuild the auth object, and the `end_test` check uses `and` instead of `&`. Unused private helpers and the live-call `__main__` block were removed, and `__main__` now runs an offline self-check of every keyword.
- **`WebDownloader` fixes.** `DOWNLOAD` always returned the MD5 of an empty file, because the hash update sat outside the read loop. It also built a shell command from the link and path (shell injection), and raised on any wget output. It now runs wget without a shell, reports wget's standard exit status and its meaning on failure (for example `wget exit status 4: Network failure`), saves to exactly `path_to_download/file_name` (replacing an older file and creating the directory), and removes partial files after a failure. New `SET DOWNLOAD PROXY` keyword and an optional `proxy` argument on `DOWNLOAD`; with neither, the environment's proxy settings apply as before.
- **`BUILD ZEPHYR APP` cmake arguments.** From Robot Framework, `-DCONFIG_FOO=y` arrives as a named argument (Robot splits on `=`), so it was turned into the invalid flag `---DCONFIG-FOO=y` and never reached cmake. `BUILD ZEPHYR APP` now collects every `-D...` argument and passes it after `--`, in order, after any positional cmake arguments. The other West keywords refuse names that start with a dash, with a clear error. `west_interface.py` now has a self-check, including a run through Robot Framework itself.
- **`RUN WEST TWISTER` names the failed testcases.** When Twister fails, the error now starts with the testcases that failed (identifier, status and reason from `twister.json`), ahead of the full stdout and stderr.
- **Flash timeout units.** `FLASH THROUGH UART` and `SEND FILE THROUGH UART` documented `timeout` as minutes, but the value has always been passed to the XModem sender as seconds (the wait for each packet's response). The behaviour is unchanged; the documentation and error messages now say seconds.
- **`GET FILE CHECKSUM` keyword (Dut).** Returns the MD5 of a file's contents. `SEND FILE THROUGH UART` keeps its existing return value, so suites that check it see no change; use the new keyword when the checksum of the file itself is needed.
- **`uartUniflashCFG` (`WITH_CFG`) now reports failures.** The old code never captured the UniFlash script's output, so a failed flash returned `0` and the test passed. It now raises `AssertionError` with the exit code. The command runs without a shell (a port or path with spaces or `;` is passed as data) and uses the same Python interpreter as Robot instead of `python`. Arguments and the `0` return on success are unchanged.
- **`SEND COMMAND AND VERIFY` no longer waits forever.** With no `timeout`, the value `None` went to pexpect, which waits indefinitely for a string that never arrives. It now uses the same default as `EXPECT STRING AT UART PORT`.
- **`DISCONNECT FROM UART PORT` checks the port.** An instance connected to one port used to close it even when given another port name, which could drop the wrong DUT. It now raises `AssertionError` when the port is not the one it holds. On an instance that is not connected the call does nothing. The argument is unchanged.
- **UART flow-control check corrected.** `SET UART PORT` and `CONNECT TO UART PORT` rejected `xonxoff` alone and `rtscts` alone, and accepted both together. They now accept either mode by itself and reject only both enabled. Defaults are unchanged.
- **`AutomationHeader` fixes.** `MEASURE POWER` failed on every successful measurement because of a wrong `logger.info` call, so it never returned its result; it now returns the result dictionary. `SET DUT` now raises when the automation header is not defined in the board file, where it used to send nothing and pass. `SET BOOT MODE` explains that `SET DUT` must come first and names an unknown boot mode in its error. Repeated header checks are shared helpers, and the debug dumps of the board dictionary are removed. Keyword names and arguments are unchanged.
- **Configuration classes (`BenchConfig`, `GlobalConfig`).** The control-parameter getters return `None` instead of crashing when a bench file has no `dut_ctrl_params`. A missing or malformed global config now raises a `RuntimeError` naming the file, where it was printed and ignored, and the directory getters name the missing key. `GLOBAL CONFIG SETUP` used to fail every time, because loading the file dropped the session timestamp; it now works. The two copies of the directory-creation code are one helper. Both files are read as UTF-8 and accept a byte-order mark. Keyword names and arguments are unchanged.
- **Network keywords (`EthernetInterface`, `Ping`, `Iperf`).** `PING DUT` now fails when ping fails; before, a ping to an unreachable host logged an error and still passed. `SET DUT FOR NETWORK` and `SET DUT FOR IPERF` no longer return an exception object instead of raising, and both classes start with no DUT set instead of raising `AttributeError`. The iperf server process is kept on the object instead of a module-level global, so two `Iperf` objects no longer share it and `SEND IPERF CLIENT COMMAND` no longer hits a `NameError` when no server was started. `JOIN SERVER THREAD` is kept and now waits for the host server process. Keyword names and arguments are unchanged.
- **`OpenOCD` gdb-server fixes.** `START GDB SERVER` sent the server's output to pipes nothing read, so a gdb-server that printed more than about 64 KB blocked forever; the output is now discarded. `STOP GDB SERVER` no longer fails with an unhandled timeout when the server ignores the terminate request; it kills the server and waits for it.
- **`OpenOCD` exit codes are strict.** Only exit code 0 is success by default. On two MSPM0G3519 LaunchPads, successful program, verify and reset runs exit 0, while a verify of a missing image and an unknown command both exit 1, so accepting 1 let failed verifies pass. `SET OPENOCD CONFIG` has a new optional `accepted_exit_codes` (for example `0,1`) for an openocd build that exits 1 on a successful run. `START GDB SERVER` `extra_args` now understands quotes, so `-c "adapter serial MG000321"` can select one probe when several are attached.
- **Several boards on one bench (`OpenOCD`).** `SET OPENOCD CONFIG` has a new optional `adapter_serial`, the serial number of the debug probe, and every keyword of that instance then uses that probe only. Import the library once per board with an alias (`Library  astra.openocd.openocd_interface.OpenOCD  AS  board_a`) and set each alias's own serial. This needs `SUITE` scope: Robot gives all aliases of a `GLOBAL` library the same object, so the second board's settings overwrote the first's. Checked on two MSPM0G3519 LaunchPads, each reached by its own serial, with a gdb-server per board.
- **GDB server start-up and clean-up (`OpenOCD`).** `START GDB SERVER` now returns only once the gdb port accepts connections, so a debugger started right after it finds a live server. If openocd exits during start-up (for example no probe), or the port does not open within the new optional `startup_timeout` (default 10 s), it raises and leaves no process behind. A gdb-server a test left running is now stopped when the library goes out of scope.
- **Child processes are killed on interrupt (`West`, `OpenOCD`).** When a keyword is interrupted while a `west` or `openocd` process is streaming its output (Ctrl-C, a Robot timeout), the child process is now killed instead of being left running.
- **Logging fix.** Three places called `logger.warning`, which Robot Framework's logger does not have (it is `logger.warn`). The calls in `AutomationHeader`, `ImageComparator` and the new `OpenOCD` code failed with `AttributeError` when reached.
- **`Singleton` base class is thread safe.** Creating a `BenchConfig` or `GlobalConfig` from several threads at once could produce several instances. Creation is now guarded by a reentrant lock, so a singleton that creates another singleton does not deadlock. `Dut` is not affected: it stays a normal class, one instance per UART port.
- **`SDCard` fixes.** The keyword `RUN THE FALSH COMMANDS` is renamed `RUN THE FLASH COMMANDS`. The old spelling still works, so existing suites are not affected. `SEND NFS COMMANDS` and `VERIFY NFS COMMANDS` no longer raise `UnboundLocalError` when given an empty list (they return `None`). The Python methods `send_nfs_comands` and `verify_nfs_comands` are renamed `send_nfs_commands` and `verify_nfs_commands`, with the old names kept. `SET DUT FOR SDAUTO` no longer returns an exception object, a new `SDCard` starts with no DUT set instead of raising `AttributeError`, and the class documentation lists the keywords that exist.
- **DSS, KPI and base-flow fixes.** The DSS gateway port is now found by trying to bind a socket, not by parsing `netstat -a` output: on a machine without `netstat` the old code checked nothing, and it could loop forever. It gives up with a `RuntimeError` after 200 attempts. DSS errors use `AssertionError` and the critical error constant, and the debug-session log shows the real session. `KpiTemplateManager` now inherits `ListenerV3`, as its `@library(listener='SELF')` declaration needs. `BaseFlow.execute()` runs `setup()` and raises `NotImplementedError` only when no subclass overrides it, so a subclass can call `super().execute()` to run `setup()`; `BaseFlow` itself and subclasses without `execute()` can still be created.
- **Audio measurement and OctaCapture (PR #28).** New `astra.audio_processing` (`AudioApi`, `AudioManipulation`, `LoopbackTest`), the `astra.external_devices.octacapture` driver and `astra.utils.excel_reporter`. `AudioApi` calibrates an audio interface and plays and records with gain compensation, and measures latency, SNR, THD, gain, cross correlation, clicks, silence and glitches. `AudioManipulation` edits WAV files without hardware (gain, normalize, trim, concatenate, split, merge, resample, spectrograms). The Excel reporter writes formatted workbooks from Robot Framework.
  - Written for and tested on Windows with an ASIO audio interface (the OctaCapture has no Linux driver). The modules import and the file based keywords run without hardware, scipy or PortAudio; a keyword that needs something missing says what to install.
  - No audio or driver files are shipped. Generate signals with `GET SINE TONE FILE`, `GENERATE SINE TONE FILE` and `GENERATE TONE BURST FILE`, or pass your own WAV files. Install PortAudio and the ASIO driver for your interface yourself.
  - Calibrate first: the calibration JSON ships as a zero-filled placeholder. Run `CALIBRATE OCTACAPTURE BASELINE` and the gain/latency calibration keywords to fill it in for your own device. The steps are in the `audio_api.py` docstring.
  - The PR defined `PLAY RECORD MULTI CHANNEL` twice, so the first one could never be called. It is now available as `PLAY RECORD SIMULTANEOUS` (code unchanged); `PLAY RECORD MULTI CHANNEL` is the second one, as before.

## Development

- **Docker development container (PR #32).** `docker/Dockerfile`, `build_astra.sh` and `start_astra.sh`, to avoid problems installing the editor's GUI toolkit on the host. The image builds the astra wheel from the repository sources, so it always matches the checked-out version, and it uses the public `python:3.12-alpine` base. Proxy settings are build arguments that default to empty and are not stored in the image; `build_astra.sh` passes `http_proxy`, `https_proxy`, `ftp_proxy` and `no_proxy` from your environment when they are set, and works from any directory. The container's default command is `sh`, so `start_astra.sh` opens an interactive shell with the virtual environment already on `PATH`; the previous `bash` command does not exist on Alpine and exited at once.

## Compatibility

No keyword lost or gained a mandatory argument. Every added argument is optional.

One behaviour change to be aware of: `Dut` was a singleton, so every `Dut()` in a run returned the same object and shared one UART connection. Each `Dut()` is now an independent instance with its own connection. A suite that created `Dut()` in several places and relied on them all being connected through the first call must now keep and reuse one object (in Robot, import the library once, or use an alias per port). A suite that already used one `Dut()` is not affected. `UartInterface` also uses `GLOBAL` library scope, so one library instance, and its connection, lasts for the whole run instead of one test case.

## Not in this release

PRs #31 (bug fixes, draft), #27 (replaced by #36), #17 and #16. From #28: `release_report.py` (internal report generator), the empty uniflash stubs, the audio WAV files and the PortAudio/ASIO DLLs.

Removed: `astra.run_scripts.astra_sample_download` (the `sample` command). It cloned an example test suite from a company-internal repository, which is not reachable from outside the company. Example test suites for TI devices are planned as a public GitHub repository.
