#!/usr/bin/ucode
// SPDX-License-Identifier: GPL-2.0-only
//
// Look for a newer firmware among the GitHub releases of this build and
// install it.
//
// Releases are scanned for an image that matches this boot's profile and whose
// name ends in the build revision, for example
// immortalwrt-mediatek-filogic-tenda_be12-pro-squashfs-sysupgrade-tenda-be12-pro-26.12.26-06.29.29-r51857389731-1.bin.
// The number after the "r" is the GitHub Actions run id and the number after
// the dash is its attempt, so a larger pair is a newer firmware; the tag and
// the title of the release are free text.
// The profile comes from /usr/share/openwrt-build/build-info.json, written by
// this project's build, or from the single keyword in UCI
// fwupdate.main.device_match when set. Older images without the build record
// fall back to /tmp/sysinfo/board_name and /tmp/sysinfo/model.
//
//   fwupdate status              what is known, as JSON
//   fwupdate check               ask GitHub for the latest release for this model
//   fwupdate download            fetch and verify the image of that release
//   fwupdate cancel              stop a running download
//   fwupdate verify              check the downloaded image before installing
//   fwupdate upgrade [-n]        install it (-n: do not keep the settings)
//   fwupdate ignore [revision]   do not announce this release (none: undo)
//   fwupdate daemon              check once a day (run by procd)

'use strict';

let fs = require('fs');
let uci = require('uci');
let math = require('math');

const STATE_DIR = '/tmp/fwupdate';
const CHECK_FILE = STATE_DIR + '/check.json';
const DOWNLOAD_FILE = STATE_DIR + '/download.json';
const IMAGE = STATE_DIR + '/firmware.bin';
const DEFAULT_REPO = 'johnnywongxy/7299';
const PER_PAGE = 100;
const MAX_PAGES = 5;
const CHECK_INTERVAL = 86400;
const RETRY_INTERVAL = 3600;

function config() {
	let c = uci.cursor();
	let s = c.get_all('fwupdate', 'main') || {};

	return {
		auto_check: s.auto_check != '0',
		repo: s.repo || DEFAULT_REPO,
		api_url: s.api_url,
		mirror: s.mirror,
		proxy: s.proxy,
		device_match: s.device_match ? trim(s.device_match) : '',
		ignore: s.ignore
	};
}

// Normalize board_name ("tplink,tl-7dr7299-v1"), model ("TP-Link TL-7DR7299 v1")
// and image names ("...-tplink_tl-7dr7299-v1-squashfs-sysupgrade-...bin") to the same form.
function normalize_model(s) {
	let v = replace(lc(s || ''), /[^a-z0-9]+/g, '_');

	return replace(replace(v, /^_+/, ''), /_+$/, '');
}

function read_first_line(path) {
	let lines = split(fs.readfile(path) || '', '\n');

	return length(lines) ? trim(lines[0]) : '';
}

// True when the key tokens occur in the tokens, never inside a token.
function tokens_contain(tokens, key) {
	let i = 0;

	while (i + length(key) <= length(tokens)) {
		let j = 0;

		while (j < length(key) && tokens[i + j] == key[j])
			j++;

		if (j == length(key))
			return i + length(key);

		i++;
	}

	return -1;
}

function contains(haystack, needle) {
	let i = 0;

	while (i + length(needle) <= length(haystack)) {
		if (substr(haystack, i, length(needle)) == needle)
			return true;

		i++;
	}

	return false;
}

// The manual keyword is a plain substring; automatic candidates must sit on
// a left token boundary and be followed by an image/revision token (or end)
// so a base board like "sr1010" does not match a variant like "sr1010-max".
// A profile id from the build record is matched on token boundaries directly:
// its id is unique to the release even when several profiles share a board.
function model_matches(name, keys, strict) {
	let norm = normalize_model(name);
	let tokens = split(norm, '_');

	for (let k in keys) {
		if (!k)
			continue;

		if (!strict) {
			if (contains(norm, k))
				return true;
			continue;
		}

		let key = split(k, '_');
		let end = tokens_contain(tokens, key);

		if (end < 0)
			continue;

		if (strict == 'profile')
			return true;

		if (end == length(tokens))
			return true;

		let next = tokens[end];

		if (match(next, /^(squashfs|sysupgrade|factory|ubifs|initramfs|ext4|jffs2|combined|owrt|zwrt|firmware|kernel|rootfs|generic)$/) ||
		    match(next, /^r?[0-9]+[a-z]*$/))
			return true;
	}

	return false;
}

