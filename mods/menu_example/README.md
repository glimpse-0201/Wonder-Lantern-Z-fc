# menu_example — 首个候选 Mod（host 构建已验证，未引入源码、未实机）

来源：上游 WonderLantern/wonder-lantern-z30 `mods/menu_example/`
（基线 a7c0521，WLCL 2.0）。参考仓库 lIrrin67 的 `mods/menu_example/`
有同名 Mod 可对照。本目录仍不含源码，构建时取上游源码与 SDK。

选择理由：零机身地址，只用 Core API v6 声明式菜单
（`WL_CORE_FLAG_MENU`）与配置存储；验证目标是管线本身
（编译 → .PAT → MODS.LST → 核心加载 → 扩展菜单 Mods 页 →
WL.CFG 配置持久化），失败定位最干净。

已验证（2026-12-31，host 侧，明细见 `../README.md` 验证记录）：
`mods/build_mod.sh menu_example` 用 Arm GNU Toolchain 14.3.Rel1
编译出 `mods/build/MENU_EXA.PAT`（1788 B，tail 1492 B，32 条 ABS32
重定位，0 edits/sites/imports，min_core_api=6），上游 `--check` 与
`mods/verify_pat.py` 交叉解析（上游 / 本仓库 / 参考仓库）全过，
两次构建逐字节一致。源码中 `Z30/WL.CFG` 只是注释，配置走核心
`cfg_read`/`cfg_write` API，无硬编码路径。

待办（阶段 2b）：
1. 核心同步 Mod 加载管线（`core_api.py` + MODS.LST 加载器 +
   Mods 菜单页），核心须提供 Core API v6 与 MENU cap；本仓库
   `CardPatch` 补 meta 字段。
2. 决定源码与 `sdk/` 是否 vendor 进本仓库；引入时保留许可头，
   登记 `THIRD_PARTY_NOTICES.md`。
3. 实机验证：菜单页显示、开关/选项持久化、删文件后不加载、
   故意损坏 .PAT 时核心跳过且正常开机。

在以上完成前，本目录不含可上机运行的 Mod。
