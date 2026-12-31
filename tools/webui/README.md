# 本地网页界面（tools/webui）

整合 Z fc 桌面工具与上游 Z30 打包器的图形化功能，纯本地运行：
Python 标准库 `http.server` + 单页 HTML/JS，图片预览在前端 canvas
完成，后端只做格式转换（复用 `src/zfc_extensions/host/` 管线）。
文件不离开本机，默认只绑 127.0.0.1。

## 启动

```bash
# 仓库根目录；依赖 numpy（转换管线需要），其余为标准库
python tools/webui/server.py            # 默认 http://127.0.0.1:8765/ 并打开浏览器
python tools/webui/server.py --port 9000 --no-browser
python tools/webui/server.py --host 127.0.0.1   # 默认只绑本机；改 0.0.0.0 前请想清楚
python tools/webui/server.py --firmware ../firmware/Z_fc_0181.bin  # 打包页默认固件
```

## 四个页面 + SD 卡直写

顶部 SD 卡栏：自动检测可移动盘（Linux 扫 `/media`、`/run/media`、
`/mnt` 下的 vfat/exfat/ntfs 挂载与子目录；macOS `/Volumes/*`；
Windows 可移动盘符），也可手动填写目录。未选卡时各页「写入 SD 卡」
自动降级为浏览器下载。目标已存在时后端返回 409，前端弹窗确认后
才带 `overwrite=1` 重写；写入为同目录临时文件 + `os.replace` 原子
替换。目标路径全部由类型+槽位白名单生成（不接受用户文件名），
父目录符号链接越界、目标为符号链接、写仓库/主目录/文件系统根
一律拒绝，写前校验内容 magic 与大小、剩余空间。

| 写入类型 | 卡上位置 |
|---|---|
| 照片 LUT / 内置 LUT / 云创（默认） | `ZFC/LUT/LUT01.YF4` … `LUT16.YF4` |
| 云创（选 ZFC/NP3） | `ZFC/NP3/B01.YF4` … `B16.YF4`（上游布局预留，当前 Z fc 机身侧只读 ZFC/LUT） |
| 快门声音 | `SHUTTER.WAV` 或 `SHUTTER/1~4.WAV` |
| 打包产物 | `EG198581.BIN` + `ZFC/WL.PATCH`（整套预检，确认前一个都不写） |

| 页面 | 功能 |
|---|---|
| 照片 LUT | 导入照片 + .cube 或选内置 12 款，分屏滑杆对比，强度 100/75/50/25%，预览可切换完整表网格 / 1 KiB 硬件模拟，导出或直写 64 MiB .YF4 |
| 云创色彩 .NP3 | 导入 .NP3，预览可切换白盒 17³ 网格 / 1 KiB 硬件模拟，direct（1 KiB）/ full（64 MiB）双格式导出或直写 |
| 快门声音 | WebAudio 解码、波形裁剪、8 kHz 模拟试听，导出或直写机身格式 WAV |
| 功能选择 | 30 个 preset 逐项勾选（默认 full 24 项），填固件路径后调用 `patch.py` 真实构建，异步进度/日志轮询，产物下载/直写 SD 卡/清理 |

## 1 KiB 硬件模拟预览（依据与近似点）

把 .cube/.NP3 先编译成 direct 表（MP01 3×3 矩阵+17 点曲线+5 锚点
Y2C、HS01 32 扇区、RG01 3×65 曲线），再用编译器自带前向模型
`cloud_np3/compiler.py:b16_forward_rgb65_hsl` 渲染 17³ 网格供前端
插值。管线：照片 sRGB → 反演原厂 Standard（B16/A6）→ CMAT →
RG01 → B16/A6 → HS01 → Y2C_GAIN；输入反演与编译器拟合路径一致
（`invert_stock_to_pre_lin`），恒等表模拟误差约 0.05%。

近似点（如实标注）：B16/A6 与 HS01 增益/相位是 Z30 C 1.20 标定值，
Z fc 实机未验证；输入是照片 sRGB 反演的等效 ISP 前数据，不等于
传感器实拍；17³ 网格插值会平滑饱和色角；空间滤波（清晰度/锐化）
无法模拟。它呈现的是 1 KiB 表本身的成片（含拟合误差，如 filmic
配方与白盒网格比均值约 1.8%、p95 约 6.7%），与完整表/白盒网格
预览切换对比正是用途。

## 机身侧打包

