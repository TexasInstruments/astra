"""Saleae Logic 2 driver for ASTRA.

Controls a Saleae logic analyzer through the Logic 2 desktop app and its
automation API (PyPI ``logic2-automation``, module ``saleae.automation``).
One class, ``SaleaeInAstra``, is both the Robot Framework library and a
plain Python API. Its constructor takes no arguments: set everything with
the ``SET SALEAE ...`` keywords (or ``CONFIGURE SALEAE``) in the setup and
close it in the teardown.

Prerequisites
-------------
1. A Saleae device connected to the host and wired to the DUT.
2. Saleae Logic 2 installed by the user (it is not shipped with ASTRA).
3. The Python extra: ``pip install astra[saleae]``.

Step by step
------------
1. ``SET SALEAE DEVICE SERIAL``, ``SET SALEAE APP PATH``, ``SET SALEAE
   PORT`` (or ``CONFIGURE SALEAE`` for all); read back with ``GET ...``.
2. ``LAUNCH SALEAE BACKEND``: checks the install, starts Logic 2 once and
   finds the device.
3. ``DEVICE CONFIG``: channels, sample rates, threshold.
4. ``CAPTURE CONFIG``: Manual, Timed or Digital trigger.
5. ``START SALEAE CAPTURE``: ``wait=False`` returns at once, ``wait=True``
   blocks until the capture ends.
6. Act on the DUT, then ``WAIT SALEAE CAPTURE`` or ``STOP SALEAE CAPTURE``.
7. Optional decoding: ``ADD SPI/I2C/UART/SALEAE ANALYZER``, then
   ``EXPORT ANALYZER TABLE`` and ``READ ANALYZER TABLE``.
8. ``SAVE SAL FILE``, ``EXPORT RAW SALEAE DATA IN CSV`` / ``BINARY``.
9. ``STOP SALEAE BACKEND``: safe in a test, in a teardown, or both. A
   listener also closes it at the end of the top-level suite.

For a single blocking capture use a one-shot ``RUN ...`` keyword; it does
steps 2 and 5 to 9 in one call.

Logging: every call writes ``name(param=value, ...)`` to the Robot log at
INFO level, so the values each API received are always visible. Errors go
to ``logger.error`` and recoverable problems to ``logger.warn``. For more
detail call ``SET SALEAE DEBUG  |  True`` (backend calls and return
values); with debug off that detail is at the DEBUG level and shows with
``robot --loglevel DEBUG``.

Setup and teardown (one import per device)::

    Library  astra.external_devices.saleae.saleae_drv.SaleaeInAstra  AS  SALEAE

    *** Keywords ***
    SALEAE SETUP
        SALEAE.SET SALEAE DEVICE SERIAL  |  ${SALEAE_SERIAL}
        SALEAE.SET SALEAE APP PATH       |  ${SALEAE_PATH}
        SALEAE.SET SALEAE PORT           |  10430
        SALEAE.LAUNCH SALEAE BACKEND

    SALEAE TEARDOWN
        SALEAE.STOP SALEAE BACKEND

Capture around a reboot::

    SALEAE.DEVICE CONFIG        |  channels=${{[0, 1]}}
    SALEAE.CAPTURE CONFIG       |  Timed  |  duration=10
    SALEAE.START SALEAE CAPTURE
    Reboot The Board
    SALEAE.WAIT SALEAE CAPTURE  |  timeout=30
    SALEAE.SAVE SAL FILE        |  /tmp/captures  |  boot.sal

Two devices on one host: import twice (``AS SALEAE_A``, ``AS SALEAE_B``)
and give each its own port with ``SET SALEAE PORT``.

Plain Python::

    saleae = SaleaeInAstra()
    saleae.configure("SALEAE_SERIAL_001", "/opt/Logic/Logic")
    saleae.launch_backend()
    saleae.set_device_config([0, 1])
    saleae.set_capture_config("timed", duration=5)
    saleae.start_capture(wait=True)
    saleae.save_sal("/tmp/captures")
    saleae.close_backend()

Exceptions: ``SaleaeDriverError`` (bad arguments, call order, device or
Logic 2 failure), ``SaleaeNotInstalledError`` (package or Logic 2 missing)
and ``SaleaeTimeoutError`` (capture not finished in time).

Migration: ``START TIMED/DIGITAL/SPI/I2C/UART CAPTURE`` are replaced by
``START SALEAE CAPTURE`` (non-blocking by default). The edge ``FALING``
is still accepted but deprecated; use ``FALLING``.

Testing: no hardware is needed for the default tests::

    python saleae_drv.py                # simulation tests (fake backend)

Hardware tests are written but disabled until a device is connected::

    SALEAE_HW_TESTS=1 SALEAE_SERIAL=... SALEAE_LOGIC2_PATH=... \\
        python saleae_drv.py --hw

The hardware tests have not been run; the driver is only verified against
a simulated backend.
"""

import csv
import functools
import inspect
import os
import threading
import weakref

try:
    from robot.api import logger
    from robot.api.deco import keyword, library
    from robot.api.interfaces import ListenerV3
except ImportError:  # Robot is optional for the API and the tests.
    import logging

    class _Log:
        """Minimal stand-in for ``robot.api.logger``; keeps what it logs."""

        _log = logging.getLogger("saleae_drv")
        seen = []

        def _put(self, level, msg):
            self.seen.append((level, str(msg)))

        def info(self, msg, also_console=False):
            """Log an info message."""
            self._put("INFO", msg)
            self._log.info(msg)

        def debug(self, msg):
            """Log a debug message."""
            self._put("DEBUG", msg)
            self._log.debug(msg)

        def warn(self, msg):
            """Log a warning."""
            self._put("WARN", msg)
            self._log.warning(msg)

        def error(self, msg):
            """Log an error."""
            self._put("ERROR", msg)
            self._log.error(msg)

    logger = _Log()

    def keyword(name=None, **_options):
        """Stand-in for ``robot.api.deco.keyword``."""
        def mark(func):
            func.robot_name = name
            return func
        return mark

    def library(**_options):
        """Stand-in for ``robot.api.deco.library``."""
        return lambda cls: cls

    class ListenerV3:
        """Stand-in base class for the Robot listener."""

__all__ = ["SaleaeDriverError", "SaleaeInAstra", "SaleaeNotInstalledError",
           "SaleaeTimeoutError"]

DEFAULT_PORT = 10430
DEFAULT_RATE = 10_000_000
APP_PATH_ENV = "SALEAE_LOGIC2_PATH"
_PORTS = {}  # port -> weakref of the session that owns it


class SaleaeDriverError(RuntimeError):
    """Bad arguments, wrong call order, device or Logic 2 failure.

    Every error is written to the Robot log with ``logger.error`` when it
    is created, like the other ASTRA interfaces do before they raise.
    """

    def __init__(self, message=""):
        super().__init__(message)
        logger.error(str(message))


class SaleaeNotInstalledError(SaleaeDriverError):
    """``logic2-automation`` or the Logic 2 app is missing."""


class SaleaeTimeoutError(SaleaeDriverError):
    """A capture did not finish within the timeout."""


def _channels(values, label):
    """Return ``values`` as a list of unique non-negative ints."""
    if values is None:
        return []
    if isinstance(values, (str, bytes)) or not hasattr(values, "__iter__"):
        raise SaleaeDriverError(f"{label} must be a list of channels")
    result = []
    for value in values:
        try:
            number = int(value)
            bad = isinstance(value, bool) or number < 0
        except (TypeError, ValueError):
            bad = True
        if bad or number in result:
            raise SaleaeDriverError(f"Invalid or duplicate channel in {label}")
        result.append(number)
    return result


def _positive(value, label):
    """Return ``value`` as a float greater than zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise SaleaeDriverError(f"{label} must be a number") from None
    if number <= 0:
        raise SaleaeDriverError(f"{label} must be greater than 0")
    return number


def _dir(directory):
    """Create ``directory`` if needed and return it."""
    if os.path.exists(directory) and not os.path.isdir(directory):
        raise NotADirectoryError(f"Not a directory: {directory}")
    os.makedirs(directory, exist_ok=True)
    return directory


def _quiet(func):
    """Call ``func``; log a driver error instead of raising it."""
    try:
        func()
    except SaleaeDriverError as exc:
        logger.warn(f"Saleae cleanup: {exc}")


def _short(value, limit=200):
    """Return ``repr(value)`` cut to ``limit`` characters."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit - 3] + "..."


def _logged(func):
    """Log each call with the parameter values it received.

    Writes one ``logger.info`` line per call, for example
    ``set_port(port=10431)``, defaults included. The return value goes to
    the debug log. A failure that is not a driver error is logged with
    ``logger.error`` before it propagates.
    """
    spec = inspect.signature(func)

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        """Log the call, run ``func`` and log what happens."""
        try:
            bound = spec.bind(self, *args, **kwargs)
        except TypeError:
            return func(self, *args, **kwargs)  # Python raises the TypeError
        bound.apply_defaults()
        shown = ", ".join(f"{key}={_short(value)}"
                          for key, value in bound.arguments.items()
                          if key != "self")
        logger.info(f"{func.__name__}({shown})")
        try:
            result = func(self, *args, **kwargs)
        except SaleaeDriverError:
            raise  # already logged when it was created
        except Exception as exc:
            logger.error(f"{func.__name__} failed: {exc!r}")
            raise
        self._dbg(f"{func.__name__} returned {_short(result)}")
        return result

    return wrapper


