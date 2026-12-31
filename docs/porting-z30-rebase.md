# 方案 B：重新基于上游 Z30 适配 Z fc — 第一阶段报告

日期：2026-12-31。分支：`port/z30-upstream-rebase`（未提交、未推送，工作区改动供审查）。

## 基线

| 仓库 | 基线 commit | 说明 |
|---|---|---|
| WuYan-JH/Wonder-Lantern-Z-fc（本仓库） | `94aeca2` | v2.8，24 项功能，Nikon Z fc C 1.81 |
| WonderLantern/wonder-lantern-z30（上游） | `a7c0521` | Nikon Z30 C 1.20，31 项功能 |
| lIrrin67/wonder-lantern-zfc（参考） | `600a23b` | 兼容上游 Mod SDK 的 Z fc 移植，CameraProfile 已取证 |
| PuzzleFF/zfc-patchkit（参考） | `35983cf` | Z fc 逆向补丁工具包 |

本仓库本就是上游的派生快照：`src/zfc_extensions/` 与上游 `src/z30_extensions/`
结构一一对应（assembly/build/card/plan/thumb/features/host/platform），平台层
`platform/zfc_181.py` 对应上游 `platform/z30_120.py`（同为 BASE 0x10020000、
CAPACITY 0x2940000，SCATTER 与容器格式不同）。

## 差异清单

- Python 文件：上游 258 个，本仓库 128 个，共同 125 个；上游独有 133 个，
  本仓库独有 3 个（`features/photo/photo_lut_log.py`、`photo_lut_smp.py`、
  `platform/zfc_181.py`）。
- 测试：上游 169 个测试文件，本仓库 2 个（且依赖原厂固件，见下）。
- 上游独有模块按目录：research 48、photo 29、host 10、lut 7、connect 5、
  card 5、menu 5、aspect 4、liveview 4、modules 4、video 2、sound 1 等。
- 共同文件大幅变更（上游/本仓库体积比）：`features/tracking3d/tracking.py`
  4.37×、`features/card/ready_banner.py` 3.83×、`card.py` 3.40×、`build.py`
  2.88×、`host/photo_lut.py` 2.83×（111 KB vs 39 KB）、`features/menu/framework.py`
  1.66×、`features/portrait/layout.py` 1.65×。即上游不只是多了功能，
  核心框架（card/build/menu）也已显著演进，逐文件同步成本高于预期。
- 上游新增功能模块（机身侧）：`features/photo/cloud_np3(.py/_ui.py)`、
  `color_badge.py`、`color_mode.py`、`af_jump_confirm*`、`fn_zebra.py`、
  `fn_lut_strip.py`、`bird_*`、`face_v2*`、`subject_shield*`、`track_recover*`、
  `mf_rangefinder*`、`mode_look_memory*`、`features/liveview/starlight.py`、
  `red_night*`、`features/sound/half_press.py`、`features/video/tone_mode*`、
  `features/lut/`（DLTP v5）、`features/research/precapture*`（7 文件）、
  `live_photo*`（4 文件）、`open_gate.py`、`native_og.py`、
  `oversampled_1080p.py`、`oversampled_copy.py`，及 connect/card/menu/aspect/
  modules 的框架类新增。

### 重要不一致：README 与源码

README 声称 v2.8 照片 LUT 支持 1 KiB Direct-ISP 与 20 MiB NU20，但本分支源码
（94aeca2）中没有 DIRECT_ISP/RGB65/NU20 相关代码：`host/photo_lut.py` 只有
`MIPU_FLAG_VALID=1`、`MIPU_FLAG_BW=2`，机身侧 `features/photo/photo_lut.py`
在加载时要求文件大小严格等于 512 B + 64 MiB（`R_FS_SIZE` 拒绝其他大小）。
槽位扫描只读 512 B 头，所以 1 KiB 文件能被列出并用 MP01/HS01 预览，
但拍照加载会被拒绝。推测发布二进制领先于公开源码，或 README 超前于实现；
无论哪种，**以源码为准**：当前固件只接受 64 MiB 完整表。

## 功能可行性矩阵（Z fc C 1.81）

四档：A 可直接移植 / B 需重定位挂点后可移植 / C 硬件或固件规格限制可能不可用 /
D 无法判定，需实机或固件转储。所有地址均为上游 Z30 C 1.20 地址，Z fc 侧
一律未取证，不得直接使用。

