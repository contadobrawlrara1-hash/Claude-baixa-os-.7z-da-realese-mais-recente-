#!/usr/bin/env python3
"""Cria a versão LITE do mod Vs Sonic.exe Unofficial.

Regras (pra não quebrar o jogo):
  - NÃO mexe em .xml, .json, .exe, .dll, nem em nomes/caminhos de arquivo
  - NÃO muda dimensões de imagem nem proporção de vídeo
  - .ogg  -> mesmo arquivo, bitrate menor (duração conferida)
  - .mp4  -> mesmo nome, altura máx. 480 px, mesma duração
  - .webp -> mesmas dimensões, qualidade 75 (só troca se ficar >25% menor)
  - qualquer falha = mantém o arquivo original

Uso: python3 optimize.py <pasta-do-mod>
"""
import os, sys, io, json, subprocess, time
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.abspath(sys.argv[1])
CPUS = max(1, os.cpu_count() or 1)


def probe(p):
    return json.loads(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_entries',
         'stream=codec_type,channels,width,height,bit_rate:format=duration,bit_rate',
         '-of', 'json', p]))


def do_ogg(p):
    o = probe(p)
    ch = int(o['streams'][0]['channels'])
    dur = float(o['format']['duration'])
    br = int(o['format'].get('bit_rate') or 0) / 1000
    sz = os.path.getsize(p)
    target = 96 if ch >= 2 else 64
    if br <= target * 1.15:
        return ('skip', sz, sz)
    tmp = p + '.tmp.ogg'
    try:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-vn', '-map_metadata', '-1',
                        '-threads', '1', '-c:a', 'libvorbis', '-b:a', f'{target}k', tmp],
                       check=True, capture_output=True)
        d2 = float(probe(tmp)['format']['duration'])
        sz2 = os.path.getsize(tmp)
        if abs(d2 - dur) <= 0.08 and sz2 < sz:
            os.replace(tmp, p)
            return ('ok', sz, sz2)
        os.remove(tmp)
        return ('keep', sz, sz)
    except Exception:
        if os.path.exists(tmp): os.remove(tmp)
        return ('err', sz, sz)


def do_mp4(p):
    o = probe(p)
    dur = float(o['format']['duration'])
    sz = os.path.getsize(p)
    v = [s for s in o['streams'] if s['codec_type'] == 'video'][0]
    h = int(v['height'])
    kbps = sz * 8 / 1000 / max(dur, 0.1)
    if h <= 480 and kbps < 700:
        return ('skip', sz, sz)
    tmp = p + '.tmp.mp4'
    try:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-map', '0:v:0', '-map', '0:a:0?',
                        '-vf', "scale=-2:'min(480,ih)',format=yuv420p", '-threads', '1',
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '27',
                        '-c:a', 'aac', '-b:a', '64k', '-movflags', '+faststart', tmp],
                       check=True, capture_output=True)
        d2 = float(probe(tmp)['format']['duration'])
        sz2 = os.path.getsize(tmp)
        if abs(d2 - dur) <= 0.25 and sz2 < sz:
            os.replace(tmp, p)
            return ('ok', sz, sz2)
        os.remove(tmp)
        return ('keep', sz, sz)
    except Exception:
        if os.path.exists(tmp): os.remove(tmp)
        return ('err', sz, sz)


def do_webp(p):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    sz = os.path.getsize(p)
    try:
        im = Image.open(p); im.load(); size = im.size
        b = io.BytesIO()
        if im.mode in ('RGBA', 'LA'):
            im.save(b, 'WEBP', quality=75, method=4, alpha_quality=90)
        else:
            im.save(b, 'WEBP', quality=75, method=4)
        data = b.getvalue(); del im
        if Image.open(io.BytesIO(data)).size == size and len(data) < 0.75 * sz:
            open(p + '.tmp', 'wb').write(data)
            os.replace(p + '.tmp', p)
            return ('ok', sz, len(data))
        return ('keep', sz, sz)
    except Exception:
        if os.path.exists(p + '.tmp'): os.remove(p + '.tmp')
        return ('err', sz, sz)


def work(args):
    kind, p = args
    try:
        r = {'ogg': do_ogg, 'mp4': do_mp4, 'webp': do_webp}[kind](p)
    except Exception:
        s = os.path.getsize(p); r = ('err', s, s)
    return (kind, os.path.relpath(p, ROOT), *r)


def main():
    t0 = time.time()
    jobs = {'ogg': [], 'mp4': [], 'webp': []}
    for r, _, fs in os.walk(ROOT):
        for f in fs:
            e = f.lower().rsplit('.', 1)[-1]
            p = os.path.join(r, f)
            if e in ('ogg', 'mp4'): jobs[e].append(p)
            elif e == 'webp' and os.path.getsize(p) > 200_000: jobs['webp'].append(p)
    jobs['webp'].sort(key=lambda p: -os.path.getsize(p))
    log = []
    # webp usa menos processos (imagens enormes gastam muita RAM); ogg/mp4 usam todos
    for kind, workers in (('ogg', CPUS), ('mp4', CPUS), ('webp', min(3, CPUS))):
        if not jobs[kind]: continue
        with ProcessPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(work, [(kind, p) for p in jobs[kind]], chunksize=1))
        log += res
        b = sum(x[3] for x in res); a = sum(x[4] for x in res)
        ok = sum(1 for x in res if x[2] == 'ok')
        print(f"{kind:5} {len(res):4} arquivos, {ok:4} reduzidos: {b/1e6:7.0f} MB -> {a/1e6:7.0f} MB  [{time.time()-t0:.0f}s]", flush=True)
    with open(os.path.join(os.path.dirname(ROOT), 'relatorio_lite.json'), 'w') as f:
        json.dump(log, f)
    errs = [x[1] for x in log if x[2] == 'err']
    print(f"mantidos por erro: {len(errs)}", errs[:10])


if __name__ == '__main__':
    main()
