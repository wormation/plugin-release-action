"""Verify a generated greeting starter release against an isolated Wormation tenant."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from package import MAX_SIZE, identity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", help="owner/repo")
    parser.add_argument("tag")
    parser.add_argument("--wormation", required=True, type=Path, help="Wormation checkout")
    parser.add_argument("--url", required=True, help="Isolated local server, e.g. http://127.0.0.1:8080")
    args = parser.parse_args()
    if not args.url.startswith("http://127.0.0.1:"):
        parser.error("Use an isolated loopback test server")
    root = args.wormation.resolve()
    token = os.environ.pop("TEST_WORMATION_TOKEN")

    def call(method, **request):
        # Send credentials via stdin rather than exposing them in the command line.
        cmd = [root / "admin-ui/node_modules/.bin/buf", "curl", "--protocol", "grpcweb",
               "--schema", root / "proto", "-H", "@-", "-d", "@-",
               f"{args.url}/wormation.v1.{method}"]
        body = f"Authorization: Bearer {token}\n\n{json.dumps(request)}"
        return subprocess.check_output(cmd, input=body, text=True, timeout=300)

    release = json.loads(subprocess.check_output([
        "gh", "release", "view", args.tag, "-R", args.repository,
        "--json", "assets,isDraft,isPrerelease,tagName"]))
    asset, = release["assets"]
    if (release["isDraft"] or release["tagName"] != args.tag or
            release["isPrerelease"] != ("-" in args.tag) or
            not 0 < asset["size"] <= MAX_SIZE):
        raise ValueError("Unexpected release metadata")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["gh", "release", "download", args.tag, "-R", args.repository,
                        "--dir", tmp, "--pattern", "*.wormation-plugin"], check=True)
        path, = Path(tmp).iterdir()
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if len(data) != asset["size"] or asset.get("digest") not in (None, "", "sha256:" + sha):
            raise ValueError("Release asset changed")
        bundle = json.loads(data)
    manifest = bundle["manifest"]
    package, version = identity(manifest, args.tag)
    if path.name != asset["name"] or path.name != f"{package}-{version}.wormation-plugin":
        raise ValueError("Unexpected asset name")
    if manifest.get("hosts") or manifest.get("http_credential"):
        raise ValueError("Greeting fixture must request no capabilities")
    installed = json.loads(call("PluginService/UploadPlugin", manifestJson=json.dumps(manifest),
                                component=bundle["component"]))["plugin"]
    component = hashlib.sha256(base64.b64decode(bundle["component"], validate=True)).hexdigest()
    kind, = installed["kinds"]
    if installed.get("enabled") or kind != f"tenantpkg.{package}.{manifest['kinds'][0]}@{version}:{component}":
        raise ValueError("Upload state or pin mismatch")
    call("PluginService/SetPluginActivation", package=package, version=version, enabled=True)
    flow = json.loads(call("FlowService/CreateFlow", name=package))["flow"]
    flow.update(nodes=[dict(id="start", type="trigger.start", configJson="{}"),
                       dict(id="hello", type=kind, configJson='{"greeting":"Hi"}')],
                edges=[{"from": "start", "to": "hello"}])
    run = json.loads(call("RunService/StartRun", flowId=flow["id"], draft=flow,
                          inputJson='{"name":"Ada"}'))["runId"]
    call("RunService/WatchRun", runId=run)
    result = json.loads(call("RunService/GetNodeData", runId=run, nodeId="hello", side="DATA_SIDE_OUTPUT"))
    if result["status"] != "succeeded" or json.loads(result["itemsJson"]) != [{"name": "Ada", "message": "Hi Ada"}]:
        raise ValueError(f"Unexpected greeting for run {run}")
    print(f"{path.name} sha256:{sha} → {kind} → run {run}: Hi Ada")


if __name__ == "__main__":
    main()