| 功能 | 档 | 依据 |
|---|---|---|
| 云创色彩 .NP3（host 转换） | A | 纯 host 侧；1 KiB 格式与 Z fc 现有 YF4 头布局一致（magic 0x3446595A、MP01@0x60、HS01@0xF0）。本阶段已落地，见下 |
| 云创色彩机身侧完整体验（独立目录/i 菜单拨盘条/标准基底守护/互斥） | B | 依赖 mipu_gate 桥接与优化校准属性刷新；Z fc 现有 photo_lut 已用 0x0516/0x0526 nudge 路径，基础存在，但挂点与 EVF 图标需重定位+实机 |
| DLTP v5 LUT 格式对齐 | B | 上游 host/photo_lut.py 已 2.83× 体积，机身侧 features/lut/ 全新；需同步加载器与桌面工具，并处理旧格式兼容 |
| 星光视图 starlight | B | 上游挂 0x10117C30 取景消息改 Tv；Z fc 取景链路已适配（DISP/竖屏/EVF），但消息结构与地址需在 C 1.81 重定位，EVF 下行为未知 |
| 星空红光 red_night | B | 上游挂 disp_set_output_rgb_gamma 0x1028A05C；显示 gamma 路径两机同代 EXPEED 6，大概率存在对应函数，需取证 |
| 对焦跳变确认 af_jump_confirm | B | 上游挂 0x101B2518（主体测量归属判断）；Z fc 已有 AF-C 跟踪器与 3D 跟踪挂点基础，AF 管线同代，需重定位该判断函数 |
| 半按合焦音 half_press | B | 上游多挂点（0x101E337E、0x100655A8、0x10074040 等）；Z fc 已有自定义快门声音链路，但半按事件路径需重定位 |
| Photo Fn 分配 / Fn+拨盘切 LUT（fn_zebra、fn_lut_strip） | B | 本仓库 issue #4 已证 UI 在、hook 未通；上游实现依赖 f2 Fn 列表改写（页 0x14F/0x151）等数十处 Z30 挂点，Z fc 需整套重定位。Z fc 只有一个 Fn 键，与 Z30 Fn1/Fn2 模型不同，交互需重新设计 |
| 实况照片 live_photo | B | 上游已实机（1632×1088、内存池 16、H.264 编码器 0x102C9B8E 等多挂点）；Z fc 有同代编码管线与图像池（参考仓库 Layer 1 已取证 JPEG_GATE/MIPU/845MB 图像池），但半按触发与机械快门时序不同，需大量实机 |
| 预拍摄 precapture | D | 上游自身仍在研究阶段（docs/z30-electronic-precapture.md：真实曝光归属、任务调度、可用内存待实测）；Z fc 机械快门与静音连拍路径差异未知，无固件转储无法判定 |
| Open Gate 3:2 | C | 依赖 Z30 4K 录像缩放任务与 2628 行源画面几何（docs/open-gate-32-readout.md）；Z fc 视频规格低一档（4K30），读出模式与缩放几何是否等价无证据，可能不可用 |
| 1080p 超采样 | C | 上游路线 D 依赖原厂半尺寸缩小图与 4K 读出；Z fc 是否有等价半尺寸图、复制耗时（上游 30p 平均 24.2 ms）能否承受，未知 |
| 鸟类 AF / face_v2 / subject_shield / track_recover | D | 上游 AF 模型与识别管线深度耦合（research 下大量 af_* 探针）；Z fc 识别管线版本未知，无转储无法判定 |
| MF 测距 mf_rangefinder、mode_look_memory、tone_mode | B | 显示/设置层功能，依赖菜单框架与属性读写；框架同步后大概率可移植，挂点需重定位 |
| connect 类（free_wifi、net_priority、AirDrop/AWDL 研究） | D | 上游多为研究构建；Z fc 无线硬件与地区频段、5 GHz 已有实现，但 AWDL 等路径无证据 |
| card core_api / Mod SDK / mods_ui | B | 参考仓库 lIrrin67 已证明 Loader v2.4 + Core API 在 Z fc 可跑（15 个 .PAT、CameraProfile verify 0 problems）；但与本仓库现有加载器（EG198581.BIN）是两套体系，合并需架构决策 |
| menu languages / diag / picker / scroll、aspect border | B | 框架层演进，随 card/build/menu 同步一并处理；字库槽数两机不同（Z30 25 槽、Z fc 24 槽，参考仓库已取证） |

## 本阶段已完成：云创色彩 host 侧接入

未改动任何机身侧代码。新增/引入文件：

- `src/zfc_extensions/host/np3.py`、`src/zfc_extensions/host/cloud_np3/`
  （`__init__.py`、`compiler.py`、`nonfc_ops.py`、`service.py`、
  `whitebox_compiler.py`、`whitebox_fc.py`、`assets/kaiji_fc_assets.npz`）：
  自上游 a7c0521 原样引入，保留全部许可头。服务层 WLCL 2.0 AND MIT，
  白盒引擎 MIT-NC（仅限非商业）。相对导入自包含，无上游包名依赖。
- `licenses/Z30-Direct-ISP-Tool-MIT.txt`、
  `licenses/Z30-Direct-ISP-Tool-Whitebox-MIT-NC.txt`：自上游复制；
  `THIRD_PARTY_NOTICES.md` 已加条目。
- `src/zfc_extensions/host/cloud_color.py`（新写，适配层）：双路输出——
  `direct` 写 1,024 B Direct-ISP .YF4 并按 Z fc 头布局校验；
  `full` 渲染 RGB 网格后复用现有 .cube → 64 MiB .YF4 管线，当前固件可直接用。
  含 CLI：`python -m zfc_extensions.host.cloud_color in.np3 ZFC/LUT/LUT01.YF4 [--format direct|full]`。
- `tests/test_cloud_color_host.py`：合成测试 + 可选真实 NP3 端到端
  （`WL_TEST_NP3` 环境变量，未提交任何 .NP3 配方文件）。

使用注意：只支持 Flexible Color（0310）配方；配方按尼康「标准」优化校准拟合，
机身上须把优化校准设为标准（上游固件自动守护，Z fc 版尚无）；清晰度/锐化等
空间滤波无法还原。

## 测试结果

