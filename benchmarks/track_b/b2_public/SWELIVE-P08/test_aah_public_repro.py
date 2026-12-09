"""Public check for conan issue
"[feature] Recipe definition of options with medium precedence over profiles".

The issue text does not specify how a recipe declares such options, so this file
carries one test promoted from the upstream fix's tests (source: F2P_PROMOTED).
"""
import textwrap

from conans.test.assets.genconanfile import GenConanfile
from conans.test.utils.tools import TestClient


def test_aah_promoted():
    c = TestClient()

    liba = GenConanfile("liba", "0.1").with_option("myoption", [1, 2, 3])
    libb = GenConanfile("libb", "0.1").with_requires("liba/0.1")
    app = GenConanfile().with_requires("libb/0.1")
    app.with_default_option("*:myoption!", 2)
    package_id = textwrap.dedent("""
        def package_id(self):
            self.output.info(f"MYOPTION: {self.info.options.myoption}")
        """)
    liba = str(liba) + textwrap.indent(package_id, "    ")

    c.save({"liba/conanfile.py": liba,
            "libb/conanfile.py": libb,
            "app/conanfile.py": app})
    c.run("export liba")
    c.run("export libb")

    c.run("graph info app -o *:myoption=3")
    assert "liba/0.1: MYOPTION: 2" in c.out

    # And the profile can always important-override the option
    c.run("graph info app -o *:myoption!=3")
    assert "liba/0.1: MYOPTION: 3" in c.out
