"""Make the pinned Matplotlib build products available in the public snapshot check."""

from hashlib import sha256
import io
import re
import tarfile


BUILD = "/testbed/build/cp39"
NATIVE = "/aah-matplotlib-native"
VERSION = "lib/matplotlib/_version.py"
MODULES = ("_backend_agg", "_c_internal_utils", "ft2font", "_image", "_path", "_qhull", "_tkagg", "_tri", "_ttconv")


def prepare(image, base, sources, report, *, run_container, checked):
    paths = {VERSION: VERSION}
    for module in MODULES:
        binary = f"{module}.cpython-39-x86_64-linux-gnu.so"
        package = "lib/matplotlib/backends" if module in {"_backend_agg", "_tkagg"} else "lib/matplotlib"
        paths[f"src/{binary}"] = f"{package}/{binary}"

    capture = r'''
set -eu
base="$1"
shift
args=(-c safe.directory=/testbed -C /testbed)
test "$(/usr/bin/git "${args[@]}" rev-parse HEAD)" = "$base"
/usr/bin/git "${args[@]}" diff --no-ext-diff --quiet HEAD --
exec /usr/bin/tar -C /testbed/build/cp39 -cf - -- "$@"
'''
    data = checked(run_container(image, "/bin/bash", ("--noprofile", "--norc", "-c", capture, "aah", base, *paths)))
    output = io.BytesIO()
    artifacts = {}
    with (tarfile.open(fileobj=io.BytesIO(data), mode="r:") as build,
          tarfile.open(fileobj=io.BytesIO(sources), mode="r:") as source,
          tarfile.open(fileobj=output, mode="w") as merged):
        if sorted(build.getnames()) != sorted(paths) or set(source.getnames()).intersection(paths.values()):
            raise ValueError("Unexpected build artifact paths or a collision with tracked source")
        for entry in source:
            if entry.isfile():
                with source.extractfile(entry) as stream:
                    merged.addfile(entry, stream)
            else:
                merged.addfile(entry)
        for entry in build:
            if not entry.isfile() or entry.size > 4 * 1024 * 1024:
                raise ValueError("Unexpected Matplotlib build artifact")
            with build.extractfile(entry) as stream:
                contents = stream.read()
            target = tarfile.TarInfo(paths[entry.name])
            if entry.name == VERSION:
                if not re.fullmatch(rb"version = (?:'[a-zA-Z0-9.+-]+'|\"[a-zA-Z0-9.+-]+\")\s*", contents):
                    raise ValueError("Expected the generated Matplotlib version assignment")
                target.size = len(contents)
                merged.addfile(target, io.BytesIO(contents))
            else:
                if not contents.startswith(b"\x7fELF"):
                    raise ValueError("Expected an ELF Matplotlib module")
                target.type = tarfile.SYMTYPE
                target.linkname = f"{NATIVE}/{entry.name.removeprefix('src/')}"
                merged.addfile(target)
            artifacts[target.name] = {"source": entry.name, "sha256": sha256(contents).hexdigest()}

    mount = f"type=image,source={image},target={NATIVE},image-subpath={BUILD.lstrip('/')}/src,readonly"
    checksums = "".join(f"{artifact['sha256']}  {NATIVE}/{artifact['source'].removeprefix('src/')}\n"
                        for artifact in artifacts.values() if artifact["source"].startswith("src/"))
    verify = r'''
set -eu
awk -v mount="$1" '$2 == mount && $4 ~ /(^|,)ro(,|$)/ { found=1 } END { exit !found }' /proc/mounts
exec /usr/bin/sha256sum --check --status -
'''
    checked(run_container(image, "/bin/bash", ("--noprofile", "--norc", "-c", verify, "aah", NATIVE),
                          options=("--mount", mount), input_data=checksums.encode("ascii")))
    report.update(matplotlib_native_build_artifacts=artifacts, matplotlib_native_mount=mount,
                  matplotlib_native_mount_verified=True,
                  execution_archive_sha256=sha256(output.getbuffer()).hexdigest())
    options = ("--mount", mount, "--env=PYTHONPATH=/testbed/lib:/testbed", f"--env=MESONPY_EDITABLE_SKIP={BUILD}")
    return output.getvalue(), options
