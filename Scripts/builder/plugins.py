from pathlib import Path
import re
import shutil
import tempfile

from .common import ROOT, SHA
from .sources import checkout, resolve_refs


def install_linux66_honk_stage(package, tree, profile_id):
    compat = package.get("linux66")
    if not compat or profile_id not in compat.get("profiles", []):
        return
    repository = package["repository"]
    prefix = "https://github.com/"
    slug = repository.removeprefix(prefix).removesuffix(".git")
    release = compat["release"]
    core_commit = compat["core_commit"]
    arch = compat["arch"]
    asset = compat["asset"]
    digest = compat["sha256"]
    arch_suffix = {"x86_64": "X86_64", "aarch64": "AARCH64", "armv7": "ARMV7"}.get(arch)
    if not repository.startswith(prefix) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", slug):
        raise ValueError("honk: invalid GitHub compatibility repository")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", release):
        raise ValueError("honk: invalid Linux 6.6 release tag")
    if not SHA.fullmatch(core_commit):
        raise ValueError("honk: invalid Linux 6.6 core commit")
    if arch_suffix is None:
        raise ValueError("honk: unsupported Linux 6.6 compatibility architecture")
    if Path(asset).name != asset or not re.fullmatch(r"[A-Za-z0-9._-]+\.tar\.gz", asset):
        raise ValueError("honk: invalid Linux 6.6 core asset")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("honk: invalid Linux 6.6 core SHA256")
    package_dir = tree / "package/honk"
    if not (package_dir / "Makefile").is_file():
        raise ValueError("honk: integrated recipe is missing")
    stage = (
        "# Generated from Config/packages.toml for the Linux 6.6 compatibility lane.\n"
        "PKG_SOURCE_URL:=https://github.com/" + slug + "/releases/download/" + release + "/\n"
        "HONK_CORE_LANE:=linux66\n"
        "CORE_COMMIT:=" + core_commit + "\n"
        "HONK_ASSET_" + arch_suffix + ":=" + asset + "\n"
        "HONK_HASH_" + arch_suffix + ":=" + digest + "\n"
    )
    (package_dir / "generated-stage.mk").write_text(stage)


def replacement_path(tree, index, recipe, outputs, replace):
    """Return None for a new recipe, False to keep upstream, or one feed link."""
    sources = {meta['source'] for binary, meta in index.items() if binary in outputs}
    if not sources:
        if any(Path(meta['source']).parent.name == recipe for meta in index.values()):
            raise ValueError('Occupied recipe with different outputs: ' + recipe)
        return None
    affected = {binary for binary, meta in index.items() if meta['source'] in sources}
    if not affected.intersection(replace):
        return False
    if len(sources) != 1 or affected - replace:
        raise ValueError('Replacement requires all outputs of one recipe: ' + ', '.join(sorted(affected)))
    source = Path(next(iter(sources)))
    path = tree / source.parent
    if (len(source.parts) != 5 or source.parts[:2] != ('package', 'feeds') or source.name != 'Makefile'
            or not path.is_symlink() or path.parent.resolve() != path.parent.absolute()):
        raise ValueError('Cannot safely replace upstream recipe: ' + str(source))
    return path


