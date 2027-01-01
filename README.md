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
| JDCloud RE-CS-06<br><sub>[VIKINGYFY/owrt][viking]</sub> | IPQ5322 · QCA8386 · QCN9274 ath12k 开源无线 · PPE · eMMC · LZMA / FIT | ✅ | ✅ | ✅ | ✅ | ✅ |
| Youhua PT1500-H01<br><sub>[crysister/rtl9617c][rtl]</sub> | RTL9617C · 10G PON · 1×2.5G + 3×GE · ONU / PE 管理 · 无 Wi-Fi / FXS | ✅ | ✅ | ✅ | ✅ | — |
| ZTE ZXHN G7615 v1<br><sub>[fxfall/ZWRT][zwrt]</sub> | ZX279132 · 10G PON · 1×2.5G + 3×1G · MT7916 Wi-Fi 6 · LZMA / FIT · Syzygy zwrt-full（12M kernel + 229M UBI） | ✅ | ✅ | ✅ | ✅ | — |
| ZTE ZXHN F7005TV3<br><sub>[fxfall/ZWRT][zwrt]</sub> | ZX279133 · 10G PON · 1×2.5G + 3×1G · 无 Wi-Fi / USB · 16M kernel + 216M UBI | ✅ | ✅ | ✅ | ✅ | — |
| Xiaomi Redmi AX6000 · MTK<br><sub>[padavanonly/24.10-6.6][padavan-2410]</sub> | MT7986A · MT7976 Wi-Fi 6（AX6000）· 512MB SPI-NAND · U-Boot 布局 · 闭源无线 · HNAT / WARP | ✅ | ✅ | ✅ | ✅ | — |
| Tianyi TYFZA1<br><sub>[PonWRT-TYFZA1][tyfza1]</sub> | RTL9617C · 10G EPON / XG(S)-PON · RTL8852C + RTL8192XB Wi-Fi 6 · 硬件转发 | ✅ | ✅ | ✅ | ✅ | — |
| Ruijie RG-X60 Pro · 107m<br><sub>[padavanonly/24.10-6.6][padavan-2410]</sub> | MT7986A · MT7976 Wi-Fi 6（AX6000）· 128MB SPI-NAND · 107m 布局 · 闭源无线 · HNAT / WARP | ✅ | ✅ | ✅ | ✅ | — |
| Xiaomi AX3600 · NSS<br><sub>[openwrt-ppe-nss][ppe-nss]</sub> | IPQ8071 · IPQ8071 内置 Wi-Fi 6（AX3600）+ PCIe QCA9887 IoT · 256MB SPI-NAND · OpenWrt expand 布局 · PPE 有线卸载 · NSS 无线卸载 | ✅ | ✅ | ✅ | ✅ | — |
| JDCloud RE-CS-02<br><sub>[openwrt-ppe-nss][ppe-nss]</sub> | IPQ6010 · IPQ6018 + PCIe QCN9074 Wi-Fi 6 · 1×2.5G + 4×GE · eMMC（原厂 A/B 布局）· PPE 有线卸载 · NSS 无线卸载 | ✅ | ✅ | ✅ | ✅ | — |

`✅` 集成 · `—` 未集成。PassWall 机型统一启用 sing-box、GeoView 和 Nftables 透明代理。

全部机型启用 UPnP 和 KMS。全部机型的 dnsmasq 为 2.93。

