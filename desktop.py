import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import webview


def webview_storage_path() -> str:
    """Keep WebView2 localStorage (client_uid, UI state) persistent across restarts."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".local" / "share"
    path = root / "HIKDetectWeb" / "webview"
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def bind_fullscreen(window):
    # WebView2 changes the page, while pywebview owns the Windows frame.
    form = window.native
    previous_state = form.WindowState

    def sync_fullscreen(core, _):
        nonlocal previous_state
        if core.ContainsFullScreenElement == form.is_fullscreen:
            return
        if core.ContainsFullScreenElement:
            previous_state = form.WindowState
        window.toggle_fullscreen()
        if not form.is_fullscreen:
            form.WindowState = previous_state

    def on_ready(view, event):
        if event.IsSuccess:
            view.CoreWebView2.ContainsFullScreenElementChanged += sync_fullscreen

    form.webview.CoreWebView2InitializationCompleted += on_ready


if __name__ == "__main__":
    # ponytail: dev-only Vite URL; serve built assets from FastAPI when packaging.
    url = "http://127.0.0.1:5173/"
    try:
        with urlopen(url, timeout=3):
            pass
    except (URLError, TimeoutError) as error:
        raise SystemExit("Start Vite in frontend with npm run dev, then retry.") from error

    webview.settings["ALLOW_DOWNLOADS"] = True
    window = webview.create_window("HIK Detect", url, width=1100, height=760, min_size=(480, 400), maximized=True)
    window.events.before_show += bind_fullscreen
    webview.start(
        gui="edgechromium",
        private_mode=False,
        storage_path=webview_storage_path(),
        icon=str(Path(__file__).with_name("hik_detect.ico")),
    )