def recipe_plan(lock, tree, index):
    replace = set(lock['profile'].get('replace', []))
    wanted = {key[8:] for key, value in lock['config'].items()
              if key.startswith('PACKAGE_') and value in ('y', 'm')} | replace
    candidates = []
    for name, package in lock['packages'].items():
        if package['mode'] not in ('whole', 'nested', 'local'):
            continue
        for directory in package.get('directories', ['.']):
            recipe = package.get('recipe', name) if directory == '.' else Path(directory).name
            if recipe in ('.', '..') or not re.fullmatch(r'[A-Za-z0-9_+.-]+', recipe):
                raise ValueError('Invalid recipe: ' + recipe)
            outputs = set(package.get('outputs', {}).get(recipe, [recipe]))
            candidates.append((name, directory, recipe, outputs))
    plan, claimed, detached = {}, set(), set()
    while candidates:
        pending = []
        for name, directory, recipe, outputs in candidates:
            if not outputs.intersection(wanted):
                pending.append((name, directory, recipe, outputs))
                continue
            package = lock['packages'].get(name, {})
            if package.get('mode') == 'local':
                # Bundled recipes are maintained here and may replace a recipe of
                # the source tree (ZWRT ships its own fwupdate under package/utils).
                link = None
            else:
                link = replacement_path(tree, index, recipe, outputs, replace)
                if link is False:
                    missing = (wanted & outputs) - index.keys()
                    if missing:
                        raise ValueError('Cannot add partial recipe over upstream outputs: ' + ', '.join(sorted(missing)))
                    continue
            if claimed.intersection(outputs) or (link and link in detached):
                raise ValueError('Conflicting recipe candidates: ' + recipe)
            if link:
                detached.add(link)
            claimed.update(outputs)
            plan.setdefault(name, []).append((directory, recipe, link))
            wanted.update(package.get('requires', {}).get(recipe, []))
        if len(pending) == len(candidates):
            break
        candidates = pending
    approved = {name for name, meta in index.items() if tree / Path(meta['source']).parent in detached}
    if replace - approved:
        raise ValueError('No matching feed replacement: ' + ', '.join(sorted(replace - approved)))
    added = {recipe for entries in plan.values() for _, recipe, _ in entries}
    return plan, added


def install_recipes(tree, clone, package, entries):
    for directory, recipe, link in entries:
        origin = clone / directory
        if not origin.resolve().is_relative_to(clone.resolve()) or not (origin / 'Makefile').is_file():
            raise ValueError('Invalid or missing recipe: ' + directory)
        if package['mode'] == 'whole':
            parent = tree / 'package/custom'
        elif package['mode'] == 'local' and (tree / 'package/utils' / recipe).is_dir():
            # The source already ships this recipe under package/utils (ZWRT);
            # overwrite it in place so only one recipe provides the package.
            parent = tree / 'package/utils'
        elif package['mode'] == 'local':
            parent = tree / 'package/custom'
        else:
            parent = tree / 'package'
        target = parent / recipe
        if target.exists():
            shutil.rmtree(target)
        # A recipe may link to a path that exists only on the device, such as an
        # app registration pointing into its own rootfs. There is nothing to copy
        # from such a link, so a recipe that carries one keeps its links as links.
        shutil.copytree(origin, target, ignore=shutil.ignore_patterns('.git', '.github'),
                        symlinks=package.get('keep_symlinks', False))
        if link:
            link.unlink()


def plugin_versions(lock, names, resolved):
    refs = {name: (pkg['repository'], pkg.get('branch'), pkg.get('commit'))
            for name, pkg in lock['packages'].items() if name in names and pkg.get('repository')}
    if refs:
        resolved.update(resolve_refs(refs.values(), resolved))
    return {'commits': {name: resolved[ref] for name, ref in refs.items()}}


def repository_slug(url):
    return url.rstrip('/').removesuffix('.git')


def overlay_packages(root):
    names = set()
    for path in root.rglob('Makefile'):
        if '.git' in path.parts:
            continue
        names.add(path.parent.name)
        content = path.read_text(errors='replace')
        names.update(re.findall(r'(?m)^PKG_NAME[ \t]*:?=[ \t]*(\S+)', content))
        names.update(re.findall(r'(?m)^define[ \t]+Package/([A-Za-z0-9_+.-]+)', content))
    return names


