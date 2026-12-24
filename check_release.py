"""Verify a released Hello World plugin against an isolated Wormation tenant."""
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
        body = f"Authorization: Bearer {token}\nx-wormation-node-versions: 1\n\n{json.dumps(request)}"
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
    hosts = manifest.get("hosts") or []
    requests_credential = bool(manifest.get("http_credential"))
    if hosts not in ([], ["postman-echo.com"]) or (requests_credential and not hosts):
        raise ValueError(f"Unexpected Hello World capability request: hosts={hosts}, http_credential={requests_credential}")

    installed = json.loads(call("PluginService/UploadPlugin", manifestJson=json.dumps(manifest),
                                component=bundle["component"]))["plugin"]
    component = hashlib.sha256(base64.b64decode(bundle["component"], validate=True)).hexdigest()
    kind, = installed["kinds"]
    if installed.get("enabled") or kind != f"tenantpkg.{package}.{manifest['kinds'][0]}@{version}:{component}":
        raise ValueError("Upload state or pin mismatch")

    # Enable with zero grants first and verify offline execution works without approving HTTP or credentials.
    call("PluginService/SetPluginActivation", package=package, version=version, enabled=True)
    node_config = {
        "mode": "custom",
        "greeting": "Hi",
        "note": "Demo note",
        "repeat": 2,
        "uppercase": True,
        "extraFields": [{"name": "source", "value": "hello-plugin"}],
        "splitUnnamed": True,
    }
    offline = version.startswith("2.")
    if offline:
        if hosts or requests_credential:
            raise ValueError("Offline Hello v2 must not request HTTP access")
        node_config = {"greeting": "Hi"}
    flow = json.loads(call("FlowService/CreateFlow", name=package))["flow"]
    start, = flow["nodes"]
    flow.update(nodes=[start,
                       dict(id="hello", type=kind, configJson=json.dumps(node_config))],
                edges=[{"from": start["id"], "to": "hello"}])
    run = json.loads(call("RunService/StartRun", flowId=flow["id"], draft=flow,
                          inputJson='{"name":"Ada"}'))["runId"]
    call("RunService/WatchRun", runId=run)
    result = json.loads(call("RunService/GetNodeData", runId=run, nodeId="hello", side="DATA_SIDE_OUTPUT"))
    expected = [{
        "name": "Ada",
        "message": "HI ADA, HI ADA",
        "credentialConfigured": False,
        "note": "Demo note",
        "extras": {"source": "hello-plugin"},
    }]
    if offline:
        expected = [{"name": "Ada", "message": "Hi Ada"}]
    if result["status"] != "succeeded" or json.loads(result["itemsJson"]) != expected:
        raise ValueError(f"Unexpected greeting for run {run}: {result}")

    # Verify host-injected credential picker appears once HTTP credential access is approved.
    if requests_credential:
        types_before = json.loads(call("FlowService/ListNodeTypes"))["types"]
        node_before = next(t for t in types_before if t["type"] == kind)
        fields_before = json.loads(node_before["configSchemaJson"])["fields"]
        if any(f["name"] == "credential" for f in fields_before):
            raise ValueError("Credential field must not appear before allow_credential is approved")

        call("PluginService/SetPluginActivation", package=package, version=version,
             enabled=True, hosts=hosts, allowCredential=True)
        types_after = json.loads(call("FlowService/ListNodeTypes"))["types"]
        node_after = next(t for t in types_after if t["type"] == kind)
        fields_after = json.loads(node_after["configSchemaJson"])["fields"]
        if not any(f["name"] == "credential" and f["type"] == "credential" for f in fields_after):
            raise ValueError("Host-injected credential field missing after allow_credential approval")

    print(f"{path.name} sha256:{sha} → {kind} → run {run}: OK")


if __name__ == "__main__":
    main()
