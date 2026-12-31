# Wonder Lantern Z fc 开发分支常用命令封装
# 用法：make help 查看全部目标；变量可在命令行覆盖，如 make webui PORT=9000
# 兼容 macOS 自带 make 3.81 与 GNU make，不使用高级语法。

# ---- 变量（可覆盖）-------------------------------------------------------
# Python 解释器；本机有虚拟环境时可 make test PYTHON=../.venv/bin/python
PYTHON   ?= python3
# 网页界面端口与绑定地址
PORT     ?= 8765
HOST     ?= 127.0.0.1
# 官方固件路径（自备，不随仓库分发；默认仓库同级 firmware/ 目录）
FIRMWARE ?= ../firmware/Z_fc_0181.bin
# 构建输出目录（SD 卡套件：EG198581.BIN + ZFC/WL.PATCH）
CARD     ?= output/zfc-full-menutab
# 功能 preset（patch.py 位置参数，多个用空格分隔，如 PRESETS="full imu-embedding"）
PRESETS  ?= full
# 云创转换输入配方与输出 .YF4（make np3-full NP3=配方.NP3 OUT=LUT01.YF4）
NP3      ?=
OUT      ?= LUT01.YF4
# LUT 转换输入 .cube（make lut CUBE=风格.cube OUT=LUT01.YF4）
CUBE     ?=
# Mod 名称与产物（make mod MOD=menu_example）
MOD      ?= menu_example
PAT      ?= mods/build/MENU_EXA.PAT
# arm-none-eabi 工具链 bin 目录（留空则由 mods/build_mod.sh 自动查找）
ARM_NONE_EABI_BIN ?=
# 上游 wonder-lantern-z30 检出目录（Mod 构建依赖）
WL_UPSTREAM ?= ../wonder-lantern-z30
# 推送目标：fork 仓库与分支；SSH over 443 代理脚本在仓库外（默认同级目录），
# 依赖本机 ~/.ssh/id_ed25519 已加入 GitHub 账号
FORK     ?= glimpse-0201/Wonder-Lantern-Z-fc
BRANCH   ?= port/z30-upstream-rebase
PROXY_CONNECT ?= ../proxy_connect.py

.PHONY: help webui test test-fast build build-full np3-direct np3-full lut mod mod-verify clean push

# help：列出全部目标与说明（默认目标）
help:
	@echo "Wonder Lantern Z fc 常用命令（变量可覆盖，如 make webui PORT=9000）："
	@echo "  make webui       启动本地网页界面（PORT/HOST 可配，默认 8765）"
	@echo "  make test        全量测试 unittest discover（约 5 分钟，需固件与 tables.json）"
	@echo "  make test-fast   快速测试子集：网页界面 + 云创转换"
	@echo "  make build       构建 SD 卡套件到 CARD 目录（FIRMWARE/PRESETS 可配）"
	@echo "  make build-full  同 build，显式 24 项 full + 第 8 标签页菜单"
	@echo "  make np3-full    云创 .NP3 转 64 MiB .YF4（NP3=/OUT=，当前固件可用）"
	@echo "  make np3-direct  云创 .NP3 转 1 KiB Direct-ISP .YF4（待机身侧支持）"
	@echo "  make lut         .cube 转 64 MiB .YF4（CUBE=/OUT=）"
	@echo "  make mod         构建 Mod .PAT（MOD=，需 arm-none-eabi-gcc 与上游检出）"
	@echo "  make mod-verify  校验 Mod .PAT 结构（PAT=）"
	@echo "  make clean       清理构建产物（output/、mods/build/、__pycache__）"
	@echo "  make push        推送当前分支到 fork（SSH over 443 代理方式）"

# webui：启动本地网页界面并打开浏览器；例：make webui PORT=9000
webui:
	$(PYTHON) tools/webui/server.py --port $(PORT) --host $(HOST)

# test：全量测试（构建矩阵、还原检查、Unicorn 仿真；需同级 firmware/ 与 tables.json）
test:
	$(PYTHON) -B -m unittest discover -s tests

