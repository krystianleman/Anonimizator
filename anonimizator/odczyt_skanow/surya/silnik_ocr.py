"""Silnik odczytu skanów: python silnik_ocr.py FOLDER_STRON WYNIK.json FOLDER_SURYI
Surya 2.5 na llama.cpp (C++/CUDA), bez internetu. Osobny skrypt bez importów z programu: uruchamia go Python z folderu Suryi.
Każda strona znika z dysku zaraz po odczycie.
Wynik: {"strony": [tekst albo null, gdy strony nie dało się odczytać w całości]} albo {"blad": powód}.
"""
import ctypes
import html
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BEZ_OKNA, START_S = 0x08000000, 180
MODEL = "datalab-to/surya-ocr-2.5"


class NieDaSie(Exception):
    """Powód zrozumiały dla użytkownika."""


def z_html(t):
    """HTML z modelu -> zwykłe wiersze, komórki tabel przez „ | ”. Łamanie w akapicie (<br>) to spacja,
    żeby imię i nazwisko z dwóch wierszy zostały razem."""
    t = re.sub(r"\s*\n\s*(?=</?t[dhr])", "", t)
    t = re.sub(r"<br\s*/?>", " ", t)
    t = re.sub(r"</t[dh]>\s*", " | ", t)
    t = re.sub(r"</(tr|p|div|h\d|li)>|<tr[^>]*>", "\n", t)
    t = re.sub(r"[^\S\n]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
    t = re.sub(r"(\*\*|^#+ )", "", t, flags=re.M)
    return "\n".join(w.strip(" |") for w in t.splitlines() if w.strip(" |"))


def tekst_strony(bloki, pusta):
    """Bloki strony -> tekst; None, gdy czegoś brakuje (strona pójdzie do odczytu zapasowego)."""
    if any(b.error for b in bloki) or not bloki and not pusta():
        return None
    return z_html("\n".join(b.html or "" for b in bloki))


def _gin_razem(proces):
    """llama-server ginie razem z tym skryptem, także zabitym z zewnątrz (Job Object z KILL_ON_JOB_CLOSE)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = ctypes.c_void_p
    zadanie = k32.CreateJobObjectW(None, None)
    info = (ctypes.c_byte * 144)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (x64); LimitFlags pod adresem 16
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000
    k32.SetInformationJobObject(ctypes.c_void_p(zadanie), 9, ctypes.byref(info), 144)
    if not k32.AssignProcessToJobObject(ctypes.c_void_p(zadanie), ctypes.c_void_p(int(proces._handle))):
        proces.kill()
        raise OSError("zadanie Windows")


def _serwer(kat):
    """-> (proces, port, klucz); serwer tylko na 127.0.0.1 i z jednorazowym kluczem."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    klucz = secrets.token_hex(16)
    p = subprocess.Popen([str(kat / "llama" / "llama-server.exe"), "-m", str(kat / "modele" / "surya-2.5.gguf"),
                          "--mmproj", str(kat / "modele" / "surya-2.5-mmproj.gguf"), "--host", "127.0.0.1",
                          "--port", str(port), "-ngl", "99", "--temp", "0", "--offline", "-np", "1", "-c", "16384",
                          "--jinja", "--special", "--alias", MODEL], env=dict(os.environ, LLAMA_API_KEY=klucz),
                         creationflags=BEZ_OKNA, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    _gin_razem(p)
    koniec = time.time() + START_S
    while time.time() < koniec:
        if p.poll() is not None:
            raise NieDaSie("Odczyt skanów na karcie się nie uruchomił (karta może być zajęta).")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                if r.status == 200:
                    return p, port, klucz
        except OSError:
            time.sleep(0.2)
    p.kill()
    raise NieDaSie("Odczyt skanów na karcie nie wczytał się na czas.")


def _pracuj(strony, wyj, kat):
    p, port, klucz = _serwer(kat)
    try:
        os.environ.update(HF_HOME=str(wyj.parent / "hf"), HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1",
                          DISABLE_TQDM="true", SURYA_INFERENCE_BACKEND="llamacpp",
                          SURYA_INFERENCE_URL=f"http://127.0.0.1:{port}/v1", SURYA_INFERENCE_API_KEY=klucz,
                          SURYA_INFERENCE_PARALLEL="1")
        from PIL import Image
        from surya.common.blank import is_blank_region
        from surya.inference import SuryaInferenceManager
        from surya.recognition import RecognitionPredictor
        silnik, w = RecognitionPredictor(SuryaInferenceManager()), []
        for i, f in enumerate(strony):
            with Image.open(f, formats=("PNG", "JPEG")) as im:
                obraz = im.convert("RGB")
            f.unlink()
            w.append(tekst_strony(silnik([obraz])[0].blocks, lambda: is_blank_region(obraz)))
            if p.poll() is not None:
                raise NieDaSie("Odczyt skanów na karcie się przerwał.")
            (wyj.parent / "postep").write_text(str(i + 1))
        return {"strony": w}
    finally:
        p.kill()
        p.wait()


def silnik(kat_stron, wyj, kat):
    """Wejście procesu; kod wyjścia 0, a wynik albo powód błędu w pliku wyj."""
    try:
        w = _pracuj(sorted(Path(kat_stron).glob("*.obraz")), Path(wyj), Path(kat))
    except NieDaSie as e:
        w = {"blad": str(e)}
    except Exception as e:
        w = {"blad": f"Odczyt skanów na karcie się nie udał ({type(e).__name__})."}
    Path(wyj).write_text(json.dumps(w, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(silnik(*sys.argv[1:4]))
