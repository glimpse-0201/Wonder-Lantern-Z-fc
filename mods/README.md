# mods/ — Mod SDK 插件层（构建管线已 host 验证，核心未接入）

状态：阶段 2a 脚手架 + 构建管线验证（2026-12-31）。
**已用上游 `tools/build_mod.py` 编译出 `menu_example` 的 .PAT 并通过
结构校验；未做实机验证，本仓库核心尚不加载 Mod**（阶段 2b，见
`docs/porting-z30-rebase.md` 同步计划第 5 步）。产物不要放上卡期待运行。
架构决策见 `docs/porting-z30-rebase.md`「阶段 2a」章节。

## 三层结构中的位置

- L0 常驻加载器（机身 NOR，刷一次）
- L1 单体核心 `ZFC/WL.PATCH`（SD 卡，每开机整体加载，重功能）
- L2 本目录的 Mod：一个功能一个 `.PAT` 文件，核心按清单逐个加载

## 卡上放置规则

```text
SD 卡根目录/
└── ZFC/
    ├── WL.PATCH          # 单体核心
    └── MODS/
        ├── MODS.LST      # 加载清单
        ├── MENU_EXA.PAT  # Mod 文件（8.3 文件名）
        └── M900.PAT
```

- Mod 文件名须为 8.3 格式（大写、主名 ≤8 字符、扩展名 `.PAT`），
  与上游 `mod_set.py` 的约定一致。
- 删掉 `.PAT` 文件或注释掉清单对应行，下次开机即不加载该 Mod；
  单个 Mod 损坏/初始化失败会被核心跳过，不影响开机与其他 Mod。
- 防死机保护：上次开机未稳定完成时，核心会在 `ZFC/MODS/` 留
  `.BOOTING` 标记，下次开机跳过全部 Mod（安全模式）；确认无误后
  删除该标记恢复加载。

## MODS.LST 格式

纯 ASCII 文本，每行一个 `.PAT` 文件名；`#` / `;` 开头为注释，
空行忽略。加载顺序即文件顺序（核心按 META priority 排序的构建期
工具会重排清单，手工维护时按依赖顺序写）。示例见 `MODS.LST.example`。

## 构建

```sh
mods/build_mod.sh menu_example     # 默认即 menu_example，产物 mods/build/MENU_EXA.PAT
```

脚本依次运行：上游 `tools/build_mod.py` 三基址编译 + 重定位校验 →
上游 `--check` → 本目录 `verify_pat.py` 独立结构校验（含与上游、
本仓库 `card.parse()` 的交叉解析）。`mods/build/` 与 `*.PAT` 已
gitignore，产物不入仓。

前置条件：

- 上游检出 `wonder-lantern-z30` 在本仓库同级目录（或设 `WL_UPSTREAM`）。
  Mod 源码与 SDK（`sdk/` 头文件、链接脚本、runtime 入口）目前都取自
  上游，未 vendor 进本仓库；引入时保留 WLCL 2.0 许可头并登记
  `THIRD_PARTY_NOTICES.md`。
- `arm-none-eabi-gcc`：PATH 中、`ARM_NONE_EABI_BIN` 指定，或解压在
  `~/workspace/toolchains/arm-gnu-toolchain-*-arm-none-eabi/`（Arm 官方
  tarball，下载后先校验 `.sha256asc`）。验证时用的是 Arm GNU
  Toolchain 14.3.Rel1（gcc 14.3.1）。
- 带 `capstone` 的 Python（上游 `build_mod.py` 需要，见
  `requirements.txt` 的 `capstone==5.0.9`）：`PYTHON` 指定，或
  `~/workspace/toolchains/mod-build-venv/`。
- Mod 源码以 `WL_MOD_META(...)` 声明 mod_id、version、
  `min_core_api`、`required_caps`；用到 `wl.stock` 命名挂点的 Mod
  还要求目标机型 CameraProfile 的 `exports` 提供对应名字。
  注意上游 `--check` 核对的是**上游 Z30 profile** 的 exports，
  不是 Z fc 的；Z fc exports 在
  `src/zfc_extensions/platform/profile.py`，两者不可互替。

## 管线验证记录（2026-12-31，host 侧）

`menu_example`（上游基线 `a7c0521`，零机身地址、Core API v6 声明式
菜单）构建结果，两次构建逐字节一致：

