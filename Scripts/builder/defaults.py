import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import shutil

from .common import ROOT


def shell_quote(value):
    if not isinstance(value, str) or any(character in value for character in "\r\n\0"):
        raise ValueError("Firmware defaults must be single-line strings")
    return shlex.quote(value)


def uci_batch_quote(value):
    # The shell expands here-documents even inside UCI's quote characters.
    # Escape for that outer layer after quoting the value for UCI's parser.
    return shell_quote(value).replace("\\", "\\\\").replace("$", "\\$").replace("`", "\\`")


UCODE_TOKEN = re.compile(
    r"""(?P<comment>//[^\n]*|/\*.*?\*/)|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'"""
    r"""|\x60(?:\\.|[^\x60\\])*\x60|[\w$]+|\S""",
    re.S,
)


def ucode_properties(content, start):
    """Yield top-level property names and value spans, leaving comments at the edges."""
    tokens, nesting = [], []
    pairs = {"(": ")", "[": "]", "{": "}"}
    for token in UCODE_TOKEN.finditer(content, start):
        if token.lastgroup == "comment":
            continue
        value = token[0]
        if not nesting and value in (",", "}"):
            if len(tokens) >= 3 and tokens[1][0] == ":":
                yield tokens[0][0].strip("'\""), tokens[2].start(), tokens[-1].end()
            if value == "}":
                return
            tokens.clear()
            continue
        if value in pairs:
            nesting.append(pairs[value])
        elif value in pairs.values() and (not nesting or nesting.pop() != value):
            break
        tokens.append(token)
    raise ValueError("mac80211 wifi-iface section changed upstream")


def band_ssids(values):
    """Return the default SSID for each radio band."""
    ssid = values["wifi_ssid"]
    return {"2g": ssid,
            "5g": values.get("wifi_ssid_5g", ssid),
            "6g": ssid}


def wireless_country(values):
    country = str(values.get("wifi_country", "US")).upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise ValueError("wifi_country must be a two-letter country code")
    return country


def single_quote(value):
    if not isinstance(value, str) or any(character in value for character in "\r\n\0"):
        raise ValueError("Firmware defaults must be single-line strings")
    return "'" + value.replace("'", "'\\''") + "'"


def ucode_band_ssid_expression(values, variable):
    ssids = band_ssids(values)
    return "(lc(" + variable + ') == "5g" ? ' + json.dumps(ssids["5g"]) + " : " + json.dumps(ssids["2g"]) + ")"


def rewrite_vendor_shell_ssids(content, values):
    ssids = band_ssids(values)
    for band, literal in (("2g", "ImmortalWrt-2.4G"), ("5g", "ImmortalWrt-5G")):
        needle = 'ssid="' + literal + '"'
        if content.count(needle) != 1:
            raise ValueError("Vendor shell Wi-Fi " + band + " SSID defaults changed upstream")
        content = content.replace(needle, "ssid=" + single_quote(ssids[band]))
    optional = 'ssid="ImmortalWrt-6G"'
    if optional in content:
        if content.count(optional) != 1:
            raise ValueError("Vendor shell Wi-Fi 6g SSID defaults changed upstream")
        content = content.replace(optional, "ssid=" + single_quote(ssids["6g"]))
    return content


def rewrite_vendor_ucode_ssids(content, values):
    ssids = band_ssids(values)
    for band, literal in (("2g", '"ImmortalWrt-2.4G"'), ("5g", '"ImmortalWrt-5G"')):
        if content.count(literal) != 1:
            raise ValueError("Vendor Wi-Fi " + band + " SSID defaults changed upstream")
        content = content.replace(literal, json.dumps(ssids[band]))
    optional = '"ImmortalWrt-6G"'
    if optional in content:
        if content.count(optional) != 1:
            raise ValueError("Vendor Wi-Fi 6g SSID defaults changed upstream")
        content = content.replace(optional, json.dumps(ssids["6g"]))
    return content


