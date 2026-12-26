<div align="center">

# ImmortalWrt Build

多机型固件自动构建 · 独立发布

[下载固件](https://github.com/johnnywongxy/7299/releases) · [在线构建](https://github.com/johnnywongxy/7299/actions/workflows/build.yml) · [仓库检查](https://github.com/johnnywongxy/7299/actions/workflows/check.yml)

</div>

## 机型

| 机型 | 特性 | PassWall | honk | EasyTier | AdGuard Home | usteer |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| x86-64<br><sub>[VIKINGYFY/owrt][viking]</sub> | x86-64 · BIOS / UEFI · VMDK · 无 Wi-Fi | ✅ | ✅ | ✅ | ✅ | — |
| TL-7DR7299 · MT76<br><sub>[VIKINGYFY/owrt][viking]</sub> | MT7988A · MT7992 Wi-Fi 7（BE7200）· 10G SFP+ · 开源无线 | ✅ | ✅ | ✅ | ✅ | ✅ |
| TL-7DR7299 · MTK<br><sub>[padavanonly/6.6][padavan]</sub> | MT7988A · MT7992 Wi-Fi 7（BE7200）· 10G SFP+ · 闭源无线 · HNAT / WARP · TurboACC / eQoS | ✅ | ✅ | ✅ | ✅ | — |
| Xiaomi BE6500<br><sub>[VIKINGYFY/owrt][viking]</sub> | IPQ5312 · QCA8386 · QCN9274 ath12k 开源无线 · PPE | — | — | — | — | ✅ |
| Tenda BE12 Pro<br><sub>[VIKINGYFY/owrt][viking]</sub> | MT7987A · MT7992 Wi-Fi 7 · 开源无线 | — | — | — | — | ✅ |
| S20P · MT76<br><sub>[VIKINGYFY/owrt][viking]</sub> | MT7986A · 开源无线 | ✅ | ✅ | ✅ | ✅ | ✅ |
| S20P · MTK<br><sub>[chasey-dev/25.12][chasey]</sub> | MT7986A · 闭源无线 · HNAT / WARP | ✅ | ✅ | ✅ | ✅ | — |
| JDCloud RE-CS-06<br><sub>[VIKINGYFY/owrt][viking]</sub> | IPQ5322 · QCA8386 · QCN9274 ath12k 开源无线 · PPE · eMMC · LZMA / FIT | ✅ | ✅ | ✅ | ✅ | ✅ |
| Youhua PT1500-H01<br><sub>[crysister/rtl9617c][rtl]</sub> | RTL9617C · 10G PON · 1×2.5G + 3×GE · ONU / PE 管理 · 无 Wi-Fi / FXS | ✅ | ✅ | ✅ | ✅ | — |
| ZTE ZXHN G7615 v1<br><sub>[fxfall/ZWRT][zwrt]</sub> | ZX279132 · 10G PON · 1×2.5G + 3×1G · MT7916 Wi-Fi 6 · LZMA / FIT · Syzygy zwrt-full（12M kernel + 229M UBI） | ✅ | ✅ | ✅ | ✅ | — |
| ZTE ZXHN F7005TV3<br><sub>[fxfall/ZWRT][zwrt]</sub> | ZX279133 · 10G PON · 1×2.5G + 3×1G · 无 Wi-Fi / USB · 16M kernel + 216M UBI | ✅ | ✅ | ✅ | ✅ | — |
| Xiaomi Redmi AX6000 · MTK<br><sub>[padavanonly/24.10-6.6][padavan-2410]</sub> | MT7986A · MT7976 Wi-Fi 6（AX6000）· 512MB SPI-NAND · U-Boot 布局 · 闭源无线 · HNAT / WARP | ✅ | ✅ | ✅ | ✅ | — |
| Tianyi TYFZA1<br><sub>[PonWRT-TYFZA1][tyfza1]</sub> | RTL9617C · 10G EPON / XG(S)-PON · RTL8852C + RTL8192XB Wi-Fi 6 · 硬件转发 | ✅ | ✅ | ✅ | ✅ | — |
| Ruijie RG-X60 Pro · 107m<br><sub>[padavanonly/24.10-6.6][padavan-2410]</sub> | MT7986A · MT7976 Wi-Fi 6（AX6000）· 128MB SPI-NAND · 107m 布局 · 闭源无线 · HNAT / WARP | ✅ | ✅ | ✅ | ✅ | — |

`✅` 集成 · `—` 未集成。PassWall 机型统一启用 sing-box、GeoView 和 Nftables 透明代理。

全部机型启用 UPnP 和 KMS。全部机型的 dnsmasq 为 2.93。

全部机型内置固件更新组件 `fwupdate` / `luci-app-fwupdate`（LuCI「系统 → 固件更新」页与概览提醒）：默认检查 GitHub Releases 中 `johnnywongxy/7299` 的最新版本，按机型匹配镜像、校验 SHA-256 后调用 sysupgrade 安装；可在页面里关闭自动检查、配置下载加速镜像或代理，或用「机型匹配关键词」覆盖自动识别的机型。

## 默认

- 管理：`192.168.5.254`（ZTE G7615 / F7005TV3 为 `192.168.1.1`） · `root` / 空密码
- 无线：2.4G `Merlin` · 5G `Merlin_5G` · `1234567` · US · 5G 80MHz（TYFZA1 密码 `88888888`、国家 CN）
- 界面：MaoFan（备选 bootstrap）· 简体中文
- 时区：Asia/Shanghai · 漫游：usteer（启用了 `roaming` 特性组的机型）
- ZTE G7615 / F7005TV3 内置 nftables 全锥形 NAT（`kmod-nft-fullcone`）：默认 `fullcone=1`、`fullcone6=0`，与上游默认的 `flow_offloading_hw=1` 同开；如遇 LAN 侧访问异常，可先关闭硬件流量卸载或全锥排查（参考 [ZWRT issue #170](https://github.com/fxfall/ZWRT/issues/170)）。

## 使用

- **手动构建**：Actions 选机型或 `all`；`validate_only=true` 只校验，不编译不发布
- **自动构建**：计划每日 01:58（UTC 17:58，cron `58 17 * * *`）检查源码 / 插件 / 配置，有变化才构建；GitHub Actions 的 schedule 队列存在延迟（近期实际多在 06:00 前后启动），准点以 Actions 页面为准；02:30 兜底清理同样受 schedule 延迟影响
- **发布**：除 `validate_only=true` 外，所有构建都会发布成功机型的 Release，每机型保留 2 个；每个 Release 的说明自动附带“本版更新”栏（与上一版对比：上游与项目提交、包新增及版本变化、插件与 feed 提交、构建补丁 / 特性 / 默认设置变化）
- **缓存**：ccache + host / toolchain 按兼容组共享，hostpkg 按机型独立
- **清理**：`cleanup.yml` 在构建完成后及每日 02:30 清理旧 Release、缓存和运行记录

## 配置

| 文件 | 用途 |
| :--- | :--- |
| `Config/profiles.toml` | 机型、源码、特性、包策略 |
| `Config/devices/<机型>.config` | target / device 与差异配置 |
| `Config/features/<特性>.config` | 可选特性组配置片段 |
| `Config/packages.toml` | 第三方插件候选源、Go 工具链覆盖 |
| `Config/firmware-defaults.toml` | 网络、主题、时区 |
| `Config/build-settings.toml` | 并发、定时、保留周期 |
| `Config/manifest-requirements.toml` | 发布前按包清单校验的承诺 |
| `Scripts/Patches/` | 机型源码补丁（内核压缩、布局、无线等） |
| `Scripts/Packages/` | 仓库内置软件包配方（fwupdate / luci-app-fwupdate） |
| `Scripts/uci-defaults/` | 首次启动默认设置脚本 |
| `Scripts/Ports/` | TYFZA1 移植层附带文件 |

可选私有覆盖：`Config/PRIVATE.config`、`Scripts/PRIVATE.sh`，不入库。

## 本地检查

需要 Python 3.11+。

```bash
python3 Scripts/build.py check
python3 Scripts/build.py plan --profile x86-64 --force
```

编译需在 Linux 上进行，详见 `python3 Scripts/build.py --help`。

## 注意

- 构建以上游板级默认配置为基线，只叠加机型差异；未授权的包移除或替换会直接失败。
- MT76 / MTK 两版不保证互刷，S20P 同理；H01 与 H10 不可混刷。
- G7615 仅适用于 v1（ZX279132）；本项目通过 `Scripts/Patches/zwrt-zte-g7615-lzma-kernel.patch`（LZMA/FIT 内核）与 `Scripts/Patches/zwrt-zte-g7615-zwrt-full-layout.patch` 将上游 next 的 Syzygy `prod-single-104` 双 UBI 改为 `zwrt-full` 布局：13 MiB 只读保护区 + 12 MiB 64-bit FIT 内核（0x00d00000）+ 229 MiB 共享 UBI（0x01a00000，`ubi0:rootfs` SquashFS 与 `ubi0:rootfs_data` UBIFS overlay）+ 1 MiB `bbt_reserved`。该共享 UBI 布局的系统内 sysupgrade 走标准 kernel+ubi 路径，不包含原厂 U-Boot 2016.01 的拒绝检查（只在 `prod-single-104` 双 UBI 路径）。持久化刷入前必须先安装现代 Syzygy U-Boot（M6.16-OPEN 或更新）并在其分区预设中切换 `zwrt-full`，再从 Syzygy Web 恢复页 `/flash-combo` 刷入 `sysupgrade.bin`；不要在旧 `prod-single-104` 固件系统内直接 sysupgrade 切换布局，也不要在原厂 U-Boot 下刷写。`parameter tags`、`wlan`、`usercfg` 等原厂校准与配置分区切勿擦写（CU / CT 光校准位置不同）；上游仍标记为测试中，不要把 sysupgrade 当作原厂首次刷入包。
- ZTE ZXHN F7005TV3 仅适用于中国电信版 F7005TV3（DTS `zx279133-zte-f7005tv3`）：原厂前 23 MiB 分区（含 4 MiB `parameter tags`）与尾部 1 MiB `bbt_reserved` 只读，本镜像写入 16 MiB 裸 FIT 内核（0x01700000）和 216 MiB UBI（0x02700000）；与 F7005MV3 等机型分区偏移不同，不能跨机型套用。首次刷入需拆机接 3.3V TTL，经 U-Boot TFTP 引导 initramfs.itb，备份只读分区后在内存版执行 `sysupgrade -n`，刷完后在 U-Boot 中修改 `mtdparts` / `bootcmd` 并 `saveenv`，详见上游 [F7005TV3 TTL 刷机指南](https://github.com/fxfall/ZWRT/blob/next/docs/flashing/ttl-flash-f7005tv3.md)。
- 赵云使用 LZMA / FIT 内核，保留上游 7 MiB 内核区与 eMMC 布局，刷前确认引导器兼容。
- Xiaomi Redmi AX6000 · MTK 仅适用于改装 512MB SPI-NAND 并使用 512M 版 BL2 / U-Boot（U-Boot 布局）的机器：分区沿用 [lgs2007m/Redmi-AX6000-SPI-NAND-512MB](https://github.com/lgs2007m/Redmi-AX6000-SPI-NAND-512MB) 的方案（ubi 490MB，SPI-NAND 52MHz），原厂 128MB 或原厂布局的机器不要刷。
- Tianyi TYFZA1 的 rootfs 约 81 MiB，原厂布局（上限约 33 MiB）和 v0.9.3-beta 及更早的上游固件（32.09 MiB）都放不下，不要把它当作原厂首次刷入包：先用 [TYFZA1 U-Boot 1.8](https://github.com/LeoooChen/U-Boot-TYFZA1) 恢复网页（按机型选 conf-1 或 conf-0）刷入 [PonWRT-TYFZA1](https://github.com/LeoooChen/PonWRT-TYFZA1) v0.9.4-beta 或更新的官方固件，首次启动完成存储迁移后再用 sysupgrade 升级到本项目的镜像。无线默认 2.4G `Merlin` / 5G `Merlin_5G`（密码沿用上游 `88888888`，国家 CN），与 crysister 源码的 TYFZA1 镜像布局不同，不能互刷。
- Ruijie RG-X60 Pro · 107m 仅适用于闪存已是 107m 布局的机器（`cat /proc/mtd` 里 ubi 分区的大小是 `06b00000`，即从 0x680000 开始、长 0x6b00000），板名为 `ruijie,rg-x60-pro`。原厂布局的 ubi 只有 63 MiB，放不下本项目的镜像。板名区分不了这两种布局：OpenWrt 官方固件和上游按原厂布局构建的固件与本镜像的板名相同，会不加提示地接受本镜像；该机的 sysupgrade 先删除旧卷再建新卷且不检查体积，刷前务必核对 ubi 分区的大小。构建时会核对内核与 rootfs 之后至少留 8 MiB 可写空间（本镜像约 20 MiB）。已运行 [锐捷官方社区固件](https://github.com/RuijieNetworksCommunity/MT798X-6.6-24.10) 的机器可直接升级：本镜像登记的板名 `ruijie,rg-x60-pro` 与它相同，SPI-NAND 时钟同为 52MHz。刷回该固件时需 `sysupgrade -F`：它的镜像在 107m 布局上放得下，但本固件的检查按板名在归档里找 `sysupgrade-ruijie_rg-x60-pro/CONTROL`，它的归档目录用连字符（`sysupgrade-ruijie-rg-x60-pro`），检查不通过。本镜像只经 sysupgrade 刷入，未做实机验证；从原厂固件首次刷入 OpenWrt 和恢复要拆机接 TTL 进 U-Boot 走 TFTP，见 [OpenWrt 收录该机型时的说明](https://github.com/openwrt/openwrt/commit/3de3c2bdfa6b757a1ac9fa4d9905e0d268d98e5f)，该说明刷入的是原厂布局的 OpenWrt 官方镜像。原厂布局的机器要先改成 107m 布局才能用本项目的镜像；从原厂布局改成 107m 布局的方法，本项目没有资料。
- `recovery.itb` 是恢复镜像，不是原厂首次刷入包；首次登录请修改默认密码。

[viking]: https://github.com/VIKINGYFY/immortalwrt/tree/owrt
[padavan]: https://github.com/padavanonly/immortalwrt-mt798x-6.6/tree/mt798x-mt799x-6.6-mtwifi
[padavan-2410]: https://github.com/padavanonly/immortalwrt-mt798x-6.6/tree/openwrt-24.10-6.6
[chasey]: https://github.com/chasey-dev/immortalwrt-mt798x-rebase/tree/25.12
[rtl]: https://github.com/crysister/rtl9617c-immortalwrt/tree/master
[zwrt]: https://github.com/fxfall/ZWRT/tree/next
[tyfza1]: https://github.com/LeoooChen/PonWRT-TYFZA1/tree/main
