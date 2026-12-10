import os
import platform
import subprocess
import threading
import time
from pathlib import Path
import asyncio
import json
import websockets
import psutil
import requests
import base64
import time
import urllib

from .config import get_settings
from .utils import cint, random_string, get_app_url as get_host_url

"""Locate, download and set up the bundled headless-Chromium binary.

Moved out of ``utils.print_utils`` since these helpers are not specific to
PDF/print — they provision the Chromium executable used by the whole
``utils.chromium`` stack (PDF generation, previews, scraping).
"""

import os

import click

BASE_DIR = Path(__file__).resolve().parent.parent


EXECUTABLE_PATHS = {
    "linux": ["chrome-linux", "headless_shell"],
    "darwin": ["chrome-mac", "headless_shell"],
    "windows": ["chrome-win", "headless_shell.exe"],
}

class ValidationError(Exception):
    pass


def setup_chromium():
    """Setup Chromium at the bench level."""
    # Load Chromium version from app_settings or use default

    try:
        executable = find_or_download_chromium_executable()
        click.echo(f"Chromium is already set up at {executable}")
    except Exception as e:
        click.echo(f"Failed to setup Chromium: {e}")
        raise RuntimeError(f"Failed to setup Chromium: {e}")
    return executable


def find_or_download_chromium_executable():
    """Finds the Chromium executable or downloads if not found."""
    import platform
    import shutil
    from pathlib import Path

    if chromium_path := shutil.which(get_settings().get("chromium_path", "")):
        return chromium_path

    """Determine the path to the Chromium executable."""
    chromium_dir = os.path.join(BASE_DIR, "chromium")

    platform_name = platform.system().lower()

    executable_name = EXECUTABLE_PATHS.get(platform_name)
    if not executable_name:
        raise RuntimeError(f"Chromium is not supported on this platform: {platform_name}")

    # Construct the full path to the executable
    exec_path = Path(chromium_dir).joinpath(*executable_name)
    if not exec_path.exists():
        click.echo("Chromium is not available. downloading...")
        download_chromium()
    else:
        make_chromium_executable(str(exec_path))

    if not exec_path.exists():
        click.echo("Error while downloading chrome")

    return str(exec_path)


def download_chromium():
    import platform
    import shutil
    import zipfile

    import requests

    """Download and extract Chromium for the specific version at the bench level."""
    chromium_dir = os.path.join(BASE_DIR, "chromium")

    # Remove old Chromium directory if it exists
    if os.path.exists(chromium_dir):
        click.echo("Removing old Chromium directory...")
        shutil.rmtree(chromium_dir, ignore_errors=True)

    os.makedirs(chromium_dir, exist_ok=True)

    download_url = get_chromium_download_url()
    file_name = os.path.basename(download_url)
    zip_path = os.path.join(chromium_dir, file_name)

    try:
        click.echo(f"Downloading Chromium from {download_url}...")
        # playwright's requires a user agent
        headers = {"User-Agent": "Wget/1.21.1"}
        with requests.get(download_url, stream=True, timeout=(10, 60), headers=headers) as r:
            r.raise_for_status()  # Raise an error for bad status codes
            total_size = int(r.headers.get("content-length", 0))  # Get total file size
            with (
                click.progressbar(length=total_size, label="Downloading Chromium") as bar,
                # zip_path is bench-internal (<bench>/chromium/<basename of download url>), not user input.
                # nosemgrep: frappe-semgrep-rules.rules.security.frappe-security-file-traversal
                open(zip_path, "wb") as f,
            ):
                for chunk in r.iter_content(chunk_size=65536):
                    f.write(chunk)
                    bar.update(len(chunk))

        click.echo("Extracting Chromium...")
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(chromium_dir)

        if os.path.exists(zip_path):
            os.remove(zip_path)

        # There should be only one directory
        # Ensure the correct directory is renamed
        extracted = os.listdir(chromium_dir)[0]
        executable_path = EXECUTABLE_PATHS[platform.system().lower()]
        chrome_folder_name = executable_path[0]

        if extracted != chrome_folder_name:
            extracted_dir = os.path.join(chromium_dir, extracted)
            renamed_dir = os.path.join(chromium_dir, chrome_folder_name)
            if os.path.exists(extracted_dir):
                click.echo(f"Renaming {extracted_dir} to {renamed_dir}")
                os.rename(extracted_dir, renamed_dir)
            else:
                raise RuntimeError(f"Failed to rename extracted directory. Expected {chrome_folder_name}.")
            if os.path.exists(renamed_dir):
                executable_shell = os.path.join(renamed_dir, "chrome-headless-shell")
                if os.path.exists(executable_shell):
                    os.rename(executable_shell, os.path.join(renamed_dir, "headless_shell"))
                else:
                    raise RuntimeError("Failed to rename executable. Expected chrome-headless-shell.")

        # zipfile.extractall() does not restore permissions, so the binary always needs a chmod.
        # Keep this outside the rename branch: the linux-arm64 build already extracts to
        # chrome-linux/headless_shell and would otherwise be left non-executable.
        make_chromium_executable(os.path.join(chromium_dir, *executable_path))

        click.echo(f"Chromium is ready to use at: {chromium_dir}")
    except requests.Timeout:
        click.echo("Download timed out. Check your internet connection.")
        raise RuntimeError("Download timed out.")
    except requests.ConnectionError:
        click.echo("Failed to connect to Chromium download server.")
        raise RuntimeError("Connection error.")
    except requests.RequestException as e:
        click.echo(f"Failed to download Chromium: {e}")
        raise RuntimeError(f"Failed to download Chromium: {e}")
    except zipfile.BadZipFile as e:
        click.echo(f"Failed to extract Chromium: {e}")
        raise RuntimeError(f"Failed to extract Chromium: {e}")


