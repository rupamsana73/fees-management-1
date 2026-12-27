"""Gate production builds on the push workflow for this exact main revision."""
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPO = "rupamsana73/fees-management-1"


def wait_for_ci(sha):
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        raise SystemExit("Missing production Git SHA")
    url = (f"https://api.github.com/repos/{REPO}/actions/workflows/ci.yml/runs"
           f"?branch=main&event=push&head_sha={sha}&per_page=5")
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        try:
            with urlopen(Request(url, headers={"User-Agent": "FeeFlow-build"}), timeout=10) as response:
                runs = json.load(response)["workflow_runs"]
        except HTTPError as exc:
            if exc.code in (403, 429):
                raise SystemExit("GitHub API access limited. Retry the build later.") from exc
            print("Waiting for GitHub:", exc.code, flush=True)
        except (URLError, TimeoutError):
            print("Retrying GitHub connection", flush=True)
        else:
            for run in runs:
                if (run["head_sha"] != sha or run["event"] != "push"
                        or run["head_branch"] != "main" or run["path"] != ".github/workflows/ci.yml"):
                    continue
                print("FeeFlow CI:", run["html_url"], run["status"], flush=True)
                if run["status"] == "completed":
                    if run["conclusion"] == "success":
                        return
                    raise SystemExit("Deployment blocked: CI " + str(run["conclusion"]))
                break
        time.sleep(18)
    raise SystemExit("No successful CI result within ten minutes")


if __name__ == "__main__":
    if os.getenv("VERCEL_ENV") == "production":
        wait_for_ci(os.environ.get("VERCEL_GIT_COMMIT_SHA"))
