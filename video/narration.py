"""Synthèse locale du commentaire et des sous-titres à partir de narration.md."""
import hashlib
import json
import re
import textwrap
import urllib.request
import wave
from pathlib import Path

import numpy as np
import onnxruntime as ort
from piper_tts import PiperConfig, PiperVoice, SynthesisConfig

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".work" / "voice"
MODEL = "fr_FR-siwis-medium.onnx"
REVISION = "c6f97394e50f7b497d4c739188a49a0f1b532767"
BASE = f"https://huggingface.co/rhasspy/piper-voices/resolve/{REVISION}/fr/fr_FR/siwis/medium/"
FILES = {
    MODEL: "b1d946fd68d0347155fa59bce0a018924abbef3c1561181db45ca463d83963ef",
    MODEL + ".json": "3b3efdbcdcae930c40d8255527170ec5c87bf05e510b67f53d75fd028df40f43",
}
RATE = 22050
# Orthographe réservée au moteur vocal, sans modifier les sous-titres.
PRONUNCIATION = {
    "PixelWar": "Pixel Ouor", "Spark": "Sparque", "PostgreSQL": "Poste grèsse",
    "ChatGPT": "Tchat Gé Pé Té", "Python": "Paille tonne", "FastAPI": "Faste A P I",
    "Docker Compose": "Dockeur Compeauze", "Structured Streaming": "streuktcheurd striming",
    "pixel.actions": "pixel point actions", "pixel.resolved": "pixel point rizolvd",
    "MLlib": "M L libe", "Parquet": "Parké",
}
LENGTH_SCALE = 1.13
GAP = 0.42


def read_voice():
    """Télécharger les deux fichiers de voix une fois et vérifier leur intégrité."""
    for filename, expected in FILES.items():
        path = OUT / filename
        if not path.exists():
            print(f"Téléchargement de {filename}", flush=True)
            tmp = path.with_suffix(path.suffix + ".part")
            urllib.request.urlretrieve(BASE + filename, tmp)
            if hashlib.sha256(tmp.read_bytes()).hexdigest() != expected:
                raise ValueError("Fichier de voix incomplet ou inattendu")
            tmp.replace(path)
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Empreinte inattendue pour {path}")
    cfg = json.loads((OUT / (MODEL + ".json")).read_text(encoding="utf8"))
    assert cfg["audio"]["sample_rate"] == RATE
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    ort.set_seed(8)
    session = ort.InferenceSession(str(OUT / MODEL), options, providers=["CPUExecutionProvider"])
    return PiperVoice(session, PiperConfig.from_dict(cfg))


def render(voice, sentence):
    text = sentence
    for word, spoken in PRONUNCIATION.items():
        text = text.replace(word, spoken)
    key = f"{REVISION}/{LENGTH_SCALE}/{text}"
    cache = OUT / "cache" / (hashlib.sha256(key.encode()).hexdigest() + ".npy")
    if not cache.exists():
        config = SynthesisConfig(length_scale=LENGTH_SCALE)
        parts = [x.audio_float_array for x in voice.synthesize(text, syn_config=config)]
        np.save(cache, np.concatenate(parts))
    data = np.load(cache)
    active = np.flatnonzero(np.abs(data) > 0.006)
    if not active.size:
        raise ValueError(f"Voix absente pour {sentence}")
    data = data[max(0, active[0] - 800) : active[-1] + 1600]
    rms, peak = np.sqrt(np.mean(data**2)), np.max(np.abs(data))
    data *= min(0.095 / rms, 0.92 / peak)
    return (data * 32767).astype("<i2")


def pieces(text):
    """Former des cartons de deux lignes au plus, avec coupure près d’une virgule."""
    if len(text) <= 43:
        return [text]
    breaks = [i.start() for i in re.finditer(r" (?![?!])", text)]
    halfway = len(text) / 2
    fits = [i for i in breaks if max(i, len(text)-i-1) <= 43]
    if fits:
        cut = min(fits, key=lambda i: abs(i - halfway) - 8 * (text[i - 1] == ","))
        return [text[:cut] + "\n" + text[cut+1:]]
    if not breaks:
        return ["\n".join(textwrap.wrap(text, 43))]
    cut = min(breaks, key=lambda i: abs(i - halfway) - 15 * (text[i - 1] == ","))
    return pieces(text[:cut]) + pieces(text[cut + 1:])


def stamp(samples):
    seconds, ms = divmod(round(samples * 1000 / RATE), 1000)
    minutes, sec = divmod(seconds, 60)
    return f"{minutes // 60:02}:{minutes % 60:02}:{sec:02},{ms:03}"


def silence(seconds):
    return np.zeros(round(seconds * RATE), dtype="<i2")


def write_wav(path, data):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(data.tobytes())


def main():
    (OUT / "cache").mkdir(parents=True, exist_ok=True)
    voice = read_voice()
    script = Path(__file__).with_name("narration.md").read_text(encoding="utf8")
    scenes, audio, subs = [], [], []
    start = 0
    for block in script.split("\n## ")[1:]:
        heading, script = block.strip().split("\n", 1)
        number, title = heading.split(" — ", 1)
        body = " ".join(script.split())
        segments = [silence(0.50)]
        for sentence in re.split(r"(?<=[.?!]) +", body):
            samples = render(voice, sentence)
            at = start + sum(map(len, segments))
            labels = pieces(sentence)
            total = sum(map(len, labels))
            cursor = 0
            for label in labels:
                a = stamp(at + cursor * len(samples) // total)
                cursor += len(label)
                b = stamp(at + cursor * len(samples) // total)
                subs.append(f"{len(subs)+1}\n{a} --> {b}\n{label}\n")
            segments.extend([samples, silence(GAP)])
        segments[-1] = silence(1.10)
        # Arrondir la durée à 100 ms pour un montage à 10, 20 ou 30 images/s.
        n = sum(map(len, segments))
        segments.append(silence(((-n) % (RATE // 10)) / RATE))
        data = np.concatenate(segments)
        path = OUT / f"scene_{number}.wav"
        write_wav(path, data)
        scenes.append(dict(
            id=int(number), title=title, script=body,
            path=path.relative_to(ROOT).as_posix(),
            start=start / RATE, end=(start + len(data)) / RATE, duration=len(data) / RATE,
        ))
        audio.append(data)
        print(f"{stamp(start)}  {len(data)/RATE:4.1f} s   {heading}", flush=True)
        start += len(data)
    if not scenes:
        raise ValueError("Le texte ne contient aucune scène.")
    write_wav(OUT / "narration.wav", np.concatenate(audio))
    (OUT / "timeline.json").write_text(json.dumps(scenes, indent=2, ensure_ascii=False), encoding="utf8")
    (OUT / "narration.srt").write_text("\n".join(subs), encoding="utf8")
    print(f"Durée totale {stamp(start)}")


if __name__ == "__main__":
    main()
