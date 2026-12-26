"""Keyword library for downloading artifacts from the web with wget (curl on Windows)."""
import hashlib
import os
import subprocess
import sys

from robot.api import logger
from robot.api.deco import keyword, library
from robot.api.interfaces import ListenerV3

# Standard wget exit statuses (see the EXIT STATUS section of `man wget`).
WGET_EXIT_STATUS = {
    0: "No problems occurred",
    1: "Generic error",
    2: "Parse error (command-line options, .wgetrc or .netrc)",
    3: "File I/O error",
    4: "Network failure",
    5: "SSL verification failure",
    6: "Username/password authentication failure",
    7: "Protocol error",
    8: "Server issued an error response",
}

# Standard curl exit statuses that matter for a download (see `man curl`).
CURL_EXIT_STATUS = {
    0: "No problems occurred",
    1: "Unsupported protocol",
    2: "Failed to initialize",
    3: "URL malformed",
    5: "Could not resolve proxy",
    6: "Could not resolve host",
    7: "Failed to connect",
    22: "Server issued an error response",
    23: "File I/O error",
    28: "Operation timed out",
    35: "SSL handshake failure",
    51: "SSL certificate verification failure",
    60: "SSL certificate verification failure",
}


@library(listener='SELF')
class WebDownloader(ListenerV3):
    """Downloads artifacts from the web using wget and verifies MD5 checksums.

    On Windows, where wget is not normally installed, curl.exe (part of
    Windows 10 and later) is used instead; everything else behaves the same.

    Proxy settings are taken from the environment (http_proxy, https_proxy,
    ftp_proxy, no_proxy) unless SET DOWNLOAD PROXY is called, in which case the
    values given there are used for every later DOWNLOAD. A single DOWNLOAD can
    also override the proxy with its optional proxy argument.
    """

    # One instance for the whole run, so a proxy set in Suite Setup is kept.
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'

    def __init__(self) -> None:
        self.http_proxy = None
        self.https_proxy = None
        self.no_proxy = None

    @keyword('SET DOWNLOAD PROXY')
    def set_download_proxy(self, http_proxy: str = None, https_proxy: str = None,
                           no_proxy: str = None):
        """Set (or update) the proxy used by DOWNLOAD.

        Only non-None arguments overwrite the existing value. Pass an empty
        string to clear one setting. Anything never set falls back to the
        environment.

        Usage:
            SET DOWNLOAD PROXY | http://proxy.example.com:80
            SET DOWNLOAD PROXY | http_proxy=http://proxy.example.com:80 | https_proxy=http://proxy.example.com:80 | no_proxy=localhost,127.0.0.1

        Args:
            http_proxy (str, optional): proxy URL for http downloads.
            https_proxy (str, optional): proxy URL for https downloads.
                Defaults to the http_proxy value when only http_proxy is given
                and https_proxy was never set.
            no_proxy (str, optional): comma separated hosts that bypass the proxy.
        """
        logger.info(f"SET DOWNLOAD PROXY http_proxy={http_proxy} "
                    f"https_proxy={https_proxy} no_proxy={no_proxy}")
        if http_proxy is not None:
            self.http_proxy = http_proxy
            if https_proxy is None and self.https_proxy is None:
                self.https_proxy = http_proxy
        if https_proxy is not None:
            self.https_proxy = https_proxy
        if no_proxy is not None:
            self.no_proxy = no_proxy

    def Md5checksum(self, filepath: str):
        """Calculate the MD5 checksum of a file.

        Args:
            filepath (str): path of the file to calculate the md5 checksum

        Returns:
            str: checksum value in hexadecimal format.
        """
        with open(filepath, 'rb') as fh:
            m = hashlib.md5()
            while True:
                data = fh.read(8192)
                if not data:
                    break
                m.update(data)
        return m.hexdigest()

    @keyword('DOWNLOAD')
    def download_with_wget(self, web_link: str, path_to_download: str, file_name: str,
                           proxy: str = None):
        """Download a file using wget and return its MD5 checksum.

        The file is saved as path_to_download/file_name, replacing any earlier
        file of that name, and the destination directory is created if needed.

        Usage:
            DOWNLOAD | ${ARTIFACTS_LINK} | ${DIRECTORY} | ${FILE_NAME}
            DOWNLOAD | ${ARTIFACTS_LINK} | ${DIRECTORY} | ${FILE_NAME} | proxy=http://proxy.example.com:80

        Args:
            web_link (str): URL of the artifact to download
            path_to_download (str): destination directory
            file_name (str): name the file is saved under
            proxy (str, optional): proxy URL for this download only. Overrides
                SET DOWNLOAD PROXY and the environment.

        Returns:
            str: MD5 checksum of the downloaded file

        Raises:
            ValueError: if the download tool exits with a non-zero status. The
                message carries the exit status number and its standard
                meaning (for example "wget exit status 4: Network failure",
                or "curl exit status 7: Failed to connect" on Windows).
        """
        os.makedirs(path_to_download, exist_ok=True)
        file_path = os.path.join(path_to_download, file_name)
        tool, exit_statuses = self._download_tool()
        if tool == "curl":
            # curl.exe, not curl: in PowerShell plain "curl" is an alias of another command
            cmdline = ["curl.exe" if sys.platform == "win32" else "curl",
                       "-L", "-f", "-sS", "-o", file_path]
            cmdline += self._curl_proxy_arguments(proxy)
            cmdline.append(web_link)
        else:
            cmdline = ["wget", "-O", file_path, web_link]
        logger.info(f"Command built: {cmdline}")
        logger.console(f"Command built: {cmdline}")
        with subprocess.Popen(cmdline, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=self._proxy_environment(proxy)) as process:
            output, error = process.communicate()

        if process.returncode != 0:
            if os.path.isfile(file_path):
                os.remove(file_path)  # -O / -o leave an empty/partial file on failure
            meaning = exit_statuses.get(process.returncode, f"Unknown {tool} exit status")
            logger.info(f"{tool} failed (exit status {process.returncode}: {meaning})\n"
                        f"[stdout]: {output}\n[stderr]: {error}")
            raise ValueError(f"Failed downloading the artifact; "
                             f"{tool} exit status {process.returncode}: {meaning}")

        logger.info(f"Artifact successfully downloaded to {file_path}")
        md5_checksum = self.Md5checksum(file_path)
        logger.info(f"Checksum of downloaded artifact: {md5_checksum}")
        return md5_checksum

    @staticmethod
    def _download_tool():
        """The command line tool to use and its table of exit statuses:
        curl on Windows, wget everywhere else."""
        if sys.platform == "win32":
            return "curl", CURL_EXIT_STATUS
        return "wget", WGET_EXIT_STATUS

    def _curl_proxy_arguments(self, proxy: str = None):
        """Proxy options for curl. curl does not read every proxy variable that
        wget does, so a proxy that was set explicitly (the proxy argument or SET
        DOWNLOAD PROXY) is passed on the command line. Without one, curl uses
        the environment on its own. With a proxy set, '--noproxy' is always
        given, so that no_proxy (or an empty list) is applied the same way
        everywhere, including for loopback addresses, which curl would skip."""
        chosen = proxy if proxy is not None else (self.https_proxy or self.http_proxy)
        if not chosen:
            return []
        return ["--proxy", chosen, "--noproxy", self.no_proxy or ""]

    def _proxy_environment(self, proxy: str = None):
        """Build the environment for wget: the current one plus any proxy
        values set through SET DOWNLOAD PROXY or the per-call proxy argument."""
        env = os.environ.copy()
        http_proxy = proxy if proxy is not None else self.http_proxy
        https_proxy = proxy if proxy is not None else self.https_proxy
        for name, value in (("http_proxy", http_proxy), ("https_proxy", https_proxy),
                            ("ftp_proxy", http_proxy), ("no_proxy", self.no_proxy)):
            if value is not None:
                env[name] = env[name.upper()] = value
        return env