def rewrite_vendor_shell_country(content, values):
    pattern = r"(?m)^([ \t]*set wireless\.\$\{dev\}\.country=).*$"
    content, count = re.subn(pattern, lambda match: match[1] + uci_batch_quote(wireless_country(values)), content)
    if count != 1:
        raise ValueError("Vendor shell Wi-Fi country default changed upstream")
    return content


def rewrite_vendor_ucode_country(content, values):
    content, count = re.subn(r'"country": "[A-Z]{2}"',
                             lambda _: '"country": ' + json.dumps(wireless_country(values)), content)
    if count != 1:
        raise ValueError("Vendor Wi-Fi country default changed upstream")
    return content


def rewrite_ucidef_board(tree, values):
    """Patch the TYFZA1 port's board.d wireless defaults and its HT20 compatibility check."""
    ssids = band_ssids(values)
    country = wireless_country(values)
    board = tree / "target/linux/rtl9617c/base-files/etc/board.d/03_wireless"
    if not board.is_file():
        raise ValueError("TYFZA1 board wireless defaults are missing")
    content = board.read_text()
    for band, literal in (("2g", "TYFZA1-2.4G"), ("5g", "TYFZA1-5G")):
        pattern = re.compile(
            r"(?m)^([ \t]*ucidef_set_wireless[ \t]+" + band + r"[ \t]+)'" + re.escape(literal)
            + r"'([ \t]+\S+[ \t]+)'[^'\n]*'[ \t]*$")
        content, count = re.subn(
            pattern,
            lambda match: (match[1] + single_quote(ssids[band]) + match[2]
                           + single_quote(values["wifi_password"])),
            content)
        if count != 1:
            raise ValueError("TYFZA1 board Wi-Fi " + band + " defaults changed upstream")
    content, count = re.subn(r'(?m)^([ \t]*ucidef_set_country[ \t]+)"[A-Z]{2}"[ \t]*$',
                             lambda match: match[1] + single_quote(country), content)
    if count != 1:
        raise ValueError("TYFZA1 board Wi-Fi country default changed upstream")
    board.write_text(content)
    script = tree / "target/linux/rtl9617c/base-files/etc/uci-defaults/92-tyfza1-wireless-country"
    if not script.is_file():
        raise ValueError("TYFZA1 wireless defaults script is missing")
    content = script.read_text()
    pattern = re.compile(r"(?m)^([ \t]*)TYFZA1-2\.4G\|PonWRT-2\.4G\)$")
    content, count = re.subn(
        pattern,
        lambda match: match[1] + "TYFZA1-2.4G|PonWRT-2.4G|" + single_quote(ssids["2g"]) + ")",
        content)
    if count != 1:
        raise ValueError("TYFZA1 wireless HT20 compatibility defaults changed upstream")
    needle = '[ "$key" = 88888888 ]'
    if content.count(needle) != 1:
        raise ValueError("TYFZA1 wireless key check changed upstream")
    content = content.replace(needle, '[ "$key" = ' + single_quote(values["wifi_password"]) + ' ]')
    content, count = re.subn(r'(?m)^([ \t]*\[ -n "\$country" \] \|\| uci set "wireless\.\$1\.country=)[A-Z]{2}"$',
                             lambda match: match[1] + country + '"', content)
    if count != 1:
        raise ValueError("TYFZA1 wireless country default changed upstream")
    script.write_text(content)


def rewrite_mac80211_width(content, values):
    width_5g = int(values.get("wifi_5g_width", 80))
    if width_5g not in (80, 160):
        raise ValueError("wifi_5g_width must be 80 or 160")
    # Upstream indents with tabs; tolerate any whitespace so a re-indent cannot
    # silently disable the 5G width cap.
    width_pattern = re.compile(r"(?m)^([ \t]*)else if \(width > 80\)\n[ \t]*width = 80;")
    width_match = width_pattern.search(content)
    if not width_match or len(width_pattern.findall(content)) != 1:
        raise ValueError("mac80211 channel width defaults changed upstream")
    indent = width_match[1]
    body_indent = re.match(r"[ \t]*", width_match[0].split("\n", 1)[1])[0]
    width_override = (
        indent + 'else if (band_name == "5G" && width > ' + str(width_5g) + ")\n"
        + body_indent + "width = " + str(width_5g) + ";\n"
        + width_match[0].replace("width > 80", 'band_name != "5G" && width > 80', 1)
    )
    return content[:width_match.start()] + width_override + content[width_match.end():]


