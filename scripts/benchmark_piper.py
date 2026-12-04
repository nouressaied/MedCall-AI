import time
import wave
import statistics
from pathlib import Path
from piper_tts import PiperVoice

model = Path("models/piper/fr_FR-siwis-medium.onnx")
output = Path("results/piper_persistent")
output.mkdir(parents=True, exist_ok=True)

# Chargement unique du modele
start = time.perf_counter()
voice = PiperVoice.load(model, use_cuda=False)
load_ms = (time.perf_counter() - start) * 1000

print(f"Chargement du modele : {load_ms:.2f} ms")

text = "Bonjour, Madame Roberta Dubois. Votre rendez-vous pour un scanner abdominal est confirme."

# Warm-up
with wave.open(str(output / "warmup.wav"), "wb") as wav:
    voice.synthesize_wav(text, wav)

times = []

for i in range(10):
    start = time.perf_counter()

    with wave.open(str(output / f"test_{i+1}.wav"), "wb") as wav:
        voice.synthesize_wav(text, wav)

    elapsed = (time.perf_counter() - start) * 1000
    times.append(elapsed)
    print(f"Test {i+1} : {elapsed:.2f} ms")

print("\n===== RESULTATS PIPER PERSISTANT =====")
print(f"Moyenne : {statistics.mean(times):.2f} ms")
print(f"Mediane : {statistics.median(times):.2f} ms")
print(f"Minimum : {min(times):.2f} ms")
print(f"Maximum : {max(times):.2f} ms")
print(f"Ecart-type : {statistics.stdev(times):.2f} ms")
print(f"Gain approximatif : {(1-statistics.mean(times)/1489.748)*100:.2f} %")