环境：Python 3.12 venv（pytest 9.2、numpy、keystone/capstone/unicorn）。

- 新增 `tests/test_cloud_color_host.py`：9 passed + 1 skipped；
  设 `WL_TEST_NP3` 指向 上游内置配方 filmic.np3 后 10 passed（8.6 s）。
- 手工端到端：filmic.np3 → direct 1,024 B（4.2 s，标题 Filmic_Fabio，
  头校验通过）；→ full 67,109,376 B（magic/MP01/HS01 位置正确）。
- 现有 `tests/test_zfc_card_loader.py`、`tests/test_zfc_m4_and_matrix.py`：
  全部 19 项 error，原因是缺原厂固件 `../firmware/Z_fc_0181.bin`
  （FileNotFoundError）。这是既有阻塞，与本阶段改动无关（未触碰机身侧代码）；
  需用户自备官方 C 1.81 固件放入 `firmware/` 后才能跑。

## 后续阶段计划

1. **阶段 2（机身侧最小改动）**：放宽 photo_lut 加载大小校验，接受 1 KiB
   Direct-ISP（MP01/HS01/RG01）并走硬件直出；加标准基底守护。需实机验证
   取景/成片一致性。改动前先确认 README 声称的 v2.8 二进制行为，避免与
   已发布版冲突。
2. **阶段 3（框架同步）**：评估 card/build/menu 框架同步 vs 采用参考仓库的
   Mod SDK 路线（二选一，架构决策需项目维护者拍板）；字库 24/25 槽差异处理。
3. **阶段 4（功能逐项）**：按 B 档顺序 red_night → starlight →
   af_jump_confirm → half_press → 云创完整体验 → live_photo；每项先在
   C 1.81 固件转储上取证挂点，再移植、再实机。
4. **不做/待判定**：Open Gate、1080p 超采样先验证 Z fc 读出几何再决定；
   预拍摄等上游自身定型；鸟类 AF 等识别管线类需固件转储对比。

## 需实机验证项

- full 格式云创 LUT 放进 `ZFC/LUT/` 后取景预览与 JPEG 直出色彩是否符合预期
  （优化校准设为标准时）。
- 1 KiB direct 文件在当前 v2.8 发布二进制上的实际行为（是否如 README 声称可用）。
- 阶段 2 的 1 KiB 直出取景/成片一致性、与 64 MiB 槽位混装切换、拔卡恢复。
- 所有 B 档功能的挂点取证与真机回归（崩溃恢复、长时间录像发热、EVF 行为）。

---

# 阶段 2a：混合路线架构决策（2026-12-31，用户已拍板）

## 三层结构

混合模式 = 常驻加载器 + 单体核心 `WL.PATCH`（重功能）+ Mod SDK `.PAT`
（轻功能/扩展）。这正是上游 Z30 的实际形态：Mod SDK 是核心之上的一层，
不是单体的替代品；上游 31 项核心功能仍是单体内置，`mods/` 只有
focal_length、m900、mtp_fast、photo_fx、video_rot、wifi_5ghz 及示例/调试
Mod（上游 README 自述 Mod 源码「实验性，暂停开发」）。

| 层 | 载体 | 生命周期 | 职责 |
|---|---|---|---|
| L0 常驻加载器 | 机身 NOR（Z fc 为 `EG198581.BIN`，上游 Loader v2.4） | 刷一次 | 开机从 SD 卡加载核心；安全模式/救砖；INFO 服务表（load_file/apply_edits/crc32/sync/symbols/字库表） |
| L1 单体核心 | SD 卡 `ZFC/WL.PATCH` | 每开机整体加载，拔卡恢复原厂 | 菜单框架（第 8 标签页）、深度耦合重功能、Core API 发布、Mod 加载器（读 `ZFC/MODS/MODS.LST`）、故障隔离与防死机保护（`.BOOTING`） |
| L2 Mod 插件 | SD 卡 `ZFC/MODS/*.PAT`（C 源码，arm-none-eabi-gcc 编译） | 按 `MODS.LST` 逐个加载；删文件/注释清单行即不加载 | 相对独立的轻功能与第三方扩展；单 Mod 失败自动跳过 |

版本对应：上游基线 a7c0521 的 SDK 为 Core API v8
（`sdk/include/wl_sdk.h` 的 `WL_CORE_API_VERSION 8`）；Mod 以
`WL_MOD_META.min_core_api` 声明最低核心版本，核心拒绝加载要求高于自身的
Mod。参考仓库 lIrrin67 对齐的是上游 `81a3aff`（Core API v6），落后当前
基线两个大版本，借用其代码时须核对 v7（共享 hook）/v8（Mod 发布服务）
的增量。

## 功能归属判定标准

进核心（任一成立）：① 深度耦合拍摄/取景/编码管线，需共享挂点、内存池或
取景刷新；② 与其他核心功能互斥或共享状态（如云创色彩 ↔ 照片 LUT）；
③ 需要原生菜单页/i 菜单格位/取景叠加的完整体验；④ 失败会危及开机或
拍摄主链路，必须随核心整体回归。

做 Mod（全部成立）：① 挂点少且可经 Core API / `wl.stock` 导出名访问，
或零机身地址；② 失败可隔离（跳过不影响拍摄）；③ 开关语义清晰，用户
可能想独立增删；④ 不依赖核心私有内存布局。