# Each must appear exactly once in a wifi-scripts mac80211.uc that takes the country,
# the SSID and the key from board data (wlan.defaults in /etc/board.json).
BOARD_DEFAULTS_ANCHORS = {
    "wireless defaults lookup": r"defaults = wlan\.defaults\.ssids\?\.\[band_name\]\?\.ssid \? wlan\.defaults\.ssids\?\.\[band_name\] : wlan\.defaults\.ssids\?\.all;",
    "country lookup": r"country = wlan\.defaults\.country;",
    "no-country guard": r"if \(!country && band_name != '2g'\)\n[ \t]*defaults = null;",
    "country line": r"(?m)^set \$\{s\}\.country='\$\{country \|\| ''\}'$",
    "ssid line": r"(?m)^set \$\{si\}\.ssid='\$\{defaults\?\.ssid \|\| \"OpenWrt\"\}'$",
    "encryption line": r"(?m)^set \$\{si\}\.encryption='\$\{defaults\?\.encryption \|\| encryption\}'$",
    "key line": r"(?m)^set \$\{si\}\.key='\$\{defaults\?\.key \|\| \"\"\}'$",
    "disabled line": r"(?m)^set \$\{si\}\.disabled='\$\{defaults \? 0 : 1\}'$",
}
COUNTRY_FALLBACK = re.compile(
    r"\b(?P<variable>\w*country)\s*\|\|\s*(?P<quote>['\"])(?P<fallback>[A-Z0-9]{2})(?P=quote)"
)
WIFI_IFACE_BLOCK = re.compile(r"""set_section\(\s*iface\s*,\s*(['"])wifi-iface\1\s*,\s*\{""")


def uses_board_defaults(content):
    """Tell OpenWrt main's wifi-scripts from ImmortalWrt-style scripts of the same shape."""
    # ImmortalWrt-style scripts spell the interface defaults as a property block;
    # ZWRT's template-style script falls back to a default country. OpenWrt main
    # does neither and reads everything from board data.
    return not WIFI_IFACE_BLOCK.search(content) and not COUNTRY_FALLBACK.search(content)


def rewrite_mac80211_board_defaults(content, values):
    """Patch the wifi-scripts that take their defaults from board data.

    OpenWrt main's script has no default country, SSID or key: without board data
    every radio gets an empty country and a disabled interface. The project's
    values go in through the board data (see board_wireless_script); only the
    interface state and the 5G width cap are written into the script.
    """
    for name, pattern in BOARD_DEFAULTS_ANCHORS.items():
        if len(re.findall(pattern, content)) != 1:
            raise ValueError("mac80211 " + name + " changed upstream")
    # `defaults` is null for a band without an entry in the board data, for example
    # 6 GHz. Upstream keeps such an interface disabled, and so does this line.
    disabled = str(int(values["wifi_disabled"]))
    content = re.sub(BOARD_DEFAULTS_ANCHORS["disabled line"],
                     lambda match: match[0].replace("defaults ? 0 : 1", "defaults ? " + disabled + " : 1"),
                     content)
    return rewrite_mac80211_width(content, values)