function device_matches(name, dev) {
	let strict = dev.source == 'manual' ? false : (dev.source == 'profile' ? 'profile' : true);

	return model_matches(name, dev.keys, strict);
}

function read_json(path) {
	let data = fs.readfile(path);

	if (data == null)
		return null;

	try {
		return json(data);
	}
	catch (e) {
		return null;
	}
}

// The build record embedded by this project names the profile and the run.
function build_info() {
	let info = read_json('/usr/share/openwrt-build/build-info.json');

	if (type(info) != 'object' || !info.profile_id || info.run_id == null || info.run_attempt == null)
		return null;

	let run = '' + info.run_id;
	let attempt = '' + info.run_attempt;

	if (!match(run, /^[0-9]+$/) || !match(attempt, /^[0-9]+$/))
		return null;

	return { profile: info.profile_id, run: +run, attempt: +attempt };
}

function device_model(cfg) {
	if (cfg.device_match) {
		let key = normalize_model(cfg.device_match);

		return { display: cfg.device_match, source: 'manual', keys: key ? [ key ] : [] };
	}

	let info = build_info();

	if (info?.profile) {
		let key = normalize_model(info.profile);

		if (key)
			return { display: info.profile, source: 'profile', keys: [ key ] };
	}

	let board = read_first_line('/tmp/sysinfo/board_name');
	let model = read_first_line('/tmp/sysinfo/model');
	let keys = [];

	for (let cand in [ board, model ]) {
		let key = normalize_model(cand);
		let seen = false;

		for (let existing in keys)
			if (existing == key)
				seen = true;

		if (key && !seen)
			push(keys, key);
	}

	return {
		display: model || board || '',
		source: 'auto',
		keys: keys
	};
}

function parse_revision(rev) {
	let m = match(rev, /^r([0-9]+)(\+([0-9]+))?-([0-9a-f]+)$/);

	if (!m)
		return null;

	let attempt = match(m[4], /^[0-9]+$/) ? +m[4] : null;

	return { revision: rev, count: +m[1] + +(m[3] ?? 0), hash: m[4], attempt: attempt };
}

function revision_newer(a, b) {
	if (!a || !b)
		return false;

	if (a.count != b.count)
		return a.count > b.count;

	if (a.attempt != null && b.attempt != null && a.attempt != b.attempt)
		return a.attempt > b.attempt;

	return false;
}

// Write through a temporary file, so that a reader never sees half of it.
function write_json(path, data) {
	fs.mkdir(STATE_DIR);
	fs.writefile(path + '.tmp', sprintf('%J\n', data));
	fs.rename(path + '.tmp', path);
}

function shell_quote(s) {
	return "'" + replace(s, "'", "'\\''") + "'";
}

function running_firmware() {
	let fw = {};

	for (let line in split(fs.readfile('/etc/openwrt_release') || '', '\n')) {
		let m = match(line, /^(DISTRIB_[A-Z]+)='(.*)'$/);

		if (m)
			fw[m[1]] = m[2];
	}

	let info = build_info();
	let revision = fw.DISTRIB_REVISION;
	let parsed = parse_revision(revision);

	if (info) {
		revision = sprintf('r%d-%d', info.run, info.attempt);
		parsed = parse_revision(revision);
	}

	return {
		description: fw.DISTRIB_DESCRIPTION,
		revision: revision,
		parsed: parsed
	};
}