判定不确定时默认进核心：拆 Mod 的前提是共享设施已做成 API，上游尚未
完成这一步，强行拆分只会把耦合变成跨文件耦合。

## 逐项归属（上游 31 项 + Z fc 独有）

| 功能 | 归属 | 理由/备注 |
|---|---|---|
| 照片 LUT | 核心 | MIPU 管线、取景预览、与云创互斥 |
| 云创色彩 .NP3 | 核心（host 转换已落地） | 同上；host 侧转换不进机身 |
| 胶片颗粒 | 核心（已有）；上游另有 photo_fx Mod 版可作实验 | JPEG 前像素总线；核心版已验证，不重复拆 |
| 柔焦 / 磨皮 | 核心（已有）；同上 | 同上 |
| 日期水印 | 核心（已有） | JPEG 后处理与字库共享 |
| 预拍摄 | 核心（待判定 D 档） | 取景缓冲队列、快门时序 |
| 实况照片 | 核心（B 档） | 编码管线、图像池、半按触发 |
| 六种画幅（扩展画幅） | 核心（已有） | 取景/回放/NEF XMP 全链路 |
| M 档 900 秒 | 核心（已有）；首个功能 Mod 候选（见下） | 单挂点轻功能，上游与参考仓库均有 Mod 版 |
| NEF 压缩选择 | 核心（已有） | 菜单与拍摄管线 |
| Open Gate 3:2 | 核心（C 档，可能不可用） | 视频读出几何 |
| 1080p 超采样 | 核心（C 档，可能不可用） | 同上 |
| 更高码率与更长慢动作 | 核心（已有） | 编码器参数 |
| 陀螺仪防抖 | 核心（已有） | IMU + 电子防抖管线 |
| Gyroflow 元数据 | 核心（已有，IMU 嵌入） | 录像元数据链路 |
| 方向元数据（视频方向） | 核心（已有）；上游有 video_rot Mod 版 | mux 挂点少，可作后续 Mod 候选 |
| 3D 跟踪 | 核心（已有） | AF 管线深度耦合 |
| AF-C 增强（AF-C 跟踪器） | 核心（已有） | 同上 |
| 对焦范围锁与距离标尺 | 核心（已有） | 镜头驱动与取景标尺 |
| 对焦框颜色 | 核心（已有） | 取景叠加；参考仓库有 af_colour Mod 版可参考 |
| 对焦跳变确认 | 核心（B 档） | AF 判断挂点，与跟踪器共享状态 |
| 自定义 DISP 与示波器 | 核心（已有） | 取景布局框架本身 |
| 照片斑马纹 | 核心（已有） | 取景叠加；参考仓库有 photo_zebra Mod 版 |
| 竖拍界面（竖屏界面） | 核心（已有，含 EVF 适配） | 布局框架 |
| 星光视图 | 核心（B 档） | 取景增益/Tv 改写 |
| 星空红光模式 | 核心（B 档） | 显示 gamma 路径 |
| 焦距显示 | 核心（已有）；上游有 focal_length Mod 版 | 取景 widget 挂点，可作 Mod 候选 |
| 双击 ISO（双击 Fn 切自动 ISO） | 核心（已有） | 按键事件链路 |
| 两页 i 菜单 | 核心（已有） | 菜单框架本身 |
| 自定义快门声音 | 核心（已有） | 静音拍摄声音链路 |
| 半按合焦音 | 核心（B 档，实验性默认关） | 半按事件多挂点，与快门声音共享链路 |
| 5 GHz Wi-Fi | 核心（已有）；上游有 wifi_5ghz Mod 版 | 单表重定向，可作 Mod 候选 |
| 更快的 MTP（MTP 加速） | 核心（已有）；上游有 mtp_fast Mod 版 | 挂点少，可作 Mod 候选 |
| 机身诊断（Z fc 独有） | 核心 | 温度/视图状态/LUT 格式显示，依赖核心状态 |
| 拍照 Fn 按键分配 / Fn+拨盘切 LUT（Z fc 独有，issue #4 未通） | 核心（B 档） | 按键绑定与 LUT 状态共享；Z fc 单 Fn 键需重设计交互 |
| EVF 适配（Z fc 独有） | 核心 | 显示框架层，Z30 无此硬件 |
| 离线桌面工具（Z fc 独有） | host 侧 | 不进机身；后续与上游打包器合并评估 |

结论：现有 24 项全部留在核心，不做拆分迁移；Mod 层从新增轻功能和
上游现成 Mod 开始，避免为拆而拆。m900/focal_length/wifi_5ghz/mtp_fast/
video_rot 五个上游 Mod 与核心功能重叠，其价值是验证 Mod 管线与提供
可独立开关的替代实现，不是功能增量。

## 与上游 / lIrrin67 的关系

- 上游 WonderLantern/wonder-lantern-z30：架构与功能来源，基线锁定
  a7c0521 同步；其 `platform/profile.py` 明确预留 zfc/z50 占位
  （`PROFILES = {'z30-c1.20': ..., 'zfc': None, 'z50': None}`），
  移植路径就是填一份 Z fc CameraProfile 并通过 `verify()`。