def board_wireless_values(values):
    """Return the per-band SSIDs, the encryption and the key for the board data, after checking them."""
    # The script prints these values inside single quotes and UCI has no escape
    # for a single quote inside them, so one in a value would break the whole batch.
    ssids = band_ssids(values)
    for name, value in (("wifi_ssid", ssids["2g"]), ("wifi_ssid_5g", ssids["5g"]),
                        ("wifi_password", values["wifi_password"]), ("wifi_encryption", values["wifi_encryption"])):
        if "'" in value:
            raise ValueError(name + " must not contain a single quote")
    return ssids


def board_wireless_script(values):
    """Return a board.d script that feeds the project's Wi-Fi defaults to OpenWrt's wifi-scripts."""
    ssids = board_wireless_values(values)
    lines = [
        "#!/bin/sh",
        "# Project Wi-Fi defaults for the OpenWrt wifi-scripts that read them from board data.",
        "# Without board data every radio comes up without a country and disabled.",
        ". /lib/functions/uci-defaults.sh",
        "",
        "board_config_update",
        "ucidef_set_country " + single_quote(wireless_country(values)),
    ]
    # No 6 GHz entry: WPA2-PSK is not allowed there and the interfaces stay disabled.
    for band in ("2g", "5g"):
        lines.append("ucidef_set_wireless " + band + " " + single_quote(ssids[band]) + " "
                     + single_quote(values["wifi_encryption"]) + " " + single_quote(values["wifi_password"]))
    lines += ["board_config_flush", "", "exit 0", ""]
    return "\n".join(lines)


BOARD_WIRELESS_NAME = "zz-project-wireless"
# Upstream guards these calls, as in `[ -f "$x" ] && ucidef_set_wireless all ...`.
BOARD_WIRELESS_SETTINGS = re.compile(r"\bucidef_set_(?:country|wireless)\b")
# A recipe may install a file under /etc/board.d under another name, as uboot-envtools
# does with uboot-envtools/files/fw_defaults -> /etc/board.d/05_fw_defaults.
BOARD_INSTALL = re.compile(r"\$\(1\)/etc/board\.d/([A-Za-z0-9_.+-]+)")


def later_board_files(tree):
    """Yield (name, sources) for every board.d file a target, a package or a feed may
    install after the project's own, with the files that show whether it sets Wi-Fi defaults.

    Covered: files kept in an etc/board.d directory, and files a Makefile installs there
    under a fixed name written as $(1)/etc/board.d/<name>. A name assembled from variables
    is not seen.
    """
    later = BOARD_WIRELESS_NAME.encode()
    for base in (tree / "target/linux", tree / "package", tree / "feeds"):
        if not base.is_dir():
            continue
        # Do not follow links: package/feeds/<name> is a link to feeds/<name>, walked there.
        for current, directories, names in os.walk(base, followlinks=False):
            directories[:] = [name for name in directories if name != ".git"]
            folder = Path(current)
            if folder.as_posix().endswith(("base-files/etc/board.d", "files/etc/board.d")):
                for name in names:
                    if name.encode() >= later and (folder / name).is_file():
                        yield name, [folder / name]
            elif "Makefile" in names:
                for name in BOARD_INSTALL.findall((folder / "Makefile").read_text(errors="replace")):
                    if name.encode() >= later:
                        yield name, [path for path in folder.rglob("*") if path.is_file()]


def write_board_wireless(tree, values):
    """Add the project's Wi-Fi defaults as a board.d file that runs after the source's own."""
    # board_detect sources /etc/board.d/* in byte order and a later file replaces
    # an earlier value, so the name has to sort after every file a package or a
    # target may install there, such as uboot-envtools' 05_fw_defaults.
    target = tree / "files/etc/board.d" / BOARD_WIRELESS_NAME
    if target.exists() or target.is_symlink():
        raise ValueError("Project Wi-Fi defaults path is occupied: " + str(target))
    content = board_wireless_script(values)
    for name, sources in later_board_files(tree):
        for path in sources:
            if BOARD_WIRELESS_SETTINGS.search(path.read_text(errors="replace")):
                raise ValueError("A board.d file would override the project Wi-Fi defaults: "
                                 "/etc/board.d/" + name + " (from " + str(path) + ")")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    target.chmod(0o755)