def get_chromium_download_url():
    # Avoid this unless it is going to run on a single type of platform and you have the correct binary hosted.
    app_settings = get_settings()

    chrome_download_url = app_settings.chromium_download_url

    if chrome_download_url:
        return chrome_download_url

    """
    We are going to use chrome-for-testing builds but unfortunately it doesn't have linux arm64 https://github.com/GoogleChromeLabs/chrome-for-testing/issues/1
    so we will use playwright's fallback builds for linux arm64
    TODO: we will also use the fallback builds for windows arm
    https://community.arm.com/arm-community-blogs/b/tools-software-ides-blog/posts/native-chromium-builds-windows-on-arm
    """
    """
    To find the CHROME_VERSION AND CHROME_FALLBACK_VERSION, follow these steps:
    1. Visit the GitHub Actions page for Playwright: https://github.com/microsoft/playwright/actions/workflows/roll_browser_into_playwright.yml
    2. Open the latest job run.
    3. Navigate to the "Roll to New Browser Version" step.
    4. In the logs, look for a line similar to:
        Downloading Chromium 133.0.6943.16 (playwright build v1155)
        Here, the first number (e.g., 133.0.6943.16) is the CHROME_VERSION, and the second number (e.g., 1155) is the CHROME_FALLBACK_VERSION.
    """
    # Using Google's chrome-for-testing-public builds for most platforms. (close to end user experience)
    # For Linux ARM64, we use Playwright's Chromium builds due to the lack of official support.

    download_path = {
        "linux64": "%s/linux64/chrome-headless-shell-linux64.zip",
        "mac-arm64": "%s/mac-arm64/chrome-headless-shell-mac-arm64.zip",
        "mac-x64": "%s/mac-x64/chrome-headless-shell-mac-x64.zip",
        "win32": "%s/win32/chrome-headless-shell-win32.zip",
        "win64": "%s/win64/chrome-headless-shell-win64.zip",
    }
    linux_arm_download_path = {
        "ubuntu20.04-arm64": "%s/chromium-headless-shell-linux-arm64.zip",
        "ubuntu22.04-arm64": "%s/chromium-headless-shell-linux-arm64.zip",
        "ubuntu24.04-arm64": "%s/chromium-headless-shell-linux-arm64.zip",
        "debian11-arm64": "%s/chromium-headless-shell-linux-arm64.zip",
        "debian12-arm64": "%s/chromium-headless-shell-linux-arm64.zip",
    }

    platform_key = calculate_platform()

    version = "133.0.6943.35"
    playwright_build_version = "1157"

    base_url = "https://storage.googleapis.com/chrome-for-testing-public/"
    playwright_base_url = "https://cdn.playwright.dev/dbazure/download/playwright/builds/chromium/"

    # Overwrite with values from app_settings ( escape hatch )
    version = app_settings.chromium_version or version
    playwright_build_version = app_settings.playwright_chromium_version or playwright_build_version
    # make sure that you have all required flavours at correct urls
    base_url = app_settings.chromium_download_base_url or base_url
    playwright_base_url = app_settings.playwright_chromium_download_base_url or playwright_base_url

    if platform_key in download_path:
        relative_path = download_path[platform_key]
    elif platform_key in linux_arm_download_path:
        version = playwright_build_version
        base_url = playwright_base_url
        relative_path = linux_arm_download_path[platform_key]
    else:
        raise ValidationError(
            f"No download path configured or Chromium download not available for platform: {platform_key}"
        )

    return f"{base_url}{relative_path % version}"


def make_chromium_executable(executable):
    """Make the Chromium executable."""
    if os.path.exists(executable):
        # check if the file is executable
        if os.access(executable, os.X_OK):
            click.echo(f"Chromium executable is already executable: {executable}")
            return
        click.echo(f"Making Chromium executable: {executable}")
        os.chmod(executable, 0o755)  # Set executable permissions
        click.echo(f"Chromium executable permissions set: {executable}")
    else:
        raise RuntimeError(f"Chromium executable not found: {executable}.")


def calculate_platform():
    """
    Determines the host platform and returns it as a string.
    Includes logic for Linux ARM, Linux x64, macOS (Intel and ARM), and Windows (32-bit and 64-bit).

    Returns:
            str: The detected platform string (e.g., 'linux64', 'mac-arm64', etc.).
    """
    import platform

    system = platform.system().lower()
    arch = platform.machine().lower()

    # Handle Linux ARM-specific logic
    if system == "linux" and arch == "aarch64":
        distro_info = get_linux_distribution_info()
        distro_id = distro_info.get("id", "")
        version = distro_info.get("version", "")
        major_version = int(version.split(".")[0]) if version else 0

        if distro_id == "ubuntu":
            if major_version < 20:
                return "ubuntu18.04-arm64"
            if major_version < 22:
                return "ubuntu20.04-arm64"
            if major_version < 24:
                return "ubuntu22.04-arm64"
            if major_version < 26:
                return "ubuntu24.04-arm64"
            return "<unknown>"

        if distro_id in ["debian", "raspbian"]:
            if major_version < 11:
                return "debian10-arm64"
            if major_version < 12:
                return "debian11-arm64"
            return "debian12-arm64"
        return "<unknown>"

    # Handle other platforms
    elif system == "linux" and arch == "x86_64":
        return "linux64"
    elif system == "darwin" and arch == "arm64":
        return "mac-arm64"
    elif system == "darwin" and arch == "x86_64":
        return "mac-x64"
    elif system == "windows" and arch == "x86":
        return "win32"
    elif system == "windows" and arch == "x86_64":
        return "win64"

    return "<unknown>"


def get_linux_distribution_info():
    # not tested
    """Retrieve Linux distribution information using the `distro` library."""
    try:
        import distro
    except ImportError:
        return {"id": "", "version": ""}

    return {"id": distro.id().lower(), "version": distro.version()}


