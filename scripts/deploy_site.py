"""Build the static site and publish it to the AWS resources made by infra/site (Terraform).

uv run python scripts/deploy_site.py
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web" / "dist"


def run(tool: str, *args: str, cwd: Path = ROOT, **env: str) -> str:
    exe = shutil.which(tool)  # finds npm.cmd on Windows
    if exe is None:
        raise SystemExit(f"{tool} is not installed")
    r = subprocess.run([exe, *args], cwd=cwd, env={**os.environ, "AWS_PAGER": "", **env},
                       stdout=subprocess.PIPE, text=True, encoding="utf-8")  # fmt: skip
    if r.returncode:
        raise SystemExit(f"{tool} {args[0]} failed\n{r.stdout}")
    return r.stdout


def main() -> None:
    raw = json.loads(run("terraform", "output", "-json", cwd=ROOT / "infra" / "site"))
    if missing := {"bucket", "distribution", "url"} - raw.keys():
        raise SystemExit(f"infrastructure incomplete, missing {sorted(missing)}: "
                         "run `terraform apply` in infra/site")  # fmt: skip
    out = {k: v["value"] for k, v in raw.items()}
    run("npm", "run", "build", cwd=ROOT / "web", VITE_STATIC="1")
    target = f"s3://{out['bucket']}"
    # Hashed assets can be cached forever; everything else is revalidated. Assets go first, so
    # a new index.html never points at files that aren't there yet.
    run("aws", "s3", "sync", str(DIST / "assets"), f"{target}/assets", "--only-show-errors",
        "--cache-control", "public,max-age=31536000,immutable")  # fmt: skip
    run("aws", "s3", "sync", str(DIST), target, "--exclude", "assets/*", "--delete",
        "--only-show-errors", "--cache-control", "no-cache")  # fmt: skip
    if out["distribution"]:
        run("aws", "cloudfront", "create-invalidation", "--distribution-id",
            out["distribution"], "--paths", "/*")  # fmt: skip
    print(f"deployed: {out['url']}")


if __name__ == "__main__":
    main()