| 项 | 值 |
|---|---|
| 产物 | `mods/build/MENU_EXA.PAT`，1788 B |
| SHA-256 | `4ce4e1338f5a782c360f95c9550a80f8dedb4d6e60688ce8edaac9794f00e955` |
| 容器 | WLCP format 2，resident_id=0（universal），link_base `0x20000000`，body 1764 B，crc32 `0x26a49180` |
| 段 | TAIL 1492 B / RELOCS 128 B / EDITS 4 B（0 条）/ INIT 4 B（`[0]`）/ META 96 B（flags=0，其余段 flags=1） |
| 重定位 | 32 条，全部 ABS32，偏移 592..1368；三基址校验由上游构建完成 |
| META | `wl.example.menu` v1.2，min_core_api=6，priority=50，required_caps=`0x200`（MENU）；tail 内 WLMD 在偏移 1372，与 META 段逐字节一致 |
| 上游 `--check` | OK（edits/sites/imports 均为 0，11 条 WL_TEXT 中文菜单文本） |
| 交叉解析 | 上游 `card.parse()`、本仓库 `card.parse()`、参考仓库 `core.card.unpack_wlcp()` 均可解析；前两者 `pack(parse())` 往返逐字节一致。本仓库 `CardPatch` 尚无 meta 字段，META 段落入 `extra`（阶段 2b 补） |

复现：`mods/build_mod.sh menu_example`，或单独校验已有产物
`python3 mods/verify_pat.py mods/build/MENU_EXA.PAT --upstream ../wonder-lantern-z30 --zfc . --ref ../ref-lIrrin67-zfc`。

这只证明「编译 → .PAT 结构」一段管线。加载、菜单页、WL.CFG 持久化、
故障隔离都要等核心同步 Mod 加载管线（阶段 2b 第 5 步）后实机验证。

## 版本对应关系

| 组件 | 版本 |
|---|---|
| 上游基线 | WonderLantern/wonder-lantern-z30 `a7c0521` |
| Core API（SDK） | v8（`WL_CORE_API_VERSION`） |
| 参考仓库 lIrrin67 对齐 | 上游 `81a3aff`，Core API v6（借用代码须核对 v7/v8 增量） |
| 本仓库核心 | 尚未同步 Mod 加载管线（阶段 2b，见移植文档同步计划第 5 步） |

Mod 的 `min_core_api` 不得高于核心实际发布的 API 版本，否则核心
拒绝加载。首个候选 Mod `menu_example` 要求 v6；`m900` 要求 v5。

## m900 评估（未构建）

管线通了之后首个功能 Mod 选 `m900`（单挂点 `prop.read_flag`）。
评估结论：**exports 已有，差的是 property key 参数化与核心侧接入**。

- Z fc profile 已有 `prop.read_flag` export：`0x100F2D50`，原厂
  8 字节 `38 b5 0c 46 00 21 21 60`，与 Z30 挂点字节相同、地址不同
  （Z30 为 `0x100F303C`）。命名挂点解析这一关可过。
- 但上游 `mods/m900/m900.c` 在 hook 里硬编码 Z30 的 property key
  `0x11A3`；Z fc C 1.81 的扩展 M 档 key 是 `0x10C1`（profile 的
  `prop.extended_m_key`，参考仓库 `mods_zfc/zfc_c181.h` 同值）。
  直接构建的 .PAT 能链接、能加载，但永远不会命中。构建脚本因此
  默认拒绝构建 m900（`WL_ALLOW_M900_UPSTREAM=1` 可强行）。
  正确做法：key 改为构建期注入或经 export 取得，不得把 `0x10C1`
  再硬编码进通用 Mod 源码。
- 参考仓库 `mods_zfc/m900` 是旧式写法（`WL_MOD_EDIT_JUMP` 硬编码
  地址、min_core_api=1、无 SERVICES cap），与上游命名挂点版
  （min_core_api=5、`WL_CORE_FLAG_SERVICES`）不是同一 ABI，不能混用。
- 核心侧仍缺：Core API v5+ 的 `wl.stock` 服务与 MODS.LST 加载器
  （本仓库无 `features/card/core_api.py`），这是阶段 2b 第 5 步。

## 许可

上游 Mod 源码与 SDK 为 WLCL 2.0：免费分发、保留声明、公开修改版
提供同许可源码并标明来源。引入任何上游文件时保留原许可头。
