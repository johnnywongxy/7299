from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import re
import shutil
import tarfile
import tempfile

from .baseline import audit, delta
from .common import ROOT, file_hash, read_json, read_lock, read_plugin_lock, read_toml, run, write_json
from .config import merge_config, profile_platform, serialize_config, validate_config
from .fingerprints import config_marker, firmware_marker, source_marker


def image_manifest(target, profile, profile_id=None, platform=None):
    platform = platform or profile_platform(profile)
    manifests = sorted(p for p in target.glob("*.manifest") if p.is_file())
    device_suffix = "-" + platform["device"] + ".manifest"
    platform_suffix = "-" + platform["target"] + "-" + platform["subtarget"]
    # Older CI exported PROFILE, which upstream used as a manifest suffix.
    # Match only this locked profile, then the normal target-wide manifest.
    suffixes = [device_suffix]
    if profile_id:
        suffixes.append(platform_suffix + "-" + profile_id + ".manifest")
    suffixes.append(platform_suffix + ".manifest")
    candidates = []
    for suffix in suffixes:
        candidates = [p for p in manifests if p.name.endswith(suffix)]
        if candidates:
            break
    if len(candidates) != 1:
        found = ", ".join(p.name for p in manifests) or "none"
        raise ValueError("Expected one matching package manifest; found: " + found)
    return candidates[0]


def validate_image_packages(target, profile, profile_id=None, platform=None):
    manifest = image_manifest(target, profile, profile_id, platform)
    print("Package manifest found: " + manifest.name)
    return manifest


def fit_device_images(target, platform, label, recovery_endings=("-initramfs-recovery.itb", "-recovery.itb")):
    images = []
    available = sorted(path for path in target.glob("*.itb") if path.is_file())
    # Final filenames include OpenWrt's squashfs/initramfs prefixes.
    suffixes = {"sysupgrade": ("-squashfs-sysupgrade.itb", "-sysupgrade.itb"),
                "recovery": tuple(recovery_endings)}
    for kind, endings in suffixes.items():
        candidates = [path for path in available
                      if any(path.name.endswith("-" + platform["device"] + ending) for ending in endings)]
        if len(candidates) != 1:
            matched = ", ".join(path.name for path in candidates) or "none"
            found = ", ".join(path.name for path in available) or "none"
            raise ValueError(
                f"Expected one {label} {kind}.itb image; matched {len(candidates)}: {matched}; available: {found}")
        images.extend(candidates)
    return images


def validate_jdcloud_sysupgrade(path, tree, compression="lzma"):
    # Check the shipped FIT, not just the source recipe; never enlarge the kernel slot.
    if compression not in ("lzma", "gzip"):
        raise ValueError("Invalid RE-CS-06 kernel compression")
    with tempfile.TemporaryDirectory(prefix="owrt-kernel-check-") as temporary:
        kernel = Path(temporary) / "kernel.itb"
        with tarfile.open(path) as archive:
            members = [m for m in archive.getmembers() if m.isfile() and m.name.endswith("/kernel")]
            if len(members) != 1:
                raise ValueError("Expected one RE-CS-06 sysupgrade kernel")
            size = members[0].size
            limit = 7168 * 1024
            if not 0 < size <= limit:
                raise ValueError(f"RE-CS-06 FIT kernel exceeds 7 MiB or is empty: {size} bytes")
            with archive.extractfile(members[0]) as source, kernel.open("wb") as destination:
                shutil.copyfileobj(source, destination)
        listing = run(str(tree / "staging_dir/host/bin/mkimage"), "-l", str(kernel))
        compressions = re.findall(r"(?m)^\s*Compression:\s*(.+?)\s*$", listing)
        if not listing.startswith("FIT description:") or not compressions or compressions[0] != compression + " compressed":
            raise ValueError(f"Expected a {compression.upper()}-compressed RE-CS-06 FIT kernel")
    print(f"RE-CS-06 FIT kernel verified: {size} / {limit} bytes; {compression.upper()}")