@library(scope="GLOBAL", listener="SELF")
class SaleaeInAstra(ListenerV3):
    """Robot library and Python API for a Saleae logic analyzer.

    The constructor takes no arguments. Configure with the ``SET SALEAE
    ...`` keywords in the setup, close with ``STOP SALEAE BACKEND`` in the
    teardown. Import once per device (``AS <alias>``) for several devices.

    Usage:
        Library  astra.external_devices.saleae.saleae_drv.SaleaeInAstra
        ...  AS  SALEAE
            -- every keyword is then called as SALEAE.<KEYWORD NAME>
        SALEAE.CONFIGURE SALEAE  |  SALEAE_SERIAL_001  |  /opt/Logic/Logic
        SALEAE.LAUNCH SALEAE BACKEND
        SALEAE.RUN TIMED I2C CAPTURE  |  0  |  1  |  /tmp/captures
        SALEAE.STOP SALEAE BACKEND
            -- the shortest full sequence; see the module notes for more
    """

    ROBOT_AUTO_KEYWORDS = False

    def __init__(self):
        self._sal = None  # backend module: imported on first use or injected
        self._serial = self._app_path = None
        self._port = DEFAULT_PORT
        self._mgr = self._cap = self._dev_cfg = self._cap_cfg = None
        self._mode = None
        self._debug = False
        self._digital, self._analog, self._analyzers = [], [], {}

    # -- internals ----------------------------------------------------------

    def _api(self):
        """Return ``saleae.automation`` (or the injected test backend)."""
        if self._sal is None:
            try:
                from saleae import automation
            except ImportError as exc:
                raise SaleaeNotInstalledError(
                    "Python package 'logic2-automation' is not installed. "
                    "Install it with: pip install astra[saleae]") from exc
            self._sal = automation
        return self._sal

    def _call(self, func, *args, **kwargs):
        """Call ``func``; turn Saleae errors into driver errors."""
        self._dbg(f"backend {getattr(func, '__name__', func)} "
                  f"args={_short(args)} kwargs={_short(kwargs)}")
        try:
            return func(*args, **kwargs)
        except self._api().SaleaeError as exc:
            raise SaleaeDriverError(f"Saleae error: {exc}") from exc

    def _dbg(self, message):
        """Write a debug line: at INFO level if debug is on, else DEBUG."""
        if self._debug:
            logger.info(f"DEBUG: {message}")
        else:
            logger.debug(message)

    def _idle(self, what):
        """Raise if Logic 2 is running (settings are then locked)."""
        if self._mgr is not None:
            raise SaleaeDriverError(
                f"Logic 2 is running; call close_backend to change {what}")

    def _need_cap(self):
        """Return the open capture or raise."""
        if self._cap is None:
            raise SaleaeDriverError(
                "No open capture. Call start_capture or load_capture first")
        return self._cap

    @_logged
    def set_backend(self, backend):
        """Inject a fake ``saleae.automation``; a test hook, not a keyword.

        Usage:
            library.set_backend(fake_automation)
                -- used by the simulation tests; Robot suites never call it
        """
        self._idle("the backend module")
        self._sal = backend

    # -- settings: set and get ----------------------------------------------

    @keyword("SET SALEAE DEVICE SERIAL")
    @_logged
    def set_device_serial(self, dev_serial):
        """Set the serial number of the Saleae device to use.

        Raises:
            SaleaeDriverError: empty serial, or Logic 2 is running

        Usage:
            SALEAE.SET SALEAE DEVICE SERIAL  |  SALEAE_SERIAL_001
                -- the device is looked up by this serial at launch
        """
        if dev_serial is None or not str(dev_serial).strip():
            raise SaleaeDriverError("Device serial number is required")
        self._idle("the device serial")
        self._serial = str(dev_serial).strip()
        logger.info(f"Saleae device serial set to {self._serial}")

    @keyword("GET SALEAE DEVICE SERIAL")
    @_logged
    def get_device_serial(self):
        """Return the device serial, or None if it was never set.

        Usage:
            ${serial}=  SALEAE.GET SALEAE DEVICE SERIAL
                -- reads back the serial that was set
        """
        return self._serial

    @keyword("SET SALEAE APP PATH")
    @_logged
    def set_app_path(self, app_path=None):
        """Set the Logic 2 executable; empty uses env SALEAE_LOGIC2_PATH.

        Raises:
            SaleaeDriverError: Logic 2 is running

        Usage:
            SALEAE.SET SALEAE APP PATH  |  /opt/Logic/Logic
                -- Logic 2 is started from this path
            SALEAE.SET SALEAE APP PATH  |  ${EMPTY}
                -- falls back to the SALEAE_LOGIC2_PATH variable
        """
        self._idle("the Logic 2 path")
        self._app_path = str(app_path) if app_path else None
        logger.info(f"Saleae Logic 2 path set to {self._app_path}")

    @keyword("GET SALEAE APP PATH")
    @_logged
    def get_app_path(self):
        """Return the Logic 2 path, or None (env variable is then used).

        Usage:
            ${path}=  SALEAE.GET SALEAE APP PATH
                -- reads back the path; empty means the env variable is used
        """
        return self._app_path

    @keyword("SET SALEAE PORT")
    @_logged
    def set_port(self, port: int = DEFAULT_PORT):
        """Set the Logic 2 automation port (1-65535); one per device.

        Raises:
            SaleaeDriverError: invalid port, or Logic 2 is running

        Usage:
            SALEAE.SET SALEAE PORT  |  10431
                -- a second device on its own port
        """
        try:
            value = int(port)
        except (TypeError, ValueError):
            raise SaleaeDriverError(f"Invalid port {port!r}") from None
        if not 1 <= value <= 65535:
            raise SaleaeDriverError(f"Port {value} is out of range")
        self._idle("the port")
        self._port = value
        logger.info(f"Saleae automation port set to {value}")

    @keyword("GET SALEAE PORT")
    @_logged
    def get_port(self):
        """Return the automation port (10430 unless changed).

        Usage:
            ${port}=  SALEAE.GET SALEAE PORT
                -- reads back the port in use, 10430 unless changed
        """
        return self._port

    @keyword("CONFIGURE SALEAE")
    @_logged
    def configure(self, dev_serial, app_path=None, port: int = DEFAULT_PORT):
        """Set serial, path and port in one call.

        Shortcut for the three setters; nothing changes if a value is bad.

        Raises:
            SaleaeDriverError: bad serial or port, or Logic 2 is running

        Usage:
            SALEAE.CONFIGURE SALEAE  |  SALEAE_SERIAL_001  |  /opt/Logic/Logic
                -- serial and path; the port stays 10430
            SALEAE.CONFIGURE SALEAE  |  SALEAE_SERIAL_002  |  port=10431
                -- second device; the path comes from SALEAE_LOGIC2_PATH
        """
        old = (self._serial, self._app_path, self._port)
        try:
            self.set_device_serial(dev_serial)
            self.set_port(port)
            self.set_app_path(app_path)
        except SaleaeDriverError:
            self._serial, self._app_path, self._port = old
            raise

    @keyword("SET SALEAE DEBUG")
    @_logged
    def set_debug(self, enabled: bool = True):
        """Show debug detail (backend calls, return values) in the log.

        Every call already logs its parameter values at INFO level. With
        debug on, the extra detail is also written at INFO level so it
        shows in the normal log. With debug off it goes to the DEBUG
        level, visible with ``robot --loglevel DEBUG``.

        Usage:
            SALEAE.SET SALEAE DEBUG  |  True
                -- backend calls and return values appear in the log
            SALEAE.SET SALEAE DEBUG  |  False
                -- that detail goes to the DEBUG level only
        """
        self._debug = bool(enabled)

    # -- Logic 2 lifecycle --------------------------------------------------

    def _check_install(self):
        """Return the Logic 2 path, or raise if anything is missing."""
        if self._serial is None:
            raise SaleaeDriverError("Set the device serial first")
        self._api()
        path = self._app_path or os.environ.get(APP_PATH_ENV)
        if not path:
            raise SaleaeNotInstalledError(
                "Logic 2 path not set. Install Logic 2 from "
                "https://www.saleae.com/downloads/ and set its path with "
                f"SET SALEAE APP PATH or {APP_PATH_ENV}.")
        if os.path.isdir(path):
            raise SaleaeNotInstalledError(
                f"Logic 2 path is a directory, not the executable: {path}")
        if not os.path.isfile(path):
            raise SaleaeNotInstalledError(f"Logic 2 not found at: {path}")
        if not os.access(path, os.X_OK):
            raise SaleaeNotInstalledError(f"Logic 2 not executable: {path}")
        return path

    @keyword("LAUNCH SALEAE BACKEND")
    @_logged
    def launch_backend(self):
        """Check the install, start Logic 2 once and find the device.

        Does nothing if it is already running.

        Raises:
            SaleaeNotInstalledError: the install check failed
            SaleaeDriverError: port in use, Logic 2 unreachable, device
                not visible

        Usage:
            SALEAE.LAUNCH SALEAE BACKEND
                -- the serial must be set first; calling it twice is safe
        """
        if self._mgr is not None:
            return
        path = self._check_install()
        ref = _PORTS.get(self._port)
        if ref is not None and ref() not in (None, self):
            raise SaleaeDriverError(
                f"Port {self._port} is used by another Saleae session. "
                "Use one port per device")
        _PORTS[self._port] = weakref.ref(self)
        mgr, api = None, self._api()
        try:
            mgr = api.Manager.launch(application_path=path, port=self._port)
            seen = [str(d.device_id) for d in
                    mgr.get_devices(include_simulation_devices=True)]
            self._dbg(f"Visible devices: {seen}")
            if self._serial not in seen:
                raise SaleaeDriverError(
                    f"Device '{self._serial}' not found. "
                    f"Visible devices: {seen or 'none'}")
        except Exception as exc:
            del _PORTS[self._port]
            if mgr is not None:
                try:
                    mgr.close()
                except Exception as close_exc:
                    logger.warn(f"Closing Logic 2 failed: {close_exc}")
            if isinstance(exc, SaleaeDriverError):
                raise
            raise SaleaeDriverError(
                f"Cannot reach Logic 2 on port {self._port}: {exc}") from exc
        self._mgr = mgr
        logger.info(f"Logic 2 ready on port {self._port}", also_console=True)

    @keyword("STOP SALEAE BACKEND")
    @_logged
    def close_backend(self):
        """Close the open capture, then Logic 2. Safe to repeat.

        Raises:
            SaleaeDriverError: a close failed (Logic 2 is still closed)

        Usage:
            SALEAE.STOP SALEAE BACKEND
                -- closes the capture and Logic 2
            [Teardown]  SALEAE.STOP SALEAE BACKEND
                -- use as the teardown so Logic 2 always closes
        """
        failure = None
        try:
            self.close_capture()
        except SaleaeDriverError as exc:
            failure = exc
        mgr, self._mgr = self._mgr, None
        if mgr is not None:
            logger.info(f"Closing Logic 2 on port {self._port}")
        ref = _PORTS.get(self._port)
        if ref is not None and ref() in (self, None):
            del _PORTS[self._port]
        if mgr is not None:
            try:
                mgr.close()
            except Exception as exc:
                raise SaleaeDriverError(f"Closing Logic 2 failed: {exc}") \
                    from exc
        if failure is not None:
            raise failure

    @_logged
    def end_suite(self, data, result):
        """Close at the end of the top-level suite (Robot calls this).

        Usage:
            SALEAE.STOP SALEAE BACKEND
                -- still the way to close; this hook is a safety net
        """
        if getattr(data, "parent", None) is None:
            _quiet(self.close_backend)

    @_logged
    def close(self):
        """Close when the library is released (Robot calls this).

        Usage:
            SALEAE.STOP SALEAE BACKEND
                -- the explicit keyword with the same effect
        """
        _quiet(self.close_backend)

    @keyword("LIST SALEAE DEVICES")
    @_logged
    def list_devices(self, include_simulation: bool = False):
        """Return the visible devices as a list of dicts.

        Returns:
            list[dict]: device_id, device_type, is_simulation

        Raises:
            SaleaeDriverError: Logic 2 is not running

        Usage:
            ${devices}=  SALEAE.LIST SALEAE DEVICES
            ${all}=  SALEAE.LIST SALEAE DEVICES  |  include_simulation=True
                -- also lists Logic 2 simulation devices
        """
        if self._mgr is None:
            raise SaleaeDriverError("Logic 2 is not running")
        return [{"device_id": str(d.device_id),
                 "device_type": str(d.device_type),
                 "is_simulation": bool(d.is_simulation)}
                for d in self._call(
                    self._mgr.get_devices,
                    include_simulation_devices=include_simulation)]

    @keyword("GET SALEAE APP INFO")
    @_logged
    def get_app_info(self):
        """Return the Logic 2 application and API versions.

        Returns:
            dict: application_version, api_version

        Raises:
            SaleaeDriverError: Logic 2 is not running

        Usage:
            ${info}=  SALEAE.GET SALEAE APP INFO
            Log  ${info}[application_version]
                -- logs the Logic 2 version
        """
        if self._mgr is None:
            raise SaleaeDriverError("Logic 2 is not running")
        info = self._call(self._mgr.get_app_info)
        return {"application_version": str(info.app_version),
                "api_version": str(info.api_version)}

    # -- configuration ------------------------------------------------------

    @keyword("DEVICE CONFIG")
    @_logged
    def set_device_config(self, channels: list[int] | None = None,
                          sample_rate: int = DEFAULT_RATE,
                          analog_channels: list[int] | None = None,
                          analog_sample_rate: int | None = None,
                          threshold_volts: float | None = None,
                          glitch_filters: list | None = None):
        """Choose channels, sample rates (Hz) and the digital threshold.

        Args:
            glitch_filters: (channel, min_pulse_seconds) pairs

        Raises:
            SaleaeDriverError: no channel, bad or duplicate channel,
                missing analog sample rate

        Usage:
            SALEAE.DEVICE CONFIG  |  channels=${{[0, 1]}}
            ...  |  sample_rate=10000000
                -- digital channels 0 and 1 at 10 MHz
            SALEAE.DEVICE CONFIG  |  channels=${{[0]}}
            ...  |  analog_channels=${{[1]}}
            ...  |  analog_sample_rate=1000000  |  threshold_volts=3.3
                -- one digital and one analog channel, 3.3 V threshold
        """
        digital = _channels(channels, "channels")
        analog = _channels(analog_channels, "analog_channels")
        if not digital and not analog:
            raise SaleaeDriverError("Enable at least one channel")
        options = {"enabled_digital_channels": digital,
                   "enabled_analog_channels": analog,
                   "glitch_filters": [self._glitch(g)
                                      for g in glitch_filters or []]}
        if digital:
            options["digital_sample_rate"] = int(
                _positive(sample_rate, "sample_rate"))
            if threshold_volts is not None:
                options["digital_threshold_volts"] = float(threshold_volts)
        if analog:
            options["analog_sample_rate"] = int(
                _positive(analog_sample_rate, "analog_sample_rate"))
        self._dev_cfg = self._api().LogicDeviceConfiguration(**options)
        self._digital, self._analog = digital, analog
        logger.info(f"Device configured: digital {digital}, analog {analog}")

    def _glitch(self, item):
        """Return a glitch filter entry from ``(channel, seconds)``."""
        if hasattr(item, "channel_index"):
            return item
        try:
            channel, width = item
        except (TypeError, ValueError):
            raise SaleaeDriverError(
                "glitch_filters items must be (channel, seconds)") from None
        return self._api().GlitchFilterEntry(
            channel_index=_channels([channel], "glitch filter")[0],
            pulse_width_seconds=_positive(width, "glitch filter width"))

    def _linked(self, items):
        """Return linked channel entries from ``(channel, HIGH|LOW)``."""
        states = self._api().DigitalTriggerLinkedChannelState.__members__
        entries = []
        for item in items or []:
            if hasattr(item, "channel_index"):
                entries.append(item)
                continue
            try:
                channel, state = item
                state = str(state).strip().upper()
            except (TypeError, ValueError):
                raise SaleaeDriverError(
                    "linked_channels items must be (channel, HIGH|LOW)"
                ) from None
            if state not in states:
                raise SaleaeDriverError(f"Invalid linked state '{state}'")
            entries.append(self._api().DigitalTriggerLinkedChannel(
                channel_index=_channels([channel], "linked channel")[0],
                state=states[state]))
        return entries

    @keyword("CAPTURE CONFIG")
    @_logged
    def set_capture_config(self, mode, duration: float = 5.0,
                           trigger_channel: int = 0, edge: str | None = None,
                           after_trigger_seconds: float | None = None,
                           min_pulse_width: float | None = None,
                           max_pulse_width: float | None = None,
                           linked_channels: list | None = None,
                           trim_seconds: float | None = None):
        """Choose how the capture ends: Manual, Timed or Digital trigger.

        Args:
            mode: Manual, Timed or Digital (any case)
            edge: RISING, FALLING, PULSE_HIGH or PULSE_LOW (Digital)
            linked_channels: (channel, HIGH|LOW) pairs that must hold

        Raises:
            SaleaeDriverError: unknown mode, missing or bad edge/channel

        Usage:
            SALEAE.CAPTURE CONFIG  |  Timed  |  duration=5.0
                -- capture for 5 seconds, then stop by itself
            SALEAE.CAPTURE CONFIG  |  Digital  |  trigger_channel=0
            ...  |  edge=RISING
            ...  |  after_trigger_seconds=2
                -- start on a rising edge of channel 0, keep 2 s after it
            SALEAE.CAPTURE CONFIG  |  Manual
                -- no end; stop it with STOP SALEAE CAPTURE
        """
        api, kind = self._api(), str(mode).strip().lower()
        if kind == "manual":
            capture_mode = api.ManualCaptureMode()
        elif kind == "timed":
            capture_mode = api.TimedCaptureMode(
                duration_seconds=_positive(duration, "duration"),
                trim_data_seconds=trim_seconds)
        elif kind == "digital":
            name = str(edge or "").strip().upper()
            if name == "FALING":
                logger.warn("Edge 'FALING' is deprecated, use 'FALLING'")
                name = "FALLING"
            kinds = api.DigitalTriggerType.__members__
            if name not in kinds:
                raise SaleaeDriverError(
                    f"Digital mode needs edge: {', '.join(kinds)}")
            capture_mode = api.DigitalTriggerCaptureMode(
                trigger_type=kinds[name],
                trigger_channel_index=_channels(
                    [trigger_channel], "trigger_channel")[0],
                min_pulse_width_seconds=min_pulse_width,
                max_pulse_width_seconds=max_pulse_width,
                linked_channels=self._linked(linked_channels),
                trim_data_seconds=trim_seconds,
                after_trigger_seconds=after_trigger_seconds)
        else:
            raise SaleaeDriverError(
                f"Unknown capture mode '{mode}'. Use Manual, Timed, Digital")
        self._cap_cfg = api.CaptureConfiguration(capture_mode=capture_mode)
        self._mode = kind
        logger.info(f"Capture mode set to {kind}")

    # -- capture control ----------------------------------------------------

    @keyword("START SALEAE CAPTURE")
    @_logged
    def start_capture(self, wait: bool = False, timeout: float | None = None):
        """Start the capture; returns at once unless ``wait`` is true.

        Raises:
            SaleaeDriverError: Logic 2 not running, not configured, a
                capture is open, device missing, or wait with Manual mode
            SaleaeTimeoutError: not finished within timeout

        Usage:
            SALEAE.START SALEAE CAPTURE
            Reboot The Board
            SALEAE.WAIT SALEAE CAPTURE  |  timeout=30
                -- non-blocking: the DUT can be reset while capturing
            SALEAE.START SALEAE CAPTURE  |  wait=True  |  timeout=30
                -- blocking: starts and waits, fails after 30 seconds
        """
        if self._mgr is None:
            raise SaleaeDriverError("Logic 2 is not running. Launch it first")
        if self._dev_cfg is None or self._cap_cfg is None:
            raise SaleaeDriverError(
                "Set DEVICE CONFIG and CAPTURE CONFIG before starting")
        if self._cap is not None:
            raise SaleaeDriverError("A capture is already open. Close it")
        if wait and self._mode == "manual":
            raise SaleaeDriverError(
                "wait=True never ends with a Manual capture; use STOP")
        api = self._api()
        try:
            self._cap = self._mgr.start_capture(
                device_id=self._serial, device_configuration=self._dev_cfg,
                capture_configuration=self._cap_cfg)
        except api.MissingDeviceError as exc:
            raise SaleaeDriverError(
                f"Device {self._serial} is not connected") from exc
        except api.SaleaeError as exc:
            raise SaleaeDriverError(f"Capture failed to start: {exc}") from exc
        self._analyzers = {}
        logger.info(f"Capture started on {self._serial}")
        if wait:
            self.wait_capture(timeout)

    @keyword("WAIT SALEAE CAPTURE")
    @_logged
    def wait_capture(self, timeout: float | None = None):
        """Wait for a Timed or Digital capture to end.

        On timeout the capture is stopped and closed.

        Raises:
            SaleaeDriverError: no open capture
            SaleaeTimeoutError: not finished within timeout

        Usage:
            SALEAE.WAIT SALEAE CAPTURE
                -- waits as long as the capture needs
            SALEAE.WAIT SALEAE CAPTURE  |  timeout=30
                -- fails after 30 seconds and closes the capture
        """
        cap = self._need_cap()
        logger.info("Waiting for the capture to finish")
        if timeout is None:
            self._call(cap.wait)
            return
        limit, errors = _positive(timeout, "timeout"), []

        def target():
            try:
                cap.wait()
            except Exception as exc:  # Re-raised below, in the caller.
                errors.append(exc)

        worker = threading.Thread(target=target, daemon=True)
        worker.start()
        worker.join(limit)
        if worker.is_alive():
            try:
                cap.stop()
            except Exception as exc:
                logger.warn(f"Stopping the timed-out capture failed: {exc}")
            _quiet(self.close_capture)
            raise SaleaeTimeoutError(f"Capture not finished in {limit} s")
        if errors:
            if isinstance(errors[0], self._api().SaleaeError):
                raise SaleaeDriverError(f"Saleae error: {errors[0]}") \
                    from errors[0]
            raise errors[0]

    @keyword("STOP SALEAE CAPTURE")
    @_logged
    def stop_capture(self):
        """Stop the running capture (needed for Manual captures).

        Raises:
            SaleaeDriverError: no open capture

        Usage:
            SALEAE.CAPTURE CONFIG  |  Manual
            SALEAE.START SALEAE CAPTURE
            Run The Board Test
            SALEAE.STOP SALEAE CAPTURE
                -- ends a Manual capture when the DUT activity is done
        """
        self._call(self._need_cap().stop)
        logger.info("Capture stopped")

    @keyword("CLOSE SALEAE CAPTURE")
    @_logged
    def close_capture(self):
        """Close the open capture and keep Logic 2 running. Safe to repeat.

        Raises:
            SaleaeDriverError: Logic 2 failed to close the capture

        Usage:
            SALEAE.CLOSE SALEAE CAPTURE
            SALEAE.START SALEAE CAPTURE
                -- a second capture in the same session
        """
        cap, self._cap, self._analyzers = self._cap, None, {}
        if cap is not None:
            self._call(cap.close)
            logger.info("Capture closed")

    @keyword("LOAD SALEAE CAPTURE")
    @_logged
    def load_capture(self, file_path):
        """Open a saved .sal file; no device is needed to analyse it.

        Raises:
            SaleaeDriverError: Logic 2 not running, capture open, bad file

        Usage:
            SALEAE.LOAD SALEAE CAPTURE  |  /tmp/captures/boot.sal
            SALEAE.ADD I2C ANALYZER  |  sda=0  |  scl=1
                -- decodes a saved capture
        """
        if self._mgr is None:
            raise SaleaeDriverError("Logic 2 is not running. Launch it first")
        if self._cap is not None:
            raise SaleaeDriverError("A capture is already open. Close it")
        if not os.path.isfile(file_path):
            raise SaleaeDriverError(f"Capture file not found: {file_path}")
        self._cap = self._call(self._mgr.load_capture,
                               os.path.abspath(file_path))
        self._analyzers, self._mode = {}, None
        logger.info(f"Loaded capture {file_path}")

    # -- exports ------------------------------------------------------------

    @keyword("SAVE SAL FILE")
    @_logged
    def save_sal(self, directory, file_name="capture.sal"):
        """Save the capture as a .sal file; return its path.

        Raises:
            SaleaeDriverError: name not ending in .sal, or no capture
            NotADirectoryError: directory is an existing file

        Usage:
            ${path}=  SALEAE.SAVE SAL FILE  |  /tmp/captures
                -- saves /tmp/captures/capture.sal
            SALEAE.SAVE SAL FILE  |  /tmp/captures  |  boot_run2.sal
                -- saves with a chosen name
        """
        if not str(file_name).endswith(".sal"):
            raise SaleaeDriverError("file_name must end with .sal")
        cap = self._need_cap()
        path = os.path.join(_dir(directory), file_name)
        self._call(cap.save_capture, filepath=path)
        logger.info(f"Saved capture to {path}")
        return path

    @keyword("EXPORT RAW SALEAE DATA IN CSV")
    @_logged
    def export_csv(self, directory, analog_channels: list[int] | None = None,
                   digital_channels: list[int] | None = None,
                   analog_downsample_ratio: int = 1,
                   iso8601_timestamp: bool = False):
        """Export raw channel data as CSV; default is all enabled channels.

        Raises:
            SaleaeDriverError: no open capture
            NotADirectoryError: directory is an existing file

        Usage:
            SALEAE.EXPORT RAW SALEAE DATA IN CSV  |  /tmp/captures
                -- every enabled channel
            SALEAE.EXPORT RAW SALEAE DATA IN CSV  |  /tmp/captures
            ...  |  digital_channels=${{[0]}}  |  iso8601_timestamp=True
                -- channel 0 only, ISO 8601 timestamps
        """
        self._call(self._need_cap().export_raw_data_csv,
                   directory=_dir(directory), analog_channels=analog_channels,
                   digital_channels=digital_channels,
                   analog_downsample_ratio=analog_downsample_ratio,
                   iso8601_timestamp=iso8601_timestamp)
        logger.info(f"Exported raw CSV data to {directory}")

    @keyword("EXPORT RAW SALEAE DATA IN BINARY")
    @_logged
    def export_binary(self, directory,
                      analog_channels: list[int] | None = None,
                      digital_channels: list[int] | None = None,
                      analog_downsample_ratio: int = 1):
        """Export raw channel data as binary; default is all enabled.

        Raises:
            SaleaeDriverError: no open capture
            NotADirectoryError: directory is an existing file

        Usage:
            SALEAE.EXPORT RAW SALEAE DATA IN BINARY  |  /tmp/captures
            SALEAE.EXPORT RAW SALEAE DATA IN BINARY  |  /tmp/captures
            ...  |  digital_channels=${{[0, 1]}}
                -- channels 0 and 1 only
        """
        self._call(self._need_cap().export_raw_data_binary,
                   directory=_dir(directory), analog_channels=analog_channels,
                   digital_channels=digital_channels,
                   analog_downsample_ratio=analog_downsample_ratio)
        logger.info(f"Exported raw binary data to {directory}")

    # -- analyzers ----------------------------------------------------------

    @keyword("ADD SALEAE ANALYZER")
    @_logged
    def add_analyzer(self, name, label, settings: dict):
        """Add any Logic 2 analyzer; settings use the Logic 2 names.

        Raises:
            SaleaeDriverError: no open capture, duplicate label

        Usage:
            SALEAE.ADD SALEAE ANALYZER  |  I2C  |  my_i2c
            ...  |  ${{{"SDA": 0, "SCL": 1}}}
                -- an I2C analyzer with a custom label
            SALEAE.ADD SALEAE ANALYZER  |  Async Serial  |  dbg
            ...  |  ${{{"Input Channel": 2, "Bit Rate (Bits/s)": 115200}}}
                -- any other analyzer
        """
        cap = self._need_cap()
        if label in self._analyzers:
            raise SaleaeDriverError(f"Analyzer label '{label}' already used")
        self._analyzers[label] = self._call(
            cap.add_analyzer, name, label=label, settings=dict(settings))
        logger.info(f"Added {name} analyzer '{label}'")

    @keyword("ADD SPI ANALYZER")
    @_logged
    def add_spi_analyzer(self, mosi: int, miso: int, clock: int, cs: int,
                         bits_per_transfer: int = 8, label="SPI Analyzer"):
        """Add an SPI analyzer (default label ``SPI Analyzer``).

        Usage:
            SALEAE.ADD SPI ANALYZER  |  0  |  1  |  2  |  3
                -- MOSI=0, MISO=1, clock=2, chip select=3, 8-bit words
            SALEAE.ADD SPI ANALYZER  |  0  |  1  |  2  |  3
            ...  |  bits_per_transfer=16
        """
        # Logic 2 names the 8-bit choice "8 Bits per Transfer (Standard)".
        bits = (f"{bits_per_transfer} Bits per Transfer (Standard)"
                if bits_per_transfer == 8
                else f"{bits_per_transfer} Bits per Transfer")
        self.add_analyzer("SPI", label, {
            "MOSI": mosi, "MISO": miso, "Clock": clock, "Enable": cs,
            "Bits per Transfer": bits})

    @keyword("ADD I2C ANALYZER")
    @_logged
    def add_i2c_analyzer(self, sda: int, scl: int, label="I2C Analyzer"):
        """Add an I2C analyzer (default label ``I2C Analyzer``).

        Usage:
            SALEAE.ADD I2C ANALYZER  |  sda=0  |  scl=1
            SALEAE.ADD I2C ANALYZER  |  4  |  5  |  label=sensor_bus
                -- a second bus with its own label
        """
        self.add_analyzer("I2C", label, {"SDA": sda, "SCL": scl})

    @keyword("ADD UART ANALYZER")
    @_logged
    def add_uart_analyzer(self, rx: int, bit_rate: int, label="Uart Analyzer"):
        """Add a UART (async serial) analyzer (default ``Uart Analyzer``).

        Usage:
            SALEAE.ADD UART ANALYZER  |  rx=0  |  bit_rate=115200
            SALEAE.ADD UART ANALYZER  |  2  |  9600  |  label=console
                -- another line at 9600 baud with its own label
        """
        self.add_analyzer("Async Serial", label, {
            "Input Channel": rx, "Bit Rate (Bits/s)": bit_rate})

    @keyword("REMOVE SALEAE ANALYZER")
    @_logged
    def remove_analyzer(self, label):
        """Remove an analyzer from the open capture.

        Raises:
            SaleaeDriverError: no such analyzer, or no open capture

        Usage:
            SALEAE.REMOVE SALEAE ANALYZER  |  I2C Analyzer
                -- removes an analyzer added with its default label
        """
        cap = self._need_cap()
        if label not in self._analyzers:
            raise SaleaeDriverError(f"No analyzer labelled '{label}'")
        self._call(cap.remove_analyzer, self._analyzers.pop(label))
        logger.info(f"Removed analyzer '{label}'")

    @keyword("EXPORT ANALYZER TABLE")
    @_logged
    def export_analyzer_table(self, directory, file_name, label,
                              radix="BINARY"):
        """Export an analyzer's decoded table as CSV; return its path.

        Args:
            radix: BINARY, DECIMAL, HEXADECIMAL or ASCII

        Raises:
            SaleaeDriverError: unknown analyzer or radix, or no capture

        Usage:
            SALEAE.EXPORT ANALYZER TABLE  |  /tmp/captures  |  i2c.csv
            ...  |  I2C Analyzer
                -- decoded I2C data as binary (the default radix)
            SALEAE.EXPORT ANALYZER TABLE  |  /tmp/captures  |  uart.csv
            ...  |  console
            ...  |  radix=ASCII
                -- decoded UART data as text
        """
        cap = self._need_cap()
        if label not in self._analyzers:
            raise SaleaeDriverError(f"No analyzer labelled '{label}'")
        radixes = self._api().RadixType.__members__
        name = str(radix).strip().upper()
        if name not in radixes:
            raise SaleaeDriverError(
                f"Invalid radix '{radix}'. Use {', '.join(radixes)}")
        path = os.path.join(_dir(directory), file_name)
        table = self._api().DataTableExportConfiguration(
            analyzer=self._analyzers[label], radix=radixes[name])
        self._call(cap.export_data_table, path, analyzers=[table])
        logger.info(f"Exported analyzer table '{label}' to {path}")
        return path

    @keyword("READ ANALYZER TABLE")
    @_logged
    def read_analyzer_table(self, file_path):
        """Read an exported analyzer CSV as a list of row dicts.

        Raises:
            SaleaeDriverError: file not found

        Usage:
            ${rows}=  SALEAE.READ ANALYZER TABLE  |  /tmp/captures/i2c.csv
            Should Be Equal  |  ${rows}[0][data]  |  0x50
                -- asserts on the first decoded value
        """
        if not os.path.isfile(file_path):
            raise SaleaeDriverError(f"Table file not found: {file_path}")
        with open(file_path, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        logger.info(f"Read {len(rows)} rows from {file_path}")
        return rows

    # -- one-shot captures (blocking) ---------------------------------------

    def _one_shot(self, directory, sal_name, decode=None, timeout=None):
        """Launch if needed, capture, decode, export, save and clean up.

        ``decode`` is ``(label, table_name, add_analyzer_callable)``.
        """
        started = self._mgr is None
        logger.info(f"One-shot capture, saving to {directory}")
        try:
            self.launch_backend()
            self.start_capture(wait=True, timeout=timeout)
            if decode:
                label, table, add = decode
                add()
                self.export_analyzer_table(directory, table, label)
            digital, analog = self._digital or None, self._analog or None
            self.export_binary(directory, analog, digital)
            self.export_csv(directory, analog, digital)
            return self.save_sal(directory, sal_name)
        finally:
            _quiet(self.close_capture)
            if started:
                _quiet(self.close_backend)

    @keyword("RUN TIMED CAPTURE")
    @_logged
    def run_timed_capture(self, channels: list[int], duration: float,
                          path_to_save, sample_rate: int = DEFAULT_RATE,
                          timeout: float | None = None):
        """Timed capture, export and save in one blocking call.

        Replaces the stored configuration; returns the .sal path.

        Usage:
            SALEAE.RUN TIMED CAPTURE  |  ${{[0, 1]}}  |  5  |  /tmp/captures
                -- channels 0 and 1 for 5 s; saves .sal, CSV and binary
            SALEAE.RUN TIMED CAPTURE  |  ${{[0]}}  |  2  |  /tmp/captures
            ...  |  sample_rate=1000000
        """
        self.set_device_config(channels, sample_rate)
        self.set_capture_config("timed", duration=duration)
        return self._one_shot(path_to_save, "capture.sal", timeout=timeout)

    @keyword("RUN DIGITAL CAPTURE")
    @_logged
    def run_digital_capture(self, channels: list[int], trigger_channel: int,
                            edge: str, path_to_save,
                            after_trigger_seconds: float = 0,
                            sample_rate: int = DEFAULT_RATE,
                            timeout: float | None = None):
        """Trigger-based capture, export and save in one blocking call.

        Set a timeout: a trigger may never fire. Returns the .sal path.

        Usage:
            SALEAE.RUN DIGITAL CAPTURE  |  ${{[0, 1]}}  |  0  |  RISING
            ...  |  /tmp/captures  |  after_trigger_seconds=2  |  timeout=60
                -- rising edge on channel 0, 2 s after it, give up at 60 s
        """
        self.set_device_config(channels, sample_rate)
        self.set_capture_config(
            "digital", trigger_channel=trigger_channel, edge=edge,
            after_trigger_seconds=after_trigger_seconds)
        return self._one_shot(
            path_to_save, "capture_digital.sal", timeout=timeout)

    @keyword("RUN TIMED SPI CAPTURE")
    @_logged
    def run_timed_spi_capture(self, mosi: int, miso: int, clock: int, cs: int,
                              bits_per_transfer: int, path_to_save,
                              duration: float = 5.0,
                              sample_rate: int = DEFAULT_RATE,
                              timeout: float | None = None):
        """Timed SPI capture with a decoded table, one blocking call.

        Writes spi_data_table.csv; returns the .sal path.

        Usage:
            SALEAE.RUN TIMED SPI CAPTURE  |  0  |  1  |  2  |  3  |  16
            ...  |  /tmp/captures
                -- MOSI=0, MISO=1, clock=2, chip select=3, 16-bit words
        """
        self.set_device_config([mosi, miso, clock, cs], sample_rate)
        self.set_capture_config("timed", duration=duration)
        return self._one_shot(
            path_to_save, "capture_spi.sal",
            ("SPI Analyzer", "spi_data_table.csv",
             lambda: self.add_spi_analyzer(
                 mosi, miso, clock, cs, bits_per_transfer)), timeout)

    @keyword("RUN TIMED I2C CAPTURE")
    @_logged
    def run_timed_i2c_capture(self, sda: int, scl: int, path_to_save,
                              duration: float = 5.0,
                              sample_rate: int = DEFAULT_RATE,
                              timeout: float | None = None):
        """Timed I2C capture with a decoded table, one blocking call.

        Writes i2c_data_table.csv; returns the .sal path.

        Usage:
            SALEAE.RUN TIMED I2C CAPTURE  |  0  |  1  |  /tmp/captures
                -- SDA=0, SCL=1 for the default 5 seconds
            SALEAE.RUN TIMED I2C CAPTURE  |  sda=2  |  scl=3
            ...  |  path_to_save=/tmp/i2c  |  duration=20
        """
        self.set_device_config([sda, scl], sample_rate)
        self.set_capture_config("timed", duration=duration)
        return self._one_shot(
            path_to_save, "capture_i2c.sal",
            ("I2C Analyzer", "i2c_data_table.csv",
             lambda: self.add_i2c_analyzer(sda, scl)), timeout)

    @keyword("RUN TIMED UART CAPTURE")
    @_logged
    def run_timed_uart_capture(self, rx: int, bit_rate: int, path_to_save,
                               duration: float = 5.0,
                               sample_rate: int = DEFAULT_RATE,
                               timeout: float | None = None):
        """Timed UART capture with a decoded table, one blocking call.

        Writes serial_data_table.csv; returns the .sal path.

        Usage:
            SALEAE.RUN TIMED UART CAPTURE  |  0  |  115200  |  /tmp/captures
                -- receive line 0 at 115200 baud for 5 seconds
        """
        self.set_device_config([rx], sample_rate)
        self.set_capture_config("timed", duration=duration)
        return self._one_shot(
            path_to_save, "capture_serial.sal",
            ("Uart Analyzer", "serial_data_table.csv",
             lambda: self.add_uart_analyzer(rx, bit_rate)), timeout)


if __name__ == "__main__":
    import contextlib
    import enum
    import sys
    import tempfile
    import traceback
    import unittest

    # -----------------------------------------------------------------------
    # Simulated backend (test support)
    # -----------------------------------------------------------------------

    class _FakeError(Exception):
        """Fake ``SaleaeError``."""


    class _FakeMissingError(_FakeError):
        """Fake ``MissingDeviceError``."""


    class _Cfg:
        """Keyword-argument container used for every fake config class."""

        def __init__(self, *args, **kwargs):
            self.args = args
            self.__dict__.update(kwargs)


    class _Trigger(enum.Enum):
        """Fake ``DigitalTriggerType``."""

        RISING, FALLING, PULSE_HIGH, PULSE_LOW = 1, 2, 3, 4


    class _Level(enum.Enum):
        """Fake ``DigitalTriggerLinkedChannelState``."""

        LOW, HIGH = 1, 2


    class _Radix(enum.Enum):
        """Fake ``RadixType``."""

        BINARY, DECIMAL, HEXADECIMAL, ASCII = 1, 2, 3, 4


    class _Cap:
        """Fake capture; exports write small marker files."""

        def __init__(self, fake):
            self.fake, self.done = fake, threading.Event()

        def _out(self, path, text="sim"):
            if self.fake.fail_export:
                raise _FakeError("simulated export failure")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)

        def wait(self):
            """Block until the simulated capture ends."""
            self.fake.calls.append("wait")
            if self.fake.wait_forever:
                self.done.wait(30)

        def stop(self):
            """Stop the simulated capture."""
            self.fake.calls.append("stop")
            self.done.set()

        def close(self):
            """Close the simulated capture."""
            self.fake.calls.append("capture.close")
            self.done.set()

        def save_capture(self, filepath):
            """Write a marker .sal file."""
            self._out(filepath)

        def export_raw_data_csv(self, directory, **_options):
            """Write a marker CSV file."""
            self._out(os.path.join(directory, "digital.csv"))

        def export_raw_data_binary(self, directory, **_options):
            """Write a marker binary file."""
            self._out(os.path.join(directory, "digital_0.bin"))

        def add_analyzer(self, name, label=None, settings=None):
            """Return a simulated analyzer handle.

            SPI settings are checked against the names and values the real
            Logic 2 2.4.29 accepts, so a wrong spelling fails here too.
            """
            if name == "SPI":
                names = {"MOSI", "MISO", "Clock", "Enable", "Bits per Transfer"}
                bad = set(settings) - names
                if bad:
                    raise _FakeError(f"Invalid setting name: {sorted(bad)[0]}")
                bits = settings.get("Bits per Transfer", "")
                number = bits.split(" ")[0]
                standard = "8 Bits per Transfer (Standard)"
                if (not number.isdigit() or not 1 <= int(number) <= 64
                        or (number == "8") != (bits == standard)
                        or (number != "8"
                            and bits != f"{number} Bits per Transfer")):
                    raise _FakeError(
                        f'Invalid value type for analyzer setting '
                        f'"Bits per Transfer", received "{bits}"')
            return _Cfg(name=name, label=label)

        def remove_analyzer(self, analyzer):
            """Record the removal."""
            self.fake.calls.append("remove:" + analyzer.label)

        def export_data_table(self, filepath, analyzers=None, **_options):
            """Write a small decoded table."""
            rows = "".join(f"{a.analyzer.name},0.0,0x50\n" for a in analyzers)
            self._out(filepath, "name,start_time,data\n" + rows)


    class _Mgr:
        """Fake ``Manager`` instance."""

        def __init__(self, fake):
            self.fake = fake

        def get_devices(self, include_simulation_devices=False):
            """Return the simulated devices."""
            return [_Cfg(device_id=s, device_type="LOGIC", is_simulation=sim)
                    for s, sim in self.fake.devices
                    if include_simulation_devices or not sim]

        def get_app_info(self):
            """Return simulated version information."""
            return _Cfg(app_version="2.4.99-sim", api_version="1.0.0-sim")

        def start_capture(self, device_id=None, device_configuration=None,
                          capture_configuration=None):
            """Start a simulated capture."""
            if self.fake.missing_device:
                raise _FakeMissingError(device_id)
            self.fake.calls.append(f"start:{device_id}")
            return _Cap(self.fake)

        def load_capture(self, filepath):
            """Open a simulated saved capture."""
            self.fake.calls.append("load")
            return _Cap(self.fake)

        def close(self):
            """Close the simulated capture."""
            self.fake.calls.append("manager.close")


    class _Fake:
        """Stand-in for the ``saleae.automation`` module."""

        SaleaeError, MissingDeviceError = _FakeError, _FakeMissingError
        LogicDeviceConfiguration = CaptureConfiguration = _Cfg
        ManualCaptureMode = TimedCaptureMode = DigitalTriggerCaptureMode = _Cfg
        DigitalTriggerLinkedChannel = GlitchFilterEntry = _Cfg
        DataTableExportConfiguration = _Cfg
        DigitalTriggerType, DigitalTriggerLinkedChannelState = _Trigger, _Level
        RadixType = _Radix

        def __init__(self, serials=("SIM001",)):
            self.calls = []
            self.devices = [(serial, False) for serial in serials]
            self.missing_device = self.fail_launch = False
            self.fail_export = self.wait_forever = False
            self.Manager = self  # ``Manager.launch`` / ``Manager.connect``

        def launch(self, application_path=None, port=None, **_options):
            """Start simulated Logic 2."""
            if self.fail_launch:
                raise _FakeError("simulated launch failure")
            self.calls.append(f"launch:{port}")
            return _Mgr(self)

        def connect(self, port=None, **_options):
            """Attach to simulated Logic 2."""
            if self.fail_launch:
                raise _FakeError("simulated connect failure")
            self.calls.append(f"connect:{port}")
            return _Mgr(self)


    @contextlib.contextmanager
    def _env(serials=("SIM001",), port=DEFAULT_PORT, app=True, **fake_options):
        """Yield ``(library, fake, tmp_dir)``; the library is closed after."""
        with tempfile.TemporaryDirectory() as tmp:
            fake = _Fake(serials)
            vars(fake).update(fake_options)
            path = os.path.join(tmp, "Logic")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\n")
            os.chmod(path, 0o755)
            lib = SaleaeInAstra()
            lib.set_backend(fake)
            lib.configure(serials[0], path if app else None, port)
            try:
                yield lib, fake, tmp
            finally:
                lib.close_backend()


    def _up(lib):
        """Return True while Logic 2 runs under ``lib``."""
        return lib._mgr is not None


    def _open(lib):
        """Return True while ``lib`` has an open capture."""
        return lib._cap is not None


    def _fails(exc_type, func, *args, **kwargs):
        """Return the ``exc_type`` that ``func`` raises, else ``None``."""
        try:
            func(*args, **kwargs)
        except exc_type as exc:
            return exc
        return None


    def _ready(lib, channels=(0, 1), seconds=1.0):
        """Launch, set a timed capture and return the library."""
        lib.launch_backend()
        lib.set_device_config(list(channels))
        lib.set_capture_config("timed", duration=seconds)
        return lib


    def run_scenario(lib, out_dir):
        """Drive one object through its whole public life; return the log.

        This is the test both the simulation and the real device run. It only
        calls ``SaleaeInAstra`` methods; the backend behind it is a fake in the
        simulation and the real Logic 2 on hardware.
        """
        steps = []
        # initiation (serial, path and port were set by the caller)
        lib.launch_backend()
        steps.append("launched")
        assert lib.list_devices(include_simulation=True)
        assert lib.get_app_info()["application_version"]
        # configuration and a non-blocking capture
        lib.set_device_config([0, 1], 1_000_000)
        lib.set_capture_config("timed", duration=1)
        lib.start_capture()
        lib.wait_capture(timeout=30)
        steps.append("captured")
        # functional: save, export, decode, read back, reload
        sal = lib.save_sal(out_dir, "scenario.sal")
        lib.export_csv(out_dir)
        lib.export_binary(out_dir)
        lib.add_i2c_analyzer(0, 1)
        table = lib.export_analyzer_table(out_dir, "i2c.csv", "I2C Analyzer")
        assert isinstance(lib.read_analyzer_table(table), list)
        lib.remove_analyzer("I2C Analyzer")
        lib.close_capture()
        lib.load_capture(sal)
        steps.append("exported and reloaded")
        # deinitialization
        lib.close_backend()
        steps.append("closed")
        return steps



    # -----------------------------------------------------------------------
    # Simulation tests (default; no hardware, no saleae package, no Robot)
    # -----------------------------------------------------------------------

    def test_sim_constructor_takes_no_arguments():
        """The constructor has no parameters and starts empty."""
        assert list(inspect.signature(SaleaeInAstra.__init__).parameters) == [
            "self"]
        assert _fails(TypeError, SaleaeInAstra, object())
        lib = SaleaeInAstra()
        assert (lib.get_device_serial(), lib.get_app_path(),
                lib.get_port()) == (None, None, DEFAULT_PORT)
        assert not _up(lib) and not _open(lib)
        assert lib._mode is None
        assert list(lib._analyzers) == []


    def test_sim_setters_getters_and_configure():
        """Setters validate, getters read back, configure is all or nothing."""
        lib = SaleaeInAstra()
        lib.set_device_serial(" SIM001 ")
        assert lib.get_device_serial() == "SIM001"
        for bad in ("", "  ", None):
            assert _fails(SaleaeDriverError, lib.set_device_serial, bad)
        lib.set_app_path("/opt/Logic/Logic")
        assert lib.get_app_path() == "/opt/Logic/Logic"
        lib.set_app_path(None)
        assert lib.get_app_path() is None
        lib.set_port("10431")
        assert lib.get_port() == 10431
        for bad in ("abc", 0, 65536):
            assert _fails(SaleaeDriverError, lib.set_port, bad)
        lib.configure("A", "/x", 10432)
        assert (lib.get_device_serial(), lib.get_app_path(),
                lib.get_port()) == ("A", "/x", 10432)
        assert _fails(SaleaeDriverError, lib.configure, "B", "/y", "bad")
        assert (lib.get_device_serial(), lib.get_app_path(),
                lib.get_port()) == ("A", "/x", 10432)


    def test_sim_settings_locked_while_running():
        """Settings cannot change while Logic 2 runs, and unlock after."""
        with _env(port=10490) as (lib, _fake, _tmp):
            lib.launch_backend()
            for call in (lambda: lib.set_device_serial("X"),
                         lambda: lib.set_app_path("/y"),
                         lambda: lib.set_port(10491),
                         lambda: lib.configure("X"),
                         lambda: lib.set_backend(None)):
                error = _fails(SaleaeDriverError, call)
                assert error is not None and "close_backend" in str(error)
            lib.close_backend()
            lib.set_port(10491)


    def test_sim_install_check():
        """Launch reports a missing package, app, bad path; env is used."""
        lib = SaleaeInAstra()
        lib.set_device_serial("S")
        saved = sys.modules.get("saleae")
        sys.modules["saleae"] = None  # makes the import fail
        try:
            error = _fails(SaleaeNotInstalledError, lib._check_install)
        finally:
            if saved is None:
                del sys.modules["saleae"]
            else:
                sys.modules["saleae"] = saved
        assert error is not None and "pip install astra[saleae]" in str(error)
        assert _fails(SaleaeDriverError, SaleaeInAstra()._check_install)
        with _env(app=False) as (lib, _fake, tmp):
            os.environ.pop(APP_PATH_ENV, None)
            assert _fails(SaleaeNotInstalledError, lib._check_install)
            lib.set_app_path(os.path.join(tmp, "nope"))
            assert _fails(SaleaeNotInstalledError, lib._check_install)
            lib.set_app_path(tmp)
            assert "directory" in str(_fails(SaleaeNotInstalledError,
                                             lib._check_install))
            plain = os.path.join(tmp, "plain")
            open(plain, "w", encoding="utf-8").close()
            os.chmod(plain, 0o644)
            lib.set_app_path(plain)
            if os.name == "posix" and os.geteuid() != 0:
                assert _fails(SaleaeNotInstalledError, lib._check_install)
            lib.set_app_path(None)
            os.environ[APP_PATH_ENV] = os.path.join(tmp, "Logic")
            try:
                report = lib._check_install()
            finally:
                del os.environ[APP_PATH_ENV]
            assert report == os.path.join(tmp, "Logic")


    def test_sim_launch_and_close_lifecycle():
        """Launch and close are idempotent and repeatable."""
        with _env() as (lib, fake, _tmp):
            lib.launch_backend()
            lib.launch_backend()
            assert fake.calls.count("launch:10430") == 1
            lib.close_backend()
            lib.close_backend()
            assert not _up(lib)
            lib.launch_backend()
            assert fake.calls.count("launch:10430") == 2


    def test_sim_launch_failures_clean_up():
        """A failed launch or unknown serial closes Logic 2, frees the port."""
        with _env(port=10441, fail_launch=True) as (lib, fake, _tmp):
            error = _fails(SaleaeDriverError, lib.launch_backend)
            assert error is not None and "10441" in str(error)
            fake.fail_launch = False
            lib.launch_backend()
        with _env(port=10442) as (lib, fake, _tmp):
            lib.set_device_serial("OTHER")
            error = _fails(SaleaeDriverError, lib.launch_backend)
            assert error is not None and "SIM001" in str(error)
            assert not _up(lib)
            assert "manager.close" in fake.calls


    def test_sim_devices_and_app_info():
        """Devices and app info come back as plain data."""
        with _env(port=10443) as (lib, fake, _tmp):
            assert _fails(SaleaeDriverError, lib.list_devices)
            assert _fails(SaleaeDriverError, lib.get_app_info)
            lib.launch_backend()
            fake.devices.append(("SIMDEV", True))
            assert [d["device_id"] for d in lib.list_devices()] == ["SIM001"]
            both = lib.list_devices(include_simulation=True)
            assert len(both) == 2 and both[1]["is_simulation"]
            assert lib.get_app_info()["application_version"] == "2.4.99-sim"


    def test_sim_device_config():
        """Device configuration is validated and built."""
        lib = SaleaeInAstra()
        lib.set_backend(_Fake())
        for args in ((), ([0, 0],), ([-1],), ("01",), ([0], 0),
                     (None, 1, [1]), ([0], 1, None, None, None, [1])):
            assert _fails(
                SaleaeDriverError, lib.set_device_config, *args), args
        lib.set_device_config(
            [0, 1], 5_000_000, [2], 1_000_000, 3.3, [(0, 1e-6)])
        cfg = lib._dev_cfg
        assert cfg.enabled_digital_channels == [0, 1]
        assert cfg.enabled_analog_channels == [2]
        assert cfg.digital_threshold_volts == 3.3
        assert cfg.analog_sample_rate == 1_000_000
        assert cfg.glitch_filters[0].channel_index == 0


    def test_sim_capture_config():
        """Manual, timed and digital capture configurations."""
        lib = SaleaeInAstra()
        lib.set_backend(_Fake())
        lib.set_capture_config("Manual")
        assert lib._mode == "manual"
        for args in (("timed", 0), ("timed", "x"), ("digital",),
                     ("digital", 5, 0, "UP"), ("other",),
                     ("digital", 5, 0, "RISING", None, None, None,
                      [(1, "MID")]),
                     ("digital", 5, 0, "RISING", None, None, None, ["x"])):
            assert _fails(
                SaleaeDriverError, lib.set_capture_config, *args), args
        lib.set_capture_config("TIMED", duration=2.5, trim_seconds=0.5)
        assert lib._cap_cfg.capture_mode.duration_seconds == 2.5
        lib.set_capture_config("digital", trigger_channel=0, edge="rising",
                               after_trigger_seconds=1,
                               linked_channels=[(1, "high")])
        mode = lib._cap_cfg.capture_mode
        assert mode.trigger_type is _Trigger.RISING
        assert mode.linked_channels[0].state is _Level.HIGH
        lib.set_capture_config("digital", edge="FALING")  # deprecated alias
        assert lib._cap_cfg.capture_mode.trigger_type is _Trigger.FALLING
        lib.set_capture_config(
            "digital", edge="PULSE_LOW", min_pulse_width=1e-6)
        assert lib._cap_cfg.capture_mode.min_pulse_width_seconds == 1e-6


    def test_sim_start_wait_stop_close():
        """Start checks its inputs; non-blocking and blocking both work."""
        with _env() as (lib, fake, _tmp):
            assert _fails(SaleaeDriverError, lib.start_capture)  # no Logic 2
            lib.launch_backend()
            assert _fails(SaleaeDriverError, lib.start_capture)  # no config
            _ready(lib)
            lib.start_capture()
            assert "wait" not in fake.calls and _open(lib)
            assert _fails(SaleaeDriverError, lib.start_capture)
            assert _fails(SaleaeDriverError, lib.load_capture, __file__)
            lib.wait_capture()
            assert "wait" in fake.calls
            lib.stop_capture()
            lib.close_capture()
            lib.close_capture()
            assert not _open(lib)
            lib.start_capture(wait=True)
            assert fake.calls[-1] == "wait"
            lib.close_capture()
            lib.set_capture_config("manual")
            error = _fails(SaleaeDriverError, lib.start_capture, wait=True)
            assert error is not None and "Manual" in str(error)
            assert not _open(lib)
            assert _fails(SaleaeDriverError, lib.wait_capture)
            assert _fails(SaleaeDriverError, lib.stop_capture)


    def test_sim_timeout_and_missing_device():
        """A stuck capture times out and closes; a missing device is clear."""
        with _env(wait_forever=True) as (lib, fake, _tmp):
            _ready(lib)
            assert _fails(SaleaeTimeoutError, lib.start_capture, wait=True,
                          timeout=0.2)
            assert not _open(lib)
            assert "stop" in fake.calls and "capture.close" in fake.calls
        with _env() as (lib, fake, _tmp):
            _ready(lib)
            fake.missing_device = True
            error = _fails(SaleaeDriverError, lib.start_capture)
            assert error is not None and "SIM001" in str(error)
            assert not _open(lib)


    def test_sim_exports():
        """Save, CSV and binary exports write files and validate input."""
        with _env() as (lib, fake, tmp):
            _ready(lib)
            out = os.path.join(tmp, "out")
            assert _fails(SaleaeDriverError, lib.save_sal, out)  # no capture
            lib.start_capture(wait=True)
            assert _fails(SaleaeDriverError, lib.save_sal, out, "x.txt")
            assert os.path.isfile(lib.save_sal(out, "a.sal"))
            assert os.path.isfile(lib.save_sal(out))
            lib.export_csv(out, digital_channels=[0])
            lib.export_binary(out, digital_channels=[0])
            assert os.path.isfile(os.path.join(out, "digital.csv"))
            assert os.path.isfile(os.path.join(out, "digital_0.bin"))
            blocker = os.path.join(tmp, "file")
            open(blocker, "w", encoding="utf-8").close()
            assert _fails(NotADirectoryError, lib.export_csv, blocker)
            fake.fail_export = True
            assert _fails(SaleaeDriverError, lib.export_csv, out)
            assert _fails(SaleaeDriverError, lib.save_sal, out)


    def test_sim_analyzers_tables_and_load():
        """Add, remove, export and read analyzers; reload a saved capture."""
        with _env() as (lib, _fake, tmp):
            _ready(lib, channels=(0, 1, 2, 3))
            lib.start_capture(wait=True)
            lib.add_spi_analyzer(0, 1, 2, 3, 16)
            lib.add_i2c_analyzer(0, 1)
            lib.add_uart_analyzer(0, 115200)
            lib.add_analyzer("CAN", "bus", {"CAN": 0})
            assert len(list(lib._analyzers)) == 4
            assert _fails(
                SaleaeDriverError, lib.add_analyzer, "CAN", "bus", {})
            assert _fails(SaleaeDriverError, lib.export_analyzer_table, tmp,
                          "t.csv", "nope")
            assert _fails(SaleaeDriverError, lib.export_analyzer_table, tmp,
                          "t.csv", "bus", "OCTAL")
            path = lib.export_analyzer_table(
                tmp, "i2c.csv", "I2C Analyzer", "hexadecimal")
            rows = lib.read_analyzer_table(path)
            assert rows[0]["data"] == "0x50" and rows[0]["name"] == "I2C"
            lib.remove_analyzer("bus")
            assert "bus" not in list(lib._analyzers)
            assert _fails(SaleaeDriverError, lib.remove_analyzer, "bus")
            assert _fails(SaleaeDriverError, lib.read_analyzer_table,
                          os.path.join(tmp, "missing.csv"))
            sal = lib.save_sal(tmp, "saved.sal")
            lib.close_capture()
            assert list(lib._analyzers) == []
            assert _fails(SaleaeDriverError, lib.load_capture,
                          os.path.join(tmp, "nope.sal"))
            lib.load_capture(sal)
            lib.add_i2c_analyzer(0, 1)
            assert os.path.isfile(
                lib.export_analyzer_table(tmp, "t.csv", "I2C Analyzer"))


    def test_sim_one_shot_keywords():
        """Every RUN keyword saves a .sal and closes what it opened."""
        runs = [
            ("t", lambda s, d: s.run_timed_capture([0, 1], 1, d), None),
            ("d",
             lambda s, d: s.run_digital_capture([0, 1], 0, "RISING", d, 0.5),
             None),
            ("s", lambda s, d: s.run_timed_spi_capture(0, 1, 2, 3, 8, d, 1),
             "spi_data_table.csv"),
            ("i", lambda s, d: s.run_timed_i2c_capture(0, 1, d, 1),
             "i2c_data_table.csv"),
            ("u", lambda s, d: s.run_timed_uart_capture(0, 9600, d, 1),
             "serial_data_table.csv"),
        ]
        for name, call, table in runs:
            with _env(port=10450) as (lib, fake, tmp):
                out = os.path.join(tmp, name)
                assert os.path.isfile(call(lib, out)), name
                for expected in ("digital.csv", "digital_0.bin", table):
                    if expected:
                        found = os.path.join(out, expected)
                        assert os.path.isfile(found), name
                assert not _up(lib) and not _open(lib)
                assert fake.calls[-1] == "manager.close"
        with _env(port=10451, missing_device=True) as (lib, _fake, tmp):
            assert _fails(
                SaleaeDriverError, lib.run_timed_capture, [0], 1, tmp)
            assert not _up(lib) and not _open(lib)
        with _env(port=10452, wait_forever=True) as (lib, _fake, tmp):
            assert _fails(SaleaeTimeoutError, lib.run_digital_capture, [0], 0,
                          "RISING", tmp, 0, 1000, 0.2)
            assert not _up(lib)
        with _env(port=10453) as (lib, _fake, tmp):  # reuses a running Logic 2
            lib.launch_backend()
            lib.run_timed_capture([0], 1, tmp)
            assert _up(lib) and not _open(lib)


    def test_sim_setup_run_teardown_is_repeatable():
        """Setup configures, the test runs, teardown closes; twice in a row."""
        with _env(app=False) as (lib, _fake, tmp):
            app = os.path.join(tmp, "Logic")
            for number in range(2):
                lib.set_device_serial("SIM001")
                lib.set_app_path(app)
                lib.set_port(10495)
                lib.launch_backend()
                lib.set_device_config([0])
                lib.set_capture_config("timed", duration=1)
                lib.start_capture(wait=True)
                saved = lib.save_sal(os.path.join(tmp, str(number)))
                assert os.path.isfile(saved)
                lib.close_backend()
                assert not _up(lib)


    def test_sim_two_devices_are_independent():
        """Two libraries keep separate state; one port serves one device."""
        with _env(("DEV_A",), 10460) as (first, _fa, _ta), \
                _env(("DEV_B",), 10461) as (second, _fb, _tb):
            _ready(first)
            _ready(second, channels=(2, 3))
            first.start_capture()
            second.start_capture()
            first.close_backend()
            assert not _up(first)
            assert _up(second) and _open(second)
            assert second._digital == [2, 3]
            clash = SaleaeInAstra()
            clash.set_backend(_Fake(("DEV_B",)))
            clash.configure("DEV_B", second.get_app_path(), 10461)
            error = _fails(SaleaeDriverError, clash.launch_backend)
            assert error is not None and "10461" in str(error)
            second.close_backend()
            clash.launch_backend()
            clash.close_backend()


    def test_sim_listener_hooks():
        """Only the top-level suite end closes; errors are logged only."""
        with _env(port=10480) as (lib, _fake, _tmp):
            lib.launch_backend()
            lib.end_suite(_Cfg(parent=object()), None)
            assert _up(lib)
            lib.end_suite(_Cfg(parent=None), None)
            assert not _up(lib)
            lib.launch_backend()
            lib.close()
            assert not _up(lib)
        lib = SaleaeInAstra()

        def broken():
            raise SaleaeDriverError("simulated close failure")

        lib.close_backend = broken
        lib.end_suite(_Cfg(parent=None), None)
        lib.close()


    def test_sim_logging_follows_astra_pattern():
        """Actions log info, recoverable problems warn, errors log first."""
        log = getattr(logger, "seen", None)
        if log is None:  # Robot's own logger is active; nothing to inspect.
            raise unittest.SkipTest("Robot logger in use")
        with _env(port=10497) as (lib, _fake, tmp):
            del log[:]
            _ready(lib)
            lib.start_capture(wait=True)
            lib.save_sal(tmp)
            levels = {level for level, _msg in log}
            assert "INFO" in levels and "ERROR" not in levels
            text = " ".join(msg for _level, msg in log)
            for part in ("Capture started", "Saved capture", "Logic 2 ready"):
                assert part in text, part
            del log[:]
            assert _fails(SaleaeDriverError, lib.start_capture)
            assert log[-1][0] == "ERROR" and "already open" in log[-1][1]
            del log[:]
            bare = SaleaeInAstra()
            bare.set_device_serial("S")
            os.environ.pop(APP_PATH_ENV, None)
            assert _fails(SaleaeNotInstalledError, bare._check_install)
            assert [lv for lv, _m in log].count("ERROR") == 1
            del log[:]
            lib.close_capture()
            lib.set_capture_config("digital", edge="FALING")
            assert any(level == "WARN" and "deprecated" in msg
                       for level, msg in log)


    def test_sim_every_api_logs_its_parameters():
        """Every public method is wrapped; calls log the values received."""
        for name, member in vars(SaleaeInAstra).items():
            if not name.startswith("_") and callable(member):
                assert hasattr(member, "__wrapped__"), f"{name} is not logged"
        log = getattr(logger, "seen", None)
        if log is None:
            raise unittest.SkipTest("Robot logger in use")
        with _env(port=10498) as (lib, _fake, _tmp):
            del log[:]
            lib.set_port(10431)
            lib.set_device_config([0, 1], 5_000_000, threshold_volts=3.3)
            infos = [msg for level, msg in log if level == "INFO"]
            assert "set_port(port=10431)" in infos
            assert any(msg.startswith("set_device_config(channels=[0, 1], "
                                      "sample_rate=5000000, "
                                      "analog_channels=None")
                       and "threshold_volts=3.3" in msg for msg in infos)
            del log[:]
            assert _fails(SaleaeDriverError, lib.set_port, "bad")
            assert log[0] == ("INFO", "set_port(port='bad')")
            assert log[-1][0] == "ERROR"
            del log[:]
            _ready(lib)
            lib.start_capture(wait=True)
            del log[:]
            assert _fails(NotADirectoryError, lib.export_csv, __file__)
            assert log[0][1].startswith("export_csv(directory=")
            assert any(level == "ERROR" and "NotADirectoryError" in msg
                       for level, msg in log)


    def test_sim_debug_switch():
        """Debug detail is at DEBUG level until SET SALEAE DEBUG."""
        log = getattr(logger, "seen", None)
        if log is None:
            raise unittest.SkipTest("Robot logger in use")
        with _env(port=10499) as (lib, _fake, _tmp):
            _ready(lib)
            del log[:]
            lib.start_capture(wait=True)
            assert any(level == "DEBUG" for level, _msg in log)
            assert not any(msg.startswith("DEBUG:") for _level, msg in log)
            lib.close_capture()
            lib.set_debug(True)
            del log[:]
            lib.start_capture(wait=True)
            shown = [msg for level, msg in log
                     if level == "INFO" and msg.startswith("DEBUG:")]
            assert any("start_capture returned None" in msg for msg in shown)
            assert any("backend wait" in msg for msg in shown)
            lib.set_debug(False)
            assert lib._debug is False


    def test_sim_scenario_through_the_public_interface():
        """Create an object and run the whole scenario on the fake backend."""
        with _env(port=10496) as (lib, _fake, tmp):
            assert run_scenario(lib, tmp) == [
                "launched", "captured", "exported and reloaded", "closed"]
            assert not _up(lib) and not _open(lib)


    def test_sim_docstrings_and_keywords():
        """Every public member has Usage; keywords are well formed."""
        assert "Usage:" in SaleaeInAstra.__doc__
        keywords = []
        for name, member in vars(SaleaeInAstra).items():
            if name.startswith("_") or not callable(member):
                continue
            assert member.__doc__ and "Usage:" in member.__doc__, name
            if hasattr(member, "robot_name"):
                keywords.append(member)
                assert "SALEAE." in member.__doc__, f"{name}: no sample row"
                assert "-- " in member.__doc__, f"{name}: no explanation"
        names = [k.robot_name for k in keywords]
        assert len(names) == len(set(names)) >= 34
        assert all(n == n.upper() for n in names)


    # -----------------------------------------------------------------------
    # Hardware tests (written, not run; need SALEAE_HW_TESTS=1 and --hw)
    # -----------------------------------------------------------------------
    # Env: SALEAE_SERIAL, SALEAE_LOGIC2_PATH, SALEAE_PORT (10430),
    # SALEAE_HW_CHANNELS ("0,1,2,3"), SALEAE_HW_LOOPBACK=1 (decode tests, bus
    # wired), SALEAE_SERIAL_2 and SALEAE_PORT_2 (two-device test).

    def _hw(serial="SALEAE_SERIAL", port="SALEAE_PORT"):
        """Return a configured library, or skip if the env is incomplete."""
        if os.environ.get("SALEAE_HW_TESTS") != "1":
            raise unittest.SkipTest("hardware tests are disabled")
        for name in (serial, APP_PATH_ENV):
            if not os.environ.get(name):
                raise unittest.SkipTest(f"hardware test needs {name}")
        lib = SaleaeInAstra()
        lib.configure(os.environ[serial], os.environ[APP_PATH_ENV],
                      int(os.environ.get(port) or DEFAULT_PORT))
        return lib


    def _hw_channels():
        """Return the hardware channel list."""
        raw = os.environ.get("SALEAE_HW_CHANNELS", "0,1,2,3")
        return [int(item) for item in raw.split(",") if item.strip()]


    def test_hw_scenario_through_the_public_interface():
        """Create an object and run the same scenario on the real device."""
        lib = _hw()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                assert run_scenario(lib, tmp)[-1] == "closed"
            finally:
                lib.close_backend()


    def test_hw_devices_capture_and_load():
        """Device list, timed capture, export and reload."""
        lib = _hw()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                lib.launch_backend()
                assert lib.get_device_serial() in [
                    d["device_id"] for d in lib.list_devices(True)]
                lib.set_device_config(_hw_channels()[:2])
                lib.set_capture_config("timed", duration=1)
                lib.start_capture(wait=True, timeout=30)
                sal = lib.save_sal(tmp, "hw.sal")
                lib.export_csv(tmp)
                lib.export_binary(tmp)
                lib.close_capture()
                lib.load_capture(sal)
            finally:
                lib.close_backend()


    def test_hw_manual_capture_and_trigger_timeout():
        """A manual capture stops cleanly; a silent trigger times out."""
        lib = _hw()
        try:
            lib.launch_backend()
            lib.set_device_config(_hw_channels()[:2])
            lib.set_capture_config("manual")
            lib.start_capture()
            lib.stop_capture()
            lib.close_capture()
            lib.set_capture_config("digital", trigger_channel=0, edge="RISING")
            try:
                lib.start_capture(wait=True, timeout=5)
            except SaleaeTimeoutError:
                assert not _open(lib)
        finally:
            lib.close_backend()


    def test_hw_decoders_with_loopback():
        """SPI, I2C and UART one-shots give decoded tables (bus wired)."""
        if os.environ.get("SALEAE_HW_LOOPBACK") != "1":
            raise unittest.SkipTest("SALEAE_HW_LOOPBACK is not 1")
        lib, ch = _hw(), _hw_channels()
        with tempfile.TemporaryDirectory() as tmp:
            lib.run_timed_i2c_capture(ch[0], ch[1], tmp + "/i2c", 2)
            lib.run_timed_uart_capture(ch[0], 115200, tmp + "/uart", 2)
            lib.run_timed_spi_capture(*ch[:4], 8, tmp + "/spi", 2)
            for folder, table in (("i2c", "i2c"), ("uart", "serial"),
                                  ("spi", "spi")):
                rows = lib.read_analyzer_table(
                    f"{tmp}/{folder}/{table}_data_table.csv")
                assert isinstance(rows, list)


    def test_hw_two_devices():
        """Two devices on separate ports capture independently."""
        first, second = _hw(), _hw("SALEAE_SERIAL_2", "SALEAE_PORT_2")
        assert first.get_port() != second.get_port()
        try:
            for lib in (first, second):
                lib.launch_backend()
                lib.set_device_config(_hw_channels()[:1])
                lib.set_capture_config("timed", duration=1)
                lib.start_capture()
            for lib in (first, second):
                lib.wait_capture(timeout=30)
        finally:
            first.close_backend()
            second.close_backend()

    def _run(prefix):
        """Run every ``prefix*`` test and return the pass/fail/skip counts."""
        counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
        for name in sorted(n for n in globals() if n.startswith(prefix)):
            try:
                globals()[name]()
                status = "PASS"
            except unittest.SkipTest as exc:
                status = "SKIP"
                print(f"SKIP  {name}: {exc}")
            except Exception:  # Report and keep going.
                status = "FAIL"
                print(f"FAIL  {name}\n{traceback.format_exc()}")
            counts[status] += 1
            if status == "PASS":
                print(f"PASS  {name}")
        return counts


    def main(argv=None):
        """Run the simulation tests, or the hardware tests with ``--hw``."""
        argv = sys.argv[1:] if argv is None else argv
        hardware = "--hw" in argv
        if hardware and os.environ.get("SALEAE_HW_TESTS") != "1":
            print("Refusing to run hardware tests: set SALEAE_HW_TESTS=1 and "
                  "connect the device.", file=sys.stderr)
            return 2
        counts = _run("test_hw_" if hardware else "test_sim_")
        print(f"\n{'hardware' if hardware else 'simulation'} tests: "
              f"{counts['PASS']} passed, {counts['FAIL']} failed, "
              f"{counts['SKIP']} skipped")
        if not hardware:
            print("Verified against a fake backend only; not a hardware test.")
        return 1 if counts["FAIL"] else 0


    raise SystemExit(main())