- lIrrin67/wonder-lantern-zfc：已完成这份 profile 及 Loader v2.4 +
  Core API 的 Z fc 移植取证（对齐上游 81a3aff / Core API v6），是平台层
  的现成材料来源；但其核心是独立重写的（core/ 目录），与本仓库现有
  EG198581.BIN 加载器 + 单体核心是两套实现，借用范围限于 profile 数据、
  取证文档与 Mod 源码参考，不整仓合并。
- PuzzleFF/zfc-patchkit：Z fc 逆向与实机行为参考，挂点取证时查证。

## 许可约束

- 上游代码 WLCL 2.0（Wonder Lantern Community License）：免费分发、
  保留声明、公开修改版提供同许可源码并显著标明来源与非官方身份。
- 云创色彩白盒引擎 MIT-NC：仅限非商业（第一阶段已引入并登记）。
- lIrrin67 仓库为 MIT：借用其 profile/代码须保留版权与许可文本，
  并在 THIRD_PARTY_NOTICES.md 登记；其声明不含 Nikon 固件与商标。
- zfc-patchkit 为 MIT（本仓库已登记）。
- Nikon 原厂固件不入仓，用户自备；构建与 verify 均依赖用户提供的
  C 1.81 固件文件。

## CameraProfile 评估（ref-lIrrin67-zfc/platform/upstream_profile_zfc181.py）

结论：**接口兼容、字段齐全、可借用，但不能原样 drop-in**，需三处适配。

- 接口兼容性：该文件自述为上游 `81a3aff` 的 drop-in 工厂，构造的正是
  上游 `CameraProfile` dataclass（key/model/firmware/container_sha256/
  stock_sha256/stock_size/base/scatter/scatter_table/code/alias/ram/
  card_dir/resident_name/natives/data/anchors）。与当前基线 a7c0521 的
  profile.py 逐字段核对：dataclass 字段无增减，`REQUIRED` 仍为
  natives 30 项、data 24 项、anchors 4 项（imu_tick/pool_is_empty/
  pool_teardown/jpeg_encode），参考 profile 全部填满。差异在可选字段
  `exports`（`wl.stock` 导出名）：上游 Z30 profile 有 19 项导出
  （mem.ram_lo/hi、prop.read_flag、mtp.*、wifi.country_table_ref、
  video.*、lv.* 等），参考 Z fc profile **未提供 exports**——这意味着
  上游五个功能 Mod（m900 等靠 `wl.stock` 命名挂点）在 Z fc 上会因
  缺导出名被构建拒绝，须逐项在 C 1.81 上取证补齐，这正是 Mod 层
  落地的主要工作量。
- 字段覆盖：natives 30/30、data 24/24、anchors 4/4（自述 verify()
  0 problems，本阶段无原厂固件无法复验）。地址来源分三类：其
  `platform/zfc_181.py` 的 Layer 0/1 表、menu_b asset_symbols、
  以及文件内硬编码并注明证据文档的个别地址（如 file_delete/
  file_rename、smp_registry/cpu_count 字面量、overlay_busy）。
- 仍 CARRIED 未取证（8 个 data 项，verify() 查不了）：language_key/
  language_hans/language_hant（菜单语言键与简繁值）、image_pool_count/
  image_pool_owner_tag（图像池槽数与 tag）、osd_target/vg_blend/
  vg_blend_src（VG 叠加目标与混合标志）。其 Wave 7 报告已把最初 12 项
  中的 6 项消解（fs_success/fs_create、image_pool_dram、overlay_busy
  等），剩余 8 项保留并写明原因。风险分级：language_* 错了只影响
  Mod 菜单语言选择；osd_target/vg_blend* 错了影响 overlay 绘制；
  image_pool_count/owner_tag 错了影响 lease 图像池，可能危及拍摄，
  阶段 2b 应优先取证这一组。
- 引入适配（本阶段只评估，未引入）：① 去掉其对 `/tmp/wl/latest/src`
  的硬编码 sys.path 与对自有 `platform.zfc_181` 的依赖，把地址表
  内联或改为本仓库 `platform/zfc_181.py` 的字段映射——注意本仓库已有
  同名文件但结构不同（现有加载器用），不能直接覆盖；② 注册进上游
  `PROFILES` 时 key 用 `zfc-c1.81`，并让 `detect()` 能按容器
  SHA-256 识别 C 1.81 固件；③ 补 exports 并逐项取证；④ 保留 MIT
  许可与署名，登记 THIRD_PARTY_NOTICES.md。建议引入方式：作为新文件
  `src/zfc_extensions/platform/profile_zfc181.py` 并注明来源 commit
  600a23b，待阶段 2b 有固件后先跑 verify() 再启用。

## Mod 层脚手架（本阶段新增，未验证）

新增 `mods/` 目录：`mods/README.md`（放置规则、MODS.LST 格式、工具链
要求、版本对应）、`mods/MODS.LST.example`、`mods/build_mod.sh`（构建
脚本骨架，检测 arm-none-eabi-gcc，缺失时明确报错退出，不伪造产物）。
本机无 arm-none-eabi-gcc，未编译任何 .PAT，未做实机验证。

首个候选 Mod：**menu_example**（上游 mods/menu_example，Core API v6，
零机身地址，只用声明式菜单 API 与配置存储）。理由：验证目标是管线
（编译→.PAT→MODS.LST→核心加载→菜单页→配置持久化）而非功能，
零地址意味着失败只可能出在管线本身，定位最干净；参考仓库 mods/ 下
已有同名 Mod 可对照。管线通了之后，首个功能 Mod 选 **m900**：
单挂点（prop.read_flag）、上游与参考仓库（mods_zfc/m900）均已编译
并 Unicorn 验证、功能已在核心中存在可对照行为，代价是需先补
`prop.read_flag` 的 Z fc exports 取证。

