"""Export a verified tenant artifact to a new directory; never execute source."""
import argparse
import json
from pathlib import Path
from services.core import artifacts
from services.core.application_factory import validate_files

def export(uid, tenant, artifact_id, destination):
    row = artifacts.get(uid, tenant, artifact_id)
    files = validate_files(json.loads(row["files"]))
    root = Path(destination)
    root.mkdir(mode=0o700, parents=False, exist_ok=False)
    for name, body in files.items():
        target = root / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8", newline="") as handle:
            handle.write(body)
    return {"id": artifact_id, "digest": row["digest"], "files": len(files)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--destination", required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.user_id,args.tenant_id,args.artifact_id,args.destination)))

if __name__ == "__main__":
    main()
