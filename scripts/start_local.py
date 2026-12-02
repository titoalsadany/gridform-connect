"""Start this checkout on an available loopback port and open it when ready."""
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn


def open_when_ready(url):
    for _ in range(120):
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1) as response:
                if response.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(0.25)


def main():
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", 8000))
        except OSError:
            listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        print(f"GRIDFORM Projects: {url}   |   tito / 12345", flush=True)
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
        config = uvicorn.Config("gridform.api:create_app", factory=True, host="127.0.0.1", port=port)
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
