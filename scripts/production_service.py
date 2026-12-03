"""Validate or deploy the application process for one reviewed production host."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs, urlsplit

MANIFEST = Path(__file__).resolve().parents[1] / "infra/production/compose.yml"
SERVICES = {"vps1": ("gateway", "workspace"), "vps3": ("orchestration", "worker")}


def validate(config, service):
    services = config["services"]
    if set(services) != {service}:
        raise ValueError("The selected host must resolve exactly its assigned service.")
    settings = services[service]
    image = settings["image"]
    if not re.fullmatch(r"[^@\s]+@sha256:[0-9a-f]{64}", image):
        raise ValueError("The application image must be pinned by SHA-256 digest.")
    environment = settings["environment"]
    database = urlsplit(environment["AADHI_DATABASE_URL"])
    options = parse_qs(database.query, keep_blank_values=True)
    if (database.scheme not in {"postgresql", "postgres"} or not database.hostname
            or not database.path.strip("/") or options.get("sslmode") != ["verify-full"]
            or set(options) & {"sslrootcert", "service", "host", "hostaddr", "port", "dbname"}):
        raise ValueError("Use a PostgreSQL URI with a host, database and sslmode=verify-full.")
    ca = next(mount for mount in settings["volumes"] if mount["target"] == environment["PGSSLROOTCERT"])
    if not ca.get("read_only") or not Path(ca["source"]).is_file():
        raise ValueError("The configured production CA must be an existing read-only file.")
    ports = settings.get("ports", [])
    if service == "workspace":
        if (len(ports) != 1 or ports[0].get("host_ip") != "127.0.0.1"
                or str(ports[0].get("published")) != "18083" or ports[0].get("target") != 8000):
            raise ValueError("The workspace must publish only on 127.0.0.1:18083.")
    elif ports:
        raise ValueError("The orchestration worker must not publish ports.")
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "up"))
    parser.add_argument("host", choices=SERVICES)
    parser.add_argument("--env-file", required=True, type=Path)
    args = parser.parse_args()
    profile, service = SERVICES[args.host]
    command = ["docker", "compose", "--env-file", str(args.env_file.resolve()),
               "-f", str(MANIFEST), "--profile", profile]
    try:
        result = subprocess.run(command + ["config", "--format", "json"],
                                check=True, capture_output=True, text=True)
        image = validate(json.loads(result.stdout), service)
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError, StopIteration) as error:
        if type(error) is ValueError:
            parser.exit(1, f"{error}\n")
        parser.exit(1, "Unable to validate the production Compose configuration. Review the manifest and environment privately.\n")
    print(f"{args.host}: {service} validated for {image}", flush=True)
    if args.action == "up":
        subprocess.run(command + ["up", "-d", "--no-build", "--wait", "--wait-timeout", "120", service],
                       check=True)


if __name__ == "__main__":
    main()