## 核心同步计划（card/build/menu 框架）

文件清单（上游 → 本仓库，体积为当前基线实测）：

| 文件 | 上游 | 本仓库 | 性质 |
|---|---|---|---|
| `card.py` | 62,781 B | 18,472 B | 卡补丁组装、Mod 加载、配置；冲突热点最高 |
| `build.py` | 31,053 B | 10,799 B | 构建编排、功能选择 |
| `features/menu/framework.py` | 66,062 B | 39,710 B | 菜单框架；字库槽数差异（Z30 25 / Z fc 24）在此 |
| `features/card/loader.py` | 27,020 B | 24,594 B | 常驻加载器生成；与 EG198581.BIN 现有体系对齐问题 |
| `features/card/core_api.py` | 19,478 B | 无 | Core API + MODS.LST 加载器，新增 |
| `features/card/core_rt/`、`mods_ui.py`、`debug_ptp.py`、`icon_clip.py` | 有 | 无 | Mod 运行时/插件管理页/调试，新增 |
| `container.py` | 4,331 B | 无 | 固件容器解析，新增（C 1.81 容器参数待核） |
| `plan.py` / `assembly.py` / `thumb.py` | 9,283 / 5,315 / 2,938 B | 6,896 / 2,546 / 2,764 B | 基础层，差异相对小 |
| `platform/profile.py` | 236 行 | 无 | CameraProfile 机制，新增（见上评估） |
| `host/photo_lut.py` | 111 KB | 39 KB | DLTP v5 与云创 host 侧，随功能同步 |

冲突热点：① 地址常量——上游框架代码里散布 Z30 C 1.20 地址，凡未走
CameraProfile 的都要逐处改走 profile 或 Z fc 地址表，这是同步的主要
成本而非文件合并本身；② 字库与图标资源（24/25 槽、Z fc 独有图标）；
③ 加载器体系——上游 Loader v2.4 与本仓库 EG198581.BIN 的 INFO ABI
是否一致，未取证前不能假设可互换；④ 配置格式 WL.CFG 记录的兼容
（已有用户卡上的配置不能被新核心破坏）。

建议顺序（每步独立可验证，前一步不过不进下一步）：

1. `platform/profile.py` + Z fc profile 引入，先在 host 侧用用户固件
   跑 `verify()` 与 `missing()`（不碰机身代码）。
2. 基础层 plan/assembly/thumb 对齐，跑现有测试（需固件）确认构建产物
   不变或差异可解释。
3. `container.py` + `build.py`：让构建能识别 C 1.81 容器并生成与现
   发布版等价的 WL.PATCH，逐字节 diff 审查。
4. `features/card/loader.py` 对齐：先证明新加载器与 EG198581.BIN 的
   ABI 关系（兼容则不动常驻层，不兼容则单独立项实机验证）。
5. `card.py` + `core_api.py` + `core_rt/` + `mods_ui.py`：Mod 加载
   管线进核心，此时 menu_example 才能上机验证。
6. `features/menu/framework.py` 同步：字库槽数、EVF/竖屏布局回归，
   实机逐页核对。
7. 功能层逐项（DLTP v5、云创机身侧、red_night、starlight……），
   按第一阶段 B 档顺序，每项先固件取证挂点再移植再实机。

每步验证方法：host 侧单元测试 + 构建产物 diff +（有固件后）verify()/
restore_check 反向还原校验；机身侧一律实机验证（开机、菜单、拍摄、
拔卡恢复、Mod 故障隔离），无实机结论不写「可用」。

## 阶段 2b 还缺什么

- 用户自备 Nikon Z fc C 1.81 原厂固件（跑 verify()、现有 19 项测试、
  挂点与 exports 取证、CARRIED 字段消解）。
- 实机：1 KiB direct LUT 在 v2.8 发布二进制上的真实行为、full 格式
  云创色彩、后续 Mod 管线与核心同步的逐项回归。
- arm-none-eabi-gcc 工具链（编译 .PAT；本机当前无）。
- 决策：常驻加载器是否从 EG198581.BIN 迁移到上游 Loader v2.4
  （取决于 ABI 取证结果，阶段 2b 评估后定）。

## 测试基线修复（2026-12-31）

官方 C 1.81 固件已获取（尼康下载中心，SHA-256 与 docs/building.md
记录一致），放于仓库同级 `firmware/Z_fc_0181.bin`，不入仓；
`platform/tables.json` 按文档从 zfc-patchkit 复制，gitignore 排除。

首次全量 `unittest discover`：19 项中 16 通过、3 失败，定位如下：

1. `test_01_preset_resolution_and_conflicts`：数量断言过期，
   `full` 已为 24 项而断言写 23。已修正为 24（含 full+imu-embedding、
   full+nef-* 替换后仍 24 的两处）。
2. `test_02_card_builds_menu_tab_no_banner_and_decoupled_menu`：
   同上，`enabled_features` 断言 23 -> 24。
