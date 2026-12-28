"""
Build the web page in dist/web, and with --serve also open it in the browser.

    python web/build.py --serve

The page runs the calculations of pcie_eq in the browser, with Pyodide. It needs no server except for the files.
"""

import argparse
import shutil
import webbrowser
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_WEB = Path(__file__).resolve().parent
_ROOT = _WEB.parent
OUTPUT = _ROOT / "dist" / "web"


def build(output=OUTPUT):
    """Write the page to an empty or new folder. Python code goes into one file, without the desktop interface."""
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(_WEB / "static", output)
    with zipfile.ZipFile(output / "python.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for folder in (_ROOT / "pcie_eq", _WEB / "webapp"):
            for path in sorted(folder.glob("*.py")):
                archive.write(path, f"{folder.name}/{path.name}")
    return output


class _Handler(SimpleHTTPRequestHandler):
    # Windows can have another type for .js, and browsers then refuse to run it.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description="Build the web page.")
    parser.add_argument("--serve", action="store_true", help="show the page in the browser, until Ctrl+C is pressed")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="with --serve, do not open a browser")
    options = parser.parse_args()
    output = build()
    print(f"Built {output}")
    if options.serve:
        # Only this computer can reach the page.
        with ThreadingHTTPServer(("127.0.0.1", options.port), partial(_Handler, directory=str(output))) as server:
            address = f"http://127.0.0.1:{options.port}/"
            print(f"{address}  (Ctrl+C stops it)", flush=True)
            if not options.no_browser:
                webbrowser.open(address)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
