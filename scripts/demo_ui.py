"""Run the credential-free gateway fixture and Streamlit console together."""
import argparse
import os
import signal
import subprocess
import sys


def stop(signum, frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8501, type=int)
    parser.add_argument("--api-port", default=8000, type=int)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, stop)
    env = {name: value for name, value in os.environ.items() if not name.startswith("ROUTER_")}
    env.update(ROUTER_API_KEY="demo-client", ROUTER_OPERATOR_KEY="demo-operator",
               ROUTER_UI_API_URL=f"http://127.0.0.1:{args.api_port}", ROUTER_DEMO_TIERS="1")
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
         "--port", str(args.api_port), "--no-access-log"], env=env,
    )
    ui = None
    try:
        ui = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "frontend.py", "--server.address", args.host,
             "--server.port", str(args.port)], env=env,
        )
        raise SystemExit(ui.wait())
    except KeyboardInterrupt:
        pass
    finally:
        for process in (ui, api):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    main()