全部机型内置 DDNS.to 内网穿透（`ddnsto` 主程序与 `luci-app-ddnsto` 管理页，入口在 LuCI「服务 → DDNSTO 远程控制」），默认关闭，在页面里填入 token 后启用。配方取自 [istoreos/istoreos-app-hub](https://github.com/istoreos/istoreos-app-hub)。

全部机型内置性能测试工具 `coremark`（`/bin/coremark`）与 `iperf3`；除 x86-64 外的机型另带 `kmod-mtd-rw`，它只把 `mtd-rw.ko` 放进固件，不会自动加载，手动 `insmod mtd-rw i_want_a_brick=1` 才会把所有 MTD 分区改为可写（含校准、引导器等只读分区），刷前须清楚后果。

全部机型内置固件更新组件 `fwupdate` / `luci-app-fwupdate`（LuCI「系统 → 固件更新」页与概览提醒）：默认检查 GitHub Releases 中 `johnnywongxy/7299` 的最新版本，按机型匹配镜像、校验 SHA-256 后调用 sysupgrade 安装；可在页面里关闭自动检查、配置下载加速镜像或代理，或用「机型匹配关键词」覆盖自动识别的机型。

## 默认

- 管理：`192.168.5.254`（ZTE G7615 / F7005TV3 为 `192.168.1.1`） · `root` / 空密码
- 无线：2.4G `Merlin` · 5G `Merlin_5G` · `12345678` · US · 5G 80MHz
- 界面：MaoFan（备选 bootstrap）· 简体中文
- 时区：Asia/Shanghai · 漫游：usteer（启用了 `roaming` 特性组的机型）
- ZTE G7615 / F7005TV3 内置 nftables 全锥形 NAT（`kmod-nft-fullcone`）：默认 `fullcone=1`、`fullcone6=0`，与上游默认的 `flow_offloading_hw=1` 同开；如遇 LAN 侧访问异常，可先关闭硬件流量卸载或全锥排查（参考 [ZWRT issue #170](https://github.com/fxfall/ZWRT/issues/170)）。
- ZTE G7615 / F7005TV3 的有线转发与 NAT 由 ZWRT 的 NPU 驱动（`kmod-nnp`）接管，驱动启动时加载 `nnp-firmware` 的预编译微码（`/lib/firmware/nnp/<芯片>/nnp.bin`）。微码由 ZWRT 项目独立开发，按 `LicenseRef-ZWRT-NNP-Firmware` 随 ZWRT / ImmortalWrt 社区固件作非商业再分发；许可原文随镜像保留在 `/lib/firmware/nnp/LICENSE.nnp-firmware`。不要删除该目录：驱动加载不到微码时不会创建网口。

## 使用

- **手动构建**：Actions 选机型或 `all`；`validate_only=true` 只校验，不编译不发布
- **自动构建**：计划每日 01:28（UTC 17:28，cron `28 17 * * *`）检查源码 / 插件 / 配置，有变化才构建；GitHub Actions 的 schedule 队列存在延迟（近期实际多在 06:00 前后启动），准点以 Actions 页面为准；02:30 兜底清理同样受 schedule 延迟影响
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
- MT76 / MTK 两版不保证互刷；H01 与 H10 不可混刷。
- G7615 仅适用于 v1（ZX279132）；本项目通过 `Scripts/Patches/zwrt-zte-g7615-lzma-kernel.patch`（LZMA/FIT 内核）与 `Scripts/Patches/zwrt-zte-g7615-zwrt-full-layout.patch` 将上游 master 的 Syzygy `prod-single-104` 双 UBI 改为 `zwrt-full` 布局：13 MiB 只读保护区 + 12 MiB 64-bit FIT 内核（0x00d00000）+ 229 MiB 共享 UBI（0x01a00000，`ubi0:rootfs` SquashFS 与 `ubi0:rootfs_data` UBIFS overlay）+ 1 MiB `bbt_reserved`。本镜像的分区是 `kernel` 12 MiB（0x00d00000）+ `ubi` 229 MiB（0x01a00000），与 Syzygy U-Boot 的 `zwrt-full` 预设数值一致，没有 `bootmeta` 和独立的 `rootfs_data` 分区。该共享 UBI 布局的系统内 sysupgrade 走标准 kernel+ubi 路径，不包含原厂 U-Boot 2016.01 的拒绝检查（只在 `prod-single-104` 双 UBI 路径）。持久化刷入前必须先安装第三方 U-Boot，并在它的恢复页里确认分区预设是 `zwrt-full`（12 MiB 内核 + 229 MiB UBI）——两个来源的 U-Boot 默认布局不同：ZWRT 的 `fxfall/zwrt-uboot` 默认就是 `zwrt-full`，不用切换；Syzygy 的 U-Boot（ASDguy9527/Syzygy，M6.19）默认是三分区的 `prod-single-104`，要在恢复页手动切到 `zwrt-full`。切换后从 U-Boot 的恢复页 `/flash-combo` 刷入 `sysupgrade.bin`。不要在 `prod-single-104` 布局的固件系统内直接 sysupgrade（分区不同），也不要在原厂 U-Boot 下刷写。`parameter tags`、`wlan`、`usercfg` 等原厂校准与配置分区切勿擦写（CU / CT 光校准位置不同）；上游仍标记为测试中，不要把 sysupgrade 当作原厂首次刷入包。
- G7615 升级到上游 master 后，Wi-Fi 硬件卸载（WED）与 FTTR 口的行为与之前的版本不同，本镜像均未做实机验证。**WED**：上游对 ZTE 目标把 `mt7915e` 加载参数设为 `wed_enable=Y`，由 `kmod-zte-nnp-wed` 接管，该模块自身没有开关。ZX279132 的 WED 是 master 上的新实现，上游 README 写明完整实机回归仍在安排中；如出现客户端无法关联、经 Wi-Fi 登录超时或延迟异常，把 `mt7915e` 的 `wed_enable` 设为 `0` 后重启排查（替代旧版 `zte_woe_en=0` 的办法）。**FTTR 口**：master 的 G7615 设备树带 FTTR 主设备节点，启动脚本默认把 `fttr0` 加入 `br-lan`，在网桥里会多出这个口；不需要时把 `zte_fttr` 的 `global.auto_bridge` 设为 `0`。
- ZTE ZXHN F7005TV3 仅适用于中国电信版 F7005TV3（DTS `zx279133-zte-f7005tv3`）：原厂前 23 MiB 分区（含 4 MiB `parameter tags`）与尾部 1 MiB `bbt_reserved` 只读，本镜像写入 16 MiB 裸 FIT 内核（0x01700000）和 216 MiB UBI（0x02700000）；与 F7005MV3 等机型分区偏移不同，不能跨机型套用。首次刷入需拆机接 3.3V TTL，经 U-Boot TFTP 引导 initramfs.itb，备份只读分区后在内存版执行 `sysupgrade -n`，刷完后在 U-Boot 中修改 `mtdparts` / `bootcmd` 并 `saveenv`，详见上游 [F7005TV3 TTL 刷机指南](https://github.com/fxfall/ZWRT/blob/master/docs/flashing/ttl-flash-f7005tv3.md)。
- 赵云使用 LZMA / FIT 内核，保留上游 7 MiB 内核区与 eMMC 布局，刷前确认引导器兼容。
- Xiaomi Redmi AX6000 · MTK 仅适用于改装 512MB SPI-NAND 并使用 512M 版 BL2 / U-Boot（U-Boot 布局）的机器：分区沿用 [lgs2007m/Redmi-AX6000-SPI-NAND-512MB](https://github.com/lgs2007m/Redmi-AX6000-SPI-NAND-512MB) 的方案（ubi 490MB，SPI-NAND 52MHz），原厂 128MB 或原厂布局的机器不要刷。
- Tianyi TYFZA1 的 rootfs 约 81 MiB，原厂布局（上限约 33 MiB）和 v0.9.3-beta 及更早的上游固件（32.09 MiB）都放不下，不要把它当作原厂首次刷入包：先用 [TYFZA1 U-Boot 1.8](https://github.com/LeoooChen/U-Boot-TYFZA1) 恢复网页（按机型选 conf-1 或 conf-0）刷入 [PonWRT-TYFZA1](https://github.com/LeoooChen/PonWRT-TYFZA1) v0.9.4-beta 或更新的官方固件，首次启动完成存储迁移后再用 sysupgrade 升级到本项目的镜像。无线默认 2.4G `Merlin` / 5G `Merlin_5G`（密码 `12345678`，国家 US），与 crysister 源码的 TYFZA1 镜像布局不同，不能互刷。
- Ruijie RG-X60 Pro · 107m 仅适用于闪存已是 107m 布局的机器（`cat /proc/mtd` 里 ubi 分区的大小是 `06b00000`，即从 0x680000 开始、长 0x6b00000），板名为 `ruijie,rg-x60-pro`。原厂布局的 ubi 只有 63 MiB，放不下本项目的镜像。板名区分不了这两种布局：OpenWrt 官方固件和上游按原厂布局构建的固件与本镜像的板名相同，会不加提示地接受本镜像；该机的 sysupgrade 先删除旧卷再建新卷且不检查体积，刷前务必核对 ubi 分区的大小。构建时会核对内核与 rootfs 之后至少留 8 MiB 可写空间（本镜像约 20 MiB）。已运行 [锐捷官方社区固件](https://github.com/RuijieNetworksCommunity/MT798X-6.6-24.10) 的机器可直接升级：本镜像登记的板名 `ruijie,rg-x60-pro` 与它相同，SPI-NAND 时钟同为 52MHz。刷回该固件时需 `sysupgrade -F`：它的镜像在 107m 布局上放得下，但本固件的检查按板名在归档里找 `sysupgrade-ruijie_rg-x60-pro/CONTROL`，它的归档目录用连字符（`sysupgrade-ruijie-rg-x60-pro`），检查不通过。本镜像只经 sysupgrade 刷入，未做实机验证；从原厂固件首次刷入 OpenWrt 和恢复要拆机接 TTL 进 U-Boot 走 TFTP，见 [OpenWrt 收录该机型时的说明](https://github.com/openwrt/openwrt/commit/3de3c2bdfa6b757a1ac9fa4d9905e0d268d98e5f)，该说明刷入的是原厂布局的 OpenWrt 官方镜像。原厂布局的机器要先改成 107m 布局才能用本项目的镜像；从原厂布局改成 107m 布局的方法，本项目没有资料。
- Xiaomi AX3600 · NSS 仅适用于闪存已是 OpenWrt expand 布局（ubootmod / 大分区）的机器（IPQ8071，256MB SPI-NAND，板名 `xiaomi,ax3600`）：内核在独立的 `ubi_kernel` 分区（0x0a00000，35.75 MiB），`rootfs` 分区从 0x2dc0000 起直到闪存末尾（210.25 MiB），两者都是 UBI。这也是 OpenWrt 官方当前为该机型采用的布局，运行较新的 OpenWrt 官方固件的机器可以直接 sysupgrade。原厂分区布局和旧 OpenWrt stock 布局（`rootfs` 与 `rootfs_data` 共用一个较小的 UBI）的机器不要直接 sysupgrade 本镜像：三种布局的板名相同，固件会不加提示地接受，而升级过程不检查现有布局，直接往名为 `ubi_kernel` 的分区写内核。这类机器先用 initramfs-factory.ubi 启动，它会把这两个分区 ubiformat 成新布局（U-Boot 及其环境变量在 0x0a00000 之前，不受影响），再刷 sysupgrade.bin；该转换会清空原有配置。从原厂固件首次刷 OpenWrt 请按 OpenWrt 设备页操作，本镜像不是原厂首次刷入包。构建时会核对内核在 ubi_kernel 分区内放得下（上限 30474240 字节）。有线转发与 NAT 由 PPE 硬件卸载（首次启动即开启），Wi-Fi 数据面由 NSS 核接管。无线默认值（`Merlin` / `Merlin_5G`、US）由本项目写入板级数据并排在 OpenWrt 自己的板级脚本之后生效，在 U-Boot 环境变量里设置的 `owrt_ssid` / `owrt_wifi_key` / `owrt_country` 不会改变它们。本镜像只经 sysupgrade 刷入，未做实机验证。
- JDCloud RE-CS-02 仅适用于 JDCloud RE-CS-02（IPQ6010，板名 `jdcloud,re-cs-02`），沿用原厂 GPT 的 A/B 布局：升级时读取 `0:BOOTCONFIG` 选择当前槽位，把内核写入 `0:HLOS`（或 `0:HLOS_1`，上限 6 MiB）、rootfs 写入 `rootfs`（或 `rootfs_1`）。内核分区放不下带 BPF 类型信息与 eBPF 事件支持的内核，所以这台机器关闭了它们（其余内核选项与 OpenWrt 上游相同），依赖它们的 eBPF 程序在本机型上不可用；构建时会核对内核不超过 6 MiB。已运行 OpenWrt 的机器可在 LuCI 升级；从原厂固件首次刷入请按 OpenWrt 设备页操作，本镜像不是原厂首次刷入包。有线转发由 PPE 硬件卸载，Wi-Fi 数据面由 NSS 核接管。无线默认值由本项目写入板级数据并排在 OpenWrt 自己的板级脚本之后生效，在 U-Boot 环境变量里设置的 `owrt_ssid` / `owrt_wifi_key` / `owrt_country` 不会改变它们（同 Xiaomi AX3600）。本镜像未做实机验证。
- TL-7DR7299 · MTK 的 CPU 最高频率超到 2 GHz（`Scripts/Patches/padavan-7dr7299-cpu-2ghz-opp.patch`，在 1.8 GHz / 900 mV 之上加一档 2 GHz / 950 mV）。该内核默认 governor 为 performance，启动后即运行在最高档，无需设置。MT7988 超频没有厂商支持，950 mV 是起点值而非实测值；efuse 电压校正只作用于 1.8 GHz 那一档；温控到 117 °C 才给 CPU 限频。首次启动请接串口并留意温度，确认方法：`cat /sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_cur_freq` 应为 `2000000`。不稳定时刷回上一版 `7dr7299-mtk` 固件即可，引导器未改动。本改动未做实机验证。
- `recovery.itb` 是恢复镜像，不是原厂首次刷入包；首次登录请修改默认密码。

[viking]: https://github.com/VIKINGYFY/immortalwrt/tree/owrt
[padavan]: https://github.com/padavanonly/immortalwrt-mt798x-6.6/tree/mt798x-mt799x-6.6-mtwifi
[padavan-2410]: https://github.com/padavanonly/immortalwrt-mt798x-6.6/tree/openwrt-24.10-6.6
[rtl]: https://github.com/crysister/rtl9617c-immortalwrt/tree/master
[zwrt]: https://github.com/fxfall/ZWRT/tree/master
[tyfza1]: https://github.com/LeoooChen/PonWRT-TYFZA1/tree/main
[ppe-nss]: https://github.com/JuliusBairaktaris/openwrt-ppe-nss/tree/ppe-nss
