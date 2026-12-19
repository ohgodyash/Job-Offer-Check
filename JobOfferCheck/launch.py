"""Local-only launcher with an optional in-process smoke check."""

import argparse
from pathlib import Path
import os
import shutil
import socket
import threading
import webbrowser

import uvicorn

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    os.chdir(ROOT)
    from ml.predict_study import configure_local

    configure_local()
    os.environ.setdefault("ALLOW_LIVE_CHECKS", "1")
    if not shutil.which("tesseract"):
        print("Tesseract missing. Text and URL checks remain available.")
    if args.check:
        from fastapi.testclient import TestClient

        os.environ.update(
            VERIFY_JOB_BOARDS="0",
            VERIFY_RDAP="0",
            VERIFY_COMPANIES="0",
            ADMIN_TOKEN="",
        )
        from backend.demo import app

        with TestClient(app) as c:
            assert 'id="root"' in c.get("/").text
            assert c.get("/health").json() == {"status": "ok"}
            print(len(c.get("/api/config").json()["companies"]), "employer records")
            result = c.post(
                "/api/analyze",
                data={
                    "text": "Company: Infosys\nNo interview required. Pay a registration fee of INR 500. Act now!"
                },
            ).json()
            assert (
                result["text_model_used"] and result["verdict"] == "Payment requested"
            ), result
            print("Scoring method", result["score_kind"])
            if result["score_kind"] == "heuristic":
                assert result["risk_band"] == "high", result
            print("Payment example", result["risk_score"], "/ 100")
            if shutil.which("tesseract"):
                with open("data/phase7/flyer.png", "rb") as f:
                    result = c.post(
                        "/api/analyze",
                        files={"screenshot": ("test.png", f, "image/png")},
                    ).json()
                print(
                    "Flyer",
                    result["risk_score"],
                    "/ 100",
                    [e["code"] for e in result["evidence"]],
                )
                assert any(e["code"] == "upfront_fee" for e in result["evidence"]), (
                    result
                )
        return
    from backend.demo import app

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=args.port, access_log=False)
    )
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError as error:
            import errno

            if error.errno != errno.EADDRINUSE:
                raise
            sock.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{sock.getsockname()[1]}"
        print("Job Offer Check", address, flush=True)
        if not args.no_browser:

            def open_when_ready():
                import time

                for _ in range(120):
                    if server.started:
                        webbrowser.open(address)
                        return
                    time.sleep(0.1)

            threading.Thread(target=open_when_ready, daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