def apply_wireless_defaults(tree, values):
    """Write the project's Wi-Fi defaults into a tree's wifi-scripts, checking every anchor first."""
    path = tree / "package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc"
    original = path.read_text()
    if uses_board_defaults(original):
        content = rewrite_mac80211_board_defaults(original, values)
        write_board_wireless(tree, values)
    else:
        content = rewrite_mac80211_defaults(original, values)
    path.write_text(content)


def rewrite_mac80211_defaults(content, values):
    """Patch OpenWrt's generated Wi-Fi defaults while retaining fail-closed checks."""
    defaults = dict(ssid=values["wifi_ssid"], key=values["wifi_password"],
                    encryption=values["wifi_encryption"], disabled=str(int(values["wifi_disabled"])))
    ssid_expression = ucode_band_ssid_expression(values, "band_name")
    blocks = list(re.finditer(r"""set_section\(\s*iface\s*,\s*(['"])wifi-iface\1\s*,\s*\{""", content))
    if blocks:
        if len(blocks) != 1:
            raise ValueError("mac80211 wifi-iface section changed upstream")
        fields = {}
        for key, start, end in ucode_properties(content, blocks[0].end()):
            if key not in defaults:
                continue
            if key in fields:
                raise ValueError("mac80211 " + key + " defaults changed upstream")
            fields[key] = (start, end)
        if missing := defaults.keys() - fields.keys():
            raise ValueError("mac80211 " + ", ".join(sorted(missing)) + " defaults changed upstream")
        for key, (start, end) in reversed(fields.items()):
            replacement = ssid_expression if key == "ssid" else json.dumps(defaults[key])
            content = content[:start] + replacement + content[end:]
    else:
        for key, value in defaults.items():
            pattern = r"^(set \$\{si\}\." + key + r"=).*$"
            quoted = "'${" + ssid_expression + "}'" if key == "ssid" else uci_batch_quote(value)
            content, count = re.subn(pattern, lambda match: match[1] + quoted, content, flags=re.M)
            if count != 1:
                raise ValueError("mac80211 " + key + " defaults changed upstream")
    content = rewrite_mac80211_width(content, values)
    country = wireless_country(values)
    # Accept both `country || 'US'` and the newer `uc(configured_country || 'US')`.
    # ZWRT uses a double-quoted fallback, while VIKINGYFY uses single quotes.
    # The fallback variable is `country` in old wifi-scripts and
    # `configured_country` in current ones; accept any identifier ending in it.
    if len(COUNTRY_FALLBACK.findall(content)) != 1:
        raise ValueError("mac80211 country fallback changed upstream")
    content = COUNTRY_FALLBACK.sub(
        lambda match: match["variable"] + " || " + match["quote"] + country + match["quote"],
        content,
    )
    return content