// curl with the configured proxy; the last line it complains with is the error.
function curl(cfg, args) {
	let errfile = STATE_DIR + '/curl.err';
	let argv = [ 'curl', '-fsS', '-L', '--stderr', errfile, '-A', 'fwupdate' ];

	if (cfg.proxy)
		push(argv, '-x', cfg.proxy);

	push(argv, ...args);
	fs.mkdir(STATE_DIR);

	let rc = system(argv);
	let err = null;

	if (rc != 0) {
		let lines = filter(split(trim(fs.readfile(errfile) || ''), '\n'), length);

		err = length(lines) ? lines[-1] : sprintf('curl exited with code %d', rc);
	}

	fs.unlink(errfile);

	return err;
}

function image_score(name) {
	if (match(name, /(initramfs|recovery|factory|rootfs|vmdk)/))
		return 0;

	if (match(name, /combined-efi/))
		return fs.access('/sys/firmware/efi') ? 3 : 1;

	if (match(name, /combined/))
		return fs.access('/sys/firmware/efi') ? 1 : 3;

	return match(name, /sysupgrade/) ? 2 : 0;
}

function release_image(rel, dev) {
	let best = null;

	for (let a in rel.assets || []) {
		let name = a.name || '';
		let m = match(name, /-(r[0-9]+(\+[0-9]+)?-[0-9a-f]+)\.(bin|itb|img\.gz)$/);

		if (!m || !device_matches(name, dev))
			continue;

		let score = image_score(name);
		let parsed = parse_revision(m[1]);

		if (!score || !parsed || (best && score <= best.score))
			continue;

		let sha256 = match(a.digest || '', /^sha256:([0-9a-f]{64})$/);

		best = {
			score: score,
			image: {
				name: name,
				url: a.browser_download_url,
				size: a.size,
				sha256: sha256 ? sha256[1] : null,
				parsed: parsed
			}
		};
	}

	return best ? best.image : null;
}

function fetch_releases(cfg, page) {
	let out = STATE_DIR + '/releases.json';
	let url = cfg.api_url || sprintf('https://api.github.com/repos/%s/releases?per_page=%d&page=%d',
		cfg.repo, PER_PAGE, page);
	let err = curl(cfg, [ '--connect-timeout', '10', '--max-time', '20',
		'-H', 'Accept: application/vnd.github+json', '-o', out, url ]);
	let body = err ? null : read_json(out);

	fs.unlink(out);

	if (err)
		return { error: err, releases: [] };

	if (type(body) == 'array')
		return { error: null, releases: body };

	if (type(body) == 'object')
		return { error: null, releases: [ body ] };

	return { error: 'GitHub sent something that is not a release', releases: [] };
}

function check() {
	let cfg = config();
	let dev = device_model(cfg);
	let prev = read_json(CHECK_FILE) || {};
	let keep_prev = !prev.error && prev.model == dev.display && prev.model_source == dev.source;
	let result = {
		time: time(),
		error: null,
		notice: null,
		release: keep_prev ? prev.release : null,
		model: dev.display,
		model_source: dev.source
	};

	if (!length(dev.keys)) {
		result.error = cfg.device_match
			? 'device_match has no usable characters; set a model keyword in /etc/config/fwupdate'
			: 'Cannot determine the device model; set device_match in /etc/config/fwupdate';
		write_json(CHECK_FILE, result);

		return result;
	}

	let best = null;
	let error = null;
	let scanned = 0;
	let page = 1;
	let pages = cfg.api_url ? 1 : MAX_PAGES;

	while (page <= pages) {
		let res = fetch_releases(cfg, page);

		if (res.error) {
			error = res.error;
			break;
		}

		scanned += length(res.releases);

		for (let rel in res.releases) {
			if (rel.draft || rel.prerelease)
				continue;

			let img = release_image(rel, dev);

			if (!img || !img.parsed)
				continue;

			if (!best || revision_newer(img.parsed, best.image.parsed))
				best = {
					tag: rel.tag_name,
					name: rel.name || rel.tag_name,
					url: rel.html_url,
					published: rel.published_at,
					notes: rel.body,
					image: img
				};
		}

		if (best || length(res.releases) < PER_PAGE)
			break;

		page++;
	}

	if (error)
		result.error = error;
	else if (best)
		result.release = best;
	else
		result.notice = sprintf('No firmware for model "%s" found in the latest %d releases',
			dev.display, scanned);

	write_json(CHECK_FILE, result);

	return result;
}