class ChromiumManager:
    _instance = None
    # Serializes obtain/register/teardown under threaded serving: without it,
    # one request's per-request teardown can terminate the chromium another
    # request obtained but hasn't registered a browser on yet.
    _lock = threading.RLock()

    @classmethod
    def acquire(cls):
        """Return (manager, token) with the token already registered, atomically.

        Holding a registered token keeps _close_browser from tearing chromium
        down while this request is using it."""
        with cls._lock:
            manager = cls()
            token = random_string(10)
            manager.add_browser(token)
            return manager, token

    def release(self, token):
        """Deregister the token and tear chromium down if nobody else holds one."""
        with ChromiumManager._lock:
            self.remove_browser(token)
            self._close_browser()

    def add_browser(self, browser):
        self._browsers.append(browser)

    def remove_browser(self, browser):
        if browser in self._browsers:
            self._browsers.remove(browser)

    def __new__(cls):
        # Rebuild singleton when chromium subprocess is missing or has exited.
        # subprocess.Popen stays truthy after the underlying process dies, so
        # `not cls._instance._chromium_process` never trips — use poll() instead.
        if (
            cls._instance is None
            or cls._instance._chromium_process is None
            or cls._instance._chromium_process.poll() is not None
        ):
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """Initialize only once."""
        if hasattr(self, "_initialized"):  # Prevent multiple initializations
            return
        self._initialized = True  # Mark as initialized

        self._browsers = []
        self._chromium_process = None
        self._chromium_path = None
        self._devtools_url = None
        self._initialize_chromium()

    def _initialize_chromium(self):
        # ideally browser is initailized from before request hook.
        # if _chromium_process is not available then initialize it.
        if self._chromium_process:
            return
        # get site config and load chromium settings.
        app_settings = get_settings()

        # only when we want to chromium on separate docker / server ( not implemented/tested yet )
        self.CHROMIUM_WEBSOCKET_URL = app_settings.chromium_websocket_url or ""
        if self.CHROMIUM_WEBSOCKET_URL:
            print("PDF: Using external chromium websocket url. Make sure it is accessible.")
            self._devtools_url = self.CHROMIUM_WEBSOCKET_URL
            return

        """
        Number of allowed open websocket connections to chromium.
        This number will basically define how many concurrent requests can be handled by one chromium instance.
        #TODO: Implement/Modify logic to handle multiple chromium instance in one class / per worker. currently we are starting one chromium.
        """
        self.CHROME_OPEN_CONNECTIONS = app_settings.chromium_max_concurrent or 1
        # if we want to use persistent ( long running ) chromium for all sites.
        # current approch starts chrome per worker process.
        # TODO: Better Implement logic to support for persistent chrome proccess.
        self.USE_PERSISTENT_CHROMIUM = app_settings.use_persistent_chromium or False
        #  time to wait for chromium to start and provide dev tools url used in _set_devtools_url.
        self.START_TIMEOUT = app_settings.chromium_start_timeout or 3
        # Allow a single PDF request to opt into interactive Chromium debugging in developer mode only.
        self.debug_mode = app_settings.developer_mode

        self._chromium_path = find_or_download_chromium_executable()
        if self._verify_chromium_installation():
            if not self._devtools_url:
                self.start_chromium_process(debug=self.debug_mode)

    def _verify_chromium_installation(self):
        """Ensures Chromium is available and executable, raising clearer errors if not."""
        if not os.path.exists(self._chromium_path):
            raise ValidationError(
                f"Chromium not available at the specified path. Please check the path: {self._chromium_path}"
            )
        if not os.access(self._chromium_path, os.X_OK):
            raise ValidationError(f"Chromium not executable at {self._chromium_path}")
        return True

    def start_chromium_process(self, debug=False):
        """
        Launches Chromium in headless mode with robust logging and error handling.
        chrome switches
        https://peter.sh/experiments/chromium-command-line-switches/

        NOTE: dbus issue in docker
        https://source.chromium.org/chromium/chromium/src/+/main:content/app/content_main.cc;l=229-241?q=DBUS_SESSION_BUS_ADDRESS&ss=chromium
        """
        self._reap_orphaned_chromium()
        try:
            if debug:
                command_args = [
                    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",  # path to locally installed chrome browser for debugging.
                    "--remote-debugging-port=0",
                    "--user-data-dir=/tmp/chromium-{}-user-data".format(
                        get_settings().app_url + random_string(10)
                    ),
                    "--disable-gpu",
                    "--no-sandbox",
                    "--no-first-run",
                    "",
                ]
            else:
                command_args = [
                    self._chromium_path,
                    # 0 will automatically select a random open port from the ephemeral port range.
                    "--remote-debugging-port=0",
                    "--disable-gpu",  # GPU is not available in production environment.
                    "--disable-field-trial-config",
                    "--disable-background-networking",
                    "--disable-background-timer-throttling",
                    "--disable-backgrounding-occluded-windows",
                    "--disable-back-forward-cache",
                    "--disable-breakpad",
                    "--disable-client-side-phishing-detection",
                    "--disable-component-extensions-with-background-pages",
                    "--disable-component-update",
                    "--no-default-browser-check",
                    "--disable-default-apps",
                    "--disable-dev-shm-usage",
                    "--disable-extensions",
                    "--disable-features=ImprovedCookieControls,LazyFrameLoading,GlobalMediaControls,DestroyProfileOnBrowserClose,MediaRouter,DialMediaRouteProvider,AcceptCHFrame,AutoExpandDetailsElement,CertificateTransparencyComponentUpdater,AvoidUnnecessaryBeforeUnloadCheckSync,Translate,HttpsUpgrades,PaintHolding,ThirdPartyStoragePartitioning,LensOverlay,PlzDedicatedWorker",
                    "--allow-pre-commit-input",
                    "--disable-hang-monitor",
                    "--disable-ipc-flooding-protection",
                    "--disable-popup-blocking",
                    "--disable-prompt-on-repost",
                    "--disable-renderer-backgrounding",
                    "--force-color-profile=srgb",
                    "--metrics-recording-only",
                    "--no-first-run",
                    "--password-store=basic",
                    "--use-mock-keychain",
                    "--no-service-autorun",
                    "--export-tagged-pdf",
                    "--disable-search-engine-choice-screen",
                    "--unsafely-disable-devtools-self-xss-warnings",
                    "--enable-use-zoom-for-dsf=false",
                    "--use-angle",
                    "--headless",
                    "--hide-scrollbars",
                    "--mute-audio",
                    "--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4",
                    "--no-sandbox",
                    "--no-startup-window",
                    # related to HeadlessExperimental flag enable when Implement Deterministic rendering. check page class for more info.
                    # "--enable-surface-synchronization",
                    # "--run-all-compositor-stages-before-draw",
                    # "--disable-threaded-animation",
                    # "--disable-threaded-scrolling",
                    # "--disable-checker-imaging",
                ]

            self._start_chromium_process(command_args)

        except Exception as e:
            print(f"Error starting Chromium: {e}")
            raise ValidationError("Could not start Chromium. Check logs for details.")

    # Apply the decorator to monitor Chromium subprocess usage for development / debugging purposes.
    # it will print and write usage data to a file ( defaults to chrome_process_usage.json).
    # from print_designer.pdf_generator.monitor_subprocess import monitor_subprocess_usage
    # @monitor_subprocess_usage(interval=0.1)
    def _start_chromium_process(self, command_args):
        # stdout is never read, and an unread PIPE fills the OS buffer and blocks
        # chromium on write; stderr is drained after the DevTools URL is captured.
        if platform.system().lower() == "windows":
            # hide cmd window
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE
            self._chromium_process = subprocess.Popen(
                command_args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                errors="replace",
                startupinfo=startupinfo,
                text=True,
            )
        else:
            self._chromium_process = subprocess.Popen(
                command_args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace"
            )
        return self._chromium_process

    def _reap_orphaned_chromium(self):
        """Kill chromium processes leaked by dead workers.

        Cleanup normally happens in the caller's `finally`, but a worker killed
        mid-render (dev auto-reload, SIGKILL, crash) never runs it and its
        chromium survives forever. Such processes are reparented to init/launchd
        (ppid 1), so kill anything running this bench's chromium binary whose
        parent is gone before starting a new one.
        """
        chromium_path = os.path.realpath(self._chromium_path)
        for proc in psutil.process_iter(["exe", "ppid", "cmdline"]):
            try:
                if (
                    proc.info["ppid"] == 1
                    and proc.info["exe"] == chromium_path
                    and "--headless" in (proc.info["cmdline"] or [])
                ):
                    for child in proc.children(recursive=True):
                        child.kill()
                    proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    def _set_devtools_url(self):
        """
        Monitor Chromium's stderr for the DevTools WebSocket URL
        ----------------
        other approch: if we choose port using find_available_port we can avoid this entirely and fetch_devtools_url() method.

        NOTE:	1) in current approch output to stderr is pretty consistent.
                        2) other approch may seem reliable but it is slow compared to this in testing.

        TODO:
        final approch can be decided later after testing in production.
        """
        stderr = self._chromium_process.stderr
        start_time = time.time()
        output = []

        while time.time() - start_time < self.START_TIMEOUT:
            # Read a single line from stderr and check if it contains the DevTools URL.
            # Not using select() because it is not supported on Windows for non-socket file descriptors.
            line = stderr.readline()
            if not line:
                break
            output.append(line)
            # not sure if "DevTools listening on" is consistent in all chromium versions.
            if "DevTools listening on" in line:
                url_start = line.find("ws://")
                if url_start != -1:
                    self._devtools_url = line[url_start:].strip()
                    break

        if self._devtools_url:
            self._drain_stderr(stderr)
            return

        self._raise_start_failure(output)

    def _drain_stderr(self, stderr):
        """Keep reading chromium's stderr for the rest of its lifetime.

        Nothing consumes it after the DevTools URL line, and a chatty chromium
        (GPU fallback spam, broken resources) blocks on write once the ~64KB
        pipe buffer fills, hanging the render."""
        threading.Thread(target=stderr.read, daemon=True).start()

    def _raise_start_failure(self, output):
        """Report why Chromium never handed us a DevTools URL, quoting its own stderr.

        stderr reaching EOF races the process becoming reapable, so give a dead Chromium
        a moment to be collected rather than misreporting it as a live one.
        """
        try:
            exit_code = self._chromium_process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            exit_code = None
        chromium_output = "".join(output).strip() or "<no output on stderr>"

        if exit_code is None:
            self._chromium_process.terminate()
            raise TimeoutError(
                f"Chromium did not report a DevTools URL within {self.START_TIMEOUT}s. "
                f"Raise `chromium_start_timeout` in site config if this machine is slow.\n"
                f"Chromium output:\n{chromium_output}"
            )

        raise RuntimeError(
            f"Chromium exited with code {exit_code} before reporting a DevTools URL.\n"
            f"Chromium output:\n{chromium_output}"
        )

    def _close_browser(self):
        """
        Close the headless Chromium browser.
        """
        with ChromiumManager._lock:
            self._close_browser_locked()

    def _close_browser_locked(self):
        if self._browsers:
            print("Cannot close Chromium as there are active browser instances.")
            return
        if getattr(self, "USE_PERSISTENT_CHROMIUM", False):
            return
        if self._chromium_process:
            self._chromium_process.terminate()
            try:
                self._chromium_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._chromium_process.kill()
                self._chromium_process.wait()
        ChromiumManager._instance = None
        self._chromium_process = None
        self._devtools_url = None
        print("Headless Chromium closed successfully.")

    def detach_debug_browser(self):
        """
        Detach the generator from an interactive debug Chromium process.

        This keeps the debug browser window available for inspection, while ensuring
        the next PDF request starts with a fresh generator/process instead of reusing
        the old debug session.
        """
        ChromiumManager._instance = None
        self._initialized = False
        self._chromium_process = None
        self._devtools_url = None

    # not used anywhere in the code. read _set_devtools_url for more info.  useful in case we want to take different approch to fetch devtools url.
    def fetch_devtools_url(self, port):
        if not port:
            return None
        url = f"http://127.0.0.1:{port}/json/version"
        try:
            response = requests.get(url)
            response.raise_for_status()  # Raise an exception for HTTP errors
            response_data = response.json()
            return response_data["webSocketDebuggerUrl"].strip()
        except requests.ConnectionError:
            print(
                f"Failed to connect to the Chrome DevTools Protocol. Is Chrome running with --remote-debugging-port={port}"
            )
        except requests.RequestException as e:
            print(f"An error occurred: {e}")
        return None

