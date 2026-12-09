"""Public check for conan issue
"[feature] upload the binary package just created with `create`/`export-pkg`".

The issue text does not specify the expected output/CLI, so this file carries one
test promoted from the upstream fix's tests (source: F2P_PROMOTED).
"""
import json

from conans.test.utils.tools import TestClient, GenConanfile


def test_aah_promoted():
    client = TestClient()
    client.save({"conanfile.py": GenConanfile("pkg", "0.1")})

    # Wrong folders
    client.run("export-pkg . --format=json", redirect_stdout="exported.json")
    graph = json.loads(client.load("exported.json"))
    node = graph["graph"]["nodes"]["0"]
    assert "pkg/0.1" in node["ref"]
    # https://github.com/conan-io/conan/issues/15041
    assert "da39a3ee5e6b4b0d3255bfef95601890afd80709" == node["package_id"]
    assert "485dad6cb11e2fa99d9afbe44a57a164" == node["rrev"]
    assert "0ba8627bd47edc3a501e8f0eb9a79e5e" == node["prev"]
    assert "Build" == node["binary"]
    assert node["rrev_timestamp"] is not None
    assert node["prev_timestamp"] is not None

    # Make sure the exported json file can be used for ``conan lsit --graph`` input to upload
    client.run("list --graph=exported.json -gb=build --format=json")
    pkglist = json.loads(client.stdout)
    revs = pkglist["Local Cache"]["pkg/0.1"]["revisions"]["485dad6cb11e2fa99d9afbe44a57a164"]
    assert "da39a3ee5e6b4b0d3255bfef95601890afd80709" in revs["packages"]
