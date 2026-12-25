"""音声ファイルを、このパソコンの中だけで文字にする。"""
import hashlib
import os
import re
import ssl
import tarfile
import urllib.request
from pathlib import Path

import av
import certifi
import numpy as np
import sherpa_onnx

MODELS = Path(__file__).resolve().parent / "models"
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
WHISPER = "sherpa-onnx-whisper-turbo.tar.bz2"
SHA = {
    WHISPER: "b11acbbcd660b44a8e0df33724feb5aaa709cf65668f2823d59f656312544f22",
    "silero_vad.onnx": "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
}
PARTS = ["turbo-encoder.int8.onnx", "turbo-decoder.int8.onnx", "turbo-tokens.txt"]
RATE = 16000


def ready():
    return all((MODELS / n).exists() for n in PARTS + ["silero_vad.onnx"])


def _download(name, progress):
    dst = MODELS / (name + ".part")
    h, done = hashlib.sha256(), 0
    ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where())
    with urllib.request.urlopen(BASE + name, context=ctx, timeout=60) as r, open(dst, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        while b := r.read(1 << 20):
            f.write(b)
            h.update(b)
            done += len(b)
            progress("初回準備：文字起こし用の部品をダウンロード中", done / total if total else 0)
    if h.hexdigest() != SHA[name]:
        dst.unlink()
        raise RuntimeError("ダウンロードした部品が壊れています。もう一度お試しください。")
    return dst


def prepare(progress):
    """初回だけ、認識用の部品（約560MB）を取得する。音声は送らない。"""
    MODELS.mkdir(exist_ok=True)
    if not (MODELS / "silero_vad.onnx").exists():
        _download("silero_vad.onnx", progress).replace(MODELS / "silero_vad.onnx")
    if not all((MODELS / n).exists() for n in PARTS):
        arc = _download(WHISPER, progress)
        progress("初回準備：部品を展開中（数分かかります）", 0)
        with tarfile.open(arc) as t:
            for m in t:
                name = m.name.rsplit("/", 1)[-1]
                if m.isfile() and name in PARTS:
                    tmp = MODELS / (name + ".part")
                    with t.extractfile(m) as src, open(tmp, "wb") as f:
                        while b := src.read(1 << 20):
                            f.write(b)
                    tmp.replace(MODELS / name)
        arc.unlink()


def load_audio(fileobj):
    rs, out = av.AudioResampler(format="s16", layout="mono", rate=RATE), []
    # mode を省くと、一時ファイルの種類によって書き出し用と誤判定される（Could not determine output format）
    with av.open(fileobj, mode="r") as c:
        if not c.streams.audio:
            raise RuntimeError("このファイルには音声が入っていません。")
        for frame in c.decode(audio=0):
            out += [g.to_ndarray().ravel() for g in rs.resample(frame)]
        out += [g.to_ndarray().ravel() for g in rs.resample(None)]
    return np.concatenate(out) if out else np.zeros(0, np.int16)


def as_float(x):
    return x.astype(np.float32) / 32768


def speech_chunks(x, limit=25 * RATE, gap=int(1.2 * RATE), pad=int(0.2 * RATE)):
    """声のある部分を探し、近いものは25秒までまとめる。(開始, 終了) を返す。"""
    c = sherpa_onnx.VadModelConfig()
    c.silero_vad.model = "silero_vad.onnx"
    c.silero_vad.threshold = 0.4
    c.silero_vad.min_silence_duration = 0.4
    c.silero_vad.max_speech_duration = 20
    c.sample_rate = RATE
    vad, segs = sherpa_onnx.VoiceActivityDetector(c, buffer_size_in_seconds=60), []

    def drain():
        while not vad.empty():
            segs.append((vad.front.start, vad.front.start + len(vad.front.samples)))
            vad.pop()

    for i in range(0, len(x), 512):
        vad.accept_waveform(as_float(x[i:i + 512]))
        drain()
    vad.flush()
    drain()
    out = []
    for s, e in segs:
        if out and s - out[-1][1] < gap and e - out[-1][0] <= limit:
            out[-1][1] = e
        else:
            out.append([s, e])
    return [(max(0, s - pad), min(len(x), e + pad)) for s, e in out]


def split_rows(text, start, end):
    """長いまとまりを文ごとに分ける。時刻は文字数の割合から求めた目安。"""
    rows, pos = [], 0
    for part in re.findall(r".{15,}?[。？?！!]+|.+$", text, re.S):
        at = start + (end - start) * pos / len(text)
        rows.append({"start": round(max(start, at - (1 if pos else 0)), 1), "text": part.strip()})
        pos += len(part)
    return [r for r in rows if r["text"]]


def transcribe(fileobj, progress):
    prepare(progress)
    os.chdir(MODELS)  # Windowsで日本語フォルダ名でも読めるよう、相対パスで渡す
    progress("音声を読み込み中", 0)
    x = load_audio(fileobj)
    chunks = speech_chunks(x)
    if not chunks:
        raise RuntimeError("人の声が見つかりませんでした。")
    progress("文字起こしの準備中", 0)
    rec = sherpa_onnx.OfflineRecognizer.from_whisper(
        *PARTS, language="ja", num_threads=max(2, min(8, (os.cpu_count() or 4) // 2)))
    rows = []
    for i, (s, e) in enumerate(chunks):
        progress("文字起こし中", i / len(chunks))
        st = rec.create_stream()
        # 既定の毎秒6トークンでは日本語の発言の後半が欠ける
        st.set_option("max_tokens_per_second", "25")
        st.accept_waveform(RATE, as_float(x[s:e]))
        rec.decode_stream(st)
        if text := st.result.text.strip():
            rows += split_rows(text, s / RATE, e / RATE)
    return rows
