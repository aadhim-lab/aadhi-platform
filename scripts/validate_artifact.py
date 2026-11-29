"""Trusted operator CLI; never expose Docker access to customer requests."""
import argparse
import json
import subprocess
import tempfile
import uuid
import os
from pathlib import Path
from scripts.export_artifact import export
from services.core.artifacts import record_validation

COMPOSE = Path(__file__).resolve().parents[1] / "infra/sandbox/compose.yml"

def validate(uid, tenant, artifact_id):
    with tempfile.TemporaryDirectory(prefix="aadhi-validation-") as directory:
        root = Path(directory) / "bundle"
        metadata = export(uid, tenant, artifact_id, root)
        # Rootless Docker's container user needs read access to the fixture.
        # The enclosing temporary directory remains private to the operator.
        for path in root.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)
        root.chmod(0o755)
        project = "aadhi-validation-" + uuid.uuid4().hex
        env = dict(os.environ, AADHI_ARTIFACT_DIR=str(root))
        command = ["docker", "compose", "-p", project, "-f", str(COMPOSE)]
        try:
            result = subprocess.run(command + ["run", "--rm", "--no-deps", "validator"],
                                    env=env, capture_output=True, timeout=120, check=False)
            return {**metadata, "status": "static_passed" if result.returncode == 0 else "validation_failed",
                    "exit_code": result.returncode, "scope": "static_structure_only"}
        finally:
            subprocess.run(command + ["down", "--timeout", "5"], env=env,
                           capture_output=True, timeout=30, check=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("user-id", "tenant-id", "artifact-id"):
        parser.add_argument("--"+key, required=True)
    args = parser.parse_args()
    report = validate(args.user_id, args.tenant_id, args.artifact_id)
    report['validation_id'] = record_validation(args.user_id,args.tenant_id,args.artifact_id,report)
    print(json.dumps(report))
    return 0 if report["status"] == "static_passed" else 1

if __name__ == "__main__":
    raise SystemExit(main())
