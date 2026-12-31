# 第三方许可与来源

这是 Z fc 移植项目的发布准备稿。随附的许可文本保留对应上游的原始声明。项目各部分的适用条件由各自来源决定。

- **Wonder Lantern Z30** 提供菜单、画幅、加载器等实现的上游参考与移植来源。按上游标注保留版权及许可。受 Wonder Lantern Community License 约束的公开修改版本需提供同许可源码，并免费分发。其余上游原创部分的适用范围见上游说明。 [上游许可证清单](https://github.com/WonderLantern/wonder-lantern-z30/blob/main/THIRD_PARTY_NOTICES.md) · [社区许可证](licenses/Wonder-Lantern.txt) · [Z30 MIT 文本](licenses/WonderLantern-Z30-MIT.txt)
- **zfc-patchkit** 提供 Z fc 固件结构、适配和实机行为参考。保留上游 MIT 许可声明。第三方容器解码表来自其记载的 nikon-firmware-tools，用户在本地按 README 准备。 [MIT 文本](licenses/zfc-patchkit-MIT.txt) · [来源台账](https://github.com/PuzzleFF/zfc-patchkit/blob/main/docs/V2-PROVENANCE.md)
- **Noto Sans CJK** 转换字形遵循 SIL OFL 1.1。对应数据文件为 `src/zfc_extensions/platform/zfc_181_extra_glyphs.json`。 [OFL 文本](licenses/OFL-Noto-CJK.txt)
- **Wonder Lantern Z5** 的胶片颗粒算法是 Z30 上游列明的来源。 [上游 MIT 文本](licenses/Z5-Extensions-MIT.txt)
- **z30-direct-isp-tool（Miku-Z）** 提供云创色彩 `.NP3` → 1 KiB Direct-ISP 的白盒引擎与编译流程，经上游 Wonder Lantern Z30 的 `host/cloud_np3/` 与 `host/np3.py` 原样引入（基线 a7c0521）。服务层为 WLCL 2.0 AND MIT，白盒引擎（`whitebox_fc.py`、`whitebox_compiler.py`、`nonfc_ops.py`）为 MIT-NC，仅限非商业用途。 [MIT 文本](licenses/Z30-Direct-ISP-Tool-MIT.txt) · [MIT-NC 文本](licenses/Z30-Direct-ISP-Tool-Whitebox-MIT-NC.txt)
- **shisongsong/lut-studio** 提供网页界面内置 34 款 .cube LUT 中的 12 款（`tools/webui/builtin_luts.zip`，与上游 Wonder Lantern Z30 基线 a7c0521 的 `builtin_luts.zip` 中同名文件逐字节一致），按 MIT 许可分发（Copyright (c) 2026 shisongsong），许可全文随包附于 zip 内及 `tools/webui/LUT-Studio-MIT.txt`。上游其余 22 款 LUT 与 16 款云创 .NP3 配方（`tools/webui/builtin_np3/`，原样复制自上游 `host/cloud_np3/presets/`，作者见网页界面清单）无明确授权声明，应用户要求引入本仓库，仅供个人非商业使用，不声称已获授权，权利归原作者（配方归 Nikon 及各创作者）。 [lut-studio v1.1.0](https://github.com/shisongsong/lut-studio/releases/tag/v1.1.0)
- **daisyUI 5.5.14 与 Tailwind CSS 4.1.18** 提供网页界面组件与工具类样式，MIT 许可（Copyright (c) 2020 Pouya Saadeghi；Copyright (c) Tailwind Labs, Inc.），资源本地化于 `tools/webui/vendor/`（daisyui.css、tailwind-browser.js）离线引用，许可全文见同目录 `daisyui-LICENSE.txt` 与 `tailwindcss-LICENSE.txt`。
- **Nikon** 官方固件由使用者自行获取。发布准备稿中只包含构建源码、校验信息和构建资源。
- **Python 依赖** 由使用者通过 pip 安装，遵循各自的许可证。

公开前请核对移植者自己的版权与许可声明，以及两个在当前 Z30 副本中未找到同名字节来源的图标 `imenu_icon_stamp_off.png`、`imenu_icon_stamp_on.png`。相关作者或原始生成脚本可作为来源记录。确认文件来源后，在这里补充署名和适用许可。
