# Wonder Lantern Z fc — 开发分支 port/z30-upstream-rebase

**简体中文** · [English](README.en.md)（英文版尚未同步本分支内容，以中文为准）

> ⚠️ **这是开发分支，不是发布版。** 日常使用请下载
> [WuYan-JH/Wonder-Lantern-Z-fc 的 v2.8 发布版](https://github.com/WuYan-JH/Wonder-Lantern-Z-fc/releases/tag/v2.8)。
> 本分支的新增功能多为 host 侧（电脑端）实现，机身侧移植与实机验证尚未完成，
> 未标注「已验证」的功能不要当作可用。

面向 **Nikon Z fc C 1.81** 的固件扩展：常驻加载器刷入一次后，扩展功能由 SD 卡上的
`ZFC/WL.PATCH` 加载，扩展菜单位于主菜单第 8 个标签页，EVF 已适配；拔卡即恢复原厂。

## 基于关系

| 角色 | 仓库 / 分支 | 基线 |
|---|---|---|
| 改造基础 | [WuYan-JH/Wonder-Lantern-Z-fc](https://github.com/WuYan-JH/Wonder-Lantern-Z-fc) `main`（v2.8，24 项功能） | `94aeca2` |
| 同步对象（上游） | [WonderLantern/wonder-lantern-z30](https://github.com/WonderLantern/wonder-lantern-z30)（Nikon Z30 C 1.20，31 项功能） | `a7c0521` |
| 参考 | [lIrrin67/wonder-lantern-zfc](https://github.com/lIrrin67/wonder-lantern-zfc)（兼容上游 Mod SDK 的 Z fc 移植） | `600a23b` |
| 参考 | [PuzzleFF/zfc-patchkit](https://github.com/PuzzleFF/zfc-patchkit)（Z fc 逆向补丁工具包） | `35983cf` |

本仓库本就是上游 Z30 版的派生快照（`src/zfc_extensions/` 与上游
`src/z30_extensions/` 结构对应），但核心框架（card/build/menu）已落后上游多个版本。
本分支按**混合路线**重新同步上游：

- **L0 常驻加载器**：刷入一次，最小化，负责救援/安全模式（当前仍为 `EG198581.BIN`；
  是否迁移上游 Loader v2.4 待 ABI 取证，未定）。
- **L1 单体核心 `WL.PATCH`**：SD 卡加载的重功能（照片 LUT、云创色彩机身侧、3D 跟踪、
  菜单框架等），拔卡恢复原厂；现有 24 项功能保持在核心内不拆分。
- **L2 Mod `.PAT`**：`MODS/` 目录下的独立模块，按 `MODS.LST` 加载，删文件或注释一行即停用。

完整记录（差异清单、可行性矩阵、逐项归属、各阶段结果）见
[docs/porting-z30-rebase.md](docs/porting-z30-rebase.md)。

## 本分支已落地

以下均已提交并有测试或实测记录；「实机」指在 Z fc 真机上验证，本分支新增项尚无实机验证。

- **云创色彩（.NP3）host 转换**：导入尼康云创配方（仅 `0310` Flexible Color），
  双路导出 `.YF4`——`full` 为 64 MiB 完整表，可直接放入当前固件照片 LUT 槽位
  （优化控制请设为「标准」）；`direct` 为 1 KiB Direct-ISP 硬件直出表，
  待机身侧放宽大小校验后才能拍照加载。清晰度/锐化等空间滤波无法在表中还原。
  命令见下文「云创色彩转换」。
- **本地网页界面**（`tools/webui/`）：整合 Z fc 桌面工具与上游打包器的图形功能，
  四个页签——照片 LUT（导入照片/.cube、分屏对比、强度切换、1 KiB 硬件模拟预览、
  内置上游全部 34 款 LUT）、云创色彩（内置上游 16 款配方或导入 .NP3，
  预览、direct/full 导出）、
  快门声音（波形裁剪、8 kHz 试听、导出 WAV）、功能选择（勾选映射打包 preset、
  异步构建 `EG198581.BIN` + `WL.PATCH`）。支持 SD 卡直写（覆盖确认、防路径穿越），
  无卡时降级为下载。说明见 [tools/webui/README.md](tools/webui/README.md)。
- **Mod 层脚手架与管线验证**（`mods/`）：构建脚本、`.PAT` 独立校验器、menu_example 示例；
  已用 Arm 官方 GNU Toolchain 14.3 真实构建并三方交叉解析校验通过。
  机身侧 `MODS.LST` 加载器尚未接通，**Mod 还不能上机加载**。见 [mods/README.md](mods/README.md)。
- **CameraProfile 固件复验**：`platform/profile.py` 的 exports 已填 27 项，
  用官方 C 1.81 固件实测 `verify()` 无问题；8 个 CARRIED 字段仍未取证（已标注，
  image_pool 一组风险最高）。
- **测试基线修复**：全量测试 22 项全部通过（含过期数量断言修正、BLX 校验误报修复）。

## 未完成

- 机身侧云创色彩完整体验（独立菜单页、i 菜单条、标准基底保护、与照片 LUT 互斥）。
- 核心同步主体：card/build/menu 框架同步 + Core API / `MODS.LST` 加载器（阶段 2b 主体）。
- 常驻加载器是否迁移上游 Loader v2.4（待 ABI 取证）。
- 上游其余功能移植（星光视图、星空红光、对焦跳变确认、半按合焦音、实况照片、
  预拍摄等，见可行性矩阵；Open Gate 3:2 与 1080p 超采样可能受 Z fc 硬件规格限制不可用）。
- 实机验证：1 KiB direct 在 v2.8 发布二进制的真实行为、full 云创色彩成片、
  Mod 上机加载、SD 卡直写后相机读取。

## 已知问题

- **README 与源码不一致（基线遗留）**：v2.8 说明声称照片 LUT 支持 1 KiB Direct-ISP 与
  20 MiB NU20，但公开源码（`94aeca2`）中无相关实现，机身侧加载要求文件严格为
  512 B + 64 MiB。推测发布二进制领先于公开源码；以源码为准时，当前固件只接受
  64 MiB 完整表。1 KiB 文件能被扫描列出并预览，但拍照加载会被拒绝。
- **Photo Fn 按键分配 / Photo LUT + 拨盘**：菜单与配置已编译入，但 Z fc 侧挂点疑似未接通，
  设置后不生效（上游 issue #4；双击 Fn 切自动 ISO 是独立路径，不受影响）。
- **日期水印空格字形**：空格被渲染为噪声块（上游 issue #3）。

## 24 项核心功能一览（基线 v2.8）

自定义 DISP（含 Luma Wave / RGB Parade / RGB Wave / RGB Hist 示波器）、扩展画幅、
照片斑马纹、双页 i 菜单、竖屏界面、M 档 900 秒、磨皮、柔焦、照片 LUT（16 槽位）、
胶片颗粒、日期水印、NEF 格式菜单、自定义快门声音、3D 跟踪、对焦框颜色、
AF-C 跟踪器、对焦范围锁、双击 Fn 切自动 ISO（0.5 秒窗口）、焦距显示、视频方向、
视频码率与慢动作（25 分钟）、陀螺仪电子防抖、MTP 加速、5 GHz Wi-Fi。
另有机身诊断与拍照 Fn 按键分配（见已知问题）。

功能细节与使用方式见
[v2.8 发布说明](https://github.com/WuYan-JH/Wonder-Lantern-Z-fc/releases/tag/v2.8)。

## 安装与 SD 卡文件位置

安装方式与 v2.8 相同：首次安装将 `EG198581.BIN` 放 SD 卡根目录刷入常驻加载器
（固件版本显示 `+WL`），之后日常升级只替换 `ZFC/WL.PATCH`。完整步骤见
[v2.8 发布说明](https://github.com/WuYan-JH/Wonder-Lantern-Z-fc/releases/tag/v2.8)；
首次安装前请备份 SD 卡、充满电，本版仅适用于 **Nikon Z fc C 1.81**。

| 文件 | 放置位置 | 用途 |
|---|---|---|
| `EG198581.BIN` | 首次安装时 SD 卡根目录 | 常驻加载器，安装后固件显示 `+WL` |
| `ZFC/WL.PATCH` | SD 卡 `ZFC/` | 扩展功能卡补丁，升级只换此文件 |
| `LUT01.YF4` ～ `LUT16.YF4` | SD 卡 `ZFC/LUT/` | 照片 LUT（含云创 full 转换产物），对应 16 个槽位 |
| `SHUTTER.WAV` | SD 卡根目录 | 单个自定义快门声音 |
| `1.WAV` ～ `4.WAV` | SD 卡 `SHUTTER/` | 多个快门声音，机身上切换 |
| `MODS/*.PAT`、`MODS.LST` | SD 卡 `MODS/`（预留） | Mod 模块与加载清单，加载器未接通，暂勿使用 |

## 网页界面

```bash
make webui                          # 默认 http://127.0.0.1:8765/ 并打开浏览器
make webui PORT=9000                # 换端口
# 原始命令：python tools/webui/server.py [--port 9000] [--no-browser]
```

纯本地运行（Python 标准库 + 前端 canvas，无新依赖），默认只绑本机。

## 云创色彩转换（命令行）

```bash
make np3-full NP3=配方.NP3 OUT=LUT01.YF4     # 64 MiB 完整表
make np3-direct NP3=配方.NP3 OUT=LUT01.YF4   # 1 KiB Direct-ISP
make lut CUBE=风格.cube OUT=LUT01.YF4        # .cube 转 64 MiB .YF4
# 原始命令：PYTHONPATH=src python -m zfc_extensions.host.cloud_color 配方.NP3 LUT01.YF4 --format full|direct
```

`full`（默认）生成 64 MiB 完整表，放入 `ZFC/LUT/` 即可在当前固件使用；
`direct` 生成 1 KiB 硬件直出表，待机身侧支持。仅支持 `0310` Flexible Color 配方。

## 构建与测试

构建需要自备尼康官方 Z fc C 1.81 固件（`Z_fc_0181.bin`，不随仓库分发）与
`platform/tables.json` 解码表，准备方式与校验值见 [docs/building.md](docs/building.md)。

常用命令已封装在根目录 `Makefile`，`make help` 列出全部目标与说明：

```bash
make build FIRMWARE=Z_fc_0181.bin   # 构建加载器与 WL.PATCH 到 output/zfc-full-menutab
make test                           # 全量测试（约 5 分钟）
make test-fast                      # 快速子集：网页界面 + 云创转换
make mod                            # 构建 Mod .PAT（需 arm-none-eabi-gcc）
make clean                          # 清理构建产物
# 原始命令：python patch.py --source Z_fc_0181.bin --output output/zfc-full-menutab --card --menu-tab full
#           python -B -m unittest discover -s tests
```

Mod 构建需要 `arm-none-eabi-gcc`，见 [mods/README.md](mods/README.md)。

## 许可与署名

- 本项目受 **Wonder Lantern Community License（WLCL）** 约束：免费分发、保留署名，
  公开修改版本需提供同许可源码。见 [licenses/Wonder-Lantern.txt](licenses/Wonder-Lantern.txt)。
- 上游 Z30 与 zfc-patchkit 等来源保留各自 MIT 许可；云创色彩白盒引擎为
  **MIT-NC，仅限非商业用途**；网页界面内置 34 款 LUT 中 12 款按 MIT 许可分发，其余 22 款 LUT 与
  16 款云创 .NP3 配方来自上游 wonder-lantern-z30，未见明确授权，
  仅供个人非商业使用，权利归原作者（配方归 Nikon 及各创作者）。
- 全部来源与许可文本见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 尼康官方固件由使用者自行获取，本仓库不分发固件。
