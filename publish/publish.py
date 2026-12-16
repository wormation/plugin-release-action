"""Publish only the verified bytes. Never import from or check out the caller."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess


def api(path, method="GET", **fields):
    args = ["gh", "api", "--method", method, f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"]
    if fields:
        args += ["--input", "-"]
    return json.loads(subprocess.check_output(args, input=json.dumps(fields).encode() if fields else None))


def check_tag(tag, commit):
    obj = api(f"git/ref/tags/{tag}")["object"]
    for _ in range(16):
        if obj["type"] != "tag":
            break
        obj = api(f"git/tags/{obj['sha']}")["object"]
    if obj["type"] != "commit" or obj["sha"] != commit:
        raise ValueError("Tag moved; publish a new version from the intended commit")


def find_release(tag):
    page = 1
    while True:
        releases = api(f"releases?per_page=100&page={page}")
        for release in releases:
            if release["tag_name"] == tag:
                return release
        if len(releases) < 100:
            return None
        page += 1


def upload(release_id, name, data):
    path = (f"/repos/{os.environ['GITHUB_REPOSITORY']}"
            f"/releases/{release_id}/assets?name={name}")
    # GitHub requires Content-Length and rejects chunked stdin uploads.
    conn = http.client.HTTPSConnection("uploads.github.com", timeout=120)
    try:
        conn.request("POST", path, body=data, headers={
            "Authorization": "Bearer " + os.environ["GH_TOKEN"],
            "User-Agent": "wormation-plugin-release-action",
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(data)),
        })
        response = conn.getresponse()
        if response.status != 201:
            raise RuntimeError(f"Upload failed (HTTP {response.status}); inspect the draft")
    finally:
        conn.close()


def download(asset_id):
    return subprocess.check_output(["gh", "api",
        f"repos/{os.environ['GITHUB_REPOSITORY']}/releases/assets/{asset_id}",
        "-H", "Accept: application/octet-stream"])


def publish(tag, commit, name, digest, data):
    if not re.fullmatch(r"v[0-9A-Za-z.-]+", tag) or not re.fullmatch(
            rf"[0-9A-Za-z_-]+-{re.escape(tag[1:])}\.wormation-plugin", name):
        raise ValueError("Unexpected tag or asset name")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Artifact changed after verification")
    check_tag(tag, commit)
    marker = f"<!-- wormation/plugin-release-action {commit} sha256:{digest} -->"
    prerelease = "-" in tag
    release = find_release(tag)
    if release is None:
        notes = api("releases/generate-notes", "POST", tag_name=tag, target_commitish=commit)
        release = api("releases", "POST", tag_name=tag, target_commitish=commit,
                      name=tag, draft=True, prerelease=prerelease,
                      body=marker + "\n\n" + notes["body"])
    endpoint = f"releases/{release['id']}"

    def matching(item):
        if not (item["body"] or "").startswith(marker) or item["tag_name"] != tag:
            raise ValueError("Unrelated release or different build; inspect the draft or bump version")

    matching(release)
    if release["draft"] and not release["assets"]:
        upload(release["id"], name, data)
        release = api(endpoint)
        matching(release)
    assets = release["assets"]
    if (len(assets) != 1 or assets[0]["name"] != name or assets[0]["state"] != "uploaded"
            or download(assets[0]["id"]) != data):
        raise ValueError("Conflicting or incomplete upload; inspect the draft or bump version")
    check_tag(tag, commit)
    if release["draft"]:
        release = api(endpoint, "PATCH", draft=False, prerelease=prerelease,
                      make_latest="false" if prerelease else "legacy")
    if release["draft"] or release["prerelease"] != prerelease:
        raise ValueError("Unexpected release state; inspect release")
    return release["html_url"]


if __name__ == "__main__":
    env = os.environ
    if env["GITHUB_EVENT_NAME"] != "push" or env["GITHUB_REF_TYPE"] != "tag":
        raise SystemExit("Tag push required")
    path, = Path("incoming").iterdir()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 33 * 1024 * 1024:
        raise SystemExit("Invalid artifact")
    url = publish(env["GITHUB_REF_NAME"], env["GITHUB_SHA"], env["FILENAME"],
                  env["DIGEST"], path.read_bytes())
    with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"[Release]({url}) · `{env['FILENAME']}`\n\nBundle SHA-256: `{env['DIGEST']}`"
              f"\n\nComponent or provider contract SHA-256: `{env['COMPONENT']}`\n\n"
              "For public discovery add the `wormation-plugin` repository topic. "
              "For private distribution share the asset with tenant administrators.", file=summary)