class Page:
    def __init__(self, session, browser_context_id, page_type):
        self.session = session
        result, error = self.session.send(
            "Target.createTarget", {"url": "", "browserContextId": browser_context_id}
        )
        if error:
            print(f"Error creating new page: {error}")

        self.target_id = result["targetId"]
        self.type = page_type
        result, error = self.session.send(
            "Target.attachToTarget", {"targetId": self.target_id, "flatten": True}
        )
        if error:
            raise RuntimeError(f"Error attaching to target: {error}")
        self.session_id = result["sessionId"]
        self.send("Page.enable")
        self.frame_id = None
        self.get_frame_id_on_demand()
        self.set_media_emulation("print")
        # self.set_cookies()
        self.options = {}

    # TODO: make send to return future and don't wait for it by default.
    def send(self, method, params=None, return_future=False):
        if params is None:
            params = {}
        return self.session.send(method, params, self.session_id, return_future)

    def get_frame_id_on_demand(self):
        if self.frame_id:
            return self.frame_id
        try:
            result, error = self.send("Page.getFrameTree")
            if error:
                raise RuntimeError(f"Error fetching frameId: {error}")
            frame_tree = result["frameTree"]
            frame = frame_tree["frame"]
            self.frame_id = frame["id"]
            return self.frame_id
        except Exception as e:
            print(f"Error fetching frameId: {str(e)}")
            raise

    def _ensure_frame_id(self):
        if not self.frame_id:
            self.get_frame_id_on_demand()
        return self.frame_id

    def set_media_emulation(self, media_type: str = "print"):
        """Set media emulation for the page."""
        return self.send("Emulation.setEmulatedMedia", {"media": media_type})

    # def set_cookies(self):
    #     if frappe.session and frappe.session.sid and hasattr(frappe.local, "request"):
    #         domain = frappe.utils.get_host_name().split(":", 1)[0]
    #         cookie = {
    #             "name": "sid",
    #             "value": frappe.session.sid,
    #             "domain": domain,
    #             "sameSite": "Strict",
    #         }
    #         _result, error = self.send("Network.enable")
    #         if error:
    #             raise RuntimeError(f"Error enabling network: {error}")
    #         _result, error = self.send("Network.setCookie", cookie)
    #         if error:
    #             raise RuntimeError(f"Error setting cookie: {error}")
    #         _result, error = self.send("Network.disable")
    #         if error:
    #             raise RuntimeError(f"Error disabling network: {error}")

    def intercept_request_and_fulfill(self, url_pattern):
        """Starts intercepting network requests for the given target_id and URL pattern."""
        data = {}

        def on_request_paused_event(future, response):
            """Callback for when a request is paused (intercepted)."""
            params = response.get("params")
            if params and params.get("requestId"):
                data["request_id"] = params["requestId"]
                if not future.done():
                    future.set_result(data["request_id"])

        # Start listening for requestPaused event
        event = self.session.start_listener(
            "Fetch.requestPaused", on_request_paused_event, self.session_id, self.target_id, self.frame_id
        )

        # Enable request interception for the specified URL pattern
        self.session.send("Fetch.enable", {"patterns": [{"urlPattern": url_pattern}]})

        def intercept_and_fulfill():
            self.session.wait_for_event(event)
            self.session.send(
                "Fetch.fulfillRequest",
                {"requestId": event[1].result(), "responseCode": 200},
                return_future=True,
            )
            self.session.remove_listener("Fetch.requestPaused", event)

        return intercept_and_fulfill

    # def intercept_request_for_local_resources(self, url_pattern="*"):
    #     """Starts intercepting network requests for the given target_id and URL pattern."""
    #     import os

    #     data = {}

    #     bench_sites = os.path.abspath(os.path.join(frappe.utils.get_bench_path(), "sites"))
    #     asset_path = os.path.abspath(os.path.join(bench_sites, "assets"))
    #     site_public_root = os.path.realpath(frappe.utils.get_site_path("public"))
    #     site_private_files_root = os.path.realpath(frappe.utils.get_site_path("private/files"))

    #     def on_request_paused_event(future, response):
    #         """Callback for when a request is paused (intercepted)."""
    #         params = response.get("params")
    #         if params and params.get("requestId"):
    #             data["request_id"] = params["requestId"]
    #             url = params["request"]["url"]

    #             if isinstance(url, str) and url.startswith(get_host_url()):
    #                 parsed = urllib.parse.urlparse(url)
    #                 clean_path = urllib.parse.unquote(parsed.path).lstrip("/")
    #                 query_params = urllib.parse.parse_qs(parsed.query)

    #                 if clean_path.startswith("assets/"):
    #                     final_system_path = os.path.abspath(os.path.join(bench_sites, clean_path))
    #                     is_safe = os.path.commonpath([final_system_path, asset_path]) == asset_path
    #                 elif clean_path.startswith("private/files/"):
    #                     # Covers private files, but we need to check if the user has permission to read the file.
    #                     # Based on frappe.utils.response.download_private_file

    #                     can_read = False
    #                     if frappe.session.user == "Administrator":
    #                         can_read = True
    #                     elif frappe.session.user != "Guest":
    #                         # Determine whether the user has permission to read the file based on the fid in the query parameters.
    #                         # If missing, then all "File" documents with the same path will be checked for a match, which is less efficient.
    #                         # Normalize file_url to start with a leading slash for comparison.
    #                         fid: str | None = query_params.get("fid", [None])[0]
    #                         if find_file_by_url("/" + clean_path, name=fid):
    #                             can_read = True

    #                     # Resolve the final system path and check if it's within the site_private_files_root.
    #                     file_path = clean_path.removeprefix("private/files/")
    #                     final_system_path = os.path.realpath(os.path.join(site_private_files_root, file_path))
    #                     is_safe = can_read and (
    #                         os.path.commonpath([final_system_path, site_private_files_root])
    #                         == site_private_files_root
    #                     )
    #                 else:
    #                     # Covers files/, builder_assets/, etc... under public root.
    #                     final_system_path = os.path.realpath(os.path.join(site_public_root, clean_path))
    #                     is_safe = (
    #                         os.path.commonpath([final_system_path, site_public_root]) == site_public_root
    #                     )

    #                 if is_safe and os.path.isfile(final_system_path):
    #                     content = frappe.read_file(final_system_path, as_base64=True)
    #                     response_headers = []
    #                     # write logic to handle all file types as required
    #                     if clean_path.endswith(".svg"):
    #                         response_headers.append({"name": "Content-Type", "value": "image/svg+xml"})
    #                     if content:
    #                         self.session.send(
    #                             "Fetch.fulfillRequest",
    #                             {
    #                                 "requestId": data["request_id"],
    #                                 "responseCode": 200,  # actually hande the response code from the request
    #                                 "responseHeaders": response_headers,
    #                                 "body": content,
    #                             },
    #                             return_future=True,
    #                         )
    #                         return
    #                 elif clean_path:
    #                     self.session.send(
    #                         "Fetch.failRequest",
    #                         {"requestId": data["request_id"], "errorReason": "AccessDenied"},
    #                         return_future=True,
    #                     )
    #                     frappe.log_error(
    #                         title="Attempted Unauthorized File Access in PDF Generator",
    #                         message=f"Blocked access to: {clean_path} \nResolved Path to: {final_system_path}",
    #                     )
    #                     return
    #             self.session.send(
    #                 "Fetch.continueRequest",
    #                 {"requestId": data["request_id"]},
    #                 return_future=True,
    #             )

    #     # Start listening for requestPaused event
    #     self.session.start_listener(
    #         "Fetch.requestPaused", on_request_paused_event, self.session_id, self.target_id, self.frame_id
    #     )

    #     # Enable request interception for the specified URL pattern
    #     self.session.send("Fetch.enable", {"patterns": [{"urlPattern": url_pattern}]})

    def set_tab_url(self, url):
        """Navigate to a URL and fulfill the request with status code 200."""

        # Intercept and fulfill request with 200 status code
        wait_and_fulfill = self.intercept_request_and_fulfill(url)
        # Now, navigate after intercepting the request
        wait_start = self.wait_for_load(wait_for="load")
        page_navigate = self.send("Page.navigate", {"url": url}, return_future=True)
        wait_and_fulfill()

        def wait_for_navigate():
            self.session.wait_for_event(page_navigate, 3)
            wait_start()

        self.wait_for_navigate = wait_for_navigate

    def navigate(self, url, wait_for=None):
        """Really load a URL and wait for render (vs set_tab_url's empty-body stub)."""
        wait_start = self.wait_for_load(wait_for=wait_for or ["load", "DOMContentLoaded", "networkIdle"])
        _result, error = self.send("Page.navigate", {"url": url})
        if error:
            raise RuntimeError(f"Error navigating to URL: {error}")
        wait_start()

    def evaluate(self, expression, await_promise=False):
        self.send("Runtime.enable")
        result, error = self.send(
            "Runtime.evaluate", {"expression": expression, "awaitPromise": await_promise}
        )
        if error:
            # retry if error in 500ms for 3 times (just safe guard as i had few edge cases where it failed).
            # waiting for network is still slower than this.
            for _i in range(3):
                time.sleep(0.5)
                result, error = self.send(
                    "Runtime.evaluate", {"expression": expression, "awaitPromise": await_promise}
                )
                if not error:
                    break
            if error:
                self.send("Runtime.disable")
                raise RuntimeError(f"Error evaluating expression: {error}")

        self.send("Runtime.disable")
        return result

    # set wait_for to networkIdle if pdf is not rendering correctly.
    # if you face header Height to be incorrect as some external script is changing elements.
    # networkIdle is most stable option but make it a lot slower so avoiding for now. enable if not stable
    def set_content(self, html, wait_for=None):
        if not wait_for:
            wait_for = ["load", "DOMContentLoaded"]
        # self.intercept_request_for_local_resources()
        wait_start = self.wait_for_load(wait_for=wait_for)
        self.send("Page.setDocumentContent", {"frameId": self._ensure_frame_id(), "html": html})
        self.wait_for_set_content = wait_start

    def wait_for_load(self, wait_for, timeout=60):
        self.send("Page.setLifecycleEventsEnabled", {"enabled": True})
        status = {}
        if isinstance(wait_for, str):
            status[wait_for] = False
        if isinstance(wait_for, list):
            for event in wait_for:
                status[event] = False

        def on_lifecycle_event(future, response):
            params = response.get("params", {})
            if params.get("name") in status.keys():
                status[params.get("name")] = True
                if all(status.values()):
                    if not future.done():
                        future.set_result(response)

        event = self.session.start_listener(
            "Page.lifecycleEvent", on_lifecycle_event, self.session_id, self.target_id, self.frame_id
        )

        def start_wait():
            self.session.wait_for_event(event, timeout)
            self.session.remove_listener("Page.lifecycleEvent", event)

        return start_wait

    def get_element_height(self, selector="body"):
        # if not self.is_print_designer:
        #     selector = ".wrapper"

        # Primary: use the wrapper's own getBoundingClientRect().height.
        # With display:flow-root on .wrapper (chrome_pdf_header_footer.html) the BFC
        # guarantees floated children are included in the layout height, so this is
        # the correct rendered height.
        #
        # Fallback (height==0, e.g. unusual letterhead that defeats display:flow-root):
        # walk in-flow descendants and return the farthest bottom edge.
        # Absolutely/fixed-positioned descendants are skipped so they can't
        # inflate the measurement beyond the actual visual content.
        js = f"""(function() {{
            var wrapper = document.querySelector('{selector}');
            if (!wrapper) return 0;
            var h = wrapper.getBoundingClientRect().height;
            if (h > 0) return Math.ceil(h);
            var top = wrapper.getBoundingClientRect().top;
            var maxBottom = top;
            var nodes = wrapper.querySelectorAll('*');
            for (var i = 0; i < nodes.length; i++) {{
                var pos = window.getComputedStyle(nodes[i]).position;
                if (pos === 'absolute' || pos === 'fixed') continue;
                var b = nodes[i].getBoundingClientRect().bottom;
                if (b > maxBottom) maxBottom = b;
            }}
            return Math.ceil(maxBottom - top);
        }})()"""
        try:
            result = self.evaluate(js)
            height = result.get("result", {}).get("value", 0) or 0
        except Exception:
            # Fallback to DOM.getBoxModel if JS evaluation fails entirely
            try:
                self.send("DOM.enable")
                doc_result, _err = self.send("DOM.getDocument")
                doc_node_id = doc_result["root"]["nodeId"]
                result, _err = self.send("DOM.querySelector", {"nodeId": doc_node_id, "selector": selector})
                node_id = result["nodeId"]
                result, _err = self.send("DOM.getBoxModel", {"nodeId": node_id})
                height = result["model"]["height"]
            finally:
                self.send("DOM.disable")
        return height

    def add_page_size_css(self):
        width = str(self.options["paperWidth"]) + "in"
        height = str(self.options["paperHeight"]) + "in"
        marginLeft = str(self.options["marginLeft"]) + "in"
        marginRight = str(self.options["marginRight"]) + "in"
        marginTop = str(self.options["marginTop"]) + "in"
        marginBottom = str(self.options["marginBottom"]) + "in"

        # Enable DOM and CSS agents
        result, error = self.send("DOM.enable")
        if error:
            raise RuntimeError(f"Error enabling DOM: {error}")

        result, error = self.send("CSS.enable")
        if error:
            raise RuntimeError(f"Error enabling CSS: {error}")

        # Create a new stylesheet
        result, error = self.send("CSS.createStyleSheet", {"frameId": self._ensure_frame_id()})
        if error:
            raise RuntimeError(f"Error creating stylesheet: {error}")

        style_sheet_id = result["styleSheetId"]

        # Define the CSS rule for the page size
        css_rule = f"""
            @page {{
                size: {width} {height};
                margin: {marginTop} {marginRight} {marginBottom} {marginLeft};
            }}
        """

        # Apply the CSS rule to the created stylesheet
        result, error = self.send("CSS.setStyleSheetText", {"styleSheetId": style_sheet_id, "text": css_rule})

        if error:
            raise RuntimeError(f"Error setting stylesheet text: {error}")

        self.send("CSS.disable")
        self.send("DOM.disable")

    def set_device_metrics(self, width=1280, height=720, scale_factor=1):
        """Override viewport size for deterministic screenshot dimensions (default 1280x720)."""
        _result, error = self.send(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": scale_factor, "mobile": False},
        )
        if error:
            raise RuntimeError(f"Error setting device metrics: {error}")

    def capture_screenshot(self, image_format="jpeg", quality=30):
        """Screenshot the current viewport; returns raw image bytes."""
        params = {"format": image_format, "captureBeyondViewport": False}
        if image_format in ("jpeg", "webp"):  # quality is only valid for lossy formats
            params["quality"] = quality
        result, error = self.send("Page.captureScreenshot", params)
        if error:
            raise RuntimeError(f"Error capturing screenshot: {error}")
        return base64.b64decode(result["data"])

    def generate_pdf(self, wait_for_pdf=True, raw=False):
        self.add_page_size_css()
        if not wait_for_pdf:
            self.wait_for_pdf = self.send("Page.printToPDF", self.options, return_future=True)
            return

        result, error = self.send("Page.printToPDF", self.options)
        if error:
            raise RuntimeError(f"Error generating PDF: {error}")
        if "stream" not in result:
            raise ValueError("Stream handle not returned from Page.printToPDF")
        return self.get_pdf_from_stream(result["stream"], raw)

    def get_pdf_stream_id(self):
        # wait for the send task to complete; its result is the response future
        self.session.wait_for_event(self.wait_for_pdf)
        response_future = self.wait_for_pdf.result()
        # the task resolves when the command is *sent*, so also wait for the
        # Page.printToPDF response before reading the stream handle
        self.session.wait_for_event(response_future, timeout=30)
        if not response_future.done() or response_future.cancelled():
            raise RuntimeError("Timed out waiting for the Page.printToPDF response")
        response = response_future.result()
        stream_id = response["result"]["stream"]
        return stream_id

    def get_pdf_from_stream(self, stream_id, raw=False):
        from io import BytesIO

        from pypdf import PdfReader

        pdf_data = b""
        offset = 0
        while True:
            chunk_result, error = self.send("IO.read", {"handle": stream_id, "offset": offset, "size": 4096})
            if error:
                raise RuntimeError(f"Error reading PDF chunk: {error}")
            chunk_data = chunk_result["data"]
            # we don't use base64Encode option but added check anyway as it is one of the valid options.
            if chunk_result.get("base64Encoded", False):
                chunk_data = base64.b64decode(chunk_data)
            pdf_data += chunk_data
            offset += len(chunk_data)
            if chunk_result.get("eof", False):
                break

        _result, error = self.send("IO.close", {"handle": stream_id})
        if error:
            raise RuntimeError(f"Error closing PDF stream: {error}")

        if raw:
            return pdf_data

        return PdfReader(BytesIO(pdf_data))

    def close(self):
        self.session.send("Fetch.disable")
        _result, error = self.send("Target.closeTarget", {"targetId": self.target_id})
        if error:
            raise RuntimeError(f"Error closing target: {error}")