3. `test_10_all_blx_targets_valid_and_plut_opens_zfc_lut_on_real_rom`：
   BLX 校验报 `0x100360e4 NON_PROLOGUE: stmdb`。调查结论为
   **测试校验逻辑误报，非补丁缺陷**：0x100360E4 是照片 LUT 双核
   并行（photo_lut_smp.py）调用的任务退出 syscall 桩（EXIT），
   与 CREATE 0x10035FDC、START 0x10036444 是同一组 ARM 模式桩，
   入口均为 `stmdb sp!, {r4}` / `add r4, sp, #4` /
   `stmdb sp!, {lr}` / `svc #6`。`stmdb sp!, {...}` 即 ARM 模式的
   push，capstone 不拼写为 push；原校验白名单只有 Thumb 的
   push/push.w/mrc。CREATE/START 因在原厂代码中有 BL 调用点而
   通过 ground-truth 集合校验，EXIT 无原厂 BL 调用点，落入
   序言白名单才暴露。修复为白名单接受 `stmdb sp!`（严格限定
   sp 基址，不放宽其他 stmdb），生成代码未改动。

修正后三项单独重跑全部通过（72.6 s）；全量 `unittest discover` 19 项全部通过（278.9 s，OK）。

## 网页界面整合（2026-12-31）

新增 `tools/webui/` 本地网页界面，整合 Z fc 桌面工具与上游 Z30
打包器的图形化功能。纯本地：标准库 `http.server` + 单页 HTML/JS，
默认绑 127.0.0.1:8765，`python tools/webui/server.py` 一键启动并
打开浏览器。图片预览在前端 canvas，后端只做转换（复用 host 管线；
.venv 无 Pillow，未引入新依赖）。

- 照片 LUT 页：导入照片 + .cube，分屏滑杆对比，强度
  100/75/50/25%，选槽位导出 64 MiB .YF4（`ZFC/LUT/LUT01..16.YF4`）。
  仓库无内置 34 款风格资源，只支持导入 .cube；预览为前端三线性
  插值近似，1 KiB 硬件模拟预览未接通。
- 云创色彩页：导入 .NP3，后端白盒引擎渲染 17³ 网格供前端预览
  （近似，空间滤波无法还原），direct/full 双格式导出；标注 0310
  限制与 MIT-NC 非商业。direct 仍受机身侧大小校验限制。
- 快门声音页：WebAudio 解码/波形裁剪/8 kHz 模拟试听，后端
  规范化为 8 kHz 单声道 16 位 PCM（≤1.08 s，防爆音归一化），
  输出 `SHUTTER.WAV` 或 `SHUTTER/1~4.WAV`。无内置示例音效。
- 功能选择页：24 项核心功能勾选生成配置清单与构建命令说明；
  **机身侧打包未接通，不生成 WL.PATCH**，Mod 层仍为脚手架。
- 无 SD 卡直写：浏览器下载后手动拷贝。

验证：新增 `tests/test_webui_api.py`（健康/首页、cube 转换与
拒绝、NP3 格式与垃圾输入拒绝、快门 WAV 规范化与截断；真实
.NP3 端到端需 `WL_TEST_NP3`）。本地结果：与
`test_cloud_color_host.py` 合跑 15 passed + 2 skipped；设
`WL_TEST_NP3` 指向上游 filmic.np3 后 webui 测试 7 passed。
实际启动服务 curl 验证：首页 200、`/api/health` ok、NP3 direct
转换返回 1,024 B、preview-grid 返回 17³ 网格（Filmic_Fabio），
验证后已关停服务。未提交、未推送，机身侧代码零改动。

## 阶段 2b 前置补全（2026-12-31）

### 网页界面补全（tools/webui）

- **SD 卡直写**：后端检测可移动盘（Linux `/proc/mounts` 的
  `/media`、`/run/media`、`/mnt` 下 vfat/exfat/ntfs，macOS `/Volumes/*`，
  Windows 可移动盘符）或用户指定目录，写入 `ZFC/LUT/LUT01~16.YF4`、
  `ZFC/NP3/B01~16.YF4`（上游布局预留，当前机身侧只读 ZFC/LUT，界面已
  标注）、`SHUTTER.WAV`/`SHUTTER/1~4.WAV`，及构建整套
  `EG198581.BIN` + `ZFC/WL.PATCH`。安全：目标路径只由 kind+slot 白名单
  生成，符号链接越界/目标为符号链接/写仓库与主目录一律拒绝；已存在且
  未确认返回 409，前端弹窗确认后覆盖；原子写+fsync。无卡时降级为下载。
- **1 KiB 硬件模拟预览**：按 `cloud_np3/compiler.py` 的块格式与前向模型
  `b16_forward_rgb65_hsl`（MP01 CMAT→RG01→HS01→Y2C）模拟 direct 表
  渲染，LUT 页与云创页可与完整表/白盒网格预览切换。实测恒等表最大误差
  约 0.05%；filmic direct 模拟 vs 白盒网格均值 1.8%、p95 6.7%（即 1 KiB
  拟合误差）。B16/A6 与 HS01 常量为 Z30 C1.20 标定，Z fc 实机未验证。
