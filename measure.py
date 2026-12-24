"""Summarize a completed release run. Do not retain or print caller logs."""
import argparse
from datetime import datetime
import json
import re
import subprocess


def seconds(start, end):
    return int((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())


def summarize(run, release, logs):
    jobs = {j["name"].split(" / ")[-1]: j for j in run["jobs"]
            if j["name"].split(" / ")[-1] in ("build", "verify", "publish")}
    durations = {}
    gaps = {}
    steps = {}
    previous = run["createdAt"]
    for name in ("build", "verify", "publish"):
        job = jobs.get(name)
        if not job or job["conclusion"] == "skipped":
            continue
        gaps[name] = seconds(previous, job["startedAt"])
        previous = job["completedAt"]
        durations[name] = seconds(job["startedAt"], previous)
        for step in job["steps"]:
            if step["conclusion"] == "skipped" or not step.get("completedAt"):
                continue
            for key in ("actions/upload-artifact", "actions/download-artifact", "host.sh verify",
                        "plugin-release-action@", "plugin-release-action/publish@"):
                if key in step["name"] and not step["name"].startswith("Post "):
                    steps[f"{name}/{key}"] = seconds(step["startedAt"], step["completedAt"])
    stages = re.findall(r"release-stage (guest|checks|pack|prepare|rustup) (\d{1,8}(?:\.\d{1,3})?)s", logs)
    tools = re.findall(r"tool (host|verify|wasm-tools): (\d{1,10}) bytes, download ([\d.]{1,12})s, "
                       r"verify and extract ([\d.]{1,12})s", logs)
    return {
        "run": run["databaseId"], "attempt": run["attempt"], "commit": run["headSha"],
        "tag": run["headBranch"], "outcome": run["conclusion"],
        "published_s": seconds(run["createdAt"], release["published_at"]) if release else None,
        "workflow_s": seconds(run["createdAt"], run["updatedAt"]),
        "jobs_s": durations, "runner_s": sum(durations.values()), "gaps_s": gaps, "steps_s": steps,
        "stages_s": [(key, float(t)) for key, t in stages],
        "tools": [dict(name=k, bytes=int(size), download_s=float(d), unpack_s=float(u))
                  for k, size, d, u in tools],
        "images": sorted(set(re.findall(r"Image: (ubuntu-[0-9.]+)\s*\n[^\n]*Version: ([\d.]+)", logs))),
        "tools_mode": "linux-x86_64 prebuilt no-cache" if "release-tools linux-x86_64 prebuilt no-cache" in logs else None,
        "revisions": sorted(set(re.findall(r"wormation/plugin-release-action@([0-9a-f]{40})", logs))),
    }


def measure(repo, run_id):
    def gh(*args):
        return subprocess.check_output(["gh", *args], text=True)
    fields = "databaseId,attempt,headSha,headBranch,createdAt,updatedAt,conclusion,jobs,event"
    view = ["run", "view", str(run_id), "-R", repo]
    run = json.loads(gh(*view, "--json", fields))
    if (run["event"] != "push" or not run["conclusion"]
            or not re.fullmatch(r"v[0-9A-Za-z.-]+", run["headBranch"])):
        raise ValueError("Expected a completed tag push")
    release = None
    if run["conclusion"] == "success":
        release = json.loads(gh("api", f"repos/{repo}/releases/tags/{run['headBranch']}"))
        if release["draft"] or release["published_at"] < run["createdAt"] or run["attempt"] != 1:
            raise ValueError("Expected first-attempt publication of a new release")
    return summarize(run, release, gh(*view, "--log"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("run", type=int)
    args = parser.parse_args()
    print(json.dumps(measure(args.repo, args.run), indent=2))