def validate_emmc_kernel(path, slot):
    """Refuse a sysupgrade image whose kernel does not fit the board's kernel partition.

    emmc_upgrade_tar() writes the kernel straight into the partition device with dd
    and never compares sizes, so a kernel that is too large is cut off silently and
    the board no longer boots. `slot` is the partition size in bytes.
    """
    if type(slot) is not int or slot <= 0:
        raise ValueError('emmc-kernel needs kernel_slot: the kernel partition size in whole bytes')
    try:
        with tarfile.open(path) as archive:
            kernels = [member.size for member in archive if member.isfile() and member.name.endswith("/kernel")]
    except (tarfile.TarError, OSError) as error:
        raise ValueError('Not a sysupgrade archive: ' + str(error)) from None
    if len(kernels) != 1:
        raise ValueError('Expected one kernel member in the sysupgrade archive')
    size = kernels[0]
    if not 0 < size <= slot:
        raise ValueError('Kernel takes %d bytes; the kernel partition holds %d' % (size, slot))
    print('Kernel partition verified: %d of %d bytes; %d bytes free' % (size, slot, slot - size))


def validate_mtk_sysupgrade(path):
    # Inspect the actual SquashFS, not just Kconfig or the package manifest.
    with tempfile.TemporaryDirectory(prefix="owrt-image-check-") as temporary:
        root = Path(temporary) / "root.squashfs"
        with tarfile.open(path) as archive:
            members = [m for m in archive.getmembers() if m.isfile() and m.name.endswith("/root")]
            if len(members) != 1:
                raise ValueError("Expected one sysupgrade root filesystem")
            with archive.extractfile(members[0]) as source, root.open("wb") as destination:
                shutil.copyfileobj(source, destination)
        listing = run("unsquashfs", "-ll", str(root))
    files = {line.split(None, 5)[-1].removeprefix("squashfs-root/")
             for line in listing.splitlines() if line.startswith("-") and len(line.split(None, 5)) >= 6}
    required = {
        "lib/wifi/mtwifi.uc", "lib/wifi/mtwifi.sh", "lib/netifd/wireless/mtwifi.sh",
        "usr/share/ucode/mtwifi/driver.uc", "usr/lib/ucode/datconf.so",
        "usr/lib/ucode/l1parser.so", "usr/lib/ucode/iwinfo.so",
        "usr/share/luci-app-mtwifi-cfg/wireless-mtk.js", "etc/modules.d/mt_wifi",
        "lib/firmware/WIFI_RAM_CODE_MT7986.bin",
    }
    missing = sorted(required - files)
    for module in ("mt_wifi.ko", "conninfra.ko", "mtk_warp.ko"):
        if not any(p.startswith("lib/modules/") and p.endswith("/" + module) for p in files):
            missing.append(module)
    if missing:
        raise ValueError("MTK wireless files missing from image: " + ", ".join(missing))


IMAGE_CHECKS = ('fit-pair', 'emmc-fit', 'emmc-kernel', 'mtwifi-sysupgrade', 'ubi-space', 'ubi-kernel')
# What UBI keeps for itself: the volume table (2), wear levelling (1), erase
# block accounting (1) and the fastmap anchors (2), one eraseblock each on the
# 128 KiB-block flash used here.
UBI_RESERVED_BLOCKS = 6
# MTD_UBI_BEB_LIMIT: bad blocks expected per 1024 blocks of the whole flash.
UBI_BAD_BLOCKS_PER_1024 = 20