class CDPSocketClient:
    """
    Manages WebSocket communications with Chrome DevTools Protocol.
    Ensures robust error handling and consistent logging.
    """

    # Upper bound for any single CDP command. Generous — page loads and
    # printToPDF finish in seconds — but keeps a connected-yet-unresponsive
    # chromium (stuck renderer) from hanging the worker forever.
    COMMAND_TIMEOUT = 120

    def __init__(self, websocket_url):
        self.websocket_url = websocket_url
        self.connection = None
        self.message_id = 0
        self.pending_messages = {}
        self.listeners = {}
        self.listen_task = None
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

    def connect(self):
        """Open the WebSocket connection and start listening for messages."""
        self.loop.run_until_complete(self._connect())
        self.listen_task = self.loop.create_task(self._listen())

    async def _connect(self):
        try:
            self.connection = await websockets.connect(self.websocket_url, max_size=None)
        except Exception as e:
            print(f"Failed to connect to WebSocket: {str(e)}")
            raise

    async def _listen(self):
        try:
            async for message in self.connection:
                self._handle_message(json.loads(message))
        except Exception as e:
            print(f"WebSocket listening error:{str(e)}")
        finally:
            self._fail_pending_messages()

    def _fail_pending_messages(self):
        """Resolve every in-flight command with an error once the connection is gone.

        A caller blocked in run_until_complete on one of these futures would
        otherwise hang the worker forever when chromium crashes mid-command."""
        pending = {id(future): future for future in self.pending_messages.values()}
        self.pending_messages.clear()
        for future in pending.values():
            if not future.done():
                future.set_exception(
                    ConnectionError("Chromium CDP connection closed before a response was received")
                )

    def _handle_message(self, response):
        method = response.get("method")
        params = response.get("params", {})
        session_id = response.get("sessionId")
        target_id = params.get("targetId")
        frame_id = params.get("frameId")
        message_id = response.get("id")

        composite_key = (method, session_id, target_id, frame_id)

        # Handle responses with `id`
        if message_id and message_id in self.pending_messages:
            future = self.pending_messages.pop(message_id)
            if composite_key in self.pending_messages:
                self.pending_messages.pop(composite_key)
            if not future.done():
                future.set_result(response)

        # Handle responses without `id` using a composite key
        elif method:
            if composite_key in self.pending_messages:
                # print("matched using composite_key", composite_key)
                future = self.pending_messages.pop(composite_key)
                if not future.done():
                    future.set_result(response)

            if method in self.listeners:
                for callback, future, filters in self.listeners[method]:
                    # added not filters["key"] might cause cross talk between different sessions
                    if (
                        (not session_id or not filters["sessionId"] or filters["sessionId"] == session_id)
                        and (not target_id or not filters["targetId"] or filters["targetId"] == target_id)
                        and (not frame_id or not filters["frameId"] or filters["frameId"] == frame_id)
                    ):
                        callback(future, response)

    def disconnect(self):
        try:
            if self.listen_task:
                self.listen_task.cancel()
            self.loop.run_until_complete(self._disconnect())
            # Cancel all pending tasks before stopping the loop was causing degrading performance over time to not cancelled properly
            pending_tasks = [task for task in asyncio.all_tasks(self.loop) if not task.done()]
            for task in pending_tasks:
                task.cancel()
                try:
                    self.loop.run_until_complete(task)  # Ensure tasks finish before loop stops
                except asyncio.CancelledError:
                    pass  # Ignore cancellation errors
        except Exception as e:
            print(f"Error while disconnecting: {str(e)}")
            raise
        finally:
            self.loop.close()

    async def _disconnect(self):
        try:
            if self.connection:
                await self.connection.close()
            self.connection = None
        except Exception as e:
            print(
                f"Error during WebSocket disconnection:{str(e)}"
            )

    def send(self, method, params=None, session_id=None, return_future=False):
        if return_future:
            return asyncio.ensure_future(
                self._send(method, params, session_id, wait_future_fulfill=False), loop=self.loop
            )
        future = self.loop.run_until_complete(self._send(method, params, session_id))
        return self._destructure_response(future.result())

    async def _send(self, method, params=None, session_id=None, wait_future_fulfill=True):
        self.message_id += 1
        message_id = self.message_id
        message = {
            "id": message_id,
            "method": method,
            "params": params or {},
        }

        if session_id:
            message["sessionId"] = session_id

        if self.connection is None:
            raise RuntimeError("WebSocket connection is not open.")

        future = asyncio.Future()
        self.pending_messages[message_id] = future

        # Dynamically create the composite key
        if any(
            [
                method,
                session_id,
                params.get("targetId") if params else None,
                params.get("frameId") if params else None,
            ]
        ):
            composite_key = (
                method,
                session_id,
                params.get("targetId") if params else None,
                params.get("frameId") if params else None,
            )
            self.pending_messages[composite_key] = future

        await self.connection.send(json.dumps(message))
        if wait_future_fulfill:
            try:
                await asyncio.wait_for(future, self.COMMAND_TIMEOUT)
            except TimeoutError:
                self.pending_messages = {
                    key: value for key, value in self.pending_messages.items() if value is not future
                }
                raise TimeoutError(
                    f"Chromium did not respond to {method} within {self.COMMAND_TIMEOUT}s"
                ) from None
        return future

    def _destructure_response(self, response):
        """Destructure the response to extract useful information."""
        result = response.get("result", None)
        error = response.get("error", None)
        return result, error

    def start_listener(self, method, callback, session_id=None, target_id=None, frame_id=None):
        """Register a listener for a specific CDP event with optional filtering."""
        if method not in self.listeners:
            self.listeners[method] = []
        future = self.loop.create_future()

        event = (callback, future, {"sessionId": session_id, "targetId": target_id, "frameId": frame_id})
        if event not in self.listeners[method]:
            self.listeners[method].append(event)
        return event

    def wait_for_event(self, event, timeout=3):
        if type(event) is tuple:
            event = event[1]
        try:
            self.loop.run_until_complete(asyncio.wait_for(event, timeout))
        except TimeoutError as e:
            print(f"Timeout waiting for event: {str(e)}")

    def remove_listener(self, method, event):
        """Remove a listener for a specific CDP event."""
        self.listeners[method].remove(event)