# -*- coding: utf-8 -*-
"""Pobiera i stawia Suryę (lepszy odczyt skanów na karcie NVIDIA). Modeli nie ma w repozytorium ani w paczce programu.

    py -3.12 pobierz_ocr.py                 -> silniki\\odczyt_skanow\\surya w folderze projektu
    py -3.12 pobierz_ocr.py D:\\gdzie\\surya  -> wskazany folder; jego ścieżkę wpisz do ocr_folder.txt obok programu

Pobiera ok. 2 GB (na dysku ok. 2,5 GB): llama.cpp z bibliotekami CUDA (github.com/ggml-org/llama.cpp), wagi Suryi
(huggingface.co/datalab-to/surya-ocr-2.5-gguf) i pakiet surya-ocr z PyPI. Potrzebne: Windows x64, Python 3.12,
karta NVIDIA ze sterownikiem obsługującym CUDA 13.
Licencje: llama.cpp – MIT; kod Suryi – Apache 2.0; wagi Suryi – zmodyfikowany OpenRAIL-M z ograniczeniami
użycia komercyjnego (przeczytaj: https://huggingface.co/datalab-to/surya-ocr-2.5); biblioteki CUDA – NVIDIA."""

import hashlib
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

TU = Path(__file__).resolve().parent
LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b13731/"
WAGI = "https://huggingface.co/datalab-to/surya-ocr-2.5-gguf/resolve/bb8e8dc4ee1dd3609bf31b3f738d70589ffb7ec2/"
ARCHIWA = {
    "llama-b13731-bin-win-cuda-13.5-x64.zip": "9076385622126be5a4873b7b21a8c64fa8c083122e18fa7d08bfb452d78ff98d",
    "cudart-llama-bin-win-cuda-13.5-x64.zip": "c2bf4cc202bfbaaa7a0b75f5082457c3811326947bb216059b72839d844e9cba",
}
MODELE = {
    "surya-2.5.gguf": "45fa3e587cf5a475f06e949fbe40e67b759dbcee1830e7effbcb172445d4b6bf",
    "surya-2.5-mmproj.gguf": "f245dbf784cf73683a273a37fefae0d0d7983b083a5d2fecf9309476f861f659",
}
PAKIETY = """annotated_types==0.8.0 anyio==4.16.0 beautifulsoup4==4.15.0 certifi==2026.11.20 click==8.5.1 colorama==0.4.6
distro==1.9.0 filelock==4.7.0 filetype==1.2.0 fsspec==2026.9.0 h11==0.16.0 hf_xet==1.8.2 httpcore==1.0.9 httpx==0.29.0
huggingface_hub==1.33.0 idna==3.22 jiter==0.21.0 numpy==2.5.5 openai==2.54.0 packaging==26.4 pillow==13.0.0
platformdirs==4.16.0 psutil==7.2.2 pydantic_core==2.50.5 pydantic_settings==2.16.4 pydantic==2.14.4 pypdfium2==5.16.1
python_dotenv==1.2.5 pyyaml==6.0.5 sniffio==1.3.1 soupsieve==4.1.6 surya_ocr==0.24.1 tqdm==4.70.2
typing_extensions==4.16.0 typing_inspection==0.4.5""".split()


def suma(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pobierz(url, cel, sha):
    """Pobiera z wznawianiem; plik z inną sumą kontrolną jest odrzucany."""
    if cel.is_file() and suma(cel) == sha:
        print("jest:", cel.name)
        return
    czesc = cel.with_name(cel.name + ".czesc")
    for proba in range(1, 6):
        mam = czesc.stat().st_size if czesc.is_file() else 0
        zapytanie = urllib.request.Request(url, headers={"User-Agent": "pobierz-ocr"})
        if mam:
            zapytanie.add_header("Range", f"bytes={mam}-")
        try:
            with urllib.request.urlopen(zapytanie, timeout=60) as r, open(czesc, "ab" if r.status == 206 else "wb") as f:
                ile, ostatnio = mam if r.status == 206 else 0, 0.0
                while kawalek := r.read(1 << 20):
                    f.write(kawalek)
                    ile += len(kawalek)
                    if time.monotonic() - ostatnio > 2:
                        ostatnio = time.monotonic()
                        print(f"\r{cel.name}: {ile / 1e6:.0f} MB", end="", flush=True)
            print()
            break
        except urllib.error.HTTPError as e:
            if e.code == 416:               # część jest już kompletna
                break
            print(f"\n{cel.name}: próba {proba} – {e}")
        except OSError as e:
            print(f"\n{cel.name}: próba {proba} – {e}")
        time.sleep(5)
    if not czesc.is_file() or suma(czesc) != sha:
        czesc.unlink(missing_ok=True)
        sys.exit(f"FAIL: {cel.name} nie pobrał się w całości albo ma inną sumę kontrolną. Uruchom ponownie.")
    czesc.replace(cel)


def main():
    if sys.version_info[:2] != (3, 12) or sys.platform != "win32":
        sys.exit("FAIL: potrzebny Windows i Python 3.12 (py -3.12 pobierz_ocr.py).")
    cel = Path(sys.argv[1]).resolve() if sys.argv[1:] else TU / "silniki" / "odczyt_skanow" / "surya"
    pobrane = cel.parent / "pobrane"
    for k in (pobrane, cel / "llama", cel / "modele"):
        k.mkdir(parents=True, exist_ok=True)
    for nazwa, sha in ARCHIWA.items():
        pobierz(LLAMA + nazwa, pobrane / nazwa, sha)
        with zipfile.ZipFile(pobrane / nazwa) as z:
            z.extractall(cel / "llama")
    for nazwa, sha in MODELE.items():
        pobierz(WAGI + nazwa, cel / "modele" / nazwa, sha)
    python = cel / "python" / "Scripts" / "python.exe"
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(cel / "python")], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", *PAKIETY], check=True)
    subprocess.run([str(python), "-I", "-c", "import surya.recognition"], check=True)
    subprocess.run([str(cel / "llama" / "llama-server.exe"), "--version"], check=True)
    print(f"PASS: Surya stoi w {cel}. Archiwa w {pobrane} można usunąć.")
    if sys.argv[1:]:
        print(f"Wpisz tę ścieżkę do pliku ocr_folder.txt obok programu:\n{cel}")


if __name__ == "__main__":
    main()
