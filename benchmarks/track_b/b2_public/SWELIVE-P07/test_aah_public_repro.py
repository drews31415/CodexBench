"""Public check for conan issue "[feature] scm to conandata helper".

The issue text does not name the requested one-liner API, so this file carries
one test promoted from the upstream fix's tests (source: F2P_PROMOTED).
"""
import os
import textwrap

import pytest

from conans.test.utils.scm import create_local_git_repo, git_add_changes_commit
from conans.test.utils.test_files import temp_folder
from conans.test.utils.tools import TestClient
from conans.util.files import save_files

conanfile_scm = textwrap.dedent("""
    import os
    from conan import ConanFile
    from conan.tools.scm import Git
    from conan.tools.files import load, trim_conandata

    class Pkg(ConanFile):
        name = "pkg"
        version = "0.1"

        def export(self):
            Git(self).coordinates_to_conandata()
            trim_conandata(self)  # to test it does not affect

        def layout(self):
            self.folders.source = "."

        def source(self):
            Git(self).checkout_from_conandata_coordinates()
            self.output.info("MYCMAKE: {}".format(load(self, "CMakeLists.txt")))
            self.output.info("MYFILE: {}".format(load(self, "src/myfile.h")))

        def build(self):
            cmake = os.path.join(self.source_folder, "CMakeLists.txt")
            file_h = os.path.join(self.source_folder, "src/myfile.h")
            self.output.info("MYCMAKE-BUILD: {}".format(load(self, cmake)))
            self.output.info("MYFILE-BUILD: {}".format(load(self, file_h)))
    """)


@pytest.mark.tool("git")
def test_aah_promoted():
    conanfile = conanfile_scm
    folder = os.path.join(temp_folder(), "myrepo")
    url, commit = create_local_git_repo(files={"conanfile.py": conanfile,
                                               "src/myfile.h": "myheader!",
                                               "CMakeLists.txt": "mycmake"}, folder=folder)

    c = TestClient(default_server_user=True)
    c.run_command('git clone "{}" .'.format(url))
    c.run("create .")
    assert "pkg/0.1: MYCMAKE: mycmake" in c.out
    assert "pkg/0.1: MYFILE: myheader!" in c.out
    c.run("upload * -c -r=default")

    # Do a change and commit, this commit will not be used by package
    save_files(path=folder, files={"src/myfile.h": "my2header2!"})
    git_add_changes_commit(folder=folder)

    # use another fresh client
    c2 = TestClient(servers=c.servers)
    c2.run("install --requires=pkg/0.1@ --build=pkg*")
    assert "pkg/0.1: MYCMAKE: mycmake" in c2.out
    assert "pkg/0.1: MYFILE: myheader!" in c2.out

    # local flow
    c.run("install .")
    c.run("build .")
    assert "conanfile.py (pkg/0.1): MYCMAKE-BUILD: mycmake" in c.out
    assert "conanfile.py (pkg/0.1): MYFILE-BUILD: myheader!" in c.out