# test-fast：快速子集（网页界面接口 + 云创 host 转换），日常改动先跑这个
test-fast:
	$(PYTHON) -B -m pytest tests/test_webui_api.py tests/test_cloud_color_host.py -q

# build：用官方固件构建常驻加载器 + ZFC/WL.PATCH 到 CARD 目录
# 例：make build FIRMWARE=/path/Z_fc_0181.bin CARD=output/card PRESETS=full
build:
	@test -f "$(FIRMWARE)" || { echo "错误: 未找到固件 $(FIRMWARE)，请自备尼康官方 Z_fc_0181.bin 并用 FIRMWARE= 指定路径（见 docs/building.md）"; exit 1; }
	$(PYTHON) patch.py --source "$(FIRMWARE)" --output "$(CARD)" --card --menu-tab $(PRESETS)

# build-full：24 项功能集成版（full preset + 第 8 标签页菜单），与 build 默认等价
build-full:
	$(MAKE) build PRESETS=full

# np3-full：云创配方转 64 MiB 完整表 .YF4，放入 SD 卡 ZFC/LUT/ 即可用
# 例：make np3-full NP3=配方.NP3 OUT=LUT01.YF4（仅 0310 Flexible Color 配方）
np3-full:
	@test -n "$(NP3)" || { echo "错误: 请指定配方，如 make np3-full NP3=配方.NP3 OUT=LUT01.YF4"; exit 1; }
	PYTHONPATH=src $(PYTHON) -m zfc_extensions.host.cloud_color "$(NP3)" "$(OUT)" --format full

# np3-direct：云创配方转 1 KiB Direct-ISP .YF4（机身侧大小校验放宽后可用）
np3-direct:
	@test -n "$(NP3)" || { echo "错误: 请指定配方，如 make np3-direct NP3=配方.NP3 OUT=LUT01.YF4"; exit 1; }
	PYTHONPATH=src $(PYTHON) -m zfc_extensions.host.cloud_color "$(NP3)" "$(OUT)" --format direct

# lut：.cube 风格文件转 64 MiB .YF4（复用 host/photo_lut.py 管线）
# 例：make lut CUBE=风格.cube OUT=LUT01.YF4
lut:
	@test -n "$(CUBE)" || { echo "错误: 请指定 .cube，如 make lut CUBE=风格.cube OUT=LUT01.YF4"; exit 1; }
	PYTHONPATH=src $(PYTHON) -c "import sys; from zfc_extensions.host.photo_lut import build_yf4_file; r=build_yf4_file(sys.argv[1], sys.argv[2]); print(r['output'], r['bytes'], 'bytes')" "$(CUBE)" "$(OUT)"

# mod：构建 Mod .PAT（默认 menu_example）；需 arm-none-eabi-gcc 与上游检出
# 例：make mod MOD=menu_example ARM_NONE_EABI_BIN=/path/to/toolchain/bin
mod:
	WL_UPSTREAM="$(WL_UPSTREAM)" ARM_NONE_EABI_BIN="$(ARM_NONE_EABI_BIN)" PYTHON="$(PYTHON)" sh mods/build_mod.sh "$(MOD)"

# mod-verify：独立校验 .PAT 容器结构（WLCP/CRC/重定位/META）；例：make mod-verify PAT=mods/build/MENU_EXA.PAT
mod-verify:
	$(PYTHON) mods/verify_pat.py "$(PAT)"

# clean：清理构建产物与缓存，不删源码、固件与内置资源
clean:
	rm -rf output outputs mods/build
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	@echo "已清理 output/、outputs/、mods/build/ 与 __pycache__"

# push：推送当前分支到 fork（SSH over 443 + 本地代理隧道，脚本在仓库外）
# 依赖：PROXY_CONNECT 指向的 proxy_connect.py、~/.ssh/id_ed25519 已加入 GitHub
push:
	git -c core.sshCommand='ssh -p 443 -i ~/.ssh/id_ed25519 -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ProxyCommand="python3 $(PROXY_CONNECT) ssh.github.com 443"' push ssh://git@ssh.github.com/$(FORK).git $(BRANCH)
