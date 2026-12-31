# SPDX-License-Identifier: LicenseRef-Wonder-Lantern-Community-2.0
# Copyright (c) 2026 Wonder Lantern Z fc contributors
"""本地网页界面后端：整合 Z fc 桌面工具与上游 Z30 打包器的图形化功能。

纯本地运行：Python 标准库 http.server + 单页 HTML/JS（index.html），
图片预览在前端 canvas 完成，后端只做格式转换（复用
src/zfc_extensions/host/ 的 cloud_color / photo_lut 管线）。
默认只绑 127.0.0.1。

启动：python tools/webui/server.py [--port 8765] [--host 127.0.0.1]
      [--no-browser] [--firmware <Z_fc_0181.bin>]

接口（转换类请求体为原始文件字节，参数走 query string；JSON 接口除外）：
  GET  /                        首页
  GET  /api/health              健康检查
  POST /api/convert/cube?slot=1&title=Name
       .cube 文本 -> 64 MiB .YF4 下载（文件名 LUTxx.YF4）
  POST /api/convert/np3?format=direct|full&slot=1&title=Name
       .NP3 -> .YF4 下载（direct=1 KiB，full=64 MiB）
  POST /api/np3/preview-grid    .NP3 -> JSON {size, name, grid}（白盒网格）
  POST /api/np3/direct-preview-grid
       .NP3 -> 先编译 1 KiB direct 表（MP01/HS01/RG01），再用编译器
       自带前向模型模拟渲染 17^3 网格（见 simulate_direct_grid 说明）
  POST /api/cube/direct-preview-grid
       .cube -> 编译 direct 表后同上模拟
  POST /api/direct/simulate-grid
       1,024 B direct .YF4 -> 解析 MP01/HS01/RG01 后模拟网格
  POST /api/shutter/wav?slot=0  WAV -> 8 kHz 单声道 16 位 PCM WAV
  GET  /api/builtin-luts        内置 34 款 LUT 清单（12 款 MIT，其余见许可说明）
  GET  /api/builtin-np3         内置 16 款云创配方清单（见许可说明）
  GET  /api/builtin-np3/file?id=filmic   内置 .NP3 原始字节
  GET  /api/builtin-luts/cube?id=fuji-pro400h   内置 .cube 文本（前端预览）
  POST /api/builtin-luts/convert?id=..&slot=1   内置 LUT -> .YF4 下载

  SD 卡直写（目标路径全部由 kind+slot 白名单生成，不接受用户文件名）：
  GET  /api/card/roots          检测可移动盘/挂载点（Linux /media、
                                /run/media、/mnt；macOS /Volumes；Windows 盘符）
  POST /api/card/probe          JSON {root} -> 目录校验 + 卡上已有文件清单
  POST /api/card/write?kind=cube|builtin-lut|np3|shutter&root=<卡根目录>
       &slot=1&overwrite=0&format=full&dest=lut|np3&id=..&title=..
       请求体为源文件（builtin-lut 无请求体）；目标已存在且 overwrite!=1
       时返回 409 {needs_confirm:true, existing:{...}}，前端确认后重试。
       写入位置：lut -> ZFC/LUT/LUTxx.YF4；np3+dest=np3 -> ZFC/NP3/Bxx.YF4
       （上游布局预留，当前 Z fc 机身侧只读 ZFC/LUT，见 README）；
       shutter -> SHUTTER.WAV 或 SHUTTER/1..4.WAV。
  POST /api/card/write-build    JSON {job_id, root, overwrite}
       把构建产物 EG198581.BIN + ZFC/WL.PATCH 写入卡根目录（同 409 逻辑）。

  机身侧打包（调用仓库 patch.py，异步子进程 + 轮询）：
  GET  /api/build/features      preset 清单（id/中文名/是否 full 24 项/备注）
  GET  /api/build/defaults      默认固件候选与构建输出目录
  POST /api/build/start         JSON {firmware, presets, menu_tab,
                                no_banner, universal} -> {job_id, ...}
                                presets 即 patch.py 的 preset 名（逐项可选，
                                冲突由 build.resolve_presets 校验并如实报错；
                                恰为 full 24 项时映射为 ['full']）
  GET  /api/build/job/<id>      状态/日志/产物清单/校验报告摘要
  GET  /api/build/job/<id>/artifact?name=ZFC/WL.PATCH   下载单个产物
  DELETE /api/build/job/<id>    清理该任务产物目录（仓库外临时目录）

构建产物写到系统临时目录（或 $WL_WEBUI_BUILD_DIR）下的独立子目录，
不进仓库；固件缺失时明确报错，不启动构建。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from zfc_extensions.host import cloud_color, photo_lut  # noqa: E402
from zfc_extensions.host.cloud_np3 import service as _np3_service  # noqa: E402

INDEX_HTML = Path(__file__).with_name('index.html')
VENDOR_DIR = Path(__file__).with_name('vendor')
VENDOR_FILES = {'daisyui.css': 'text/css; charset=utf-8',
                'tailwind-browser.js': 'text/javascript; charset=utf-8'}
BUILTIN_ZIP = Path(__file__).with_name('builtin_luts.zip')
MAX_BODY = 32 * 1024 * 1024  # .cube 最大约 65^3 行文本，留足余量
DEFAULT_FIRMWARE = ''  # main() 的 --firmware 注入；空则自动探测候选路径


def _slot(query):
    slot = int(query.get('slot', ['1'])[0])
    if not 1 <= slot <= photo_lut.LUT_SLOTS:
        raise ValueError(f'槽位须为 1..{photo_lut.LUT_SLOTS}，收到 {slot}')
    return slot


# ---------------------------------------------------------------- 转换（原有）

def convert_cube_bytes(cube_bytes, slot=1, title=''):
    """(.cube bytes, slot, title) -> (filename, yf4 bytes)。"""
    text = cube_bytes.decode('utf-8-sig')
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / photo_lut.slot_filename(slot)
        photo_lut.build_yf4_from_cube_text(
            text, out, title=title or 'WebUI LUT', source='<webui-cube>')
        return out.name, out.read_bytes()


def convert_np3_bytes(np3_bytes, fmt='full', slot=1, title=''):
    """(.NP3 bytes, fmt, slot, title) -> (filename, yf4 bytes)。"""
    if fmt not in cloud_color.FORMATS:
        raise ValueError(f'未知格式 {fmt!r}，应为 {cloud_color.FORMATS}')
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'recipe.np3'
        src.write_bytes(np3_bytes)
        out = Path(tmp) / photo_lut.slot_filename(slot)
        cloud_color.convert_np3(src, out, fmt=fmt, title=title)
        return out.name, out.read_bytes()


def _grid_rows(grid, size):
    rows = []
    for b in range(size):
        for g in range(size):
            for r in range(size):
                rows.append([round(float(v), 4) for v in grid[b, g, r]])
    return rows


def np3_preview_grid(np3_bytes, size=17):
    """.NP3 bytes -> dict(size, name, grid)；grid 红最快、每项 [r,g,b] 0..1。"""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'recipe.np3'
        src.write_bytes(np3_bytes)
        recipe = _np3_service.read_supported_np3(src)
        grid = _np3_service.render_np3_grid(src, size=size)  # [b, g, r, c]
    return dict(size=size, name=recipe.get('name') or '',
                grid=_grid_rows(grid, size))


def shutter_wav_bytes(wav_bytes, slot=0):
    """任意 WAV -> 8 kHz 单声道 16 位 PCM WAV（线性重采样 + 归一化防爆音）。

    前端 WebAudio 已完成解码/裁剪并导出 WAV；这里做机身格式的最终
    规范化。时长上限约 1.08 秒（机身规格），超出截断。
    """
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes), 'rb') as wf:
        channels, width, rate, frames = (wf.getnchannels(), wf.getsampwidth(),
                                          wf.getframerate(), wf.getnframes())
        raw = wf.readframes(frames)
    if width == 2:
        data = np.frombuffer(raw, dtype='<i2').astype(np.float64) / 32768.0
    elif width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128) / 128.0
    elif width == 4:
        data = np.frombuffer(raw, dtype='<i4').astype(np.float64) / 2147483648.0
    else:
        raise ValueError(f'不支持的 WAV 位深：{width * 8} bit')
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    if rate != 8000 and len(data):
        n_out = max(1, round(len(data) * 8000 / rate))
        data = np.interp(np.linspace(0, len(data) - 1, n_out),
                         np.arange(len(data)), data)
    data = data[:int(1.08 * 8000)]
    peak = np.max(np.abs(data)) if len(data) else 0.0
    if peak > 0.98:
        data = data * (0.98 / peak)
    pcm = np.clip(np.round(data * 32767), -32768, 32767).astype('<i2')
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(pcm.tobytes())
    name = 'SHUTTER.WAV' if int(slot) == 0 else f'{int(slot)}.WAV'
    return name, buf.getvalue()


# ------------------------------------------------- 1 KiB direct 硬件模拟预览
#
# 语义依据（不编造，全部来自仓库内 host 代码）：
# - 块格式：host/cloud_np3/compiler.py 头部说明与 pack_*_block：
#   MP01 144 B（3x3 CMAT Q10 行和 1024 + 3x17 tone Q12 + 5 锚点 Y2C Q10）、
#   HS01 264 B（32 扇区 (a,b,e,f) Q8）、RG01 400 B（3x65 曲线 Q12）。
# - 前向模型：compiler.b16_forward_rgb65_hsl ——
#   CMAT -> RG01 -> 原厂 Standard 下游 B16_0 亮度曲线 / A6_0 色度增益
#   -> HS01（扇区索引 HSL_HUE_TO_HW、EF 增益 1.18、相位 -0.75）
#   -> Y2C_GAIN（按 Y_raw 插值 5 锚点）。B16/A6 表为 Z30 C 1.20
#   Standard 优化校准 ROM 实测值（compiler.py 常量注释）。
# - 输入域：模型输入是 ISP 前的线性 RGB。编译器拟合时用
#   invert_stock_to_pre_lin 把 sRGB 目标色反演回该域
#   （compiler.py compile_grid65_to_rgb65_isp），预览沿用同一反演：
#   照片 sRGB -> 反演原厂 Standard -> direct 表 -> sRGB。
# 近似点：
# - B16/A6 与 HS01 常量在 Z30 上标定，Z fc 实机未验证；两机同为
#   EXPEED 6 且 direct 表格式一致，但成片可能有偏差。
# - 真实机身输入是传感器 ISP 数据而非照片 sRGB 反演，预览是
#   「以 Standard 成片为输入」的等效模拟，不等于实拍。
# - 17^3 网格 + 前端三线性插值，饱和色角的拟合误差会被插值平滑；
#   1 KiB 表本身对原效果的拟合误差（如 filmic 配方与白盒网格比
#   均值约 1.8%、p95 约 6.7%，2026-12-31 本地实测）也会如实呈现，
#   这正是与完整表/白盒网格预览切换对比的意义。
# - 空间滤波（清晰度/锐化/颗粒）不在 direct 表内，无法模拟。

DIRECT_MODEL_META = dict(
    model='EXPEED 6 Direct-ISP 前向模型（cloud_np3/compiler.py '
          'b16_forward_rgb65_hsl）',
    pipeline='照片 sRGB -> 反演原厂 Standard(B16/A6) -> CMAT(MP01) '
             '-> RG01 3x65 曲线 -> B16/A6 -> HS01 32 扇区 -> Y2C_GAIN',
    basis='块格式与常量来自 host/cloud_np3/compiler.py（Z30 C 1.20 '
          'Standard ROM 标定）；输入反演与编译器拟合路径一致'
          '（invert_stock_to_pre_lin）',
    approximations=[
        'B16/A6、HS01 增益/相位为 Z30 标定值，Z fc 实机未验证',
        '输入为照片 sRGB 反演的等效 ISP 前数据，不等于传感器实拍输入',
        '17^3 网格前端三线性插值；空间滤波（清晰度/锐化）无法模拟',
        '呈现的是 1 KiB 表本身的成片（含其拟合误差），与完整表预览不同',
    ],
)


def simulate_direct_grid(mipu, hs01, rg01, size=17):
    """(MP01, HS01, RG01) 参数 dict -> 模拟渲染的 size^3 RGB 网格 [b,g,r,c]。

    参数格式与 cloud_np3 编译器输出一致：cmat 9 项 Q10、y2c 5 项 Q10、
    sectors 32 项 (a,b,e,f) Q8、rgb_r/g/b 各 65 项 Q12。
    """
    import numpy as np
    from zfc_extensions.host.cloud_np3 import compiler
    axis = np.linspace(0.0, 1.0, size)
    b, g, r = np.meshgrid(axis, axis, axis, indexing='ij')
    rgb = np.stack((r, g, b), axis=-1)
    pre_lin = compiler.invert_stock_to_pre_lin(rgb)
    m = np.asarray(mipu['cmat'], dtype=np.float64).reshape(3, 3) / 1024.0
    cmat_6 = [m[0, 1], m[0, 2], m[1, 0], m[1, 2], m[2, 0], m[2, 1]]
    curve65 = np.array([rg01[k] for k in ('rgb_r', 'rgb_g', 'rgb_b')],
                       dtype=np.float64) / 4095.0
    y2c_5 = [v / 1024.0 for v in mipu['y2c']]
    sectors = hs01['sectors'] if hs01 and (hs01.get('flags', 0) & 1) else None
    return compiler.b16_forward_rgb65_hsl(
        pre_lin, curve65, cmat_6, y2c_5, sectors)


def parse_direct_yf4(blob):
    """1,024 B direct .YF4 -> (mipu, hs01, rg01, title)；格式不对抛 ValueError。"""
    from zfc_extensions.host.cloud_np3 import compiler
    if len(blob) != compiler.RGB65_FILE_BYTES:
        raise ValueError(
            f'direct .YF4 应为 {compiler.RGB65_FILE_BYTES} B，收到 {len(blob)} B')
    magic, = struct.unpack_from('<I', blob, 0)
    if magic != photo_lut.YF4_MAGIC:
        raise ValueError('不是 .YF4 文件（magic 不符）')
    title = blob[48:80].split(b'\0', 1)[0].decode('ascii', 'replace')
    mp = struct.unpack_from('<2I9hh17H17H17H5H2H', blob,
                            compiler.MIPU_BLOCK_OFFSET)
    if mp[0] != compiler.MIPU_MAGIC:
        raise ValueError('缺少 MP01 块')
    mipu = dict(flags=mp[1], cmat=list(mp[2:11]),
                tone_r=list(mp[12:29]), tone_g=list(mp[29:46]),
                tone_b=list(mp[46:63]), y2c=list(mp[63:68]))
    hs = struct.unpack_from('<2I128h', blob, compiler.HSL_BLOCK_OFFSET)
    if hs[0] == compiler.HSL_MAGIC and (hs[1] & compiler.HSL_FLAG_VALID):
        vals = hs[2:]
        hs01 = dict(flags=hs[1],
                    sectors=[tuple(vals[i:i + 4]) for i in range(0, 128, 4)])
    else:  # HS01 未启用时整块为零（pack_hs01_block 约定）
        hs01 = dict(flags=0, sectors=[(256, 0, 0, 0)] * 32)
    rg = struct.unpack_from('<2I65H65H65HH', blob, photo_lut.YF4_HEADER_BYTES)
    if rg[0] != compiler.RGB65_MAGIC or not (rg[1] & compiler.RGB65_FLAG_VALID):
        raise ValueError('缺少有效的 RG01 块（不是 1 KiB direct 表）')
    rg01 = dict(flags=rg[1], rgb_r=list(rg[2:67]), rgb_g=list(rg[67:132]),
                rgb_b=list(rg[132:197]))
    return mipu, hs01, rg01, title


def direct_simulate_blob(blob, size=17):
    mipu, hs01, rg01, title = parse_direct_yf4(blob)
    grid = simulate_direct_grid(mipu, hs01, rg01, size=size)
    return dict(size=size, name=title, grid=_grid_rows(grid, size),
                model=DIRECT_MODEL_META)


def np3_direct_preview_grid(np3_bytes, size=17):
    """.NP3 -> 编译 direct 表后模拟网格（编译约数秒，与导出 direct 同一路径）。"""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'recipe.np3'
        src.write_bytes(np3_bytes)
        recipe, (mipu, hs01, rg01) = _np3_service.compile_np3(src)
    grid = simulate_direct_grid(mipu, hs01, rg01, size=size)
    return dict(size=size, name=recipe.get('name') or '',
                grid=_grid_rows(grid, size), model=DIRECT_MODEL_META)


def cube_direct_preview_grid(cube_bytes, size=17):
    """.cube -> 编译 direct 表（compiler.compile_grid65_to_rgb65_isp）后模拟网格。"""
    from zfc_extensions.host.cloud_np3 import compiler
    text = cube_bytes.decode('utf-8-sig')
    src_size, rows = photo_lut.parse_cube_text(text)
    grid65 = photo_lut.resample_to_65_u16(src_size, rows)
    mipu, hs01, rg01 = compiler.compile_grid65_to_rgb65_isp(grid65)
    grid = simulate_direct_grid(mipu, hs01, rg01, size=size)
    return dict(size=size, name='', grid=_grid_rows(grid, size),
                model=DIRECT_MODEL_META)


# ---------------------------------------------------- 内置 LUT 与云创配方
#
# 上游 wonder-lantern-z30（基线 a7c0521）builtin_luts.zip 共 34 款：
# 其中 12 款与 shisongsong/lut-studio v1.1.0 逐字节一致、按 MIT 分发
# （Copyright (c) 2026 shisongsong）；其余 22 款上游未给出明确授权声明。
# 上游 16 款云创 .NP3 配方（cloud_np3/presets）为 Nikon Imaging Cloud
# 配方，上游明示未取得单独授权、权利归 Nikon 及各创作者。
# 应用户要求完整引入（.cube 与上游逐字节一致，.NP3 原样复制）；
# 无明确授权部分仅供个人非商业使用，不声称已获授权，见
# THIRD_PARTY_NOTICES.md。12 款 MIT 全文随包附于 zip 内及
# tools/webui/LUT-Studio-MIT.txt。

BUILTIN_LUTS = (
    dict(id='fuji-nc', zh='富士 NC 经典负片', en='Fuji Classic Neg',
         title='Fuji Classic Neg', license='upstream-unlicensed'),
    dict(id='fuji-cc', zh='富士 CC 经典正片', en='Fuji Classic Chrome',
         title='Fuji Classic Chrome', license='upstream-unlicensed'),
    dict(id='fuji-nn', zh='富士 NN 怀旧负片', en='Fuji Nostalgic Neg',
         title='Fuji Nostalgic Neg', license='upstream-unlicensed'),
    dict(id='fuji-ra', zh='富士 REALA ACE', en='Fuji REALA ACE',
         title='Fuji REALA ACE', license='upstream-unlicensed'),
    dict(id='kodak-portra-400', zh='柯达 Portra 400', en='Kodak Portra 400',
         title='Kodak Portra 400', license='upstream-unlicensed'),
    dict(id='kodak-5207e', zh='柯达 5207 电影卷', en='Kodak 5207E Cinema',
         title='Kodak 5207E', license='upstream-unlicensed'),
    dict(id='kodak-5219t', zh='柯达 5219 / 800T 夜景', en='Kodak 5219T Night',
         title='Kodak 5219T', license='upstream-unlicensed'),
    dict(id='kodak-colorplus-200', zh='柯达 ColorPlus 200', en='Kodak ColorPlus 200',
         title='Kodak ColorPlus 200', license='upstream-unlicensed'),
    dict(id='kodak-gold-200', zh='柯达金 200', en='Kodak Gold 200',
         title='Kodak Gold 200', license='upstream-unlicensed'),
    dict(id='leica-mtone', zh='徕卡 M Tone', en='Leica M Tone',
         title='Leica M Tone', license='upstream-unlicensed'),
    dict(id='leica-qclassic', zh='徕卡 Q Classic', en='Leica Q Classic',
         title='Leica Q Classic', license='upstream-unlicensed'),
    dict(id='ricoh-gr3-p', zh='理光 GR3 正片', en='Ricoh GR3 Positive',
         title='Ricoh GR3 Positive', license='upstream-unlicensed'),
    dict(id='ricoh-gr3-n', zh='理光 GR3 负片', en='Ricoh GR3 Negative',
         title='Ricoh GR3 Negative', license='upstream-unlicensed'),
    dict(id='ricoh-gr3-hibw', zh='理光 GR3 高反差黑白', en='Ricoh GR3 Hi-BW',
         title='Ricoh GR3 Hi-BW', license='upstream-unlicensed'),
    dict(id='cold-white-portrait', zh='干净冷白皮人像', en='Cold White Portrait',
         title='Cold Portrait', license='upstream-unlicensed'),
    dict(id='sony-fl-film', zh='索尼 FL 胶片', en='Sony FL Film',
         title='Sony FL Film', license='upstream-unlicensed'),
    dict(id='fuji-pro400h', zh='富士 Pro 400H', en='Fujifilm Pro 400H',
         title='Fuji Pro 400H', license='MIT'),
    dict(id='fuji-velvia-50', zh='富士 Velvia 50 风光', en='Fujifilm Velvia 50',
         title='Fuji Velvia 50', license='MIT'),
    dict(id='fuji-acros-100', zh='富士 Acros 100 黑白', en='Fujifilm Acros 100',
         title='Fuji Acros 100', license='MIT'),
    dict(id='kodak-ektar-100', zh='柯达 Ektar 100', en='Kodak Ektar 100',
         title='Kodak Ektar 100', license='MIT'),
    dict(id='kodachrome-64', zh='柯达 Kodachrome 64', en='Kodachrome 64',
         title='Kodachrome 64', license='MIT'),
    dict(id='kodak-trix-400', zh='柯达 Tri-X 400 黑白', en='Kodak Tri-X 400',
         title='Kodak Tri-X 400', license='MIT'),
    dict(id='leica-ccd', zh='徕卡 CCD', en='Leica CCD',
         title='Leica CCD', license='MIT'),
    dict(id='leica-mono', zh='徕卡黑白', en='Leica Mono',
         title='Leica Mono', license='MIT'),
    dict(id='hasselblad-natural', zh='哈苏自然', en='Hasselblad Natural',
         title='Hasselblad Natural', license='MIT'),
    dict(id='hasselblad-portrait', zh='哈苏人像', en='Hasselblad Portrait',
         title='Hasselblad Portrait', license='MIT'),
    dict(id='cinema-teal', zh='电影青橙', en='Cinema Teal',
         title='Cinema Teal', license='MIT'),
    dict(id='airy-day', zh='日系空气', en='Airy Day',
         title='Airy Day', license='MIT'),
    dict(id='film-look', zh='电影质感', en='Film Look',
         title='Film Look', license='upstream-unlicensed'),
    dict(id='night-scenery', zh='夜景风光', en='Night Scenery',
         title='Night Scenery', license='upstream-unlicensed'),
    dict(id='natural-landscape', zh='风光自然', en='Natural Landscape',
         title='Natural Landscape', license='upstream-unlicensed'),
    dict(id='vintage-portrait', zh='复古人像', en='Vintage Portrait',
         title='Vintage Portrait', license='upstream-unlicensed'),
    dict(id='soft-matte', zh='柔和哑光', en='Soft Matte',
         title='Soft Matte', license='upstream-unlicensed'),
    dict(id='moonlight', zh='月光冷调', en='Moonlight',
         title='Moonlight', license='upstream-unlicensed'),
)
_BUILTIN_BY_ID = {p['id']: p for p in BUILTIN_LUTS}
BUILTIN_LICENSE_NOTE = (
    '34 款中 12 款来自 shisongsong/lut-studio v1.1.0，MIT 许可'
    '（Copyright (c) 2026 shisongsong，见 LUT-Studio-MIT.txt）；'
    '其余 22 款来自上游 wonder-lantern-z30，未见明确授权，'
    '仅供个人非商业使用，权利归原作者。')

BUILTIN_NP3 = (
    dict(id='filmic', zh='经典胶片', en='Filmic', title='Filmic',
         author='Fabio Oliveira', tags_zh='均衡 · 日常'),
    dict(id='vitality-film', zh='活力胶片', en='Vitality Film', title='Vitality Film',
         author='Peng Mango', tags_zh='明亮 · 户外'),
    dict(id='japanesque-film', zh='和风胶片', en='Japanesque Film', title='Japanesque Film',
         author='Taishi Arashida', tags_zh='雅致 · 旅行'),
    dict(id='negative-cyan', zh='青调负片', en='Negative Film Cyan 01a', title='Negative Cyan 01a',
         author='Nikon', tags_zh='低饱和 · 冷影'),
    dict(id='vibrant-2383', zh='鲜明 2383', en='Vibrant 2383', title='Vibrant 2383',
         author='Francois Lamoureux', tags_zh='电影印片 · 街拍'),
    dict(id='vintage-portrait', zh='复古港风', en='Vintage Portrait', title='Vintage Portrait',
         author='Kazu Fujisawa', tags_zh='青绿 · 人像'),
    dict(id='vintage-flash', zh='复古闪光', en='Vintage Flash', title='Vintage Flash',
         author='Kazu Fujisawa', tags_zh='褪色 · 派对'),
    dict(id='teal-orange', zh='青橙', en='Color Mode Teal&Orange 01b', title='Teal&Orange 01b',
         author='Nikon', tags_zh='强对比 · 夜景'),
    dict(id='movie-green-orange', zh='电影绿橙', en='Movie Green Orange', title='Movie Green Orange',
         author='Noise Woo', tags_zh='青空 · 街拍'),
    dict(id='cinematic-night-red', zh='电影夜红', en='Cinematic Night-Red', title='Cinematic Night-Red',
         author='Kazu Fujisawa', tags_zh='绿影 · 夜景'),
    dict(id='hidamari', zh='向阳日系', en='Hidamari Color', title='Hidamari Color',
         author='Haruka Koharu', tags_zh='柔亮 · 人像'),
    dict(id='air-green', zh='空气绿', en='Air Green', title='Air Green',
         author='Takumi Gunji', tags_zh='高调 · 清新'),
    dict(id='pale-tale', zh='淡彩物语', en='Pale Tale', title='Pale Tale',
         author='Yuri', tags_zh='淡彩 · 日系'),
    dict(id='cafe-cat', zh='咖啡馆的猫', en='Café Cat', title='Cafe Cat',
         author='yomowasa', tags_zh='暖调 · 室内'),
    dict(id='golden-brown', zh='金棕', en='Golden Brown', title='Golden Brown',
         author='Siinapse', tags_zh='怀旧 · 街景'),
    dict(id='faded-blue', zh='褪色蓝', en='Faded Blue Film', title='Faded Blue Film',
         author='Kimura Hinami', tags_zh='暗调 · 冷色'),
)
_BUILTIN_NP3_BY_ID = {p['id']: p for p in BUILTIN_NP3}
BUILTIN_NP3_DIR = Path(__file__).with_name('builtin_np3')
BUILTIN_NP3_LICENSE_NOTE = (
    '16 款云创配方来自上游 wonder-lantern-z30（Nikon Imaging Cloud '
    '配方，作者见各条目），未见明确授权，仅供个人非商业使用，'
    '权利归 Nikon 及各创作者。')


def builtin_lut_cube_bytes(preset_id):
    preset = _BUILTIN_BY_ID.get((preset_id or '').strip())
    if preset is None:
        raise ValueError(f'未知内置 LUT：{preset_id!r}')
    if not BUILTIN_ZIP.is_file():
        raise ValueError('内置 LUT 资源包缺失（tools/webui/builtin_luts.zip）')
    with zipfile.ZipFile(BUILTIN_ZIP) as zf:
        return zf.read(preset['id'] + '.cube')  # 白名单文件名，无穿越面


def convert_builtin_lut(preset_id, slot=1):
    preset = _BUILTIN_BY_ID.get((preset_id or '').strip())
    if preset is None:
        raise ValueError(f'未知内置 LUT：{preset_id!r}')
    return convert_cube_bytes(builtin_lut_cube_bytes(preset_id), slot=slot,
                              title=preset['title'])


def builtin_np3_bytes(preset_id):
    preset = _BUILTIN_NP3_BY_ID.get((preset_id or '').strip())
    if preset is None:
        raise ValueError(f'未知内置云创配方：{preset_id!r}')
    path = BUILTIN_NP3_DIR / (preset['id'] + '.np3')  # 白名单文件名
    if not path.is_file():
        raise ValueError(f'内置云创配方缺失（{path}）')
    return path.read_bytes()


# ---------------------------------------------------------------- SD 卡直写

class CardExistsError(Exception):
    """目标已存在且未确认覆盖；info 供前端确认框展示。"""

    def __init__(self, info):
        super().__init__(f"目标已存在：{info['rel']}（{info['bytes']} B）")
        self.info = info


# kind -> (相对路径模板, 槽位范围)；路径只由 kind+slot 生成，杜绝穿越。
_CARD_TARGETS = {
    'lut': ('ZFC/LUT/LUT{slot:02d}.YF4', (1, 16)),
    'np3': ('ZFC/NP3/B{slot:02d}.YF4', (1, 16)),
    'shutter': (None, (0, 4)),  # slot 0 -> SHUTTER.WAV；1..4 -> SHUTTER/n.WAV
    'resident': ('EG198581.BIN', (0, 0)),
    'patch': ('ZFC/WL.PATCH', (0, 0)),
}


def card_rel_path(kind, slot=0):
    if kind not in _CARD_TARGETS:
        raise ValueError(f'未知写入类型 {kind!r}，应为 {sorted(_CARD_TARGETS)}')
    template, (lo, hi) = _CARD_TARGETS[kind]
    slot = int(slot)
    if not lo <= slot <= hi:
        raise ValueError(f'{kind} 槽位须为 {lo}..{hi}，收到 {slot}')
    if kind == 'shutter':
        return 'SHUTTER.WAV' if slot == 0 else f'SHUTTER/{slot}.WAV'
    return template.format(slot=slot)


def validate_card_root(root_str):
    """校验用户选定/填写的卡根目录，返回 resolve 后的 Path。

    拒绝：空、不存在、非目录、文件系统根、用户主目录本身、仓库内或
    包含仓库的目录（防误写进源码树）。可写性在实际写入时由 OS 判定，
    这里先用 os.access 给出明确报错。
    """
    raw = (root_str or '').strip()
    if not raw:
        raise ValueError('未指定 SD 卡目录（可从检测列表选择或手动填写路径）')
    root = Path(raw).expanduser()
    if not root.exists():
        raise ValueError(f'SD 卡目录不存在：{raw}')
    if not root.is_dir():
        raise ValueError(f'SD 卡路径不是目录：{raw}')
    root = root.resolve()
    if root.parent == root:
        raise ValueError('拒绝写入文件系统根目录，请选择 SD 卡挂载目录')
    if root == Path.home().resolve():
        raise ValueError('拒绝直接写入用户主目录，请选择 SD 卡挂载目录或其子目录')
    if root == ROOT or ROOT in root.parents or root in ROOT.parents:
        raise ValueError('拒绝写入仓库目录，请选择 SD 卡挂载目录')
    if not os.access(root, os.W_OK):
        raise ValueError(f'SD 卡目录不可写：{root}')
    return root


def _validate_card_blob(kind, blob):
    """写前校验扩展名对应的内容与大小（文件名由白名单生成，这里验内容）。"""
    if kind in ('lut', 'np3'):
        if len(blob) not in (1024, photo_lut.YF4_FILE_BYTES):
            raise ValueError(
                f'.YF4 大小应为 1024 或 {photo_lut.YF4_FILE_BYTES} B，'
                f'收到 {len(blob)} B')
        magic, = struct.unpack_from('<I', blob, 0)
        if magic != photo_lut.YF4_MAGIC:
            raise ValueError('.YF4 magic 不符，拒绝写入')
    elif kind == 'shutter':
        if len(blob) > 1024 * 1024 or blob[:4] != b'RIFF' or blob[8:12] != b'WAVE':
            raise ValueError('快门声应为 ≤1 MiB 的 RIFF/WAVE 文件')
    elif kind in ('resident', 'patch'):
        if not 0 < len(blob) <= 64 * 1024 * 1024:
            raise ValueError(f'构建产物大小异常：{len(blob)} B')


def _safe_card_target(root, rel):
    """在 root 内定位 rel 目标，防符号链接穿越；创建父目录后复查。"""
    parts = rel.split('/')
    cur = root
    for part in parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            resolved = cur.resolve()
            if resolved != root and root not in resolved.parents:
                raise ValueError(f'拒绝写入：{rel} 的父目录是越界符号链接')
        elif cur.exists() and not cur.is_dir():
            raise ValueError(f'拒绝写入：{cur} 已存在且不是目录')
    parent = root.joinpath(*parts[:-1]) if len(parts) > 1 else root
    parent.mkdir(parents=True, exist_ok=True)
    parent_resolved = parent.resolve()
    if parent_resolved != root and root not in parent_resolved.parents:
        raise ValueError(f'拒绝写入：{rel} 解析后越出选定根目录')
    target = parent / parts[-1]
    if target.is_symlink():
        raise ValueError(f'拒绝写入：目标 {rel} 是符号链接')
    if target.exists() and not target.is_file():
        raise ValueError(f'拒绝写入：目标 {rel} 已存在且不是文件')
    return target


def _existing_info(root, rel, target):
    info = dict(rel=rel, path=str(target), bytes=target.stat().st_size,
                mtime=int(target.stat().st_mtime))
    if rel.endswith('.YF4'):
        try:
            with target.open('rb') as fh:
                head = fh.read(80)
            if len(head) >= 80:
                info['title'] = head[48:80].split(b'\0', 1)[0].decode(
                    'ascii', 'replace').strip()
        except OSError:
            pass
    return info


def write_card_bytes(root, kind, slot, blob, overwrite=False):
    """把 blob 原子写入卡上白名单路径；已存在且未确认时抛 CardExistsError。"""
    rel = card_rel_path(kind, slot)
    _validate_card_blob(kind, blob)
    target = _safe_card_target(root, rel)
    existed = target.is_file()
    if existed and not overwrite:
        raise CardExistsError(_existing_info(root, rel, target))
    free = shutil.disk_usage(root).free
    if free < len(blob):
        raise ValueError(f'SD 卡剩余空间不足：需 {len(blob)} B，仅剩 {free} B')
    tmp = target.parent / f'.wl-tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}'
    try:
        with tmp.open('wb') as fh:
            fh.write(blob)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    try:  # 目录项落盘（FAT/exFAT 上尽力而为）
        dir_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass
    return dict(rel=rel, path=str(target), bytes=len(blob),
                overwritten=existed)


def probe_card(root):
    """卡目录状态：容量 + 已有白名单文件清单（供覆盖确认与界面展示）。"""
    usage = shutil.disk_usage(root)
    existing = []
    checks = ([('lut', s) for s in range(1, 17)]
              + [('np3', s) for s in range(1, 17)]
              + [('shutter', s) for s in range(0, 5)]
              + [('resident', 0), ('patch', 0)])
    for kind, slot in checks:
        rel = card_rel_path(kind, slot)
        target = root / rel
        if target.is_file() and not target.is_symlink():
            existing.append(dict(kind=kind, slot=slot,
                                 **_existing_info(root, rel, target)))
    return dict(root=str(root), label=root.name or str(root), writable=True,
                total_bytes=usage.total, free_bytes=usage.free,
                has_zfc=(root / 'ZFC').is_dir(),
                has_dcim=(root / 'DCIM').is_dir(), existing=existing)


_MOUNT_PREFIXES = ('/media/', '/run/media/', '/mnt/', '/Volumes/')
_MOUNT_FSTYPES = {'vfat', 'exfat', 'msdos', 'ntfs', 'ntfs3', 'fuseblk',
                  'apfs', 'hfsplus'}


def _unescape_mount(path):
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), path)


def detect_card_roots(search_dirs=None, mounts_text=None):
    """检测可移动盘/挂载点候选（只列目录，不写任何东西）。

    Linux：/proc/mounts 中挂在 /media、/run/media、/mnt 下的
    vfat/exfat/ntfs 等挂载 + 扫描这些目录的一至两层子目录；
    macOS：/Volumes/*；Windows：可移动/固定盘符（ctypes，尽力而为）。
    search_dirs / mounts_text 供测试注入。
    """
    candidates = {}  # resolved str -> source

    def add(path, source):
        try:
            p = Path(path)
            if p.is_dir():
                candidates.setdefault(str(p.resolve()), source)
        except OSError:
            pass

    if mounts_text is None and sys.platform.startswith('linux'):
        try:
            mounts_text = Path('/proc/mounts').read_text(
                encoding='utf-8', errors='replace')
        except OSError:
            mounts_text = ''
    for line in (mounts_text or '').splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[2] in _MOUNT_FSTYPES:
            mountpoint = _unescape_mount(fields[1])
            if mountpoint.startswith(_MOUNT_PREFIXES):
                add(mountpoint, 'mount')

    injected = search_dirs is not None
    if search_dirs is None:
        if sys.platform == 'darwin':
            search_dirs = ['/Volumes']
        elif sys.platform.startswith('win'):
            search_dirs = []
        else:
            search_dirs = ['/media', '/run/media', '/mnt']
    for base in search_dirs:
        base = Path(base)
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            if child.is_dir():
                # /media/<user>/<label> 两层；/mnt/<label> 一层
                grandchildren = [g for g in sorted(child.iterdir())
                                 if g.is_dir()] if child.name not in (
                                     'lost+found',) else []
                if grandchildren and base.name in ('media',):
                    for g in grandchildren:
                        add(g, 'scan')
                else:
                    add(child, 'scan')

    if sys.platform.startswith('win') and not injected:
        try:
            import ctypes
            import string
            for letter in string.ascii_uppercase:
                drive = f'{letter}:\\'
                # 2=可移动，3=固定；只列可移动，避免误写系统盘
                if ctypes.windll.kernel32.GetDriveTypeW(drive) == 2:
                    add(drive, 'removable')
        except Exception:
            pass

    roots = []
    for path, source in sorted(candidates.items()):
        p = Path(path)
        if p.parent == p or p == Path.home().resolve():
            continue
        try:
            usage = shutil.disk_usage(p)
            roots.append(dict(
                path=path, label=p.name or path, source=source,
                writable=os.access(p, os.W_OK),
                total_bytes=usage.total, free_bytes=usage.free,
                has_zfc=(p / 'ZFC').is_dir(), has_dcim=(p / 'DCIM').is_dir()))
        except OSError:
            continue
    return roots


# ---------------------------------------------------------------- 机身侧打包

FEATURE_LABELS = {
    'liveview-dual': ('实时取景双页', '已被 custom-disp 替代，二选一'),
    'custom-disp': ('自定义 DISP', ''),
    'shutter-sound': ('自定义快门声音', ''),
    'm900': ('M 档 900 秒', ''),
    'mtp-fast': ('MTP 加速', ''),
    'video-rot': ('视频方向', ''),
    'bitrate-slowmo-uncap': ('视频码率与慢动作', ''),
    'aspect-profiles': ('扩展画幅', ''),
    'photo-zebra': ('照片斑马纹', ''),
    'imenu-page2': ('双页 i 菜单', ''),
    'wifi-5ghz': ('5 GHz Wi-Fi', ''),
    'skin-soften': ('磨皮', ''),
    'soft-focus': ('柔焦', ''),
    'photo-lut': ('照片 LUT', ''),
    'film-grain': ('胶片颗粒', ''),
    'date-stamp': ('日期水印', ''),
    'portrait-ui': ('竖屏界面', ''),
    'nef-menu': ('NEF 格式菜单', '与 nef-uncompressed/nef-compressed 互斥'),
    'gyro-evr': ('陀螺仪电子防抖', '与 imu-embedding 互斥'),
    '3d-tracking': ('3D 跟踪', ''),
    'af-frame-colour': ('对焦框颜色', ''),
    'af-tracker': ('AF-C 跟踪器', ''),
    'focus-lock': ('对焦范围锁', '与 battery-percent 冲突'),
    'level-type-a': ('Type A 水平仪', '需 focus-lock；与 custom-disp 冲突'),
    'iso-double-click': ('双击 Fn 切自动 ISO', ''),
    'focal-length': ('焦距显示', ''),
    'imu-embedding': ('IMU 数据嵌入', '与 gyro-evr 互斥；full+此项替换 gyro-evr'),
    'nef-uncompressed': ('NEF 无压缩', '与 nef-menu/nef-compressed 互斥'),
    'nef-compressed': ('NEF 压缩', '与 nef-menu/nef-uncompressed 互斥'),
    'battery-percent': ('电量百分比', '实验功能；与 focus-lock 冲突'),
}


def build_features():
    """preset 清单：以 build.py 的 FEATURE_ORDER/FULL_FEATURES 为准，不另抄一份。"""
    from zfc_extensions import build as build_mod
    full = set(build_mod.FULL_FEATURES)
    return [dict(id=name, zh=FEATURE_LABELS.get(name, (name, ''))[0],
                 note=FEATURE_LABELS.get(name, ('', ''))[1],
                 in_full=name in full)
            for name in build_mod.FEATURE_ORDER]


def firmware_candidates():
    cands = []
    for raw in (DEFAULT_FIRMWARE, os.environ.get('WL_FIRMWARE', ''),
                str(ROOT.parent / 'firmware' / 'Z_fc_0181.bin'),
                str(ROOT / 'firmware' / 'Z_fc_0181.bin')):
        if raw and raw not in cands:
            cands.append(raw)
    return [dict(path=p, exists=Path(p).is_file()) for p in cands]


def build_base_dir():
    raw = os.environ.get('WL_WEBUI_BUILD_DIR', '').strip()
    base = Path(raw).expanduser() if raw else (
        Path(tempfile.gettempdir()) / 'wonder-lantern-webui-builds')
    return base


_JOBS = {}
_JOBS_LOCK = threading.Lock()
BUILD_RUNNER = None  # 测试可注入 fake runner(cmd, emit) -> returncode


class BuildBusyError(Exception):
    pass


def _job_public(job):
    return {k: job[k] for k in (
        'id', 'status', 'presets', 'presets_arg', 'enabled_features',
        'firmware', 'menu_tab', 'no_banner', 'universal', 'output_dir',
        'started_at', 'finished_at', 'elapsed_s', 'returncode', 'error',
        'log', 'artifacts', 'report')}


def _collect_artifacts(outdir):
    artifacts = []
    for path in sorted(outdir.rglob('*')):
        if path.is_file():
            data_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            artifacts.append(dict(
                name=path.relative_to(outdir).as_posix(),
                bytes=path.stat().st_size, sha256=data_hash))
    report = None
    patch_json = outdir / 'ZFC' / 'WL.PATCH.json'
    if patch_json.is_file():
        try:
            raw = json.loads(patch_json.read_text(encoding='utf-8'))
            report = {k: raw.get(k) for k in (
                'enabled_features', 'patch_bytes', 'patch_sha256',
                'restore_check')}
        except (OSError, ValueError):
            report = None
    return artifacts, report


def _run_job(job, cmd):
    def emit(line):
        with _JOBS_LOCK:
            job['log'].append(line.rstrip('\n'))
            del job['log'][:-500]
    try:
        if BUILD_RUNNER is not None:
            returncode = BUILD_RUNNER(cmd, emit)
        else:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace', cwd=str(ROOT))
            for line in proc.stdout:
                emit(line)
            returncode = proc.wait()
        artifacts, report = _collect_artifacts(Path(job['output_dir']))
        with _JOBS_LOCK:
            job['artifacts'] = artifacts
            job['report'] = report
            job['returncode'] = returncode
            job['status'] = 'done' if returncode == 0 else 'error'
            if returncode != 0:
                job['error'] = (f'patch.py 退出码 {returncode}，'
                                '见日志末尾（固件校验/预设冲突等）')
    except Exception as exc:  # 子进程起不来等
        with _JOBS_LOCK:
            job['status'] = 'error'
            job['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        with _JOBS_LOCK:
            job['finished_at'] = time.time()
            job['elapsed_s'] = round(job['finished_at'] - job['started_at'], 1)


def start_build(payload):
    """校验并异步启动 patch.py 构建；返回 job 公开视图。"""
    from zfc_extensions import build as build_mod
    firmware = (payload.get('firmware') or '').strip()
    if not firmware:
        for cand in firmware_candidates():
            if cand['exists']:
                firmware = cand['path']
                break
    if not firmware or not Path(firmware).expanduser().is_file():
        raise ValueError(
            f'固件不存在：{firmware or "(未填写)"}。请填写官方 '
            'Z_fc_0181.bin 的路径（仓库不附固件，见 docs/building.md）')
    firmware = str(Path(firmware).expanduser().resolve())
    presets = payload.get('presets') or []
    if isinstance(presets, str):
        presets = [presets]
    presets = [str(p).strip() for p in presets if str(p).strip()]
    if not presets:
        raise ValueError('至少勾选一项功能（或选 full 24 项）')
    # 构建链支持逐项 preset；恰为 full 集合时映射为 full，与文档命令一致。
    if set(presets) == set(build_mod.FULL_FEATURES):
        presets_arg = ['full']
    else:
        presets_arg = presets
    _, enabled = build_mod.resolve_presets(presets_arg)  # 冲突/未知在此报错
    menu_tab = bool(payload.get('menu_tab', True))
    no_banner = bool(payload.get('no_banner', False))
    universal = bool(payload.get('universal', False))

    with _JOBS_LOCK:
        if any(j['status'] == 'running' for j in _JOBS.values()):
            raise BuildBusyError('已有构建正在运行，请等它完成后再启动')
        job_id = uuid.uuid4().hex[:12]
        outdir = build_base_dir() / job_id
        outdir.mkdir(parents=True, exist_ok=False)
        job = dict(
            id=job_id, status='running', presets=presets,
            presets_arg=presets_arg, enabled_features=enabled,
            firmware=firmware, menu_tab=menu_tab, no_banner=no_banner,
            universal=universal, output_dir=str(outdir),
            started_at=time.time(), finished_at=None, elapsed_s=None,
            returncode=None, error='', log=[], artifacts=[], report=None)
        _JOBS[job_id] = job
    cmd = [sys.executable, str(ROOT / 'patch.py'),
           '--source', firmware, '--output', str(outdir), '--card']
    if menu_tab:
        cmd.append('--menu-tab')
    if no_banner:
        cmd.append('--no-banner')
    if universal:
        cmd.append('--universal')
    cmd += presets_arg
    job['log'].append('$ ' + ' '.join(cmd))
    threading.Thread(target=_run_job, args=(job, cmd), daemon=True).start()
    return _job_public(job)


def get_job(job_id):
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        return _job_public(job) if job else None


def cleanup_job(job_id):
    """删除任务产物目录；只允许删构建基目录下的本任务子目录。"""
    if not re.fullmatch(r'[0-9a-f]{12}', job_id or ''):
        raise ValueError('任务 id 不合法')
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job and job['status'] == 'running':
            raise BuildBusyError('构建运行中，不能清理')
        outdir = Path(job['output_dir']) if job else build_base_dir() / job_id
    base = build_base_dir().resolve()
    resolved = outdir.resolve()
    if resolved.parent != base:
        raise ValueError('拒绝清理构建基目录之外的路径')
    if resolved.exists():
        shutil.rmtree(resolved)
    with _JOBS_LOCK:
        _JOBS.pop(job_id, None)
    return dict(id=job_id, cleaned=str(resolved))


def job_artifact_path(job_id, name):
    """产物下载路径：name 必须命中任务产物清单且解析后仍在任务目录内。"""
    job = get_job(job_id)
    if job is None:
        raise ValueError('任务不存在（可能已清理）')
    names = {a['name'] for a in job['artifacts']}
    if name not in names:
        raise ValueError(f'产物不存在：{name}')
    outdir = Path(job['output_dir']).resolve()
    path = (outdir / name).resolve()
    if outdir not in path.parents or not path.is_file():
        raise ValueError('产物路径不合法')
    return path


# ---------------------------------------------------------------- HTTP 层

class Handler(BaseHTTPRequestHandler):
    server_version = 'WonderLanternWebUI/0.2'

    def log_message(self, fmt, *args):  # 安静一点，只打一行
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))

    def _send(self, code, body, content_type, filename=None):
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        if filename:
            self.send_header('Content-Disposition',
                             f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode('utf-8'),
                   'application/json; charset=utf-8')

    def _read_body(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length > MAX_BODY:
            raise OverflowError('文件过大')
        return self.rfile.read(length) if length else b''

    def _read_json(self):
        body = self._read_body()
        return json.loads(body.decode('utf-8')) if body else {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        try:
            if path in ('/', '/index.html'):
                self._send(200, INDEX_HTML.read_bytes(),
                           'text/html; charset=utf-8')
            elif path.startswith('/vendor/') and \
                    path[len('/vendor/'):] in VENDOR_FILES:
                name = path[len('/vendor/'):]
                self._send(200, (VENDOR_DIR / name).read_bytes(),
                           VENDOR_FILES[name])
            elif path == '/api/health':
                self._json(200, dict(
                    ok=True, service='wonder-lantern-webui',
                    features=dict(card_write=True, direct_sim=True,
                                  build=True,
                                  builtin_luts=len(BUILTIN_LUTS),
                                  builtin_np3=len(BUILTIN_NP3))))
            elif path == '/api/card/roots':
                self._json(200, dict(ok=True, roots=detect_card_roots()))
            elif path == '/api/builtin-luts':
                self._json(200, dict(ok=True, presets=list(BUILTIN_LUTS),
                                     license_note=BUILTIN_LICENSE_NOTE))
            elif path == '/api/builtin-luts/cube':
                blob = builtin_lut_cube_bytes(query.get('id', [''])[0])
                self._send(200, blob, 'text/plain; charset=utf-8')
            elif path == '/api/builtin-np3':
                self._json(200, dict(ok=True, presets=list(BUILTIN_NP3),
                                     license_note=BUILTIN_NP3_LICENSE_NOTE))
            elif path == '/api/builtin-np3/file':
                blob = builtin_np3_bytes(query.get('id', [''])[0])
                self._send(200, blob, 'application/octet-stream')
            elif path == '/api/build/features':
                self._json(200, dict(ok=True, features=build_features()))
            elif path == '/api/build/defaults':
                self._json(200, dict(
                    ok=True, firmware_candidates=firmware_candidates(),
                    build_base=str(build_base_dir())))
            elif path.startswith('/api/build/job/'):
                rest = path[len('/api/build/job/'):]
                if rest.endswith('/artifact'):
                    job_id = rest[:-len('/artifact')]
                    artifact = job_artifact_path(
                        job_id, query.get('name', [''])[0])
                    self._send(200, artifact.read_bytes(),
                               'application/octet-stream', artifact.name)
                else:
                    job = get_job(rest)
                    if job is None:
                        self._json(404, dict(ok=False, error='任务不存在'))
                    else:
                        self._json(200, dict(ok=True, job=job))
            else:
                self._json(404, dict(ok=False, error='not found'))
        except Exception as exc:
            self._json(400, dict(ok=False,
                                 error=f'{type(exc).__name__}: {exc}'))

    def do_DELETE(self):
        path = urlparse(self.path).path
        try:
            if path.startswith('/api/build/job/'):
                result = cleanup_job(path[len('/api/build/job/'):])
                self._json(200, dict(ok=True, **result))
            else:
                self._json(404, dict(ok=False, error='not found'))
        except BuildBusyError as exc:
            self._json(409, dict(ok=False, error=str(exc)))
        except Exception as exc:
            self._json(400, dict(ok=False,
                                 error=f'{type(exc).__name__}: {exc}'))

    def _card_write(self, query, body):
        kind = query.get('kind', [''])[0]
        root = validate_card_root(query.get('root', [''])[0])
        overwrite = query.get('overwrite', ['0'])[0] in ('1', 'true', 'yes')
        slot = int(query.get('slot', ['1'])[0])
        if kind == 'cube':
            _, blob = convert_cube_bytes(
                body, slot=_slot(query), title=query.get('title', [''])[0])
            result = write_card_bytes(root, 'lut', slot, blob, overwrite)
        elif kind == 'builtin-lut':
            _, blob = convert_builtin_lut(query.get('id', [''])[0],
                                          slot=_slot(query))
            result = write_card_bytes(root, 'lut', slot, blob, overwrite)
        elif kind == 'np3':
            dest = query.get('dest', ['lut'])[0]
            if dest not in ('lut', 'np3'):
                raise ValueError(f'dest 应为 lut 或 np3，收到 {dest!r}')
            _, blob = convert_np3_bytes(
                body, fmt=query.get('format', ['full'])[0], slot=_slot(query),
                title=query.get('title', [''])[0])
            result = write_card_bytes(root, dest, slot, blob, overwrite)
        elif kind == 'shutter':
            if not 0 <= slot <= 4:
                raise ValueError('快门声槽位须为 0..4')
            _, blob = shutter_wav_bytes(body, slot=slot)
            result = write_card_bytes(root, 'shutter', slot, blob, overwrite)
        else:
            raise ValueError(
                f'kind 应为 cube/builtin-lut/np3/shutter，收到 {kind!r}')
        return result

    def _card_write_build(self, payload):
        root = validate_card_root(payload.get('root', ''))
        overwrite = bool(payload.get('overwrite'))
        job = get_job(payload.get('job_id', ''))
        if job is None:
            raise ValueError('构建任务不存在（可能已清理）')
        if job['status'] != 'done':
            raise ValueError(f"构建尚未成功完成（状态 {job['status']}）")
        # 先整体预检：任一目标已存在且未确认时一个都不写，避免半套更新。
        targets = []
        for kind, name in (('resident', 'EG198581.BIN'),
                           ('patch', 'ZFC/WL.PATCH')):
            blob = job_artifact_path(job['id'], name).read_bytes()
            rel = card_rel_path(kind, 0)
            targets.append((kind, blob, rel, root / rel))
        if not overwrite:
            conflicts = [_existing_info(root, rel, target)
                         for _, _, rel, target in targets if target.is_file()]
            if conflicts:
                raise _MultiCardExists(conflicts, [])
        written = [write_card_bytes(root, kind, 0, blob, overwrite)
                   for kind, blob, _, _ in targets]
        return dict(written=written)

    def do_POST(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            body = self._read_body()
        except OverflowError:
            return self._json(413, dict(ok=False, error='文件过大'))
        try:
            if parsed.path == '/api/convert/cube':
                name, blob = convert_cube_bytes(
                    body, slot=_slot(query),
                    title=query.get('title', [''])[0])
                self._send(200, blob, 'application/octet-stream', name)
            elif parsed.path == '/api/convert/np3':
                name, blob = convert_np3_bytes(
                    body, fmt=query.get('format', ['full'])[0],
                    slot=_slot(query), title=query.get('title', [''])[0])
                self._send(200, blob, 'application/octet-stream', name)
            elif parsed.path == '/api/np3/preview-grid':
                self._json(200, dict(ok=True, **np3_preview_grid(body)))
            elif parsed.path == '/api/np3/direct-preview-grid':
                self._json(200, dict(ok=True, **np3_direct_preview_grid(body)))
            elif parsed.path == '/api/cube/direct-preview-grid':
                self._json(200, dict(ok=True,
                                     **cube_direct_preview_grid(body)))
            elif parsed.path == '/api/direct/simulate-grid':
                self._json(200, dict(ok=True, **direct_simulate_blob(body)))
            elif parsed.path == '/api/shutter/wav':
                slot = int(query.get('slot', ['0'])[0])
                if not 0 <= slot <= 4:
                    raise ValueError('快门声槽位须为 0..4')
                name, blob = shutter_wav_bytes(body, slot=slot)
                self._send(200, blob, 'audio/wav', name)
            elif parsed.path == '/api/builtin-luts/convert':
                name, blob = convert_builtin_lut(
                    query.get('id', [''])[0], slot=_slot(query))
                self._send(200, blob, 'application/octet-stream', name)
            elif parsed.path == '/api/card/probe':
                payload = json.loads(body.decode('utf-8')) if body else {}
                root = validate_card_root(payload.get('root', ''))
                self._json(200, dict(ok=True, **probe_card(root)))
            elif parsed.path == '/api/card/write':
                self._json(200, dict(ok=True, **self._card_write(query, body)))
            elif parsed.path == '/api/card/write-build':
                payload = json.loads(body.decode('utf-8')) if body else {}
                if query.get('overwrite', ['0'])[0] in ('1', 'true', 'yes'):
                    payload['overwrite'] = True
                self._json(200, dict(ok=True,
                                     **self._card_write_build(payload)))
            elif parsed.path == '/api/build/start':
                payload = json.loads(body.decode('utf-8')) if body else {}
                self._json(200, dict(ok=True, job=start_build(payload)))
            elif parsed.path.startswith('/api/build/job/') and \
                    parsed.path.endswith('/cleanup'):
                job_id = parsed.path[len('/api/build/job/'):-len('/cleanup')]
                self._json(200, dict(ok=True, **cleanup_job(job_id)))
            else:
                self._json(404, dict(ok=False, error='not found'))
        except _MultiCardExists as exc:
            self._json(409, dict(ok=False, needs_confirm=True,
                                 existing=exc.conflicts,
                                 written=exc.written,
                                 error='目标已存在，确认后覆盖'))
        except CardExistsError as exc:
            self._json(409, dict(ok=False, needs_confirm=True,
                                 existing=exc.info,
                                 error=str(exc)))
        except BuildBusyError as exc:
            self._json(409, dict(ok=False, error=str(exc)))
        except Exception as exc:  # 转换/校验错误如实返回前端显示
            self._json(400, dict(ok=False,
                                 error=f'{type(exc).__name__}: {exc}'))


class _MultiCardExists(Exception):
    def __init__(self, conflicts, written):
        super().__init__('多个目标已存在')
        self.conflicts = conflicts
        self.written = written


def main(argv=None):
    global DEFAULT_FIRMWARE
    parser = argparse.ArgumentParser(
        description='Wonder Lantern Z fc 本地网页界面（LUT / 云创色彩 / '
                    '快门声音 / 功能选择与打包 / SD 卡直写）')
    parser.add_argument('--host', default='127.0.0.1',
                        help='绑定地址（默认 127.0.0.1，仅本机）')
    parser.add_argument('--port', type=int, default=8765, help='端口（默认 8765）')
    parser.add_argument('--no-browser', action='store_true',
                        help='启动后不自动打开浏览器')
    parser.add_argument('--firmware', default='',
                        help='官方 Z_fc_0181.bin 路径（打包页默认固件）')
    args = parser.parse_args(argv)
    DEFAULT_FIRMWARE = args.firmware
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f'http://{args.host}:{args.port}/'
    print(f'Wonder Lantern 网页界面：{url}（Ctrl+C 退出）')
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
