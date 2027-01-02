"""
midad: egyptian arabic speech to text, onnx export (huggingface ehabnegm/Midad).

reproduces nemo's log-mel features (16 khz, 80 mels, 25 ms window, 10 ms hop,
pre-emphasis 0.97, per feature normalization), then greedy ctc decoding.
"""
from pathlib import Path

import numpy as np

SR, N_FFT, WIN, HOP, N_MELS, PREEMPH = 16000, 512, 400, 160, 80, 0.97
MAX_SEC, MIN_CUT = 30, 15  # the model covers about 41 s per pass
FILES = ("midad.q4.onnx", "tokenizer.model")


def mel_filters() -> np.ndarray:
    """slaney mel filter bank, same as librosa.filters.mel."""
    step, knee = 200 / 3, 1000.0
    log_step = np.log(6.4) / 27
    top = knee / step + np.log(SR / 2 / knee) / log_step
    mels = np.linspace(0.0, top, N_MELS + 2)
    hz = np.where(mels < knee / step, mels * step, knee * np.exp(log_step * (mels - knee / step)))
    freqs = np.linspace(0, SR / 2, N_FFT // 2 + 1)
    ramps = hz[:, None] - freqs[None, :]
    lower = -ramps[:-2] / np.diff(hz)[:-1, None]
    upper = ramps[2:] / np.diff(hz)[1:, None]
    weights = np.maximum(0, np.minimum(lower, upper))
    return (weights * (2.0 / (hz[2:] - hz[:-2]))[:, None]).astype(np.float32)


def features(wav: np.ndarray, filters: np.ndarray) -> tuple[np.ndarray, int]:
    frames = len(wav) // HOP + 1
    x = np.concatenate([wav[:1], wav[1:] - PREEMPH * wav[:-1]]).astype(np.float32)
    x = np.pad(x, (N_FFT // 2, N_FFT // 2), mode="constant")
    window = np.zeros(N_FFT, dtype=np.float32)
    offset = (N_FFT - WIN) // 2
    window[offset : offset + WIN] = np.hanning(WIN)
    index = np.arange(N_FFT)[None, :] + HOP * np.arange(frames)[:, None]
    spectrum = np.abs(np.fft.rfft(x[index] * window, n=N_FFT)) ** 2
    mel = np.log(spectrum @ filters.T + 2.0**-24).T
    mean = mel.mean(axis=1, keepdims=True)
    std = mel.std(axis=1, ddof=1, keepdims=True) + 1e-5
    return ((mel - mean) / std).astype(np.float32), frames


def split(wav: np.ndarray) -> list[np.ndarray]:
    """cut long audio at quiet points into pieces of 15 to 30 s."""
    parts = []
    while len(wav) > MAX_SEC * SR:
        low, high, step = MIN_CUT * SR, MAX_SEC * SR, SR // 10
        energy = [np.sum(wav[i : i + step] ** 2) for i in range(low, high - step, step)]
        cut = low + int(np.argmin(energy)) * step + step // 2
        parts.append(wav[:cut])
        wav = wav[cut:]
    parts.append(wav)
    return [p for p in parts if len(p) > HOP * 2]


class Midad:
    def __init__(self, model_dir: str = "", repo: str = "ehabnegm/Midad", threads: int = 4):
        import onnxruntime as ort
        import sentencepiece as spm

        if model_dir:
            model, tokenizer = (str(Path(model_dir) / name) for name in FILES)
        else:
            from huggingface_hub import hf_hub_download

            model, tokenizer = (hf_hub_download(repo, name) for name in FILES)
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])
        self.tokenizer = spm.SentencePieceProcessor(model_file=tokenizer)
        self.blank = self.tokenizer.get_piece_size()
        self.filters = mel_filters()

    def _decode(self, wav: np.ndarray) -> str:
        feats, frames = features(wav, self.filters)
        inputs = {"audio_signal": feats[None], "length": np.array([frames], dtype=np.int64)}
        ids, previous = [], -1
        for token in self.session.run(None, inputs)[0][0].argmax(axis=-1):
            if token != previous and token != self.blank:
                ids.append(int(token))
            previous = token
        return self.tokenizer.decode(ids)

    def transcribe(self, wav: np.ndarray) -> str:
        """wav is mono float32 at 16 khz."""
        return " ".join(text for text in (self._decode(p) for p in split(wav)) if text)
