"""Run a browser-driven test on loopback with an isolated database and real API."""
from pathlib import Path
import os
from tempfile import TemporaryDirectory
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse


def main():
    from ml.predict_study import configure_local
    base=Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as folder:
        os.environ.update(DATABASE_URL='sqlite:///'+folder+'/test.sqlite',ALLOW_LIVE_CHECKS='0',
            VERIFY_COMPANIES='0',VERIFY_JOB_BOARDS='0',VERIFY_RDAP='0',ADMIN_TOKEN='',REVIEWER_TOKEN='')
        configure_local()
        from backend.demo import app,dist
        suite=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

        @suite.get('/run',response_class=HTMLResponse)
        def run():
            return """<!doctype html><meta charset=utf-8><title>Offer checks</title>
            <style>body{font:16px system-ui;margin:24px}li{line-height:1.5}iframe{border:0}</style>
            <h1>Browser checks</h1><ol></ol><script src="/exercise.js"></script>"""

        @suite.get('/exercise.js')
        def js():
            return FileResponse(base/'tests/exercise.js',media_type='text/javascript')

        @suite.get('/fixture')
        def fixture():
            return FileResponse(base/'docs/phase-3/fee-request.png')

        # Only this test-only copy of the compiled entry point is iframe-embeddable.
        @suite.get('/frame')
        def frame():
            return FileResponse(dist/'index.html')

        suite.mount('/',app)
        uvicorn.run(suite,host='127.0.0.1',port=8262,access_log=False)


if __name__=='__main__':
    main()