function process_alive(pid) {
	return pid && fs.access(sprintf('/proc/%d', pid));
}

function download_state() {
	let st = read_json(DOWNLOAD_FILE);

	if (!st)
		return { state: 'none' };

	if (st.state == 'downloading' || st.state == 'verifying') {
		if (!process_alive(st.pid))
			return { ...st, state: 'failed', error: 'The download stopped' };

		st.received = fs.stat(IMAGE + '.part')?.size ?? 0;
	}

	if (st.state == 'ready' && !fs.access(IMAGE))
		return { state: 'none' };

	return st;
}

// What the overview and the update page show.
function status() {
	let cfg = config();
	let dev = device_model(cfg);
	let fw = running_firmware();
	let chk = read_json(CHECK_FILE);
	let update = 'unknown';

	// A cached release checked for another model or keyword must not be offered.
	if (chk && (chk.model != dev.display || chk.model_source != dev.source))
		chk = null;

	let img = chk?.release?.image;

	if (!chk?.release)
		update = 'unchecked';
	else if (fw.parsed && img?.parsed) {
		if (revision_newer(img.parsed, fw.parsed))
			update = (img.parsed.revision == cfg.ignore) ? 'ignored' : 'available';
		else if (revision_newer(fw.parsed, img.parsed))
			update = 'newer';
		else
			update = (img.parsed.revision == fw.parsed.revision) ? 'current' : 'different';
	}

	return {
		firmware: fw,
		auto_check: cfg.auto_check,
		device_match: cfg.device_match,
		model: dev.display,
		model_source: dev.source,
		ignore: cfg.ignore,
		checked: chk?.time,
		error: chk?.error,
		notice: chk?.notice,
		release: chk?.release,
		update,
		download: download_state()
	};
}

function free_tmp_bytes() {
	let p = fs.popen('df -k /tmp 2>/dev/null', 'r');
	let out = p ? p.read('all') : '';

	p?.close();

	let m = match(out, /\n\S+\s+[0-9]+\s+[0-9]+\s+([0-9]+)/);

	return m ? +m[1] * 1024 : null;
}

function sha256(path) {
	let p = fs.popen('sha256sum ' + shell_quote(path), 'r');
	let out = p ? p.read('all') : '';

	p?.close();

	return match(out, /^[0-9a-f]{64}/)?.[0];
}

function download() {
	let cfg = config();
	let dev = device_model(cfg);
	let img = read_json(CHECK_FILE)?.release?.image;
	let cur = download_state();

	if (cur.state == 'downloading' || cur.state == 'verifying')
		return 'A download is already running';

	if (!img?.url || !img?.sha256)
		return 'The latest release has no image with a revision and a SHA-256 digest';

	if (!device_matches(img.name, dev))
		return 'The release image does not match this device model';

	if (cur.state == 'ready' && cur.sha256 == img.sha256)
		return null;

	fs.unlink(IMAGE);
	fs.unlink(IMAGE + '.part');

	// sysupgrade needs room in RAM next to the image as well.
	let free = free_tmp_bytes();

	if (free != null && free < img.size + 16 * 1024 * 1024) {
		let err = sprintf('Not enough free memory: the image needs %d MiB, %d MiB are free',
			img.size / 1048576 + 16, free / 1048576);

		write_json(DOWNLOAD_FILE, { state: 'failed', error: err });

		return err;
	}

	// readfile runs in this process, so /proc/self is the download itself.
	let st = {
		state: 'downloading',
		pid: +split(fs.readfile('/proc/self/stat') || '', ' ')[0] || null,
		revision: img.parsed.revision,
		name: img.name,
		size: img.size,
		sha256: img.sha256,
		started: time()
	};

	write_json(DOWNLOAD_FILE, st);

	let err = curl(cfg, [ '--connect-timeout', '15', '--retry', '2',
		'--speed-limit', '1024', '--speed-time', '60',
		'-o', IMAGE + '.part', (cfg.mirror || '') + img.url ]);

	if (!err) {
		st.state = 'verifying';
		write_json(DOWNLOAD_FILE, st);

		if (sha256(IMAGE + '.part') != img.sha256)
			err = 'The SHA-256 of the downloaded image does not match the release';
	}

	if (err) {
		fs.unlink(IMAGE + '.part');
		write_json(DOWNLOAD_FILE, { ...st, state: 'failed', pid: null, error: err });

		return err;
	}

	fs.rename(IMAGE + '.part', IMAGE);
	write_json(DOWNLOAD_FILE, { ...st, state: 'ready', pid: null, finished: time() });

	return null;
}