def apply_defaults(tree, values, vendor=False, wireless_defaults=None, wireless=True, project_overlay=True, added=()):
    generator = tree / "package/base-files/files/bin/config_generate"
    content = generator.read_text()
    # Mark only newly generated networks. A late defaults hook must run after
    # vendor network hooks, but must never reset a kept-config sysupgrade.
    anchor = "if [ ! -s /etc/config/network ]; then\n"
    if content.count(anchor) != 1:
        raise ValueError("Fresh network generation guard changed upstream")
    content = content.replace(anchor, anchor + "\ttouch /etc/.project-lan-defaults-pending /etc/.project-system-defaults-pending || exit 1\n")
    if '999-project-ipv6' in values['uci_scripts']:
        content = content.replace(anchor, anchor + "\ttouch /etc/.project-ipv6-defaults-pending || exit 1\n")
    generator.write_text(content)
    if wireless and vendor and wireless_defaults == "mtwifi-shell":
        path = tree / "package/mtk/applications/mtwifi-cfg/files/mtwifi.sh"
        content = rewrite_vendor_shell_ssids(path.read_text(), values)
        content = rewrite_vendor_shell_country(content, values)
        needle = "set wireless.default_${dev}.ssid=${ssid}"
        if content.count(needle) != 1:
            raise ValueError("Vendor shell Wi-Fi ssid assignment changed upstream")
        pattern = r"(?m)^([ \t]*set wireless\.default_\$\{dev\}\.encryption=).*$"

        def replace_encryption(match):
            indent = re.match(r"[ \t]*", match[1])[0]
            return (match[1] + uci_batch_quote(values["wifi_encryption"]) + "\n" + indent +
                    "set wireless.default_${dev}.key=" + uci_batch_quote(values["wifi_password"]) + "\n" + indent +
                    "set wireless.default_${dev}.disabled=" + str(int(values["wifi_disabled"])))
        content, count = re.subn(pattern, replace_encryption, content)
        if count != 1:
            raise ValueError("Vendor shell Wi-Fi encryption defaults changed upstream")
        path.write_text(content)
    elif wireless and vendor:
        path = tree / "package/mtk/applications/mtwifi-cfg-ucode/files/lib/wifi/mtwifi.uc"
        content = rewrite_vendor_ucode_ssids(path.read_text(), values)
        content = rewrite_vendor_ucode_country(content, values)
        if content.count(r'"ssid": defs.ssid,') != 1:
            raise ValueError("Vendor Wi-Fi ssid defaults changed upstream")
        content, count = re.subn(
            r'"encryption": "none"',
            lambda _: ('"encryption": ' + json.dumps(values["wifi_encryption"])
                       + ',\n        "key": ' + json.dumps(values["wifi_password"])
                       + ',\n        "disabled": "' + str(int(values["wifi_disabled"])) + '"'),
            content)
        if count != 1:
            raise ValueError("Vendor Wi-Fi encryption defaults changed upstream")
        path.write_text(content)
    elif wireless and wireless_defaults == "ucidef-board":
        rewrite_ucidef_board(tree, values)
    elif wireless:
        apply_wireless_defaults(tree, values)
    overlay = tree / "files/etc/uci-defaults"
    if project_overlay:
        overlay.mkdir(parents=True, exist_ok=True)
        for name in ('95-project-defaults', '999-project-lan', '999-project-theme', *values['uci_scripts']):
            if not re.fullmatch(r'[A-Za-z0-9_-]+', name) or (overlay / name).exists() or (overlay / name).is_symlink():
                raise ValueError('Invalid or occupied UCI defaults path: ' + name)
        for name in values['uci_scripts']:
            original = ROOT / 'Scripts/uci-defaults' / name
            destination = overlay / original.name
            shutil.copy2(original, destination)
            destination.chmod(0o755)
    if values.get("network_tuning"):
        # Boot sysctl applies fq before netifd creates interfaces, not in uci-defaults.
        sysctl = tree / "files/etc/sysctl.d"
        sysctl.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "Scripts/Files/network-tuning.conf", sysctl / "11-project-network.conf")
    if project_overlay:
        # Only system settings; never overwrite restored wireless/network configuration.
        script = "#!/bin/sh\n[ -f /etc/.project-system-defaults-pending ] || exit 0\n"
        for option in ('hostname', 'timezone', 'zonename'):
            script += f"uci set system.@system[0].{option}=" + shell_quote(values[option]) + " || exit 1\n"
        script += "uci commit system || exit 1\n"
        if values.get('theme'):
            script += "uci set luci.main.mediaurlbase=" + shell_quote("/luci-static/" + values["theme"]) + " || exit 1\n"
            script += "uci commit luci || exit 1\n"
            # Keep a late marker so upstream board-level 99-* theme migration
            # cannot replace the project theme after this script runs.
            script += "touch /etc/.project-theme-defaults-pending || exit 1\n"
        script += "rm -f /etc/.project-system-defaults-pending || exit 1\n"
        (overlay / "95-project-defaults").write_text(script)
        (overlay / '95-project-defaults').chmod(0o755)
        if values.get('theme'):
            late_theme = overlay / '999-project-theme'
            late_theme.write_text(
                "#!/bin/sh\n"
                "[ -f /etc/.project-theme-defaults-pending ] || exit 0\n"
                "uci set luci.main.mediaurlbase=" + shell_quote("/luci-static/" + values["theme"]) + " || exit 1\n"
                "uci commit luci || exit 1\n"
                "rm -f /etc/.project-theme-defaults-pending || exit 1\n"
                "exit 0\n"
            )
            late_theme.chmod(0o755)
        lan_address = str(ipaddress.IPv4Address(values['lan_ip'])) + '/24'
        lan = overlay / '999-project-lan'
        lan.write_text('#!/bin/sh\n[ -f /etc/.project-lan-defaults-pending ] || exit 0\n'
                       '[ "$(uci -q get network.lan.proto)" = static ] || exit 1\n'
                       'uci set network.lan.ipaddr=' + shell_quote(lan_address) + ' || exit 1\n'
                       'uci commit network || exit 1\nrm -f /etc/.project-lan-defaults-pending || exit 1\n')
        lan.chmod(0o755)
    password = values.get("root_password_hash")
    if password:
        if not isinstance(password, str) or any(c in password for c in ":\r\n\0") or any(c.isspace() for c in password):
            raise ValueError("Invalid root password hash")
        path = tree / "package/base-files/files/etc/shadow"
        content, count = re.subn(r"^root:[^:]*:", lambda _: "root:" + password + ":", path.read_text(), flags=re.M)
        if count != 1:
            raise ValueError("Cannot set root password hash")
        path.write_text(content)
    if vendor:
        # Set packaged defaults, not restored UCI state. The init scripts respect
        # these switches, so a kept-config sysupgrade must not disable services.
        for relative, options in (
            ("package/honk/files/honk.config", ("enabled",)),
        ):
            path = tree / relative
            if relative.split("/")[1] not in added or not path.is_file():
                continue
            content = path.read_text()
            for option in options:
                pattern = r"(?m)^([ \t]*option[ \t]+" + option + r"[ \t]+)(?:'[^'\n]*'|\"[^\"\n]*\"|\S+)[ \t]*$"
                content, count = re.subn(pattern, lambda m: m[1] + "'0'", content)
                if count != 1:
                    raise ValueError("Service defaults changed upstream: " + relative + " / " + option)
            path.write_text(content)


