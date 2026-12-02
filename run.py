#!/usr/bin/env python3
"""
Start TasteTrail.

    python run.py                 start the site and open it in your browser
    python run.py --port 8001     use another port
    python run.py --no-browser    do not open the browser
    python run.py --reload        restart automatically when you edit code (for development)
"""
import argparse
import importlib.util
import shutil
import socket
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIRED_PACKAGES = {          # import name -> pip name
    "fastapi": "fastapi", "uvicorn": "uvicorn", "jinja2": "Jinja2",
    "requests": "requests", "dotenv": "python-dotenv",
}


def fail(message: str) -> None:
    print(f"\n  {message}\n")
    sys.exit(1)


def check_python() -> None:
    if sys.version_info < (3, 10):
        fail(f"TasteTrail needs Python 3.10 or newer (you have {sys.version.split()[0]}). "
             "Install a newer Python from python.org and try again.")


def check_packages() -> None:
    missing = [pip for module, pip in REQUIRED_PACKAGES.items() if importlib.util.find_spec(module) is None]
    if missing:
        fail("Some packages are missing: " + ", ".join(missing) + ".\n"
             "  Install everything with:   pip install -r requirements.txt\n"
             "  (If you use a virtual environment, activate it first.)")


def ensure_env_file() -> None:
    """First run: create .env from .env.example so there is a file to put your keys in."""
    env_file, example = ROOT / ".env", ROOT / ".env.example"
    if not env_file.exists() and example.exists():
        shutil.copyfile(example, env_file)
        print("  Created .env from .env.example. Every key is optional: add them later to unlock more features.")


def port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex((host, port)) != 0


def feature_summary() -> list[str]:
    """What is switched on, so you can see at a glance whether your keys were picked up."""
    from app import config            # loads .env

    def has(name: str) -> bool:
        return bool(config.env_str(name))

    def row(label: str, on: bool, hint: str) -> str:
        return f"  [{'on ' if on else 'off'}] {label}" + ("" if on else f"   ({hint})")

    return [
        row("Restaurant search (OpenStreetMap)", True, ""),
        row("Customer reviews and ranking", has("OPENWEBNINJA_API_KEY"), "add OPENWEBNINJA_API_KEY"),
        row("Web ratings + occasion recommendations", has("TAVILY_API_KEY") and has("GROQ_API_KEY"),
            "add TAVILY_API_KEY and GROQ_API_KEY"),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Start TasteTrail.")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="port to listen on (default 8000)")
    parser.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args()

    check_python()
    check_packages()
    ensure_env_file()
    sys.path.insert(0, str(ROOT))

    if not port_is_free(args.host, args.port):
        fail(f"Port {args.port} is already in use (is TasteTrail already running?).\n"
             f"  Close the other one, or pick another port:   python run.py --port {args.port + 1}")

    url = f"http://{args.host}:{args.port}"
    print("\n  TasteTrail Restaurant Finder")
    print("  " + "-" * 40)
    for line in feature_summary():
        print(line)
    print(f"\n  Open {url}   (Ctrl+C to stop)\n")

    if not args.no_browser and not args.reload:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()

    import uvicorn
    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload, app_dir=str(ROOT))


if __name__ == "__main__":
    main()
