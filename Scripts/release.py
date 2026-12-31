#!/usr/bin/env python3
"""Select and publish verified firmware artifacts from the build workflow."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

if __package__:
    from .builder.baseline import manifest_contains, manifest_names, parse_manifest
    from .builder.common import ROOT, read_toml
else:
    from builder.baseline import manifest_contains, manifest_names, parse_manifest
    from builder.common import ROOT, read_toml

BEIJING_TIME = timezone(timedelta(hours=8))

# GitHub's API sometimes answers a healthy request with a 5xx, and the publish jobs of
# one run all talk to it in parallel. Retry those failures instead of failing the job.
GH_ATTEMPTS = 6
TRANSIENT_FAILURE = re.compile(
    r'HTTP (?:5\d\d|429)|rate limit|timeout|timed out|connection (?:reset|refused)|'
    r'dial tcp|unexpected EOF|TLS handshake', re.IGNORECASE)


def run_gh(args):
    """Run a gh subcommand, retrying transient API failures; return its stdout."""
    for attempt in range(1, GH_ATTEMPTS + 1):
        result = subprocess.run(['gh', *args], text=True, capture_output=True)
        if result.returncode == 0:
            return result.stdout
        message = ' '.join((result.stderr or result.stdout).split())
        print('gh ' + ' '.join(args[:3]) + ' failed (attempt %d/%d): %s'
              % (attempt, GH_ATTEMPTS, message), flush=True)
        if attempt == GH_ATTEMPTS or not TRANSIENT_FAILURE.search(message):
            raise subprocess.CalledProcessError(result.returncode, ['gh', *args], result.stdout, result.stderr)
        time.sleep(60 if 'rate limit' in message.lower() else min(5 * attempt, 30))


def gh_json(endpoint, paginated=False):
    args = ['api', endpoint]
    if paginated:
        args += ['--paginate', '--slurp']
    return json.loads(run_gh(args))


def all_releases(repository):
    return [r for page in gh_json('repos/' + repository + '/releases?per_page=100', True) for r in page]


def context():
    repository = os.environ['GITHUB_REPOSITORY']
    run_id = os.environ['SOURCE_RUN_ID']
    if not re.fullmatch(r'[1-9][0-9]*', run_id):
        raise ValueError('Invalid source run ID')
    repo = gh_json('repos/' + repository)
    run = gh_json('repos/' + repository + '/actions/runs/' + run_id)
    if (run['path'] != '.github/workflows/build.yml'
            or run['head_repository']['full_name'] != repository
            or run['head_branch'] != repo['default_branch']
            or run['event'] not in ('workflow_dispatch', 'schedule')):
        raise ValueError('Only trusted default-branch firmware builds may be published')
    return repository, repo, run


def job_key(job):
    """Matrix display names may include the kernel compression variant."""
    match = re.fullmatch(r'([a-z0-9-]+)(?: / [a-z0-9-]+)? / (compile|publish)(?: / \2)?', job['name'])
    if not match:
        match = re.match(r'^build \(([^,]+),.*? / (compile|publish)(?: / \2)?$', job['name'])
    return (match[1], match[2]) if match else None


def all_jobs(repository, run):
    """Every job record of the run, including those of earlier attempts."""
    base = 'repos/' + repository + '/actions/runs/' + str(run['id'])
    return [job for page in gh_json(base + '/jobs?filter=all&per_page=100', True) for job in page['jobs']]


def latest_jobs(repository, run):
    # A partial rerun lists the jobs it reuses from an older attempt again under the
    # new attempt number, with their original start time. Keep the newest execution
    # of each job, as the attempt that first ran that execution.
    executions = {}
    for job in all_jobs(repository, run):
        key = job_key(job)
        if key:
            executions.setdefault(key, {}).setdefault(job.get('started_at') or '', []).append(job)
    latest = {}
    for key, runs in executions.items():
        newest = runs[max(runs)]
        latest[key] = min(newest, key=lambda item: (int(item['run_attempt']), int(item['id'])))
    return latest


def verify_build(repository, run, profile, attempt):
    if not re.fullmatch(r'[1-9][0-9]*', attempt):
        raise ValueError('Invalid source build attempt')
    # The matrix names the attempt that built the artifact. Look for that attempt's own
    # record: a rerun of this job alone re-lists the reused compilation under a newer number.
    compiled = [job for job in all_jobs(repository, run)
                if job_key(job) == (profile, 'compile') and str(job['run_attempt']) == attempt]
    if not compiled or any(job['conclusion'] != 'success' for job in compiled):
        raise ValueError('No matching successful compilation; refusing stale or failed build')


def plan():
    repository, _, run = context()
    profiles = read_toml(ROOT / 'Config/profiles.toml')['profiles']
    selected = os.environ.get('PROFILE', 'all')
    if selected != 'all' and selected not in profiles:
        raise ValueError('Unknown profile')
    base = 'repos/' + repository + '/actions/runs/' + str(run['id'])
    jobs = latest_jobs(repository, run)
    pages = gh_json(base + '/artifacts?per_page=100', True)
    available = [a for page in pages for a in page['artifacts'] if not a['expired']]
    matrix = {'include': []}
    has_successful_build = False
    for name in profiles:
        compile_job = jobs.get((name, 'compile'))
        if selected not in ('all', name) or not compile_job or compile_job['conclusion'] != 'success':
            continue
        has_successful_build = True
        attempt = str(compile_job['run_attempt'])
        candidates = [artifact for artifact in available
                      if artifact['name'] == 'firmware-' + name + '-' + attempt]
        if not candidates:
            continue
        artifact = max(candidates, key=lambda item: int(item['id']))
        matrix['include'].append(dict(profile=name, source_run_id=str(run['id']), source_run_attempt=attempt,
                                      artifact_id=str(artifact['id'])))
    if has_successful_build and not matrix['include']:
        raise ValueError('No successful, unexpired firmware artifacts for this selection')
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write('matrix=' + json.dumps(matrix) + '\n')
        output.write('has_releases=' + str(bool(matrix['include'])).lower() + '\n')
    print(json.dumps(matrix))


def validate_info(info, run, profile, attempt=None):
    if (info['profile_id'] != profile or str(info['run_id']) != str(run['id'])
            or info['ci_commit'] != run['head_sha']
            or not re.fullmatch(r'[0-9a-f]{40}', info['ci_commit'])
            or not re.fullmatch(r'[0-9a-f]{64}', info['fingerprint'])):
        raise ValueError('Artifact provenance does not match its source build')
    if attempt is not None and 'run_attempt' in info and str(info['run_attempt']) != attempt:
        raise ValueError('Artifact belongs to a different compilation attempt')


def release_assets(directory, info):
    names = info.get('release_assets')
    if names is None:
        # Keep legacy artifact layouts valid when rerunning older producer jobs.
        return sorted(p for p in directory.iterdir() if p.is_file())
    if (not isinstance(names, list) or not all(isinstance(name, str) for name in names)
            or len(names) != len(set(names))
            or not {'build-info.json', 'sha256sums'}.issubset(names)):
        raise ValueError('Invalid release asset list')
    for name in names:
        if name in ('.', '..', 'release-notes.md') or Path(name).name != name or '\\' in name:
            raise ValueError('Unsafe release asset name')
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Release asset missing: ' + name)
    checksum_names = []
    for line in (directory / 'sha256sums').read_text().splitlines():
        match = re.fullmatch(r'[0-9a-f]{64}  (.+)', line)
        if not match:
            raise ValueError('Invalid checksum entry')
        checksum_names.append(match[1])
    if set(checksum_names) != set(names) - {'sha256sums'} or len(checksum_names) != len(set(checksum_names)):
        raise ValueError('Checksums do not cover exactly the public release assets')
    return sorted(directory / name for name in names)


def release_title(profile_id, profile, built_at):
    name = profile.get('display_name', profile_id)
    built = datetime.fromisoformat(built_at.replace('Z', '+00:00'))
    if built.tzinfo is None:
        built = built.replace(tzinfo=timezone.utc)
    return name + ' · ' + built.astimezone(BEIJING_TIME).strftime('%Y-%m-%d')


def github_slug(url):
    match = re.fullmatch(r'https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?', (url or '').strip())
    return match.group(1) + '/' + match.group(2) if match else None


def release_asset_text(repository, asset):
    endpoint = 'repos/' + repository + '/releases/assets/' + str(asset['id'])
    return run_gh(['api', '-H', 'Accept: application/octet-stream', endpoint])


def manifest_versions(text):
    versions = {}
    for line in text.splitlines():
        match = re.match(r'^([A-Za-z0-9_.+-]+)\s+-\s+(\S+)', line)
        if match:
            versions[match.group(1)] = match.group(2)
    if not versions:
        raise ValueError('Empty or unrecognized manifest')
    return versions


def commit_link(repository_slug, sha, length=8):
    if repository_slug and re.fullmatch(r'[0-9a-f]{40}', sha or ''):
        return f'[`{sha[:length]}`](https://github.com/{repository_slug}/commit/{sha})'
    return f'`{(sha or "")[:length]}`'


def compare_commit_lines(repository_slug, base, head, limit=30):
    try:
        data = gh_json('repos/' + repository_slug + '/compare/' + base + '...' + head)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print('Cannot compare commits for ' + repository_slug + ': ' + str(error))
        return 0, ''
    commits = data.get('commits') or []
    total = data.get('total_commits', len(commits))
    lines = []
    for item in commits[:limit]:
        sha = item.get('sha', '')
        message = ((item.get('commit') or {}).get('message') or '').splitlines()
        subject = message[0].strip() if message else ''
        lines.append('- ' + commit_link(repository_slug, sha, 7) + ' ' + subject)
    remaining = total - min(total, len(commits[:limit]))
    if remaining > 0:
        lines.append(f'- …其余 {remaining} 个提交见[完整对比](https://github.com/{repository_slug}/compare/{base}...{head})')
    return total, '\n'.join(lines)


def describe_source_changes(repository, current_info, previous_info):
    parts = []
    current_source = current_info.get('source') or {}
    previous_source = previous_info.get('source') or {}
    old_slug = github_slug(previous_source.get('repository') or '')
    new_slug = github_slug(current_source.get('repository') or '')
    old_commit, new_commit = previous_source.get('commit'), current_source.get('commit')
    if old_slug and old_slug == new_slug and old_commit and new_commit and old_commit != new_commit:
        total, lines = compare_commit_lines(new_slug, old_commit, new_commit)
        if lines:
            branch = current_source.get('branch') or ''
            title = f'**上游源码**（`{new_slug}`' + (f' `{branch}`' if branch else '') + f'：`{old_commit[:7]}` → `{new_commit[:7]}`，共 {total} 个提交，含上游其它机型的改动）：'
            parts.append(title + '\n' + lines)
    old_ci, new_ci = previous_info.get('ci_commit'), current_info.get('ci_commit')
    if old_ci and new_ci and old_ci != new_ci:
        total, lines = compare_commit_lines(repository, old_ci, new_ci)
        if lines:
            parts.append(f'**项目改动**（`{old_ci[:7]}` → `{new_ci[:7]}`，共 {total} 个提交）：\n' + lines)
    return parts


def describe_package_changes(current_text, previous_text):
    current = manifest_versions(current_text)
    previous = manifest_versions(previous_text)
    added = sorted(current.keys() - previous.keys())
    removed = sorted(previous.keys() - current.keys())
    changed = [(name, previous[name], current[name])
               for name in sorted(current.keys() & previous.keys())
               if previous[name] != current[name]]
    parts = []
    if added:
        parts.append(f'**新增软件包**（{len(added)} 项）：' + '、'.join(f'`{name}`' for name in added))
    if changed:
        limit = 40
        lines = [f'- `{name}`：`{old}` → `{new}`' for name, old, new in changed[:limit]]
        if len(changed) > limit:
            lines.append(f'- …其余 {len(changed) - limit} 项见 `*.manifest`')
        parts.append(f'**版本变化**（{len(changed)} 项）：\n' + '\n'.join(lines))
    if removed:
        parts.append(f'**移除软件包**（{len(removed)} 项）：' + '、'.join(f'`{name}`' for name in removed))
    if not parts:
        parts.append('**软件包**：无变化')
    return parts


def describe_entry_changes(current_info, previous_info):
    parts = []
    old_packages = previous_info.get('packages') or {}
    new_packages = current_info.get('packages') or {}
    lines = []
    for name in sorted(set(old_packages) | set(new_packages)):
        old = old_packages.get(name) or {}
        new = new_packages.get(name) or {}
        old_commit, new_commit = old.get('commit'), new.get('commit')
        if not old_packages.get(name):
            lines.append('- 新增 `' + name + '`' + (f'：`{new_commit[:8]}`' if new_commit else ''))
        elif not new_packages.get(name):
            lines.append('- 移除 `' + name + '`')
        elif old_commit and new_commit and old_commit != new_commit:
            slug = github_slug(new.get('repository') or old.get('repository') or '')
            lines.append(f'- `{name}`：{commit_link(slug, old_commit)} → {commit_link(slug, new_commit)}')
    old_feeds = {f.get('name'): f.get('commit') for f in ((previous_info.get('source') or {}).get('feeds') or []) if f.get('name')}
    new_feeds = {f.get('name'): f.get('commit') for f in ((current_info.get('source') or {}).get('feeds') or []) if f.get('name')}
    for name in sorted(set(old_feeds) | set(new_feeds)):
        old_commit, new_commit = old_feeds.get(name), new_feeds.get(name)
        if old_commit != new_commit:
            lines.append(f'- feed `{name}`：`{(old_commit or "无")[:8]}` → `{(new_commit or "无")[:8]}`')
    if lines:
        parts.append('**插件与外部源**：\n' + '\n'.join(lines))
    return parts


def describe_profile_changes(current_info, previous_info):
    old_profile = previous_info.get('profile') or {}
    new_profile = current_info.get('profile') or {}
    lines = []
    for key, label in (('patches', '构建补丁'), ('features', '功能组')):
        old_set = set(old_profile.get(key) or [])
        new_set = set(new_profile.get(key) or [])
        added = sorted(new_set - old_set)
        removed = sorted(old_set - new_set)
        if added:
            lines.append(f'- **{label}**：新增 ' + '、'.join(f'`{item}`' for item in added))
        if removed:
            lines.append(f'- **{label}**：移除 ' + '、'.join(f'`{item}`' for item in removed))
    old_compression, new_compression = old_profile.get('kernel_compression'), new_profile.get('kernel_compression')
    if old_compression != new_compression:
        lines.append(f'- **内核压缩**：`{old_compression}` → `{new_compression}`')
    old_defaults = previous_info.get('defaults') or {}
    new_defaults = current_info.get('defaults') or {}
    if old_defaults and new_defaults:
        changed = []
        for key in sorted(set(old_defaults) | set(new_defaults)):
            if old_defaults.get(key) != new_defaults.get(key):
                changed.append(f'`{key}`：{old_defaults.get(key)} → {new_defaults.get(key)}')
        if changed:
            lines.append('- **默认设置**：' + '；'.join(changed))
    return ['**构建配置变化**：\n' + '\n'.join(lines)] if lines else []


def compare_release(repository, profile, policy, assets, current_tag=None, releases=None):
    manifests = [path for path in assets if path.suffix == '.manifest']
    if len(manifests) != 1:
        raise ValueError('Expected one firmware package manifest')
    current_text = manifests[0].read_text(encoding='utf-8')
    current = manifest_names(manifests[0])
    report = next((path for path in assets if path.name == 'package-audit.json'), None)
    abis = json.loads(report.read_text(encoding='utf-8')).get('abis', {}) if report else {}
    missing = {name for name in policy.get('protect', []) if not manifest_contains(current, name, abis.get(name))}
    if missing:
        raise ValueError('Protected packages missing before release: ' + ', '.join(sorted(missing)))
    if releases is None:
        releases = all_releases(repository)
    previous = max((r for r in releases if not r['draft'] and not r['prerelease']
                    and r['tag_name'] != current_tag
                    and re.fullmatch(re.escape(profile) + r'-r\d+-\d+', r['tag_name'])),
                   key=lambda r: (r.get('published_at') or '', r['id']), default=None)
    if not previous:
        return '\n### 本版更新\n\n首次发布，无上一版本可对比。\n'
    files = [a for a in previous['assets'] if a['name'].endswith('.manifest')]
    if len(files) != 1:
        print('Previous release has no unique manifest: ' + previous['tag_name'])
        return ''
    old_text = release_asset_text(repository, files[0])
    old = parse_manifest(old_text)
    removed, added = sorted(old - current), sorted(current - old)
    print('Previous release:', previous['tag_name'], 'removed:', removed, 'added:', added)
    parts = [f"与 `{previous['tag_name']}` 对比：新增 {len(added)} 项，移除 {len(removed)} 项（按包名，含 ABI 变化）。"]
    if removed:
        parts.append('移除：' + '、'.join('`' + name + '`' for name in removed))
    previous_info, current_info = {}, {}
    old_infos = [a for a in previous['assets'] if a['name'] == 'build-info.json']
    current_infos = [path for path in assets if path.name == 'build-info.json']
    if len(old_infos) == 1 and len(current_infos) == 1:
        try:
            previous_info = json.loads(release_asset_text(repository, old_infos[0]))
            current_info = json.loads(current_infos[0].read_text(encoding='utf-8'))
        except (subprocess.CalledProcessError, ValueError) as error:
            print('Cannot read build-info for release comparison: ' + str(error))
            previous_info, current_info = {}, {}
    if previous_info and current_info:
        parts.extend(describe_source_changes(repository, current_info, previous_info))
    parts.extend(describe_package_changes(current_text, old_text))
    if previous_info and current_info:
        parts.extend(describe_entry_changes(current_info, previous_info))
        parts.extend(describe_profile_changes(current_info, previous_info))
    return '\n### 本版更新\n\n' + '\n\n'.join(parts) + '\n'


def publish(directory):
    repository, repo, run = context()
    profile = os.environ['PROFILE']
    profiles = read_toml(ROOT / 'Config/profiles.toml')['profiles']
    attempt = os.environ['SOURCE_RUN_ATTEMPT']
    if profile not in profiles:
        raise ValueError('Invalid profile')
    verify_build(repository, run, profile, attempt)
    directory = directory.resolve()
    info = json.loads((directory / 'build-info.json').read_text())
    validate_info(info, run, profile, attempt)
    assets = release_assets(directory, info)
    subprocess.run(['sha256sum', '-c', 'sha256sums'], cwd=directory, check=True)
    marker = '<!-- build-fingerprint:' + info['fingerprint'] + ' -->'
    notes = (directory / 'release-notes.md').read_text()
    if marker not in notes:
        raise ValueError('Release notes fingerprint does not match build metadata')
    tag = profile + '-r' + str(run['id']) + '-' + attempt
    releases = all_releases(repository)
    existing = next((r for r in releases if r.get('tag_name') == tag), None)
    if existing is not None:
        if marker not in (existing.get('body') or ''):
            raise ValueError('Existing release belongs to a different build; refusing replacement')
        if not existing['draft']:
            remote = {a['name']: a['size'] for a in existing['assets']}
            if any(remote.get(p.name) != p.stat().st_size for p in assets):
                raise ValueError('Published release is incomplete; refusing replacement')
            print('Already published: ' + existing['html_url'])
            return
    else:
        notes += compare_release(repository, profile, profiles[profile], assets, current_tag=tag, releases=releases)
        notes += '\n<details>\n<summary>构建追溯</summary>\n\n'
        notes += 'CI：[`' + info['ci_commit'][:7] + '`](https://github.com/' + repository + '/commit/' + info['ci_commit'] + ')'
        notes += ' · [Actions #' + str(run['id']) + '](https://github.com/' + repository + '/actions/runs/' + str(run['id']) + ')。\n\n'
        notes += '完整构建记录见 `build-info.json`；Release 标签仅用于发布索引。\n\n</details>\n'
        with tempfile.TemporaryDirectory() as temporary:
            notes_file = Path(temporary) / 'notes.md'
            notes_file.write_text(notes)
            # A historical CI SHA can require workflows:write after main changes.
            # Target the default branch; record the true build SHA separately above.
            try:
                run_gh(['release', 'create', tag, *map(str, assets), '--draft',
                        '--target', repo['default_branch'], '--title',
                        release_title(profile, profiles[profile], info['built_at']),
                        '--notes-file', str(notes_file), '--repo', repository])
            except subprocess.CalledProcessError:
                # A create whose asset upload failed half-way leaves its draft behind: resume it.
                existing = next((r for r in all_releases(repository) if r.get('tag_name') == tag), None)
                if existing is None:
                    raise
    if existing is not None:
        # Resume only this run's unfinished draft; never replace a published release.
        run_gh(['release', 'upload', tag, *map(str, assets), '--clobber', '--repo', repository])
    run_gh(['release', 'edit', tag, '--draft=false', '--repo', repository])
    print('Published: https://github.com/' + repository + '/releases/tag/' + tag)


if __name__ == '__main__':
    # Keep the script's own lines in order with the gh output they explain.
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('plan')
    publish_parser = commands.add_parser('publish')
    publish_parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    plan() if args.command == 'plan' else publish(args.directory)
