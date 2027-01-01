"""Plan and verify upstream-first ImmortalWrt builds."""
import argparse
import re
import subprocess

from .artifacts import IMAGE_CHECKS, collect, image_space, validate_requirements
from .cache import cache_plan, cache_refresh
from .common import ROOT, read_lock, read_toml, run
from .fingerprints import ci_hash
from .config import compression_profile, config_for, profile_platform
from .pipeline import prepare
from .planner import plan
from .sources import checkout_locked, parse_feeds


EXECUTABLE_PATHS = (
    re.compile(r"^Scripts/uci-defaults/[^/]+$"),
    re.compile(r"^Scripts/Packages/[^/]+/root/(?:usr/libexec/rpcd|etc/init\.d|etc/uci-defaults|etc/hotplug\.d|usr/bin|usr/sbin|sbin|bin)/[^/]+$"),
)


def check_script_modes():
    """Refuse scripts installed to executable locations whose Git mode is not 100755.

    OpenWrt package recipes copy root/ files with their source permissions and
    rpcd only loads /usr/libexec/rpcd/* files with the user execute bit, so a
    script committed from Windows without the execute bit fails at runtime.
    """
    entries = run("git", "ls-files", "--stage", "-z", cwd=ROOT).split("\0")
    wrong = []
    for entry in filter(None, entries):
        meta, path = entry.split("\t", 1)
        mode = meta.split()[0]
        if any(pattern.match(path) for pattern in EXECUTABLE_PATHS) and mode != "100755":
            wrong.append(f"{path} ({mode})")
    if wrong:
        raise ValueError("Scripts in executable locations need Git mode 100755: " + ", ".join(wrong))


def check(args):
    check_script_modes()
    specs = read_toml(ROOT / 'Config/profiles.toml')
    packages = read_toml(ROOT / 'Config/packages.toml')
    defaults = read_toml(ROOT / 'Config/firmware-defaults.toml')
    read_toml(ROOT / 'Config/build-settings.toml')
    features = {p.stem for p in (ROOT / 'Config/features').glob('*.config')}
    validate_requirements(read_toml(ROOT / 'Config/manifest-requirements.toml'), features)
    for script in defaults.get('uci_scripts', []):
        if not (ROOT / 'Scripts/uci-defaults' / script).is_file():
            raise ValueError('Missing uci-defaults script: ' + script)
    for feature, fdefaults in defaults.get('feature_defaults', {}).items():
        if feature not in features:
            raise ValueError('Unknown feature in firmware-defaults.toml: ' + feature)
        for script in fdefaults.get('uci_scripts', []):
            if not (ROOT / 'Scripts/uci-defaults' / script).is_file():
                raise ValueError('Missing uci-defaults script: ' + script)
    for name, package in packages.items():
        unknown = set(package.get('profiles', [])) - specs['profiles'].keys() - {'all'}
        feature = package.get('feature')
        if feature is not None and feature not in features:
            raise ValueError('Unknown plugin feature: ' + name)
        if not package.get('profiles') and not feature:
            raise ValueError('Missing plugin selector: ' + name)
        if unknown or package['mode'] not in ('whole', 'nested', 'overlay', 'local'):
            raise ValueError('Invalid plugin configuration: ' + name)
        if not isinstance(package.get('keep_symlinks', False), bool):
            raise ValueError('Invalid plugin configuration: ' + name)
        if package['mode'] in ('overlay', 'local') and not package.get('directories'):
            raise ValueError('Plugin needs directories: ' + name)
        if package['mode'] == 'overlay' and not package.get('packages'):
            raise ValueError('Feed overlay needs directories and packages: ' + name)
        if package['mode'] == 'local':
            for directory in package['directories']:
                origin = ROOT / 'Scripts/Packages' / directory
                if not directory or not origin.is_dir() or not (origin / 'Makefile').is_file():
                    raise ValueError('Missing local recipe: ' + directory)
        linux66_unknown = set(package.get('linux66', {}).get('profiles', [])) - specs['profiles'].keys()
        if linux66_unknown:
            raise ValueError('Invalid linux66 profile in plugin: ' + name)
    for name, source in specs['sources'].items():
        extra = source.get('extra_feeds', [])
        if not isinstance(extra, list) or not all(isinstance(line, str) for line in extra):
            raise ValueError('extra_feeds must be a list of feed lines: ' + name)
        try:
            parse_feeds('\n'.join(extra))
        except ValueError as error:
            raise ValueError(name + ': extra_feeds: ' + str(error)) from None
    for name, profile in specs['profiles'].items():
        source = specs['sources'][profile['source']]
        config = config_for(profile)
        patches = list(profile.get('patches', [])) + list(compression_profile(name, profile).get('patches', []))
        patches.extend(p for p in profile.get('compression_patches', {}).values() if p)
        for patch in dict.fromkeys(patches):
            if not (ROOT / patch).is_file():
                raise ValueError('Missing patch: ' + patch)
        # An image check that cannot run has to fail here, not after the build.
        if profile.get('image_check') not in (None,) + IMAGE_CHECKS:
            raise ValueError(name + ': unknown image check: ' + str(profile['image_check']))
        if profile.get('image_check') in ('ubi-space', 'ubi-kernel'):
            try:
                image_space(profile.get('ubi_space'))
            except ValueError as error:
                raise ValueError(name + ': ' + str(error)) from None
        if profile.get('image_check') == 'emmc-kernel':
            slot = profile.get('kernel_slot')
            if type(slot) is not int or slot <= 0:
                raise ValueError(name + ': emmc-kernel needs kernel_slot: the kernel partition size in whole bytes')
        print(name, source['branch'], profile_platform(profile)['device'], len(config), 'settings')


def local(args):
    """Run the CI stages locally in a fresh Linux workspace; never publish."""
    lock = read_lock(args.lock)
    if lock['ci_hash'] != ci_hash():
        raise ValueError('The lock requires a matching repository checkout')
    args.commit = lock['source']['commit']
    args.fingerprint = lock['fingerprint']
    checkout_locked(args)
    prepare(args)
    if args.command == 'build':
        subprocess.run(['bash', ROOT / 'Scripts/compile.sh', args.source, ROOT / 'logs'], check=True)
        collect(args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    p = sub.add_parser("plan")
    p.add_argument("--profile", default="all")
    p.add_argument("--commit")
    p.add_argument("--packages", default="")
    p.add_argument("--kernel-compression", choices=("profile", "lzma", "gzip"), default="profile")
    p.add_argument("--event", default="workflow_dispatch")
    p.add_argument("--force", action="store_true")
    p.add_argument("--output-dir", default=".state")
    p.add_argument("--github-output")
    for name in ("prepare", "collect", "validate", "build"):
        p = sub.add_parser(name)
        p.add_argument("--source", required=True)
        p.add_argument("--lock", required=True)
        if name in ("collect", "build"):
            p.add_argument("--output-dir", default="out")
    p = sub.add_parser("cache-plan")
    p.add_argument("--source", required=True)
    p.add_argument("--lock", required=True)
    p.add_argument("--github-output", required=True)
    p = sub.add_parser("cache-refresh")
    p.add_argument("--source", required=True)
    p = sub.add_parser("checkout")
    p.add_argument("--source", required=True)
    p.add_argument("--lock", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--fingerprint", required=True)
    args = parser.parse_args()
    {"validate": local, "build": local, "check": check, "plan": plan, "checkout": checkout_locked, "prepare": prepare, "collect": collect,
     "cache-plan": cache_plan, "cache-refresh": cache_refresh}[args.command](args)


if __name__ == "__main__":
    main()
