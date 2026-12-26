# -*- coding: utf-8 -*-
"""FastPDN na karcie graficznej (CUDA) wobec procesora; skuteczność i czas liczy odchudzanie.main().
  uruchom.cmd     porownanie\\karta.py cpu-int8          (stan obecny)
  uruchom_gpu.cmd porownanie\\karta.py cuda-fp32 [ile kawałków naraz] [--profil]
  uruchom_gpu.cmd porownanie\\karta.py --fp16            (tworzy model fp16)"""
import collections
import json
import os
import subprocess
import sys
import time

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
sys.path.insert(0, os.path.dirname(TU))
sys.dont_write_bytecode = True

import odchudzanie as od  # noqa: E402

FP16 = os.path.join(os.path.dirname(TU), "modele", "fastpdn_fp16")
MODELE = {"cpu-int8": od.INT8, "cpu-fp32": od.FP32, "cuda-fp32": od.FP32, "cuda-fp16": FP16}     # program: uruchom_gpu.cmd odchudzanie.py program


def zrob_fp16():
    import onnx
    from onnxruntime.transformers.float16 import convert_float_to_float16
    os.makedirs(FP16, exist_ok=True)
    m = onnx.load(os.path.join(od.FP32, "model.onnx"))
    onnx.save(convert_float_to_float16(m, keep_io_types=True), os.path.join(FP16, "model.onnx"))
    print("fp16:", os.path.getsize(os.path.join(FP16, "model.onnx")) // 10 ** 6, "MB")


def pamiec_karty_mb():
    """Pamięć karty zajęta przez ten proces (licznik Windows, bo nvidia-smi pod WDDM jej nie podaje)."""
    ps = (f"(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory | "
          f"Where-Object Name -like 'pid_{os.getpid()}_*' | Measure-Object DedicatedUsage -Sum).Sum")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    return int(r.stdout.strip() or 0) // 2 ** 20


def main():
    if "--fp16" in sys.argv:
        return zrob_fp16()
    wariant = sys.argv[1]
    naraz = next((int(a) for a in sys.argv[2:] if a.isdigit()), 1)
    profil, karta = "--profil" in sys.argv, wariant.startswith("cuda")

    import numpy as np
    import onnxruntime as ort
    from anonimizator import warstwy
    from polanon.guards import _fastpdn as fp

    if karta:
        ort.preload_dlls(cudnn=False)
    pomiar = {"model": 0.0, "czasy": [], "pierwszy": None, "kawalki": 0}
    sesja_org = ort.InferenceSession

    def sesja(sciezka, opcje, providers):
        if karta:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            sciezka = os.path.join(MODELE[wariant], "model.onnx")
        if profil:
            opcje.enable_profiling = True
            opcje.profile_file_prefix = os.path.join(TU, "tmp", "profil_" + wariant)
        t = time.perf_counter()
        s = sesja_org(sciezka, opcje, providers=providers)
        s.disable_fallback()
        pomiar["model"] = time.perf_counter() - t
        if karta and s.get_providers()[0] != "CUDAExecutionProvider":
            raise SystemExit("Karta nie działa, sesja ma tylko: " + str(s.get_providers()))
        return s

    class Mierzony(fp.FastPDN):
        """Ta sama logika co w polanon, tylko po kilka kawałków naraz i z pomiarem czasu."""

        def entities(self, text):
            t = time.perf_counter()
            w = super().entities(text) if naraz == 1 else self._partiami(text)
            t = time.perf_counter() - t
            if pomiar["pierwszy"] is None:
                pomiar["pierwszy"] = t
            pomiar["czasy"].append(t)
            pomiar["kawalki"] = 1 + len(self._tokenizer.encode(text).overflowing)
            return w

        def _partiami(self, text):
            if not text.strip():
                return []
            enc = self._tokenizer.encode_batch([text])[0]
            kaw, found = [enc, *enc.overflowing], []
            for i in range(0, len(kaw), naraz):
                cz = kaw[i:i + naraz]
                logits = self._session.run(["logits"], {
                    "input_ids": np.array([k.ids for k in cz], dtype=np.int64),
                    "attention_mask": np.array([k.attention_mask for k in cz], dtype=np.int64)})[0]
                e = np.exp(logits - logits.max(axis=-1, keepdims=True))
                for k, sc in zip(cz, e / e.sum(axis=-1, keepdims=True)):
                    found.extend(fp.entities_of(
                        fp.pieces(text, k.ids, k.offsets, k.special_tokens_mask, sc,
                                  token_of=self._tokenizer.id_to_token, unknown_id=self.unknown_id,
                                  subword_prefix=self.subword_prefix),
                        self.labels, lambda v: float(np.mean(np.array(v, dtype=np.float32)))))
            return fp.overlapping(found) if len(kaw) > 1 else found

    ort.InferenceSession, fp.FastPDN = sesja, Mierzony
    warstwy.katalog_fastpdn = lambda: od.INT8 if wariant == "cuda-fp16" else MODELE[wariant]   # fp16 nie ma tokenizera
    warstwy._na_karcie = lambda _f: None        # tu o karcie decyduje wariant, nie program
    print(f"### {wariant}, naraz {naraz}, onnxruntime {ort.__version__}")
    sys.argv = ["odchudzanie.py", "program", "-v"]
    od.main()
    s = warstwy._modele[2].procesor._session
    print(f"   FastPDN: 10 str. {sorted(pomiar['czasy'][-3:])[1]:.2f} s ({pomiar['kawalki']} kawałków), "
          f"wczytanie {pomiar['model']:.1f} s, pierwszy tekst {pomiar['pierwszy']:.2f} s | {s.get_providers()}"
          + (f" | pamięć karty {pamiec_karty_mb()} MB" if karta else ""))
    if profil:
        ile, us = collections.Counter(), collections.Counter()
        with open(s.end_profiling(), encoding="utf-8") as f:
            for z in json.load(f):
                a = z.get("args") or {}
                if z.get("cat") == "Node" and a.get("provider"):
                    ile[a["provider"]] += 1
                    us[a["provider"], a.get("op_name")] += z["dur"]
        print("   węzły wykonane:", dict(ile))
        for (p, op), t in us.most_common(12):
            print(f"      {p:24} {op:28} {t / 1e6:.2f} s")


if __name__ == "__main__":
    main()
