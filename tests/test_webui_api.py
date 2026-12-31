"""本地网页界面后端接口测试（tools/webui/server.py，不依赖浏览器）。

真实 .NP3 转换仅在 WL_TEST_NP3 指向 Flexible Color 配方时运行，
与 test_cloud_color_host.py 一致；其余为合成数据。
"""
import io
import json
import os
import struct
import sys
import threading
import urllib.error
import urllib.request
import wave
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools' / 'webui'))

import server as webui  # noqa: E402
from zfc_extensions.host import photo_lut  # noqa: E402


def _identity_cube(size=4):
    lines = [f'LUT_3D_SIZE {size}']
    for b in range(size):
        for g in range(size):
            for r in range(size):
                lines.append(f'{r/(size-1):.6f} {g/(size-1):.6f} {b/(size-1):.6f}')
    return ('\n'.join(lines) + '\n').encode()


def _wav_bytes(rate=44100, channels=2, seconds=0.2):
    import math
    frames = int(rate * seconds)
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        data = bytearray()
        for i in range(frames):
            v = int(20000 * math.sin(2 * math.pi * 440 * i / rate))
            data += struct.pack('<h', v) * channels
        wf.writeframes(bytes(data))
    return buf.getvalue()


@pytest.fixture(scope='module')
def base_url():
    srv = ThreadingHTTPServer(('127.0.0.1', 0), webui.Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()


def _post(url, body):
    req = urllib.request.Request(url, data=body, method='POST')
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()


def test_health_and_index(base_url):
    with urllib.request.urlopen(base_url + '/api/health') as resp:
        assert json.loads(resp.read())['ok'] is True
    with urllib.request.urlopen(base_url + '/') as resp:
        html = resp.read().decode('utf-8')
    for marker in ('照片 LUT', '云创色彩', '快门声音', '功能选择',
                   'SD 卡直写', '1 KiB 硬件模拟', '内置 LUT', '开始构建'):
        assert marker in html


def test_convert_cube_identity(base_url):
    status, headers, blob = _post(
        base_url + '/api/convert/cube?slot=3&title=Identity',
        _identity_cube())
    assert status == 200
    assert 'LUT03.YF4' in headers['Content-Disposition']
    assert len(blob) == photo_lut.YF4_FILE_BYTES
    magic, = struct.unpack_from('<I', blob, 0)
    assert magic == photo_lut.YF4_MAGIC
    assert blob[48:56] == b'Identity'


def test_convert_cube_rejects_garbage(base_url):
    status, _, blob = _post(base_url + '/api/convert/cube?slot=1', b'junk')
    assert status == 400
    assert json.loads(blob)['ok'] is False


def test_convert_np3_rejects_bad_format_and_garbage(base_url):
    status, _, _ = _post(base_url + '/api/convert/np3?format=nu20', b'x')
    assert status == 400
    status, _, blob = _post(base_url + '/api/convert/np3?format=direct',
                            b'not an np3 file at all')
    assert status == 400
    assert json.loads(blob)['ok'] is False


def test_shutter_wav_normalizes(base_url):
    status, headers, blob = _post(base_url + '/api/shutter/wav?slot=2',
                                  _wav_bytes())
    assert status == 200
    assert '2.WAV' in headers['Content-Disposition']
    with wave.open(io.BytesIO(blob), 'rb') as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 8000
        assert wf.getnframes() == pytest.approx(1600, abs=2)


def test_shutter_wav_truncates_to_body_limit():
    name, blob = webui.shutter_wav_bytes(_wav_bytes(seconds=3.0), slot=0)
    assert name == 'SHUTTER.WAV'
    with wave.open(io.BytesIO(blob), 'rb') as wf:
        assert wf.getnframes() <= int(1.08 * 8000)


@pytest.mark.skipif(not os.environ.get('WL_TEST_NP3'),
                    reason='set WL_TEST_NP3 to a Flexible Color .NP3 for end-to-end')
def test_np3_preview_and_direct_convert(base_url):
    np3 = Path(os.environ['WL_TEST_NP3']).read_bytes()
    status, _, blob = _post(base_url + '/api/np3/preview-grid', np3)
    assert status == 200
    payload = json.loads(blob)
    assert payload['size'] == 17
    assert len(payload['grid']) == 17 ** 3
    status, headers, blob = _post(
        base_url + '/api/convert/np3?format=direct&slot=1', np3)
    assert status == 200
    assert len(blob) == 1024
    assert 'LUT01.YF4' in headers['Content-Disposition']


# ------------------------------------------------------------ SD 卡直写

def _post_json(url, payload):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method='POST',
        headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def _get_json(url):
    try:
        with urllib.request.urlopen(url) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_card_roots_detection_injected(tmp_path):
    card = tmp_path / 'media' / 'user' / 'NIKON'
    (card / 'DCIM').mkdir(parents=True)
    usb = tmp_path / 'mnt' / 'usb'
    usb.mkdir(parents=True)
    mounts = (f'/dev/sdb1 {card} vfat rw 0 0\n'
              '/dev/sda1 / ext4 rw 0 0\n'
              '/dev/sdc1 /media/user/OTHER ext4 rw 0 0\n')
    roots = webui.detect_card_roots(
        search_dirs=[str(tmp_path / 'media'), str(tmp_path / 'mnt')],
        mounts_text=mounts)
    paths = {r['path'] for r in roots}
    assert str(card.resolve()) in paths
    assert str(usb.resolve()) in paths
    nikon = next(r for r in roots if r['path'] == str(card.resolve()))
    assert nikon['has_dcim'] is True and nikon['free_bytes'] > 0


def test_card_write_shutter_overwrite_confirm(base_url, tmp_path):
    from urllib.parse import quote
    root = quote(str(tmp_path))
    url = f'{base_url}/api/card/write?kind=shutter&slot=2&root={root}'
    status, _, blob = _post(url, _wav_bytes())
    assert status == 200
    result = json.loads(blob)
    assert result['rel'] == 'SHUTTER/2.WAV' and result['overwritten'] is False
    written = tmp_path / 'SHUTTER' / '2.WAV'
    assert written.is_file()
    with wave.open(str(written), 'rb') as wf:
        assert wf.getframerate() == 8000 and wf.getnchannels() == 1
    # 已存在且未确认 -> 409 needs_confirm，文件不被改动
    before = written.read_bytes()
    status, _, blob = _post(url, _wav_bytes(seconds=0.1))
    assert status == 409
    payload = json.loads(blob)
    assert payload['needs_confirm'] is True
    assert payload['existing']['rel'] == 'SHUTTER/2.WAV'
    assert written.read_bytes() == before
    # 确认覆盖
    status, _, blob = _post(url + '&overwrite=1', _wav_bytes(seconds=0.1))
    assert status == 200
    assert json.loads(blob)['overwritten'] is True
    assert written.read_bytes() != before
    # probe 能看到已有文件
    status, payload = _post_json(base_url + '/api/card/probe',
                                 {'root': str(tmp_path)})
    assert status == 200
    assert [e['rel'] for e in payload['existing']] == ['SHUTTER/2.WAV']


def test_card_write_paths_and_validation(tmp_path):
    root = webui.validate_card_root(str(tmp_path))
    assert webui.card_rel_path('lut', 1) == 'ZFC/LUT/LUT01.YF4'
    assert webui.card_rel_path('np3', 16) == 'ZFC/NP3/B16.YF4'
    assert webui.card_rel_path('shutter', 0) == 'SHUTTER.WAV'
    assert webui.card_rel_path('patch') == 'ZFC/WL.PATCH'
    with pytest.raises(ValueError):
        webui.card_rel_path('lut', 17)
    with pytest.raises(ValueError):
        webui.card_rel_path('../../etc', 1)
    # 1 KiB direct 表可写 LUT 与 NP3 两个位置
    blob = _identity_direct_blob()
    out = webui.write_card_bytes(root, 'lut', 1, blob)
    assert (tmp_path / 'ZFC' / 'LUT' / 'LUT01.YF4').read_bytes() == blob
    assert out['rel'] == 'ZFC/LUT/LUT01.YF4'
    webui.write_card_bytes(root, 'np3', 2, blob)
    assert (tmp_path / 'ZFC' / 'NP3' / 'B02.YF4').is_file()
    # 内容/大小校验：坏 magic、坏大小、非 WAV 都拒绝且不落文件
    with pytest.raises(ValueError):
        webui.write_card_bytes(root, 'lut', 3, b'\0' * 1024)
    with pytest.raises(ValueError):
        webui.write_card_bytes(root, 'lut', 3, blob[:512])
    with pytest.raises(ValueError):
        webui.write_card_bytes(root, 'shutter', 1, b'not wav')
    assert not (tmp_path / 'ZFC' / 'LUT' / 'LUT03.YF4').exists()


def test_card_write_rejects_traversal_and_bad_roots(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    card = tmp_path / 'card'
    card.mkdir()
    (card / 'SHUTTER').symlink_to(outside, target_is_directory=True)
    root = webui.validate_card_root(str(card))
    _, wav = webui.shutter_wav_bytes(_wav_bytes(), slot=1)
    with pytest.raises(ValueError):
        webui.write_card_bytes(root, 'shutter', 1, wav)
    assert list(outside.iterdir()) == []  # 越界目标未被写入
    # 目标文件本身是符号链接也拒绝
    (card / 'SHUTTER.WAV').symlink_to(outside / 'evil.wav')
    with pytest.raises(ValueError):
        webui.write_card_bytes(root, 'shutter', 0, wav)
    assert not (outside / 'evil.wav').exists()
    for bad in ('', '/', str(Path.home()), str(ROOT), str(ROOT / 'tools'),
                str(tmp_path / 'nope')):
        with pytest.raises(ValueError):
            webui.validate_card_root(bad)


# ------------------------------------------------- 1 KiB direct 硬件模拟预览

def _identity_direct_blob():
    from zfc_extensions.host.cloud_np3 import compiler
    mipu = dict(flags=compiler.MIPU_FLAG_VALID | compiler.MIPU_FLAG_DIRECT_ISP
                | compiler.MIPU_FLAG_RGB65,
                cmat=[1024, 0, 0, 0, 1024, 0, 0, 0, 1024],
                tone_r=[i * 256 for i in range(17)],
                tone_g=[i * 256 for i in range(17)],
                tone_b=[i * 256 for i in range(17)], y2c=[1024] * 5)
    hs01 = dict(flags=0, sectors=[(256, 0, 0, 0)] * 32)
    curve = [round(i * 4095 / 64) for i in range(65)]
    rg01 = dict(flags=1, rgb_r=curve, rgb_g=curve, rgb_b=curve)
    header = bytearray(1024)
    struct.pack_into('<4I', header, 0, photo_lut.YF4_MAGIC, 1, 512, 0)
    header[48:56] = b'Identity'
    header[0x60:0x60 + 144] = compiler.pack_mipu_block(mipu)
    header[512:512 + 400] = compiler.pack_rg01_block(rg01)
    return bytes(header)


def test_direct_simulate_identity_blob(base_url):
    status, _, blob = _post(base_url + '/api/direct/simulate-grid',
                            _identity_direct_blob())
    assert status == 200
    payload = json.loads(blob)
    assert payload['size'] == 17 and len(payload['grid']) == 17 ** 3
    assert payload['name'] == 'Identity'
    assert 'b16_forward_rgb65_hsl' in payload['model']['model']
    grid = payload['grid']
    # 恒等 direct 表模拟应近似恒等（模型自洽，实测最大误差约 0.05%）
    for idx, expect in ((0, [0, 0, 0]), (17 ** 3 - 1, [1, 1, 1])):
        assert grid[idx] == pytest.approx(expect, abs=0.01)
    center = grid[(8 * 17 + 8) * 17 + 8]
    assert center == pytest.approx([0.5, 0.5, 0.5], abs=0.01)
    status, _, _ = _post(base_url + '/api/direct/simulate-grid', b'junk')
    assert status == 400


def test_cube_direct_preview_identity(base_url):
    status, _, blob = _post(base_url + '/api/cube/direct-preview-grid',
                            _identity_cube(size=4))
    assert status == 200
    payload = json.loads(blob)
    assert len(payload['grid']) == 17 ** 3
    center = payload['grid'][(8 * 17 + 8) * 17 + 8]
    assert center == pytest.approx([0.5, 0.5, 0.5], abs=0.03)


@pytest.mark.skipif(not os.environ.get('WL_TEST_NP3'),
                    reason='set WL_TEST_NP3 to a Flexible Color .NP3 for end-to-end')
def test_np3_direct_preview_grid(base_url):
    np3 = Path(os.environ['WL_TEST_NP3']).read_bytes()
    status, _, blob = _post(base_url + '/api/np3/direct-preview-grid', np3)
    assert status == 200
    payload = json.loads(blob)
    assert len(payload['grid']) == 17 ** 3 and payload['name']


# ------------------------------------------------------------ 内置 LUT

def test_builtin_luts_list_and_cube(base_url):
    status, payload = _get_json(base_url + '/api/builtin-luts')
    assert status == 200
    assert len(payload['presets']) == 34
    assert sum(p['license'] == 'MIT' for p in payload['presets']) == 12
    assert 'MIT' in payload['license_note'] and '未见明确授权' in payload['license_note']
    with urllib.request.urlopen(
            base_url + '/api/builtin-luts/cube?id=fuji-pro400h') as resp:
        text = resp.read().decode('utf-8-sig')
    assert 'LUT_3D_SIZE 33' in text
    status, _ = _get_json(base_url + '/api/builtin-luts/cube?id=../server')
    assert status == 400


def test_builtin_lut_convert(base_url):
    status, headers, blob = _post(
        base_url + '/api/builtin-luts/convert?id=leica-mono&slot=5', b'')
    assert status == 200
    assert 'LUT05.YF4' in headers['Content-Disposition']
    assert len(blob) == photo_lut.YF4_FILE_BYTES
    assert blob[48:58] == b'Leica Mono'


def test_builtin_np3_list_and_file(base_url):
    status, payload = _get_json(base_url + '/api/builtin-np3')
    assert status == 200
    assert len(payload['presets']) == 16
    assert all(p['author'] for p in payload['presets'])
    assert '未见明确授权' in payload['license_note']
    with urllib.request.urlopen(
            base_url + '/api/builtin-np3/file?id=filmic') as resp:
        blob = resp.read()
    assert len(blob) == 978
    # 内置配方可走既有预览管线
    status, _, body = _post(base_url + '/api/np3/preview-grid', blob)
    assert status == 200
    assert len(json.loads(body)['grid']) == 17 ** 3
    status, _ = _get_json(base_url + '/api/builtin-np3/file?id=../server')
    assert status == 400


# ------------------------------------------------------------ 机身侧打包

def test_build_features_and_validation(base_url, tmp_path):
    status, payload = _get_json(base_url + '/api/build/features')
    assert status == 200
    features = payload['features']
    assert len(features) == 30
    assert sum(f['in_full'] for f in features) == 24
    # 缺固件明确报错
    status, payload = _post_json(base_url + '/api/build/start', {
        'firmware': str(tmp_path / 'nope.bin'), 'presets': ['full']})
    assert status == 400 and '固件不存在' in payload['error']
    # 预设冲突如实报错（不假装逐项可任意组合）
    fw = tmp_path / 'Z_fc_0181.bin'
    fw.write_bytes(b'dummy')
    status, payload = _post_json(base_url + '/api/build/start', {
        'firmware': str(fw), 'presets': ['custom-disp', 'liveview-dual']})
    assert status == 400 and 'custom-disp' in payload['error']
    status, payload = _post_json(base_url + '/api/build/start', {
        'firmware': str(fw), 'presets': ['no-such-feature']})
    assert status == 400


def _fake_runner(cmd, emit):
    out = Path(cmd[cmd.index('--output') + 1])
    (out / 'ZFC').mkdir(parents=True, exist_ok=True)
    (out / 'EG198581.BIN').write_bytes(b'EG' * 100)
    (out / 'ZFC' / 'WL.PATCH').write_bytes(b'PATCH' * 100)
    (out / 'ZFC' / 'WL.PATCH.json').write_text(json.dumps({
        'enabled_features': ['photo-lut'], 'patch_bytes': 500,
        'patch_sha256': 'ab' * 32,
        'restore_check': ['card patch: OK (fake)']}), encoding='utf-8')
    emit('Built card patch  : fake')
    emit('Restore check     : OK (fake)')
    return 0


def _wait_job(base_url, job_id):
    import time
    for _ in range(100):
        status, payload = _get_json(f'{base_url}/api/build/job/{job_id}')
        assert status == 200
        if payload['job']['status'] != 'running':
            return payload['job']
        time.sleep(0.05)
    raise AssertionError('job did not finish')


def test_build_job_mock_flow(base_url, tmp_path, monkeypatch):
    monkeypatch.setenv('WL_WEBUI_BUILD_DIR', str(tmp_path / 'builds'))
    monkeypatch.setattr(webui, 'BUILD_RUNNER', _fake_runner)
    fw = tmp_path / 'Z_fc_0181.bin'
    fw.write_bytes(b'dummy')
    status, payload = _post_json(base_url + '/api/build/start', {
        'firmware': str(fw), 'presets': ['photo-lut'], 'menu_tab': True})
    assert status == 200
    job = _wait_job(base_url, payload['job']['id'])
    assert job['status'] == 'done' and job['returncode'] == 0
    assert job['enabled_features'] == ['photo-lut']
    assert {a['name'] for a in job['artifacts']} == {
        'EG198581.BIN', 'ZFC/WL.PATCH', 'ZFC/WL.PATCH.json'}
    assert job['report']['restore_check'] == ['card patch: OK (fake)']
    assert str(tmp_path / 'builds') in job['output_dir']  # 仓库外
    # 产物下载 + 穿越拒绝
    with urllib.request.urlopen(
            f"{base_url}/api/build/job/{job['id']}/artifact"
            '?name=ZFC%2FWL.PATCH') as resp:
        assert resp.read() == b'PATCH' * 100
    status, _ = _get_json(
        f"{base_url}/api/build/job/{job['id']}/artifact?name=..%2Fsecret")
    assert status == 400
    # 直写 SD 卡：先预置冲突，确认前一个都不写；确认后整套写入
    card = tmp_path / 'card'
    card.mkdir()
    (card / 'EG198581.BIN').write_bytes(b'old')
    status, payload = _post_json(base_url + '/api/card/write-build', {
        'job_id': job['id'], 'root': str(card)})
    assert status == 409 and payload['needs_confirm'] is True
    assert not (card / 'ZFC' / 'WL.PATCH').exists()
    status, payload = _post_json(base_url + '/api/card/write-build', {
        'job_id': job['id'], 'root': str(card), 'overwrite': True})
    assert status == 200
    assert (card / 'EG198581.BIN').read_bytes() == b'EG' * 100
    assert (card / 'ZFC' / 'WL.PATCH').read_bytes() == b'PATCH' * 100
    # 清理产物
    req = urllib.request.Request(
        f"{base_url}/api/build/job/{job['id']}", method='DELETE')
    with urllib.request.urlopen(req) as resp:
        assert json.loads(resp.read())['ok'] is True
    assert not Path(job['output_dir']).exists()
    status, _ = _get_json(f"{base_url}/api/build/job/{job['id']}")
    assert status == 404


def test_build_full_mapping_and_busy(base_url, tmp_path, monkeypatch):
    monkeypatch.setenv('WL_WEBUI_BUILD_DIR', str(tmp_path / 'builds'))
    release = threading.Event()

    def slow_runner(cmd, emit):
        release.wait(timeout=10)
        return _fake_runner(cmd, emit)

    monkeypatch.setattr(webui, 'BUILD_RUNNER', slow_runner)
    fw = tmp_path / 'Z_fc_0181.bin'
    fw.write_bytes(b'dummy')
    from zfc_extensions import build as build_mod
    status, payload = _post_json(base_url + '/api/build/start', {
        'firmware': str(fw), 'presets': list(build_mod.FULL_FEATURES)})
    assert status == 200
    job_id = payload['job']['id']
    assert payload['job']['presets_arg'] == ['full']  # full 集合映射
    assert len(payload['job']['enabled_features']) == 24
    status, payload = _post_json(base_url + '/api/build/start', {
        'firmware': str(fw), 'presets': ['photo-lut']})
    assert status == 409  # 已有构建运行中
    release.set()
    job = _wait_job(base_url, job_id)
    assert job['status'] == 'done'
    webui.cleanup_job(job_id)