def apply_overlays(lock, tree):
    names = [name for name, package in lock['packages'].items() if package['mode'] == 'overlay']
    if not names:
        return {}, []
    versions = plugin_versions(lock, names, {})
    feeds = {repository_slug(feed['repository']): feed for feed in lock['source']['feeds']}
    touched = set()
    for name in names:
        package = lock['packages'][name]
        feed = feeds.get(repository_slug(package['repository']))
        if feed is None:
            raise ValueError('Overlay repository is not a feed: ' + name)
        if feed['commit'] == versions['commits'][name]:
            continue
        root = tree / 'feeds' / feed['name']
        with tempfile.TemporaryDirectory(prefix='owrt-overlay-') as temporary:
            clone = Path(temporary) / 'source'
            checkout(package['repository'], versions['commits'][name], clone)
            available = set()
            for directory in package['directories']:
                relative = Path(directory)
                origin = clone / relative
                target = root / relative
                if (relative.is_absolute() or not relative.parts or '..' in relative.parts
                        or not origin.resolve().is_relative_to(clone.resolve()) or not origin.is_dir()
                        or not target.resolve().is_relative_to(root.resolve())):
                    raise ValueError('Invalid or missing overlay directory: ' + directory)
                if target.is_symlink() or target.is_file():
                    raise ValueError('Overlay target is not a directory: ' + directory)
                available |= overlay_packages(origin)
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(origin, target, ignore=shutil.ignore_patterns('.git', '.github'))
            missing = sorted(set(package['packages']) - available)
            if missing:
                raise ValueError('Overlay packages missing from directories: ' + ', '.join(missing))
        touched.add(feed['name'])
    return versions, sorted(touched)


DEPENDENCY = re.compile(r'(?<![A-Za-z0-9_.+:-])\+(@?[A-Za-z0-9_.+:-]+)')
DEPENDS = re.compile(r'(?m)^\s*(?:LUCI_)?DEPENDS\s*(?::|\?|\+)?=\s*(.*)$')


def recipe_dependencies(makefile):
    """Unconditional package dependencies of a recipe, as written in its Makefile."""
    text = re.sub(r'\\\n', ' ', makefile.read_text(encoding='utf-8', errors='replace'))
    names = set()
    for value in DEPENDS.findall(text):
        for token in DEPENDENCY.findall(value):
            name = token.split('/')[0]
            if ':' not in token and '@' not in name and '$' not in name:
                names.add(name)
    return names


def check_recipe_dependencies(tree, index, added):
    """Refuse plugin recipes whose unconditional dependencies the source cannot provide."""
    # Kconfig cannot select a package the tree does not provide and says nothing;
    # the rootfs install fails hours later, so stop before anything is compiled.
    provided = set(index) | {alias for meta in index.values() for alias in meta['provides']}
    for name, meta in sorted(index.items()):
        source = Path(meta['source'])
        if source.parent.name not in added or source.parent.parent.name not in ('package', 'custom', 'utils'):
            continue
        missing = recipe_dependencies(tree / source) - provided
        if missing:
            raise ValueError(name + ' depends on packages the source does not provide: '
                             + ', '.join(sorted(missing)))


def integrate(lock, tree, index, overlay=None):
    plan, added = recipe_plan(lock, tree, index)
    versions = plugin_versions(lock, plan, {})
    if overlay:
        versions['commits'].update(overlay['commits'])
    for name, entries in plan.items():
        package = lock['packages'][name]
        if package['mode'] == 'local':
            install_recipes(tree, ROOT / 'Scripts/Packages', package, entries)
            continue
        with tempfile.TemporaryDirectory(prefix='owrt-package-') as temporary:
            clone = Path(temporary) / 'source'
            checkout(package['repository'], versions['commits'][name], clone)
            install_recipes(tree, clone, package, entries)
            staged = {recipe for _, recipe, _ in entries}
            if 'honk' in staged:
                install_linux66_honk_stage(package, tree, lock['profile_id'])
            if 'luci-app-adguardhome-tk' in staged:
                use_packaged_adguardhome(tree)
    # Maintain the old Rust build fix without unrelated theme/download hacks.
    if "rust-host" in lock["source"].get("adaptations", []):
        for path in (tree / "feeds/packages").glob("*/rust/Makefile"):
            path.write_text(path.read_text().replace("ci-llvm=true", "ci-llvm=false"))
    return versions, added


def use_packaged_adguardhome(tree):
    # Use the packaged core without changing its version, Go or service files.
    path = tree / "package/custom/luci-app-adguardhome-tk/root/etc/config/AdGuardHome"
    content, count = re.subn(r"(?m)^([ \t]*option[ \t]+binpath[ \t]+)'[^'\n]*'[ \t]*$",
                            lambda m: m[1] + "'/usr/bin/AdGuardHome'", path.read_text())
    if count != 1:
        raise ValueError("AdGuard Home binary path defaults changed upstream")
    path.write_text(content)
