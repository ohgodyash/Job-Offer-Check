"""Run the project or tests against a private, loopback-only MySQL instance."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import socket

BASE = Path(__file__).resolve().parent
HOME = BASE / ".local/mysql"
SERVER = HOME / "server26"

STATE = HOME / "credentials.json"


def start():
    os.umask(0o077)
    HOME.mkdir(exist_ok=True, parents=True, mode=0o700)
    if not (SERVER / "bin/mysqld").is_file():
        raise SystemExit("Extract MySQL 8.0 into .local/mysql/server26 first.")
    if (HOME / "driver").exists():
        sys.path.insert(0, str(HOME / "driver"))
    import pymysql

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    args = [
        str(SERVER / "bin/mysqld"),
        "--no-defaults",
        f"--basedir={SERVER}",
        f"--datadir={HOME}/db",
        "--bind-address=127.0.0.1",
        f"--port={port}",
        "--tls-version=TLSv1.2,TLSv1.3",
        "--mysqlx=0",
        "--secure-file-priv=NULL",
        "--skip-log-bin",
        f"--log-error={HOME}/server.log",
        "--socket=",
        f"--pid-file={HOME}/server.pid",
        "--innodb-buffer-pool-size=64M",
    ]
    if not STATE.exists():
        with STATE.open("x") as fp:
            json.dump({n: secrets.token_hex(32) for n in ["root", "app", "test"]}, fp)
    if not (HOME / "db").exists() or not any((HOME / "db").iterdir()):
        subprocess.run(args + ["--initialize-insecure"], check=True)
    keys = json.loads(STATE.read_text())
    init = HOME / "initialize.sql"
    if not (HOME / "configured").exists():
        init.write_text(
            "ALTER USER 'root'@'localhost' IDENTIFIED BY '" + keys["root"] + "';\n"
        )
        args.append("--init-file=" + str(init))
    process = subprocess.Popen(args, start_new_session=True)
    try:
        for _ in range(150):
            if process.poll() is not None:
                raise SystemExit("MySQL failed to start. Check .local/mysql/server.log")
            try:
                root = pymysql.connect(
                    host="127.0.0.1", port=port, user="root", password=keys["root"]
                )
                break
            except pymysql.err.OperationalError as exc:
                if exc.args[0] == 1045:
                    raise
                time.sleep(0.2)
        else:
            raise SystemExit("MySQL startup timed out")
        with root, root.cursor() as c:
            c.execute("SELECT VERSION()")
            print("MySQL", c.fetchone()[0], flush=True)
            if not (HOME / "configured").exists():
                init.unlink(missing_ok=True)
                for account in ["app", "test"]:
                    db = "joboffer" + account
                    c.execute(
                        f"CREATE DATABASE IF NOT EXISTS {db} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_cs"
                    )
                    c.execute(
                        f"CREATE USER IF NOT EXISTS '{account}'@'localhost' IDENTIFIED BY %s",
                        (keys[account],),
                    )
                    c.execute(
                        f"GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,INDEX,ALTER,REFERENCES ON {db}.* TO '{account}'@'localhost'"
                    )
                (HOME / "configured").touch()
        test = sys.argv[1:2] == ["test"]
        account = "test" if test else "app"
        os.environ["DATABASE_URL"] = (
            f"mysql+pymysql://{account}:{keys[account]}@127.0.0.1:{port}/joboffer{account}?charset=utf8mb4"
        )
        os.environ["PYTHONPATH"] = os.pathsep.join(
            [str(HOME / "driver"), str(BASE), os.environ.get("PYTHONPATH", "")]
        )
        if test:
            os.environ["JOB_CHECK_MYSQL_TEST"] = "1"
        command = sys.argv[2:] if test else sys.argv[1:]
        if not command:
            command = ["launch.py"]
        if (
            command[0] == "launch.py"
            and "--check" not in command
            and not test
            and sys.stdout.isatty()
        ):
            subprocess.run(
                [sys.executable, "-m", "backend.admin", "first-run"],
                cwd=BASE,
                check=True,
            )
        return subprocess.call([sys.executable, *command], cwd=BASE)
    except KeyboardInterrupt:
        return 130
    finally:
        init.unlink(missing_ok=True)
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=35)


if __name__ == "__main__":
    raise SystemExit(start())