function cancel() {
	let st = download_state();

	if (st.state != 'downloading' && st.state != 'verifying')
		return 'No download is running';

	// The rpcd plugin starts the download in a session of its own: stop curl too.
	if (system([ 'kill', '-TERM', '-' + st.pid ]) != 0)
		system([ 'kill', '-TERM', '' + st.pid ]);

	fs.unlink(IMAGE + '.part');
	write_json(DOWNLOAD_FILE, { state: 'none' });

	return null;
}

// The image must still be the one the release names, and sysupgrade must accept it.
function verify() {
	let dev = device_model(config());
	let st = download_state();

	if (st.state != 'ready')
		return 'No downloaded image';

	if (st.name && !device_matches(st.name, dev))
		return 'The downloaded image does not match this device model';

	if (sha256(IMAGE) != st.sha256)
		return 'The downloaded image has changed since it was verified';

	// --test asks validate_firmware_image for the current board and platform;
	// it fails when the platform rejects the image or its device metadata.
	if (system([ '/sbin/sysupgrade', '--test', IMAGE ]) != 0)
		return 'sysupgrade does not accept the image';

	return null;
}

function upgrade(keep) {
	let err = verify();

	if (err)
		return err;

	let argv = [ '/sbin/sysupgrade' ];

	if (!keep)
		push(argv, '-n');

	push(argv, IMAGE);

	return (system(argv) == 0) ? null : 'sysupgrade failed';
}

function ignore(rev) {
	let c = uci.cursor();

	if (rev)
		c.set('fwupdate', 'main', 'ignore', rev);
	else
		c.delete('fwupdate', 'main', 'ignore');

	c.commit('fwupdate');

	return null;
}

// Check a few minutes after the start and then once a day, at a time that
// differs from router to router. A check that failed, for example before the
// WAN was up, is repeated after an hour.
function daemon() {
	math.srand(time());
	sleep((300 + math.rand() % 600) * 1000);

	while (true) {
		let last = read_json(CHECK_FILE);
		let due = (last?.time ?? 0) + (last?.error ? RETRY_INTERVAL : CHECK_INTERVAL) - time();

		if (due > 0) {
			sleep((due + math.rand() % 600) * 1000);
			continue;
		}

		if (config().auto_check)
			check();
		else
			sleep(CHECK_INTERVAL * 1000);
	}
}

function result(err) {
	if (err) {
		warn(err, '\n');
		exit(1);
	}

	exit(0);
}

switch (ARGV[0]) {
case 'status':
	print(sprintf('%J\n', status()));
	break;

case 'check': {
	let res = check();

	print(sprintf('%J\n', status()));
	exit(res.error ? 1 : 0);
}

case 'download':
	result(download());

case 'cancel':
	result(cancel());

case 'verify':
	result(verify());

case 'upgrade':
	result(upgrade(ARGV[1] != '-n'));

case 'ignore':
	result(ignore(ARGV[1]));

case 'daemon':
	daemon();
	break;

default:
	warn('usage: fwupdate status|check|download|cancel|verify|upgrade [-n]|ignore [revision]|daemon\n');
	exit(2);
}
