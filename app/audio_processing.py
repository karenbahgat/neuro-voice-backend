import json
import re
from pathlib import Path

import numpy as np
import librosa
import parselmouth
from pydub import AudioSegment
from scipy.signal import butter, filtfilt, iirnotch


BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "model_bundle"

PREPROCESS_CONFIG_PATH = MODEL_DIR / "preprocess_config.json"
FEATURE_CONFIG_PATH = MODEL_DIR / "feature_config.json"

CONVERTED_DIR = BASE_DIR / "uploaded_audio" / "converted"
CONVERTED_DIR.mkdir(parents=True, exist_ok=True)


def load_json_config(path: Path, default: dict):
    if path.exists():
        with open(path, "r") as f:
            return json.load(f)
    return default


preprocess_config = load_json_config(
    PREPROCESS_CONFIG_PATH,
    {
        "TARGET_SR": 16000,
        "FIXED_DUR": 3.0,
        "TRIM_TOP_DB": 35,
        "DO_BANDPASS": True,
        "DO_NOTCH": True,
        "DO_DENOISE": False,
    },
)

feature_config = load_json_config(
    FEATURE_CONFIG_PATH,
    {
        "N_MFCC": 13,
    },
)

TARGET_SR = int(preprocess_config["TARGET_SR"])
FIXED_DUR = float(preprocess_config["FIXED_DUR"])
TRIM_TOP_DB = int(preprocess_config["TRIM_TOP_DB"])

DO_BANDPASS = bool(preprocess_config["DO_BANDPASS"])
DO_NOTCH = bool(preprocess_config["DO_NOTCH"])
DO_DENOISE = bool(preprocess_config["DO_DENOISE"])

N_MFCC = int(feature_config.get("N_MFCC", 13))


def convert_to_wav_if_needed(audio_path: str):
    path = Path(audio_path)

    suffix = path.suffix.lower().replace(".", "")
    if not suffix:
        suffix = "audio"

    converted_path = CONVERTED_DIR / f"{path.stem}_{suffix}.wav"

    audio = AudioSegment.from_file(str(path))
    audio = audio.set_channels(1)
    audio = audio.set_frame_rate(TARGET_SR)
    audio.export(str(converted_path), format="wav")

    return str(converted_path)


def bandpass_filter(y, sr, low=50, high=None, order=4):
    if high is None:
        high = sr // 2 - 200

    nyq = 0.5 * sr
    lowc = max(low / nyq, 1e-6)
    highc = min(high / nyq, 0.999)

    b, a = butter(order, [lowc, highc], btype="band")
    return filtfilt(b, a, y).astype(np.float32)


def apply_notch_harmonics(y, sr, base_freqs=(50, 60), q=30):
    out = y.astype(np.float32)
    nyq = sr / 2.0

    for f0 in base_freqs:
        k = 1
        while (f0 * k) < nyq - 50:
            w0 = (f0 * k) / nyq
            b, a = iirnotch(w0, q)
            out = filtfilt(b, a, out).astype(np.float32)
            k += 1

    return out


def center_crop(y, sr, fixed_dur):
    win_len = int(sr * fixed_dur)

    if len(y) <= win_len:
        return y

    start = max(0, (len(y) - win_len) // 2)
    return y[start:start + win_len]


def rms_normalize(y, target_rms=0.05):
    rms = np.sqrt(np.mean(y ** 2) + 1e-9)
    return ((y / (rms + 1e-9)) * target_rms).astype(np.float32)


def load_preprocess_unified(path):
    wav_path = convert_to_wav_if_needed(path)

    y, sr = librosa.load(wav_path, sr=None, mono=True)

    if sr != TARGET_SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=TARGET_SR)
        sr = TARGET_SR

    y = y - np.mean(y)

    y_trim, _ = librosa.effects.trim(y, top_db=TRIM_TOP_DB)
    min_len = int(sr * FIXED_DUR)

    if len(y_trim) >= min_len:
        y = y_trim

    if DO_BANDPASS:
        y = bandpass_filter(y, sr, low=50, high=sr // 2 - 200)

    if DO_NOTCH:
        y = apply_notch_harmonics(y, sr, base_freqs=(50, 60), q=30)

    if DO_DENOISE:
        pass

    seg = center_crop(y, sr, FIXED_DUR)
    seg = np.pad(seg, (0, max(0, min_len - len(seg))))[:min_len]
    seg = rms_normalize(seg, target_rms=0.05)

    return seg.astype(np.float32), sr, wav_path


def safe_mean(values):
    values = np.array(values)
    values = values[np.isfinite(values)]
    return float(np.mean(values)) if len(values) > 0 else 0.0


def safe_std(values):
    values = np.array(values)
    values = values[np.isfinite(values)]
    return float(np.std(values)) if len(values) > 0 else 0.0


def safe_max(values):
    values = np.array(values)
    values = values[np.isfinite(values)]
    return float(np.max(values)) if len(values) > 0 else 0.0


def _extract_float_from_report(text, key):
    match = re.search(
        rf"{re.escape(key)}\s*:\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)",
        text
    )
    return float(match.group(1)) if match else 0.0


def extract_shimmer_apq5_pct(wav_path: str, f0min=75, f0max=500):
    try:
        snd = parselmouth.Sound(wav_path)

        pitch = snd.to_pitch(
            time_step=0.01,
            pitch_floor=f0min,
            pitch_ceiling=f0max
        )

        pp = parselmouth.praat.call(
            snd,
            "To PointProcess (periodic, cc)",
            f0min,
            f0max
        )

        report = parselmouth.praat.call(
            [snd, pitch, pp],
            "Voice report",
            0,
            0,
            f0min,
            f0max,
            1.3,
            1.6,
            0.03,
            0.45
        )

        return _extract_float_from_report(report, "Shimmer (apq5)")
    except Exception:
        return 0.0


def extract_audio_features(audio_path: str):
    y, sr, wav_path = load_preprocess_unified(audio_path)

    spectral_contrast = librosa.feature.spectral_contrast(y=y, sr=sr)
    mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=N_MFCC)
    delta2_mfcc = librosa.feature.delta(mfcc, order=2)

    shimmer_apq5_pct = extract_shimmer_apq5_pct(wav_path)

    return {
        "spectral_contrast_3_mean": safe_mean(spectral_contrast[2]),
        "mfcc_7_max": safe_max(mfcc[6]),
        "delta2_mfcc_6_std": safe_std(delta2_mfcc[5]),
        "mfcc_7_std": safe_std(mfcc[6]),
        "spectral_contrast_2_mean": safe_mean(spectral_contrast[1]),
        "shimmer_apq5_pct": shimmer_apq5_pct,
    }


def extract_rehab_embedding(audio_path: str):
    y, sr, _ = load_preprocess_unified(audio_path)
    mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=N_MFCC)
    return np.mean(mfcc, axis=1)


def calculate_audio_similarity(reference_audio_path: str, recorded_audio_path: str):
    reference_embedding = extract_rehab_embedding(reference_audio_path)
    recorded_embedding = extract_rehab_embedding(recorded_audio_path)

    numerator = np.dot(reference_embedding, recorded_embedding)
    denominator = np.linalg.norm(reference_embedding) * np.linalg.norm(recorded_embedding)

    if denominator == 0:
        return 0.0

    cosine_score = numerator / denominator
    similarity = (cosine_score + 1) / 2
    similarity = max(0.0, min(1.0, similarity))

    return float(similarity)