if __name__ == '__main__':
    # Verification of every method, using a throwaway local HTTP server.
    # No network access or internal URL is needed.
    # Run with:  python3 web_downloader.py
    import functools
    import http.server
    import tempfile
    import threading

    served_dir = tempfile.mkdtemp()
    download_dir = tempfile.mkdtemp()
    payload = b"web downloader verification payload\n" * 1000
    with open(os.path.join(served_dir, "artifact.bin"), "wb") as served_file:
        served_file.write(payload)
    expected_md5 = hashlib.md5(payload).hexdigest()

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=served_dir)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"

    downloader = WebDownloader()
    # Loopback must bypass any proxy configured in the environment.
    downloader.set_download_proxy(no_proxy="127.0.0.1")
    assert downloader.no_proxy == "127.0.0.1"
    print("[PASS] SET DOWNLOAD PROXY stores no_proxy")

    # Md5checksum: whole file, not just the final empty read
    assert downloader.Md5checksum(os.path.join(served_dir, "artifact.bin")) == expected_md5
    print("[PASS] Md5checksum matches hashlib on a multi-chunk file")
    empty_path = os.path.join(download_dir, "empty.bin")
    open(empty_path, "wb").close()
    assert downloader.Md5checksum(empty_path) == hashlib.md5(b"").hexdigest()
    print("[PASS] Md5checksum of an empty file")

    # DOWNLOAD: success returns the checksum of the downloaded file
    checksum = downloader.download_with_wget(f"{base_url}/artifact.bin", download_dir, "artifact.bin")
    assert checksum == expected_md5
    assert os.path.isfile(os.path.join(download_dir, "artifact.bin"))
    print("[PASS] DOWNLOAD returns the correct checksum")

    # DOWNLOAD: a second download replaces the file instead of writing artifact.bin.1
    with open(os.path.join(served_dir, "artifact.bin"), "wb") as served_file:
        served_file.write(b"second version")
    checksum = downloader.download_with_wget(f"{base_url}/artifact.bin", download_dir, "artifact.bin")
    assert checksum == hashlib.md5(b"second version").hexdigest()
    assert not os.path.exists(os.path.join(download_dir, "artifact.bin.1"))
    print("[PASS] DOWNLOAD replaces an existing file with the new content")

    # DOWNLOAD: destination directory is created when missing
    nested_dir = os.path.join(download_dir, "new", "nested")
    downloader.download_with_wget(f"{base_url}/artifact.bin", nested_dir, "copy.bin")
    assert os.path.isfile(os.path.join(nested_dir, "copy.bin"))
    print("[PASS] DOWNLOAD creates the destination directory")

    # DOWNLOAD: server error response -> wget exit status 8
    try:
        downloader.download_with_wget(f"{base_url}/missing.bin", download_dir, "missing.bin")
        raise RuntimeError("expected ValueError for a missing artifact")
    except ValueError as err:
        assert "exit status 8" in str(err) and WGET_EXIT_STATUS[8] in str(err), err
        print(f"[PASS] DOWNLOAD reports server error: {err}")

    # DOWNLOAD: a failed download leaves no partial file behind
    assert not os.path.exists(os.path.join(download_dir, "missing.bin"))
    print("[PASS] DOWNLOAD removes the partial file after a failure")

    # SET DOWNLOAD PROXY / proxy argument: a dead proxy is really used
    dead_proxy = "http://127.0.0.1:9"
    proxied = WebDownloader()
    proxied.set_download_proxy(http_proxy=dead_proxy)
    assert proxied.https_proxy == dead_proxy
    try:
        proxied.download_with_wget(f"{base_url}/artifact.bin", download_dir, "p.bin")
        raise RuntimeError("expected failure through a dead proxy")
    except ValueError as err:
        assert "exit status 4" in str(err), err
    print("[PASS] SET DOWNLOAD PROXY routes DOWNLOAD through the proxy")
    try:
        WebDownloader().download_with_wget(f"{base_url}/artifact.bin", download_dir, "p.bin",
                                           proxy=dead_proxy)
        raise RuntimeError("expected failure through a dead proxy")
    except ValueError as err:
        assert "exit status 4" in str(err), err
    print("[PASS] DOWNLOAD proxy argument overrides for one call")

    # DOWNLOAD: nothing listening -> wget exit status 4
    server.shutdown()
    server.server_close()
    try:
        downloader.download_with_wget(f"{base_url}/artifact.bin", download_dir, "artifact.bin")
        raise RuntimeError("expected ValueError for a network failure")
    except ValueError as err:
        assert "exit status 4" in str(err) and WGET_EXIT_STATUS[4] in str(err), err
        print(f"[PASS] DOWNLOAD reports network failure: {err}")

    # DOWNLOAD: a shell metacharacter in the link is passed to wget, not run
    marker = os.path.join(download_dir, "injected")
    try:
        downloader.download_with_wget(f"{base_url}/x; touch {marker}", download_dir, "x")
    except ValueError:
        pass
    assert not os.path.exists(marker)
    print("[PASS] DOWNLOAD does not run shell metacharacters in the link")

    # The Windows path: curl is used instead of wget. It is run for real here by
    # making the tool selection report curl, so it is checked on every platform
    # that has curl installed.
    import shutil
    import unittest.mock

    if shutil.which("curl"):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base_url = f"http://127.0.0.1:{server.server_address[1]}"
        with open(os.path.join(served_dir, "artifact.bin"), "wb") as served_file:
            served_file.write(payload)
        curl_dir = tempfile.mkdtemp()
        with unittest.mock.patch.object(WebDownloader, "_download_tool",
                                        staticmethod(lambda: ("curl", CURL_EXIT_STATUS))):
            curl_downloader = WebDownloader()
            assert curl_downloader.download_with_wget(
                f"{base_url}/artifact.bin", os.path.join(curl_dir, "new"), "a.bin") == expected_md5
            print("[PASS] DOWNLOAD through curl returns the correct checksum and creates the directory")

            try:
                curl_downloader.download_with_wget(f"{base_url}/missing.bin", curl_dir, "missing.bin")
                raise RuntimeError("expected ValueError for a missing artifact")
            except ValueError as err:
                assert "curl exit status 22" in str(err) and CURL_EXIT_STATUS[22] in str(err), err
            assert not os.path.exists(os.path.join(curl_dir, "missing.bin"))
            print("[PASS] DOWNLOAD through curl reports an error response and removes the partial file")

            marker = os.path.join(curl_dir, "injected")
            try:
                curl_downloader.download_with_wget(f"{base_url}/x; touch {marker}", curl_dir, "x")
            except ValueError:
                pass
            assert not os.path.exists(marker)
            print("[PASS] DOWNLOAD through curl does not run shell metacharacters in the link")

            # With a proxy set, loopback must go through it too (no_proxy empty)
            proxied = WebDownloader()
            proxied.set_download_proxy(http_proxy=dead_proxy, no_proxy="")
            try:
                proxied.download_with_wget(f"{base_url}/artifact.bin", curl_dir, "p.bin")
                raise RuntimeError("expected failure through a dead proxy")
            except ValueError as err:
                assert "curl exit status 7" in str(err), err
            print("[PASS] SET DOWNLOAD PROXY routes a curl DOWNLOAD through the proxy")
            try:
                WebDownloader().download_with_wget(f"{base_url}/artifact.bin", curl_dir, "p.bin",
                                                   proxy=dead_proxy)
                raise RuntimeError("expected failure through a dead proxy")
            except ValueError as err:
                assert "curl exit status 7" in str(err), err
            print("[PASS] the proxy argument routes one curl DOWNLOAD through the proxy")

            bypass = WebDownloader()
            bypass.set_download_proxy(http_proxy=dead_proxy, no_proxy="127.0.0.1")
            assert bypass.download_with_wget(
                f"{base_url}/artifact.bin", curl_dir, "b.bin") == expected_md5
            print("[PASS] no_proxy lets a curl DOWNLOAD bypass the proxy")
        server.shutdown()
        server.server_close()
    else:
        print("[SKIP] curl is not installed: the Windows download path was not run")

    print("\nAll WebDownloader checks passed")