勾选即 `patch.py` 的 preset 名，构建链支持逐项选择；恰为 full
24 项时映射为 `full`，与 `docs/building.md` 命令一致
（`--source 固件 --output <目录> --card --menu-tab full`，
`--menu-tab` 为开关、preset 在末尾）。互斥/依赖（如
custom-disp 与 liveview-dual、gyro-evr 与 imu-embedding、NEF 三选一）
由 `build.resolve_presets` 校验并如实报错，不假装可任意组合。
固件路径可填，缺失时明确报错不启动；也可启动时 `--firmware` 或
环境变量 `WL_FIRMWARE`，默认探测仓库同级 `firmware/Z_fc_0181.bin`。
产物写到系统临时目录 `wonder-lantern-webui-builds/<job>/`
（`WL_WEBUI_BUILD_DIR` 可改），仓库内不留产物；页面可下载单个
产物、整套直写 SD 卡、清理产物目录。同一时间只跑一个构建。

## 内置资源与许可判断

- **内置 LUT 12 款（已引入）**：上游 `builtin_luts.zip` 共 34 款
  （6.5 MB）。上游 `THIRD_PARTY_NOTICES.md` 只明确其中 12 款与
  shisongsong/lut-studio v1.1.0 逐字节一致、按 MIT 分发
  （Copyright (c) 2026 shisongsong）。本目录
  `builtin_luts.zip`（LZMA，约 1.28 MB，`.gitignore` 已加例外）
  只收这 12 款，`.cube` 与上游逐字节一致，包内含 MIT 全文，
  另附 `LUT-Studio-MIT.txt`，并登记仓库 `THIRD_PARTY_NOTICES.md`。
- **其余 22 款 LUT（未引入）**：文件头只有 Photoshop / LUMIX Lab /
  Resolve 导出标记，上游未给出许可声明，且上游明示「外部 LUT
  沿用各自许可、项目授权不延伸」。未获授权，只支持导入自有 .cube。
- **16 款云创 .NP3 配方（未引入）**：上游明示来源仓库无许可证
  声明、上游未取得单独授权、权利归 Nikon 及各创作者。只支持
  导入自有 .NP3。白盒转换引擎的 MIT-NC（仅限非商业）与配方
  本身权利是两回事，分别判断；引擎已在仓库内，界面已标注。
- 无内置示例快门声（仓库无此资源）。

## 其他近似 / 限制

- **direct 格式**：1 KiB 文件当前机身侧加载器会在拍照时拒绝
  （大小校验未放宽，见 `host/cloud_color.py` 说明），日常请用 full；
  direct 预览模拟的是表本身成片，不代表当前固件可拍。
- 云创只支持 0310 Flexible Color 配方；转换引擎 MIT-NC，仅限非商业。
- Mod 层（.PAT 独立文件 + MODS.LST）仍为脚手架，不在本界面。

## 接口

请求体为原始文件字节、参数走 query string（JSON 接口除外）；
错误以 JSON `{ok:false, error:...}` 返回 400，覆盖冲突 409
`{needs_confirm:true, existing:...}`。

- `GET /` 首页；`GET /api/health`
- `POST /api/convert/cube?slot=1&title=Name` → .YF4 下载
- `POST /api/convert/np3?format=direct|full&slot=1&title=Name` → .YF4 下载
- `POST /api/np3/preview-grid` → JSON `{size, name, grid}`（白盒，红最快）
- `POST /api/np3/direct-preview-grid`、`POST /api/cube/direct-preview-grid`、
  `POST /api/direct/simulate-grid`（请求体 1,024 B direct .YF4）
  → JSON `{size, name, grid, model}`（1 KiB 硬件模拟）
- `POST /api/shutter/wav?slot=0..4` → 8 kHz 单声道 16 位 PCM WAV
- `GET /api/builtin-luts`；`GET /api/builtin-luts/cube?id=..`；
  `POST /api/builtin-luts/convert?id=..&slot=1` → .YF4 下载
- `GET /api/card/roots`；`POST /api/card/probe` JSON `{root}`
- `POST /api/card/write?kind=cube|builtin-lut|np3|shutter&root=..&slot=..`
  `&overwrite=0&format=full&dest=lut|np3&id=..&title=..`
- `POST /api/card/write-build` JSON `{job_id, root, overwrite}`
- `GET /api/build/features`；`GET /api/build/defaults`
- `POST /api/build/start` JSON `{firmware, presets, menu_tab, no_banner, universal}`
- `GET /api/build/job/<id>`；`GET /api/build/job/<id>/artifact?name=..`；
  `DELETE /api/build/job/<id>` 清理产物

测试：`tests/test_webui_api.py`（不依赖浏览器；构建用 mock runner，
真实 .NP3 端到端需 `WL_TEST_NP3`）。