- **机身侧打包接通**：功能页逐项勾选直接映射 `patch.py` 的 30 个 preset
  （恰为 full 24 项映射为 `full`），异步子进程构建+轮询进度/日志/产物
  sha256/还原校验；固件路径可配置，缺失明确报错；产物在系统临时目录，
  可下载/直写 SD 卡/清理，仓库不留产物。真实完整构建手工验证：full
  24 项+menu-tab 23.4 s 成功，EG198581.BIN 38,241,414 B、
  ZFC/WL.PATCH 737,168 B（167 edits），三项 Restore check 全 OK。
- **内置资源**：上游 34 款 LUT 中仅 12 款有明确 MIT 许可
  （shisongsong/lut-studio v1.1.0 逐字节一致）→ 已引入
  `tools/webui/builtin_luts.zip` 并登记许可，界面可选；其余 22 款 LUT
  无许可声明、16 款云创 .NP3 明示无授权 → 未引入，只支持导入。

### Mod 管线验证（mods/）

- 工具链：Arm 官方 GNU Toolchain 14.3.Rel1（gcc 14.3.1）装于
  `~/workspace/toolchains/`（仓库外），官方 sha256 核对 OK。
- `sh mods/build_mod.sh menu_example` 真实构建出
  `mods/build/MENU_EXA.PAT`（1,788 B，gitignore 不入仓），两次构建
  逐字节一致。校验：WLCP format 2、CRC32 通过、32 条 ABS32 重定位、
  META `wl.example.menu` v1.2、min_core_api=6、required_caps=MENU、
  edits/sites/imports 均为 0（零机身地址属实）；上游 `card.parse()`、
  本仓 `card.parse()`、参考仓库 `unpack_wlcp()` 三方交叉解析通过，
  前两者往返逐字节一致；翻转 1 字节的负例被 CRC 拒绝。
- 新增 `mods/verify_pat.py` 独立校验器。m900 评估：exports 已有
  （`prop.read_flag` 0x100F2D50，原厂字节与 Z30 挂点相同），差的是
  property key 参数化（上游硬编码 Z30 的 0x11A3，Z fc 为 0x10C1）与
  核心侧 Core API/wl.stock/MODS.LST 加载器；构建脚本默认拒绝构建 m900
  以免产出永不命中的产物。实机加载仍待核心同步 Mod 管线。

### CameraProfile 复验（纠正 2a 评估）

2a 评估称本仓库无 profile.py，实为误判：基线已有
`src/zfc_extensions/platform/profile.py`（CameraProfile + `zfc_c181()`
工厂 + PROFILES 注册），且 exports 已填 27 项（覆盖上游 19 个
wl.stock 名称并有扩展）。因此不另建 profile_zfc181.py，避免双数据源
漂移；以现有 profile.py 为单一数据源。

- 用官方固件（SHA-256 与 docs/building.md 一致）实测：
  `missing()` 为空，`verify(stock)` 返回空（无问题）——锚点与
  Anchor 型 exports 的原厂字节、容器/模块哈希、scatter 表、CRC-16
  全部通过。新增 `tests/test_profile_zfc181.py` 固化此校验
  （无固件时 skip）。
- 8 个 CARRIED 字段（language_key/hans/hant、image_pool_count/
  owner_tag、osd_target/vg_blend/vg_blend_src）现有值与参考仓库
  借用值相同，verify() 查不了，已在 profile.py 中标注 CARRIED
  未取证；image_pool 一组风险最高，仍待实机/转储取证。
- 与 lIrrin67 profile 的差异（loader_cell、cpu_count、imu_tick
  起点差 2、overlay_busy 顺序、code_hi）未逐项裁决：本仓库值与
  现有加载器/24 项功能同源且构建测试全绿，暂以本仓库为准；
  差异项在核心同步 Loader v2.4/Core API 时再逐项取证。

### 仍未完成

- 实机验证全部未做：1 KiB direct 在 v2.8 发布二进制的真实行为、
  full 云创色彩、Mod 上机加载、SD 卡直写后相机读取。
- 核心同步（card/build/menu + core_api/MODS.LST 加载器）未开始，
  属阶段 2b 主体；常驻加载器是否迁移 Loader v2.4 待 ABI 取证。
- CARRIED 8 字段与 profile 差异项取证；direct 模拟的 Z30 标定常量未在 Z fc 验证。

### 上游内置 LUT 与云创配方完整引入（2026-12-31）

应用户要求，将上游 wonder-lantern-z30（基线 a7c0521）全部内置资源
引入：34 款 .cube LUT（`tools/webui/builtin_luts.zip`，与上游逐字节
一致，约 6.5 MB，含 12 款 MIT 的许可全文）与 16 款云创 .NP3 配方
（`tools/webui/builtin_np3/`，原样复制自上游
`host/cloud_np3/presets/`，保留原始文件名与作者署名）。

许可如实标注：12 款 LUT 为 shisongsong/lut-studio MIT；其余 22 款
LUT 与 16 款 NP3 未见明确授权，仅供个人非商业使用，权利归原作者
（配方归 Nikon 及各创作者），不声称已获授权。已登记
`THIRD_PARTY_NOTICES.md`、README 与网页界面说明；清单接口每款 LUT
带 `license` 字段。

界面接通：LUT 页可选全部 34 款预览/导出/直写；云创页新增内置
16 款下拉（标注作者），选中后走既有白盒网格/direct 模拟预览与
direct/full 导出、SD 直写管线。新增接口 `GET /api/builtin-np3`、
`GET /api/builtin-np3/file?id=..`（白名单文件名）。
