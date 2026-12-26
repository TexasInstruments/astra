from robot.api.deco import library, keyword
from robot.api.interfaces import ListenerV3
from robot.api import logger

import subprocess
import sys

@library(listener='SELF')
class uartUniflashCFG(ListenerV3):

    def __init__(self) -> None:
        pass

    @keyword('WITH_CFG')
    def uart_uniflash_cfg(self, uniflashfile, cfgfile, uart_port):
        """Flash an RTOS binary using TI UniFlash Python script.

        Usage:
            Uniflash.WITH_CFG | ${UNIFLASH_SCRIPT} | ${CFG_FILE} | ${UART_PORT}

        Args:
            uniflashfile (str): path to the UniFlash Python script
            cfgfile (str): path to the .cfg file
            uart_port (str): UART port (e.g. /dev/ttyUSB0)

        Raises:
            AssertionError: if the UniFlash script returns a non-zero exit code
        """
        cmdline = [sys.executable, uniflashfile, "--cfg", cfgfile, "-p", uart_port]
        logger.info(f"Command built: {cmdline}")

        uniProc = subprocess.Popen(cmdline, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output, error = uniProc.communicate()

        if uniProc.returncode != 0:
            logger.info(
                f"Uniflash failed (returncode={uniProc.returncode})\n"
                f"[stdout]: {output}\n[stderr]: {error}"
            )
            raise AssertionError(f"Uniflash failed with return code {uniProc.returncode}")

        logger.info("Uniflash flashing ran successfully")
        return 0


if __name__ == '__main__':
    # Verification of the WITH_CFG keyword using stand-in UniFlash scripts.
    # No UniFlash install or hardware is needed.
    # Run with:  python3 uart_uniflash_cfg.py
    import os
    import tempfile

    work_dir = tempfile.mkdtemp()

    def write_script(name: str, body: str) -> str:
        path = os.path.join(work_dir, name)
        with open(path, "w", encoding="utf-8") as script:
            script.write(body)
        return path

    # Records its arguments so the test can see exactly what was passed.
    args_file = os.path.join(work_dir, "args.txt")
    ok_script = write_script("ok.py", (
        "import sys\n"
        f"open({args_file!r}, 'w').write('\\n'.join(sys.argv[1:]))\n"))
    fail_script = write_script("fail.py", "import sys\nsys.exit(3)\n")
    cfg_file = os.path.join(work_dir, "board.cfg")

    uniflash = uartUniflashCFG()

    # Success returns 0 and passes the three arguments through unchanged
    assert uniflash.uart_uniflash_cfg(ok_script, cfg_file, "/dev/ttyUSB0") == 0
    with open(args_file, encoding="utf-8") as recorded:
        assert recorded.read().split("\n") == ["--cfg", cfg_file, "-p", "/dev/ttyUSB0"]
    print("[PASS] WITH_CFG returns 0 and passes --cfg and -p to the script")

    # A failing script is reported, not swallowed
    try:
        uniflash.uart_uniflash_cfg(fail_script, cfg_file, "/dev/ttyUSB0")
        raise RuntimeError("expected AssertionError for a failing script")
    except AssertionError as err:
        assert "return code 3" in str(err), err
        print(f"[PASS] WITH_CFG raises on a non-zero exit: {err}")

    # A missing script is an error, not a silent pass
    try:
        uniflash.uart_uniflash_cfg(os.path.join(work_dir, "missing.py"), cfg_file, "/dev/ttyUSB0")
        raise RuntimeError("expected AssertionError for a missing script")
    except AssertionError:
        print("[PASS] WITH_CFG raises when the script does not exist")

    # Spaces and shell characters in arguments are passed as data, not run
    marker = os.path.join(work_dir, "injected")
    tricky_port = f"port with space; touch {marker}"
    uniflash.uart_uniflash_cfg(ok_script, cfg_file, tricky_port)
    with open(args_file, encoding="utf-8") as recorded:
        assert recorded.read().split("\n")[-1] == tricky_port
    assert not os.path.exists(marker)
    print("[PASS] WITH_CFG does not run shell characters in the arguments")

    print("\nAll uartUniflashCFG checks passed")
