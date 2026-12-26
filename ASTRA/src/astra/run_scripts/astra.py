"""
The ``astra`` command: opens a test suite folder in VS Code.

Test cases are written in VS Code with a Robot Framework extension (RobotCode is
recommended, see the README). Nothing here is needed to run tests.

Usage:
    astra            open the current folder in VS Code
    astra <path>     open that folder or file in VS Code
"""
import shutil
import subprocess
import sys

EXTENSION_ID = "d-biehl.robotcode"


def _code_command():
    """Return the full path of the VS Code command line tool, or None."""
    return shutil.which("code")


def _extension_installed(code):
    """Return True if the RobotCode extension is installed, False if not, None if unknown."""
    try:
        result = subprocess.run([code, "--list-extensions"], capture_output=True,
                                text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return EXTENSION_ID in result.stdout.lower().split()


def main(argv=None):
    """
    Open a folder (default: the current one) in VS Code.

    Returns the exit code of VS Code, or 1 if VS Code is not available.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    target = args[0] if args else "."

    code = _code_command()
    if code is None:
        print("VS Code was not found. Install it from https://code.visualstudio.com/ and make "
              "sure the 'code' command is on your PATH (in VS Code: Command Palette -> "
              "'Shell Command: Install code command in PATH').", file=sys.stderr)
        return 1

    if _extension_installed(code) is False:
        print(f"Tip: for Robot Framework support install the RobotCode extension: "
              f"code --install-extension {EXTENSION_ID}")

    print(f"Opening {target} in VS Code....")
    return subprocess.run([code, target], check=False).returncode


if __name__ == "__main__":
    # Verification of the launcher. VS Code is replaced by a stand-in script, so
    # nothing is opened and no VS Code installation is needed.
    # Run with:  python3 astra.py
    import os
    import stat
    import tempfile

    work = tempfile.mkdtemp()
    log = os.path.join(work, "calls.txt")
    fake = os.path.join(work, "code")
    with open(fake, "w", encoding="utf-8") as script:
        script.write(f"""#!/bin/sh
echo "$@" >> "{log}"
if [ "$1" = "--list-extensions" ]; then
    printf '%s\\n' "$FAKE_EXTENSIONS"
fi
exit "${{FAKE_EXIT:-0}}"
""")
    os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)

    def run(argv, extensions="ms-python.python", path=work, exit_code="0"):
        """Call main() with the stand-in on PATH; return (exit code, calls, stdout, stderr)."""
        import contextlib
        import io
        os.environ.update(PATH=path, FAKE_EXTENSIONS=extensions, FAKE_EXIT=exit_code)
        if os.path.exists(log):
            os.remove(log)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code_rc = main(argv)
        calls = open(log, encoding="utf-8").read().splitlines() if os.path.exists(log) else []
        return code_rc, calls, out.getvalue(), err.getvalue()

    rc, calls, out, err = run([], extensions=EXTENSION_ID)
    assert rc == 0 and calls[-1] == ".", (rc, calls)
    assert "Tip" not in out
    print("[PASS] astra with no argument opens the current folder, no tip when RobotCode is installed")

    rc, calls, out, err = run(["/some/suite"], extensions=EXTENSION_ID.upper())
    assert rc == 0 and calls[-1] == "/some/suite", calls
    assert "Tip" not in out
    print("[PASS] astra <path> opens that path; the extension id is matched case-insensitively")

    rc, calls, out, err = run([], extensions="ms-python.python")
    assert rc == 0 and calls[-1] == "." and EXTENSION_ID in out and "--install-extension" in out
    assert not any("--install-extension" in c for c in calls), "must only suggest, never install"
    print("[PASS] without RobotCode it prints the install tip and still opens VS Code, installing nothing")

    rc, calls, out, err = run(["x"], exit_code="3")
    assert rc == 3, rc
    print("[PASS] the exit code of VS Code is returned")

    rc, calls, out, err = run([], path=work + "/nonexistent")
    assert rc == 1 and "code.visualstudio.com" in err and "PATH" in err, (rc, err)
    assert calls == []
    print("[PASS] without the code command it explains how to install it and returns 1")

    print("\nAll astra command checks passed")
