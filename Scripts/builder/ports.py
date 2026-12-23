"""Materialize the PonWRT-TYFZA1 port layer over its pinned openwrt/openwrt base."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .common import ROOT, SHA, run, write_json
from .sources import checkout, parse_feeds, request

LAYER_KIND = "ponwrt-tyfza1"
MIRRORS = {
    "https://git.openwrt.org/feed/packages.git": "https://github.com/openwrt/packages.git",
    "https://git.openwrt.org/project/luci.git": "https://github.com/openwrt/luci.git",
    "https://git.openwrt.org/feed/routing.git": "https://github.com/openwrt/routing.git",
    "https://git.openwrt.org/feed/telephony.git": "https://github.com/openwrt/telephony.git",
}
TEMPLATES = ROOT / "Scripts/Ports/ponwrt-tyfza1"
HELPERS_EXPR = "$(TOPDIR)/target/linux/rtl9617c/tyfza1-port"


def raw_url(repository, commit):
    repo = repository.rstrip("/").removesuffix(".git")
    if not repo.startswith("https://github.com/") or not SHA.fullmatch(commit):
        raise ValueError("Unsupported raw source: " + repository)
    return "https://raw.githubusercontent.com/" + repo.removeprefix("https://github.com/") + "/" + commit + "/"


def layer_source(source, commit, raw):
    """Read the port's source lock and feed list at the locked port commit."""
    if source.get("port_layer") != LAYER_KIND:
        raise ValueError("Unknown port layer: " + str(source.get("port_layer")))
    try:
        lock = json.loads(request(raw + "port/sources.lock.json"))
        openwrt = lock["openwrt"]
        argon = lock["luci_theme_argon"]
        base_repo, base_commit, kernel = openwrt["url"], openwrt["commit"], openwrt["kernel"]
        argon_repo, argon_commit = argon["url"], argon["commit"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Invalid port source lock") from None
    if not base_repo.startswith("https://github.com/") or not SHA.fullmatch(base_commit):
        raise ValueError("Port source lock does not pin a GitHub OpenWrt commit")
    if not argon_repo.startswith("https://github.com/") or not SHA.fullmatch(argon_commit):
        raise ValueError("Port source lock does not pin a GitHub Argon commit")
    if not isinstance(kernel, str) or not kernel:
        raise ValueError("Port source lock has no kernel version")
    port_feeds = parse_feeds(request(raw + "configs/feeds.conf").decode())
    base_text = request(raw_url(base_repo, base_commit) + "feeds.conf.default").decode()
    names = {feed["name"] for feed in port_feeds}
    feeds = port_feeds + [feed for feed in parse_feeds(base_text) if feed["name"] not in names]
    feeds = [{**feed, "repository": MIRRORS.get(feed["repository"], feed["repository"])} for feed in feeds]
    layer = dict(kind=LAYER_KIND,
                 openwrt=dict(repository=base_repo, commit=base_commit, kernel=kernel),
                 argon=dict(repository=argon_repo, commit=argon_commit))
    return {**source, "commit": commit, "feeds": feeds, "layer": layer}


def _write(path, text):
    # Keep LF in the generated tree even when building on Windows.
    Path(path).write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def _replace_once(path, old, new):
    text = Path(path).read_bytes().decode("utf-8").replace("\r\n", "\n")
    found = text.count(old)
    if found != 1:
        raise ValueError(f"{path}: expected one occurrence of {old!r}, found {found}")
    _write(path, text.replace(old, new))


def _copy(source, dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)


def _option_of(line):
    selected = re.fullmatch(r"(CONFIG_[^=]+)=.*", line)
    disabled = re.fullmatch(r"# (CONFIG_\S+) is not set", line)
    return (selected or disabled)[1] if (selected or disabled) else None


def _seed_config(tree, port, version):
    config = (port / "port/configs/tyfza1-boot.config").read_text(encoding="utf-8").splitlines()

    def drop(option):
        config[:] = [line for line in config if _option_of(line) != option]

    for option in ("CONFIG_VERSIONOPT", "CONFIG_VERSION_NUMBER", "CONFIG_VERSION_REPO",
                   "CONFIG_SIGNED_PACKAGES", "CONFIG_SIGN_EACH_PACKAGE"):
        drop(option)
    config += [f'CONFIG_VERSION_NUMBER="{version}"', "CONFIG_VERSIONOPT=y",
               'CONFIG_VERSION_REPO="https://downloads.openwrt.org/snapshots"',
               "CONFIG_SIGNED_PACKAGES=y", "CONFIG_SIGN_EACH_PACKAGE=y"]
    compat = (port / "port/configs/tyfza1-compat.config").read_text(encoding="utf-8").splitlines()
    for setting in compat:
        selected = re.fullmatch(r"(CONFIG_PACKAGE_[^=]+)=([ymn])", setting)
        disabled = re.fullmatch(r"# (CONFIG_PACKAGE_\S+) is not set", setting)
        if selected:
            if selected[2] == "m" and any(line == selected[1] + "=y" for line in config):
                continue
            drop(selected[1])
        elif disabled:
            drop(disabled[1])
        else:
            continue
        config.append(setting)
    if not any(re.fullmatch(r"CONFIG_BPF_TOOLCHAIN_\w+=y", line) for line in config):
        drop("CONFIG_DEVEL")
        config += ["CONFIG_DEVEL=y", "CONFIG_BPF_TOOLCHAIN_HOST=y",
                   'CONFIG_BPF_TOOLCHAIN_HOST_PATH="/usr/lib/llvm-18"']
    kernel_options = set()
    for path in tree.rglob("*.in"):
        if path.is_file() and ".git" not in path.parts:
            kernel_options.update(re.findall(
                r"(?m)^\s*(?:menu)?config\s+(KERNEL_[A-Z0-9_]+)",
                path.read_text(encoding="utf-8", errors="replace")))
    stale = [line for line in config
             if (option := _option_of(line)) and option.startswith("CONFIG_KERNEL_")
             and option[7:] not in kernel_options]
    config = [line for line in config if line not in stale]
    if stale:
        print("left out kernel options the tree does not define: "
              + ", ".join(_option_of(line) for line in stale))
    return "\n".join(config) + "\n"


def _apply_edits(tree, port, base_commit, port_commit, version):
    target = tree / "target/linux/rtl9617c"
    helpers = target / "tyfza1-port"
    image = target / "image/Makefile"
    _replace_once(image,
                  "TYFZA1_PROJECT ?= $(abspath $(TOPDIR)/../..)\n",
                  f"TYFZA1_PROJECT ?= {HELPERS_EXPR}\n")
    _replace_once(image,
                  "TYFZA1_SIGNING_KEYS ?= $(TYFZA1_PROJECT)/evidence/rtl-workspace/private/tyfza1-build-keys\n",
                  "TYFZA1_SIGNING_KEYS ?= $(TOPDIR)/dl/tyfza1-fit-keys\n")
    _replace_once(image,
                  "define Build/tyfza1-ubi-fit\n",
                  "define Build/tyfza1-ubi-fit\n"
                  "\tsh $(TYFZA1_PROJECT)/scripts/prepare-signing-keys.sh $(TYFZA1_SIGNING_KEYS)\n")
    _replace_once(image,
                  "  DEVICE_PACKAGES := kmod-rtl-ax-ap tyfza1-pon-control",
                  "  DEVICE_PACKAGES := tyfza1-runtime-firmware kmod-rtl-ax-ap tyfza1-pon-control")
    _replace_once(target / "base-files.mk",
                  "\t) > $(1)\nendef\n",
                  "\t) > $(1)\nendef\n"
                  "\n"
                  "\n"
                  "# The port installs the subscriber configuration with mode 0600; git cannot\n"
                  "# store a file mode, so base-files restores it.\n"
                  "define Package/base-files/install-target\n"
                  "\tchmod 0600 $(1)/etc/config/pon\n"
                  "endef\n")
    workflow = (port / ".github/workflows/build-release.yml").read_text(encoding="utf-8")
    channels = set(re.findall(r"(?m)^\s*rustup toolchain install (\S+) --profile", workflow))
    targets = set(re.findall(r"rustup target add --toolchain \S+ (\S+)", workflow))
    if len(channels) != 1 or not targets:
        raise ValueError("The port's release workflow no longer pins one Rust toolchain")
    targets_json = ", ".join(json.dumps(item) for item in sorted(targets))
    _write(tree / "rust-toolchain.toml",
           "# PonWRT-TYFZA1's release workflow compiles the OMCI engine of\n"
           "# tyfza1-pon-control with this toolchain.\n"
           "[toolchain]\n"
           f'channel = "{channels.pop()}"\n'
           f"targets = [{targets_json}]\n"
           'profile = "minimal"\n')
    package_makefile = Path(tree / "package/Makefile").read_bytes().decode("utf-8").replace("\r\n", "\n")
    hook = 'ifneq ($(TYFZA1_PROJECT),)\n\tsh "$(TYFZA1_PROJECT)/scripts/embed_kmods.sh"'
    if package_makefile.count(hook) != 1:
        raise ValueError("package/Makefile: the port's kmod repository hook changed")
    _replace_once(tree / "package/Makefile",
                  "curdir:=package\n",
                  "curdir:=package\n"
                  "\n"
                  "# FIT signing and the embedded kmod repository helpers live inside this tree.\n"
                  f"TYFZA1_PROJECT ?= {HELPERS_EXPR}\n")
    feeds = tree / "scripts/feeds"
    anchor = "\tforeach my $name (@index_feeds) {\n"
    _replace_once(feeds, anchor,
                  "\t# TYFZA1 port: apply the port's feed patches before indexing.\n"
                  "\tif (not $opts{i} and -d 'feeds/packages' and -d 'feeds/luci') {\n"
                  "\t\tsystem(\"sh $ENV{TOPDIR}/target/linux/rtl9617c/tyfza1-port/scripts/apply-feed-patches.sh\") == 0 or do {\n"
                  "\t\t\twarn \"failed to apply the TYFZA1 feed patches\\n\";\n"
                  "\t\t\t$failed=1;\n"
                  "\t\t};\n"
                  "\t}\n" + anchor)
    _write(helpers / "tyfza1.config", _seed_config(tree, port, version))
    _write(helpers / "PROVENANCE",
           f"openwrt {base_commit}\nponwrt-tyfza1 {port_commit}\nversion {version}\n")


def materialize(tree, source):
    """Replace a checked-out port layer with the OpenWrt tree its build.sh assembles."""
    tree = Path(tree).resolve()
    layer = source.get("layer")
    if not layer:
        return
    if layer.get("kind") != LAYER_KIND:
        raise ValueError("Unknown port layer: " + str(layer.get("kind")))
    if run("git", "-C", str(tree), "rev-parse", "HEAD") != source["commit"]:
        raise ValueError("Port source does not match the build plan")
    if (tree / ".port-layer.json").exists():
        raise ValueError("Source tree is already materialized")
    port = tree
    temp_root = Path(tempfile.mkdtemp(prefix=".port-layer-", dir=tree.parent))
    try:
        base = temp_root / "openwrt"
        checkout(layer["openwrt"]["repository"], layer["openwrt"]["commit"], base)
        argon = temp_root / "argon"
        checkout(layer["argon"]["repository"], layer["argon"]["commit"], argon)
        github = base / ".github"
        if github.exists():
            shutil.rmtree(github)
        for change in sorted((port / "port/openwrt-patches").glob("*.patch")):
            run("git", "-C", str(base), "apply", "--check", str(change))
            run("git", "-C", str(base), "apply", str(change))
        target = base / "target/linux/rtl9617c"
        shutil.copytree(port / "port/overlay/target/linux/rtl9617c", target, symlinks=True,
                        dirs_exist_ok=True)
        for name in ("luci-app-tyfza1-pon", "tyfza1-pon-control", "tyfza1-storage"):
            shutil.copytree(port / "port/packages" / name, base / "package" / name,
                            symlinks=True, dirs_exist_ok=True)
        shutil.copytree(argon, base / "package/luci-theme-argon", symlinks=True, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".git"))
        copies = [
            ("port/host-patches/211-dnsmasq-ubus-lifetime.patch",
             "package/network/services/dnsmasq/patches/211-dnsmasq-ubus-lifetime.patch"),
            ("port/host-patches/471-hostapd-acs-no-survey.patch",
             "package/network/services/hostapd/patches/471-hostapd-acs-no-survey.patch"),
            ("port/host-patches/120-firewall4-netifd-lower-devices.patch",
             "package/network/config/firewall4/patches/120-firewall4-netifd-lower-devices.patch"),
            ("port/host-patches/121-firewall4-interface-topology.patch",
             "package/network/config/firewall4/patches/121-firewall4-interface-topology.patch"),
            ("port/host-patches/120-netifd-interface-topology.patch",
             "package/network/config/netifd/patches/120-netifd-interface-topology.patch"),
            ("port/host-patches/130-iwinfo-txpower-unknown.patch",
             "package/network/utils/iwinfo/patches/130-iwinfo-txpower-unknown.patch"),
            ("port/host-patches/131-iwinfo-ap-scan.patch",
             "package/network/utils/iwinfo/patches/131-iwinfo-ap-scan.patch"),
            ("port/host-patches/132-iwinfo-scan-timeout.patch",
             "package/network/utils/iwinfo/patches/132-iwinfo-scan-timeout.patch"),
            ("port/host-patches/133-rpcd-async-scan.patch",
             "package/system/rpcd/patches/133-rpcd-async-scan.patch"),
            ("port/host-patches/192-apk-openwrt-mirror.patch",
             "package/system/apk/patches/192-apk-openwrt-mirror.patch"),
            ("port/host-patches/193-uclient-connect-message.patch",
             "package/libs/uclient/patches/193-uclient-connect-message.patch"),
        ]
        for source_rel, dest_rel in copies:
            _copy(port / source_rel, base / dest_rel)
        rpcd = base / "package/system/rpcd/patches/132-rpcd-scan-pause.patch"
        if rpcd.exists():
            rpcd.unlink()
        run("patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i",
            str(port / "port/host-patches/110-wireless-regdb-signed.patch"), cwd=base)
        helpers = target / "tyfza1-port"
        for sub in ("scripts", "port/tools", "port/configs", "port/host-patches",
                    "port/luci-patches", "port/scripts"):
            (helpers / sub).mkdir(parents=True, exist_ok=True)
        _copy(port / "VERSION", helpers / "VERSION")
        _copy(port / "scripts/make_ubi_fit.py", helpers / "scripts/make_ubi_fit.py")
        _copy(port / "scripts/embed_kmods.sh", helpers / "scripts/embed_kmods.sh")
        for tool in sorted((port / "port/tools").glob("*.py")):
            if not tool.name.startswith("test_"):
                _copy(tool, helpers / "port/tools" / tool.name)
        _copy(port / "port/sources.lock.json", helpers / "port/sources.lock.json")
        _copy(port / "configs/feeds.conf", helpers / "port/feeds.conf")
        for config in ("tyfza1-fit-compression.json", "tyfza1-compat.config", "tyfza1-boot.config"):
            _copy(port / "port/configs" / config, helpers / "port/configs" / config)
        _copy(port / "port/scripts/apply-luci-patches.sh", helpers / "port/scripts/apply-luci-patches.sh")
        for change in ("190-ttyd-foreign-uv-loop.patch", "191-ttyd-package-defaults.patch",
                       "194-samba4-share-defaults.patch", "195-openvswitch-crc32c.patch",
                       "196-batman-native-cfg80211.patch"):
            _copy(port / "port/host-patches" / change, helpers / "port/host-patches" / change)
        _copy(port / "tools/iperf-pon/iperf3-gro-blocking.patch",
              helpers / "port/host-patches/900-gro-blocking.patch")
        for change in sorted((port / "port/luci-patches").glob("*.patch")):
            _copy(change, helpers / "port/luci-patches" / change.name)
        shutil.copytree(TEMPLATES, base, symlinks=True, dirs_exist_ok=True)
        version = (port / "VERSION").read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", version):
            raise ValueError("Invalid port version: " + version)
        _apply_edits(base, port, layer["openwrt"]["commit"], source["commit"], version)
        _write(base / "feeds.conf.default", "".join(
            f"{feed['kind']} {feed['name']} {feed['repository']}^{feed['commit']}\n"
            for feed in source["feeds"]))
        for relative in ("target/linux/rtl9617c/tyfza1-port/scripts/apply-feed-patches.sh",
                         "target/linux/rtl9617c/tyfza1-port/scripts/prepare-signing-keys.sh",
                         "target/linux/rtl9617c/tyfza1-port/port/scripts/apply-luci-patches.sh",
                         "scripts/feeds"):
            path = base / relative
            path.chmod(path.stat().st_mode | 0o111)
        write_json(base / ".port-layer.json",
                   {"port_commit": source["commit"],
                    "openwrt_commit": layer["openwrt"]["commit"],
                    "argon_commit": layer["argon"]["commit"]})
        env = {**os.environ, "GIT_AUTHOR_NAME": "firmware-builder",
               "GIT_AUTHOR_EMAIL": "firmware-builder@localhost",
               "GIT_COMMITTER_NAME": "firmware-builder",
               "GIT_COMMITTER_EMAIL": "firmware-builder@localhost"}
        run("git", "-C", str(base), "add", "-A", "--force", env=env)
        message = (
            f"OpenWrt {layer['openwrt']['commit']} with PonWRT-TYFZA1 {source['commit'][:10]} applied as a buildable tree\n"
            "\n"
            "OpenWrt main at the commit pinned by the port, plus everything the port's\n"
            "build.sh and prepare_luci_feeds.sh assemble at build time: the OpenWrt\n"
            "patches, the rtl9617c target overlay, the three tyfza1 packages, core\n"
            "package patches, luci-theme-argon and the pinned feeds. "
            f"PonWRT-TYFZA1 {version}.\n"
        )
        subprocess.run(["git", "-C", str(base), "commit", "-q", "-F", "-"],
                       input=message, text=True, check=True, env=env)
        old = temp_root / "port-source"
        tree.rename(old)
        base.rename(tree)
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