def customize_luci(tree, values, identity):
    root = tree / "feeds/luci"
    status_files = list((root / "modules/luci-mod-status").rglob("10_system.js"))
    flash_files = list((root / "modules/luci-mod-system").rglob("flash.js"))
    if not status_files or not flash_files:
        raise ValueError("LuCI status/upgrade modules are missing")
    stamp = identity["repository_owner"] + "-" + identity["build_date"]
    for path in status_files:
        legacy = "(luciversion || '')"
        joined = "[firmware, luciversion.branch].filter(Boolean).join(' / ')"
        content = path.read_text()
        if content.count(legacy) == 1 and content.count(joined) == 0:
            replacement = legacy + " + " + json.dumps(" / " + stamp)
        elif content.count(joined) == 1 and content.count(legacy) == 0:
            replacement = (
                "[firmware, luciversion.branch, " + json.dumps(stamp)
                + "].filter(Boolean).join(' / ')"
            )
        else:
            raise ValueError("LuCI firmware version anchor changed upstream")
        path.write_text(content.replace(legacy if legacy in content else joined, replacement))
    lan_ip = str(ipaddress.IPv4Address(values["lan_ip"]))
    for path in flash_files:
        content, count = re.subn(r"(['\"])192\.168\.\d+\.\d+\1",
                                lambda m: m[1] + lan_ip + m[1], path.read_text())
        if not count:
            raise ValueError("LuCI default reconnect IP changed upstream")
        path.write_text(content)