def image_space(space):
    """Validate a profile's ubi_space table and return what the check needs from it."""
    try:
        values = {name: space[name] for name in ("partition", "flash", "erase_block", "page", "min_data")}
    except (KeyError, TypeError):
        raise ValueError('ubi_space needs partition, flash, erase_block, page and min_data') from None
    if (any(type(value) is not int or value < 0 for value in values.values())
            or any(values[name] <= 0 for name in ("partition", "flash", "erase_block", "page"))
            or values["partition"] > values["flash"] or 2 * values["page"] >= values["erase_block"]):
        raise ValueError('Invalid ubi_space table: whole bytes, a partition no larger than the flash, '
                         'a page below half the erase block')
    # A logical eraseblock loses the two header pages of its physical eraseblock.
    block = values["erase_block"]
    # The reserve covers the whole flash: bad blocks are not evenly spread. The kernel counts
    # the flash in whole eraseblocks before it applies the rule.
    bad = -(-(values["flash"] // block) * UBI_BAD_BLOCKS_PER_1024 // 1024)
    free = values["partition"] // block - bad - UBI_RESERVED_BLOCKS
    return {**values, "leb": block - 2 * values["page"], "free_blocks": free}


def validate_ubi_space(path, space):
    """Refuse a sysupgrade image that leaves too little of a UBI partition for the data volume.

    sysupgrade on such a device removes the old volumes before it creates the new
    ones and never checks sizes, so an image that does not fit bricks it.
    Returns what rootfs_data is left with, in bytes.
    """
    space = image_space(space)
    members = {}
    try:
        with tarfile.open(path) as archive:
            for member in archive:
                if member.isfile() and member.name.endswith(("/kernel", "/root")):
                    members.setdefault(member.name.rsplit("/", 1)[1], []).append(member.size)
    except (tarfile.TarError, OSError) as error:
        raise ValueError('Not a sysupgrade archive: ' + str(error)) from None
    # The kernel and the rootfs become one static volume each; each takes its
    # size rounded up to whole eraseblocks.
    blocks = 0
    for name in ("kernel", "root"):
        found = members.get(name, [])
        if len(found) != 1 or found[0] <= 0:
            raise ValueError("Expected one non-empty %s member in the sysupgrade archive" % name)
        blocks += -(-found[0] // space["leb"])
    data = (space["free_blocks"] - blocks) * space["leb"]
    if data < space["min_data"]:
        raise ValueError("Kernel and rootfs take %d of %d UBI blocks and leave %d bytes for rootfs_data; "
                         "%d required" % (blocks, space["free_blocks"], data, space["min_data"]))
    print("UBI space verified: kernel and rootfs take %d of %d blocks; rootfs_data gets %d bytes "
          "(at least %d required)" % (blocks, space["free_blocks"], data, space["min_data"]))
    return data


def validate_ubi_kernel(path, space):
    """Refuse an image whose kernel does not fit its own UBI partition.

    A board with the OpenWrt expanded layout, such as the Xiaomi AX3600, keeps
    the kernel and the rootfs in two separate UBI partitions. sysupgrade writes
    the kernel volume before it touches the rootfs, and nothing checks the size,
    so a kernel over the limit leaves a device that no longer boots.
    Returns how many bytes the kernel volume leaves free in its partition.
    """
    space = image_space(space)
    try:
        with tarfile.open(path) as archive:
            members = {}
            for member in archive:
                if member.isfile() and member.name.endswith(("/kernel", "/root")):
                    members.setdefault(member.name.rsplit("/", 1)[1], []).append(member.size)
    except (tarfile.TarError, OSError) as error:
        raise ValueError('Not a sysupgrade archive: ' + str(error)) from None
    for name in ("kernel", "root"):
        found = members.get(name, [])
        if len(found) != 1 or found[0] <= 0:
            raise ValueError("Expected one non-empty %s member in the sysupgrade archive" % name)
    # The kernel becomes one static UBI volume rounded up to whole eraseblocks.
    blocks = -(-members["kernel"][0] // space["leb"])
    limit = space["free_blocks"] * space["leb"]
    if blocks > space["free_blocks"]:
        raise ValueError("Kernel takes %d of %d UBI blocks in its %d-byte partition; %d bytes at most"
                         % (blocks, space["free_blocks"], space["partition"], limit))
    print("UBI kernel verified: %d bytes take %d of %d blocks in the kernel partition; %d bytes free"
          % (members["kernel"][0], blocks, space["free_blocks"], limit - blocks * space["leb"]))
    return limit - blocks * space["leb"]


REQUIREMENT_NAME = re.compile(r'^[A-Za-z0-9_.+-]+$')


def validate_requirements(requirements, features=None):
    if not isinstance(requirements, dict) or not requirements:
        raise ValueError('Manifest requirements must be a non-empty table')
    unknown = requirements.keys() - {'always', 'features'}
    if unknown:
        raise ValueError('Unknown manifest requirement sections: ' + ', '.join(sorted(unknown)))
    sections = []
    if 'always' in requirements:
        sections.append(('always', requirements['always']))
    feature_sections = requirements.get('features', {})
    if not isinstance(feature_sections, dict):
        raise ValueError('Manifest requirement features must be a table')
    if features is not None:
        unknown = feature_sections.keys() - set(features)
        if unknown:
            raise ValueError('Unknown requirement features: ' + ', '.join(sorted(unknown)))
    for feature, section in feature_sections.items():
        if not isinstance(feature, str) or not re.fullmatch(r'[a-z0-9-]+', feature):
            raise ValueError('Invalid requirement feature: ' + str(feature))
        sections.append(('features.' + feature, section))
    for label, section in sections:
        if not isinstance(section, dict):
            raise ValueError('Requirement section must be a table: ' + label)
        unknown = section.keys() - {'present', 'absent', 'versions'}
        if unknown:
            raise ValueError('Unknown keys in ' + label + ': ' + ', '.join(sorted(unknown)))
        for key in ('present', 'absent'):
            names = section.get(key, [])
            if not isinstance(names, list) or any(not isinstance(n, str) or not REQUIREMENT_NAME.fullmatch(n) for n in names):
                raise ValueError('Invalid package list in ' + label + '.' + key)
            if len(set(names)) != len(names):
                raise ValueError('Duplicate package in ' + label + '.' + key)
        if set(section.get('present', [])).intersection(section.get('absent', [])):
            raise ValueError('Package both present and absent in ' + label)
        versions = section.get('versions', {})
        if not isinstance(versions, dict):
            raise ValueError('Invalid versions table in ' + label)
        for name, pattern in versions.items():
            if not isinstance(name, str) or not REQUIREMENT_NAME.fullmatch(name):
                raise ValueError('Invalid package name in ' + label + '.versions')
            if not isinstance(pattern, str) or not pattern:
                raise ValueError('Invalid version pattern for ' + name + ' in ' + label)
            try:
                re.compile(pattern)
            except re.error as error:
                raise ValueError('Invalid version pattern for ' + name + ' in ' + label + ': ' + str(error)) from None
            if name in section.get('present', []) or name in section.get('absent', []):
                raise ValueError('Package listed under versions and presence in ' + label + ': ' + name)
    return sections


def manifest_versions(manifest):
    versions = {}
    for line in Path(manifest).read_text().splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[1] == '-':
            versions[fields[0]] = fields[2]
    if not versions:
        raise ValueError('Empty or unrecognized manifest')
    return versions


def check_requirements(manifest, profile):
    requirements = read_toml(ROOT / 'Config/manifest-requirements.toml')
    features = {p.stem for p in (ROOT / 'Config/features').glob('*.config')}
    sections = validate_requirements(requirements, features)
    installed = manifest_versions(manifest)
    profile_features = set(profile.get('features', []))
    problems = []
    for label, section in sections:
        if label.startswith('features.') and label.split('.', 1)[1] not in profile_features:
            continue
        for name in section.get('present', []):
            if name not in installed:
                problems.append(label + ': missing package ' + name)
        for name in section.get('absent', []):
            if name in installed:
                problems.append(label + ': unexpected package ' + name)
        for name, pattern in section.get('versions', {}).items():
            if name not in installed:
                problems.append(label + ': missing package ' + name)
            elif re.fullmatch(pattern, installed[name]) is None:
                problems.append(label + ': ' + name + ' version ' + installed[name] + ' does not match ' + pattern)
    if problems:
        raise ValueError('Manifest requirements not met:\n' + '\n'.join(problems))


def manifest_summary(manifest):
    kernel = None
    luci = set()
    for line in Path(manifest).read_text().splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1] != "-":
            continue
        name = fields[0]
        if name == "kernel":
            kernel = fields[2]
        elif name.startswith(("luci-app-", "luci-theme-")):
            luci.add(name)
    return dict(kernel=kernel, luci=sorted(luci))


def release_notes(lock, identity=None, config_name="Config-*.config", manifest=None):
    profile, values, source = lock["profile"], lock["defaults"], lock["source"]
    platform = lock.get("platform") or profile_platform(profile)
    label = profile.get("display_name", lock["profile_id"])
    repository = source["repository"].removesuffix(".git")
    notes = profile.get("distribution", "ImmortalWrt") + " · " + label + "\n\n"
    if identity:
        notes += "构建：`" + identity["repository_owner"] + "` · 北京时间 `" + identity["build_date"] + "`（编译开始）。\n\n"
    notes += "### 开始使用\n\n| 项目 | 默认设置 |\n| :--- | :--- |\n"
    notes += "| 管理入口 | `" + values["lan_ip"] + "` · HTTP / HTTPS |\n"
    notes += "| 登录 | `root` · " + ("已设密码" if values.get("root_password_hash") else "空密码") + " |\n"
    theme = "`" + values["theme"] + "`" if values.get("theme") else "沿用上游"
    notes += "| 界面 | " + theme + (" · 简体中文" if values.get("language_zh_cn") else "") + " |\n"
    notes += "| 主机名 | `" + values["hostname"] + "` |\n"
    if values.get("wireless_upstream"):
        notes += "| Wi-Fi | 沿用上游默认 |\n"
    elif values.get("wireless", platform["target"] != "x86"):
        ssid_2g = values["wifi_ssid"]
        ssid_5g = values.get("wifi_ssid_5g", ssid_2g)
        notes += "| Wi-Fi | 2.4G `" + ssid_2g + "` · 5G `" + ssid_5g + "` · `" + values["wifi_password"] + "` |\n"
    else:
        notes += "\n本机型无内置无线，不生成热点。\n"
    notes += "\n> 首次登录请修改默认密码。只刷匹配机型与分区的镜像；sysupgrade 不代表适用于原厂首次刷入，勿强刷。\n"
    if manifest:
        summary = manifest_summary(manifest)
        notes += "\n### 固件摘要\n\n| 项目 | 内容 |\n| :--- | :--- |\n"
        notes += "| 内核版本 | `" + (summary["kernel"] or "未识别") + "` |\n"
        notes += "| LuCI 应用 / 主题 | " + str(len(summary["luci"])) + " 项 |\n"
        if summary["luci"]:
            notes += ("\n<details>\n<summary>LuCI 应用与主题</summary>\n\n"
                      + "\n".join("- `" + name + "`" for name in summary["luci"])
                      + "\n\n</details>\n")
    if warning := profile.get('release_warning'):
        notes += "\n> " + warning.replace('{compression}', profile.get('kernel_compression', '').upper()) + "\n"
    notes += "\n<details>\n<summary>源码与文件</summary>\n\n"
    notes += "源码：[" + source["branch"] + " · " + source["commit"][:7] + "](" + repository + "/commit/" + source["commit"] + ")。\n\n"
    if layer := source.get("layer"):
        base_repo = layer["openwrt"]["repository"].removesuffix(".git")
        notes += "移植层基座：[OpenWrt " + layer["openwrt"]["kernel"] + " · " + layer["openwrt"]["commit"][:7] + "](" + base_repo + "/commit/" + layer["openwrt"]["commit"] + ")。\n\n"
    notes += "校验：`sha256sums` · 完整配置：`" + config_name + "` · 包清单：`*.manifest` · 上游差异：`package-audit.json` · 构建记录：`build-info.json`。\n\n"
    notes += "其余构建诊断保存在 Actions 的 logs 附件中。\n\n</details>\n\n"
    notes += "<!-- build-fingerprint:" + lock["fingerprint"] + " -->\n"
    if 'plugin_lock' in lock:
        versions = json.dumps(lock['plugin_lock']['versions'], sort_keys=True, separators=(',', ':'))
        notes += '<!-- plugin-versions:' + versions + ' -->\n'
    if "firmware_fingerprint" in lock:
        notes += firmware_marker(lock["firmware_fingerprint"]) + "\n"
    notes += "<!-- build-ci:" + lock["ci_hash"] + " -->\n"
    notes += config_marker(lock["config"]) + "\n"
    return notes + source_marker(source) + "\n"


def collect(args):
    lock = read_lock(args.lock)
    tree = Path(args.source)
    output = Path(args.output_dir).resolve()
    if output.is_symlink() or (output.exists() and (not output.is_dir() or any(output.iterdir()))):
        raise ValueError("Collection output must be an empty directory")
    profile = lock["profile"]
    platform = lock.get("platform") or profile_platform(profile)
    target = tree / "bin/targets" / platform["target"] / platform["subtarget"]
    actual = (tree / ".config").read_text()
    upstream = merge_config([(tree / ".upstream.config").read_text()])
    validate_config(lock["profile_id"], profile, actual, delta(lock, upstream))
    identity = read_json(tree / ".build-identity.json")
    if identity["profile_id"] != lock["profile_id"]:
        raise ValueError("Build identity profile mismatch")
    if (identity.get("fingerprint") != lock["fingerprint"]
            or identity.get("source_commit") != lock["source"]["commit"]):
        raise ValueError("Build identity does not match the locked source and configuration")
    plugins = read_plugin_lock(tree, lock, identity)
    completion = tree / ".build-complete.json"
    if not completion.is_file() or read_json(completion) != identity:
        raise ValueError("No successful compilation for this build. Run Scripts/compile.sh after prepare.")
    manifest = validate_image_packages(target, profile, lock["profile_id"], platform)
    check_requirements(manifest, profile)
    audit(lock, tree, actual, manifest)
    check = profile.get('image_check')
    fit_images = None
    if check == 'fit-pair':
        fit_images = fit_device_images(target, platform, profile['display_name'])
    elif check in ('emmc-fit', 'emmc-kernel', 'mtwifi-sysupgrade', 'ubi-space', 'ubi-kernel'):
        sysupgrades = list(target.glob('*' + platform['device'] + '*sysupgrade*.bin'))
        if len(sysupgrades) != 1:
            raise ValueError('Expected one sysupgrade image for ' + lock['profile_id'])
        if check == 'emmc-fit':
            validate_jdcloud_sysupgrade(sysupgrades[0], tree, profile.get('kernel_compression', 'lzma'))
        elif check == 'emmc-kernel':
            validate_emmc_kernel(sysupgrades[0], profile.get('kernel_slot'))
        elif check == 'mtwifi-sysupgrade':
            validate_mtk_sysupgrade(sysupgrades[0])
        elif check == 'ubi-kernel':
            validate_ubi_kernel(sysupgrades[0], profile.get('ubi_space'))
        else:
            validate_ubi_space(sysupgrades[0], profile.get('ubi_space'))
    elif check is not None:
        raise ValueError('Unknown image check: ' + check)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="." + output.name + "-", dir=output.parent) as temporary:
        staged = Path(temporary)
        provenance = {**lock, 'plugin_lock': plugins, 'package_candidates': lock['packages'],
                      'packages': {name: {**lock['packages'][name], 'commit': sha}
                                   for name, sha in plugins['versions']['commits'].items()}}
        collect_assets(provenance, tree, staged, target, manifest, identity, fit_images)
        staged.replace(output)


def collect_assets(lock, tree, output, target, manifest, identity, fit_images):
    """Assemble and checksum a complete release in its temporary output directory."""
    profile = lock["profile"]
    platform = lock.get("platform") or profile_platform(profile)
    variant = "-" + profile.get("kernel_compression", "lzma") if profile.get("image_check") == "emmc-fit" else ""
    stamp = lock["profile_id"] + variant + "-" + identity["build_date"] + "-r" + identity["run_id"] + "-" + identity["run_attempt"]
    diagnostics = ROOT / "logs/metadata"
    diagnostics.mkdir(parents=True, exist_ok=True)
    images = []
    for path in sorted(target.iterdir()):
        if not path.is_file():
            continue
        is_image = platform["device"] in path.name and path.name.endswith(IMAGE_EXTENSIONS) and (
            any(s in path.name for s in ("sysupgrade", "factory", "initramfs")) or
            (platform["target"] == "x86" and re.search(r"\.(img(?:\.gz)?|vmdk|vdi|qcow2)$", path.name)))
        if fit_images is not None:
            is_image = path in fit_images
        if is_image:
            if path.is_symlink() or path.stat().st_size == 0:
                raise ValueError("Firmware image must be a nonempty regular file: " + path.name)
            name = dated_filename(path.name, stamp)
            shutil.copy2(path, output / name)
            images.append(name)
        elif path.name.endswith((".buildinfo", ".json")):
            shutil.copy2(path, diagnostics / path.name)
    if not images:
        raise ValueError("No matching firmware images produced")
    config_name = "Config-" + stamp + ".config"
    shutil.copy2(tree / ".config", output / config_name)
    shutil.copy2(manifest, output / (stamp + ".manifest"))
    shutil.copy2(tree / ".package-audit.json", output / "package-audit.json")
    (diagnostics / "config.seed").write_text(serialize_config(lock["config"]))
    (diagnostics / "config.diff").write_text(run("./scripts/diffconfig.sh", cwd=tree) + "\n")
    assets = sorted(p.name for p in output.iterdir()) + ["build-info.json", "sha256sums"]
    info = {**{k: v for k, v in lock.items() if k not in ("config", "requested_packages")}, **identity,
            "images": images, "release_assets": assets,
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
    write_json(output / "build-info.json", info)
    (output / "release-notes.md").write_text(release_notes(lock, identity, config_name, manifest))
    checksums = []
    for name in sorted(assets):
        path = output / name
        if name != "sha256sums":
            checksums.append(file_hash(path) + "  " + path.name + "\n")
    (output / "sha256sums").write_text("".join(checksums))


IMAGE_EXTENSIONS = (".img.gz", ".tar.gz", ".bin", ".itb", ".img", ".vmdk", ".vdi", ".qcow2",
                    ".tar", ".ubi", ".trx", ".chk", ".elf", ".uImage", ".fit")


def dated_filename(name, stamp):
    # Keep multi-part image extensions intact, e.g. .img.gz and .tar.gz.
    suffix = "".join(Path(name).suffixes)
    # Some source names contain dots in version numbers; only use known endings.
    ending = next((s for s in IMAGE_EXTENSIONS if name.endswith(s)), suffix)
    return name[:-len(ending)] + "-" + stamp + ending if ending else name + "-" + stamp
