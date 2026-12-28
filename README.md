# Anonimizator dokumentacji medycznej

Program dla Windows, który ukrywa dane osobowe w dokumentach (np. opiniach psychologicznych i kartach leczenia), zanim
trafią do modelu językowego (AI). Działa w całości na komputerze użytkownika: podczas pracy nie łączy się z siecią.

> **Program nie wykrywa wszystkiego.** Na trzech małych, fikcyjnych zbiorach ukrywa 71 z 85, 47 z 48 i 30 z 35 oznaczonych
> danych. Przepuszcza głównie opisy, po których można kogoś rozpoznać (zawód, wyjątkowe zdarzenie, klasa szkolna).
> Na prawdziwej dokumentacji skuteczności nie zmierzono. Przed wysłaniem zawsze przeczytaj wynik.

## Co robi
Na starcie wybiera się metodę:
- **Anonimizacja** – nieodwracalna, bez hasła; wyniki w `2_Dla_AI\ANONIMOWE`.
- **Pseudonimizacja** – odwracalna: dane zastępują znaczniki (`[PACJENT_4821]`), a program przywraca je w odpowiedzi AI.
  - *z sejfem* – stały rejestr osób i oryginały zaszyfrowane AES-256-GCM, klucz z hasła (Argon2id), pendrive'a lub kodu na papierze,
  - *bez sejfu* – powiązania tylko w pamięci, do zamknięcia programu; gotowe dokumenty w `4_Gotowe`.

Formaty: `.docx`, `.txt`, `.md`, `.ods`, `.pdf` (od 0.6), a z zainstalowanym LibreOffice także `.xlsx` i `.doc`. Formatowanie zostaje (poza PDF), metadane
i komentarze są usuwane, tak samo adresy linków i opisy obrazów. Zapomniane hasło: ekran blokady → „Zresetuj hasło” (po 24 h pracy komputera nowy, pusty sejf).

**Cała partia jednym kliknięciem (od 0.7).** Przycisk „⚡ … wszystko jednym kliknięciem” przerabia wszystkie pliki z folderu bez okna sprawdzania. Wyniki nie trafiają do `2_Dla_AI`, tylko do `2_Do_przejrzenia (nieprzejrzane)`. Po partii program pokazuje listę: co gotowe, co ma uwagi (skan, obrazy) i czego nie zapisał (kontrola szczelności, obrazy, błąd). Przeczytane pliki przenosi do `2_Dla_AI` przycisk „Przejrzane”. **Nieprzejrzany plik może zawierać dane, których program nie wykrył.**

**Gdy zapis się nie uda (od 0.8)**, okno sprawdzania zostaje otwarte z Twoimi poprawkami i pokazuje, co przeszkodziło: „Ukryj to i zapisz” usuwa wskazane dane, „Usuń obrazy i zapisz” – obrazy. Dane świadomie odznaczone nie blokują zapisu; program wymienia je i pyta raz.

**Praca w tle (od 0.8).** Odczyt, OCR, wykrywanie, zapis i przywracanie nie zawieszają okna. „Zatrzymaj” przerywa odczyt skanu od razu, a w pozostałych krokach kończy bieżący plik.

Pliki dla AI mają neutralne nazwy (`dokument_001`), a powiązanie z oryginałem zostaje w programie.

**Grafiki** (logo, zdjęcia, pieczątki, znaki wodne) program domyślnie usuwa z wersji dla AI – także z nagłówków i stopek; tekst z pól tekstowych zostaje. Nie wracają w gotowym dokumencie po przywróceniu danych. Opcję można wyłączyć (z sejfem: „Ustawienia”; w pozostałych trybach: pole na ekranie głównym).

**Obrazów (przy wyłączonej opcji), wykresów, SmartArt i osadzonych plików program nie czyta.** Gdy są w dokumencie, pokazuje ich listę i bez potwierdzenia nie tworzy wersji dla AI.

Unieważniony klucz i stare hasło przestają otwierać sejf i jego kopie na dysku. Klucz główny się nie zmienia, więc kto wcześniej
skopiował stary plik rejestru i ma stary klucz, nadal może go otworzyć.

## Skany i OCR
Z PDF powstaje **dokument Worda** z samym tekstem: układ jest uproszczony, a obrazy, pieczątki, podpisy i metadane nie przechodzą.
Strony bez warstwy tekstu (skany) program czyta przez OCR, w całości na komputerze:

- **Surya** na karcie NVIDIA – dokładniejsza, ok. 5 s na stronę, potrzebuje ok. 2,5 GB wolnej pamięci karty,
- **OCR Windows** – gdy Suryi nie ma albo karta jest zajęta; wymaga polskiego pakietu OCR (Ustawienia → Czas i język → Język).
  Na słabych kserokopiach myli się wyraźnie częściej.

**Źle odczytane nazwisko lub numer nie zostanie ukryte**, dlatego dokument ze skanu otwiera okno sprawdzania, a przy pracy jednym kliknięciem trafia na listę „Do przejrzenia” z uwagą.

Modeli Suryi (ok. 2 GB) nie ma w repozytorium ani w paczce programu. Pobiera je i ustawia skrypt:

```bat
py -3.12 pobierz_ocr.py
```

Bez argumentu stawia je w `silniki\\odczyt_skanow\\surya` obok programu uruchamianego ze źródeł. Dla gotowego `.exe` podaj
folder (`py -3.12 pobierz_ocr.py D:\\surya`) i wpisz tę ścieżkę do pliku `ocr_folder.txt` obok `Anonimizator.exe`.
Źródła: [llama.cpp b13731](https://github.com/ggml-org/llama.cpp/releases/tag/b13731),
[wagi Suryi](https://huggingface.co/datalab-to/surya-ocr-2.5-gguf), [surya-ocr](https://pypi.org/project/surya-ocr/).
Wagi Suryi mają zmodyfikowaną licencję OpenRAIL-M z ograniczeniami użycia komercyjnego – przeczytaj ją przed użyciem w firmie.

## Znaczniki i relacje (od 0.5)
Program pilnuje, kto jest kim, żeby AI nie pomyliła osób o wspólnym nazwisku lub imieniu.

| zapis | znaczenie |
|---|---|
| `[PACJENT_4821:D]` | ta sama osoba, inny przypadek: `:D` kogo, `:C` komu, `:B` biernik, `:N` z kim, `:Ms` o kim, `:W` wołacz |
| `[DATA_N0007+2d:2]` | ta sama data co `[DATA_N0007+2d]`, tylko inaczej zapisana w dokumencie |
| `[DATA_N0007+2d]`, `-30d`, `+3m` | odstęp od pierwszego dnia pacjenta: 2 dni później, 30 dni wcześniej, 3 miesiące później |
| `[NAZWISKO_…]` | z dokumentu nie wynika, o którą osobę o tym nazwisku chodzi; program o tym ostrzega |

- „Pani Nowak” i „dr Nowak” trafiają do właściwej osoby według płci i roli. Zdrobnienie („Zosia”, „Zosi”) i zmiana nazwiska nie tworzą nowej osoby.
- Gdy pacjent zgadza się tylko z imienia i nazwiska, program pyta „Ten sam pacjent?”. Odpowiedź „Nie” daje imiennikowi własny znacznik.
- Odstępy między datami są widoczne dla AI, same daty nie.

Czego jeszcze nie rozróżnia:
- dwóch osób o tym samym imieniu i nazwisku w jednym dokumencie (np. matka i córka) – mają jeden znacznik,
- „dr Zieliński” po przywróceniu może wrócić z imieniem („dr Piotr Zieliński”), jeśli program je zna,
- zdrobnienie użyte tylko w odmianie („Zosi”, „Zosią”) i odmieniona miejscowość mogą dostać dwa znaczniki,
- pliki przygotowane wersją 0.4 mają stare znaczniki: przywracanie działa, ale nowe relacje pojawią się po ponownym przygotowaniu.

## Wymagania
- Windows 10/11 x64, ok. 2 GB na dysku i ok. 2,3 GB wolnej pamięci RAM podczas pracy. Po 5 minutach bez pracy modele
  są zamykane i program oddaje prawie całą tę pamięć (od 0.8); przy następnym dokumencie wczytują się same w kilka sekund.
- Karta NVIDIA od GTX 16 / RTX 20 ze sterownikiem 580 lub nowszym przyspiesza wykrywanie. Bez niej program sam liczy na procesorze.
  Model ładuje się na kartę w tle od razu po otwarciu programu (ok. 0,7 GB pamięci karty).

| 10 stron tekstu (Ryzen 5 220, RTX 5050 Laptop) | czas |
|---|---|
| z kartą | ok. 2 s |
| sam procesor | ok. 7 s |

## Jak wykrywa dane
Trafienia kilku warstw się sumują:
1. własne reguły (`anonimizator/wykrywanie.py`): PESEL, NIP, dowód z sumami kontrolnymi, telefon, adres, daty, numery dokumentów, odmiana nazwisk,
2. [polanon](https://pypi.org/project/polanon/) z modelem spaCy `pl_core_news_lg`,
3. [FastPDN](https://huggingface.co/clarin-pl/FastPDN) (CLARIN-PL) w ONNX: float16 na karcie albo int8 na procesorze.

Gdy modele się nie wczytają, program przerywa analizę, zamiast po cichu zejść do samych reguł.

## Kod
| miejsce | rola |
|---|---|
| `start.pyw` | start programu i samokontrola `--sprawdz-modele` |
| `anonimizator/warstwy.py` | modele, wybór karty lub procesora |
| `anonimizator/proces_modeli.py` | modele w osobnym procesie, zamykanym po bezczynności |
| `anonimizator/silnik.py`, `krypto.py` | rejestr osób, zamiana i przywracanie, kontrola szczelności, szyfrowanie |
| `anonimizator/dokumenty.py`, `ods.py`, `konwersja.py` | formaty plików |
| `anonimizator/gui.py`, `praca.py`, `tryby.py`, `reset.py` | okna, praca w tle, tryby pracy, reset hasła |
| `anonimizator/bez_okna.py`, `api.py`, `klient.py`, `kontrakt.py` | praca bez okna: wpięcie w inny program albo API HTTP na tym komputerze (opis na początku `kontrakt.py` i `api.py`) |
| `testy/` | testy na fikcyjnych danych; pełna seria: `py -3.12 testy\wszystkie.py` |
| `porownanie/` | środowisko, fikcyjne korpusy i pomiary skuteczności |

## Uruchomienie ze źródeł
Potrzebny Python 3.12 (x64). Modeli nie ma w repozytorium (są za duże), tworzy je poniższa procedura. Pobiera ona kilka GB.
Polecenia w `cmd`, w folderze projektu:

```bat
py -3.12 -m venv porownanie\venv
porownanie\venv\Scripts\pip install -r porownanie\requirements.txt

rem środowisko z CUDA, które korzysta też z pakietów z venv
py -3.12 -m venv porownanie\venv_gpu
echo %CD%\porownanie\venv\Lib\site-packages> porownanie\venv_gpu\Lib\site-packages\baza.pth
porownanie\venv_gpu\Scripts\pip install -r porownanie\requirements_gpu.txt

rem model FastPDN i jego dwie lżejsze wersje
porownanie\venv\Scripts\python -m polanon.fastpdn --dir modele\fastpdn --revision 0fcce46a197decff51f11a327a6509b9a5e4c95f
porownanie\uruchom.cmd porownanie\odchudzanie.py --int8
porownanie\uruchom_gpu.cmd porownanie\karta.py --fp16

porownanie\uruchom_gpu.cmd start.pyw
```

Build: `py -3.12 zloz_wydanie.py` → `dist\Anonimizator\Anonimizator.exe` i `wydanie\Anonimizator_<wersja>.zip`.
Pomiar skuteczności i czasu: `porownanie\uruchom_gpu.cmd porownanie\odchudzanie.py program -v`.

## Składniki innych autorów
Gotowy program zawiera m.in.: FastPDN (CLARIN-PL, CC BY 4.0; zmiany opisują pliki `modele/*/NOTICE.txt`), spaCy, polanon
i ONNX Runtime (MIT), pypdfium2/PDFium (Apache 2.0 / BSD), Pillow (MIT-CMU), model `pl_core_news_lg` (GNU GPL 3.0) oraz biblioteki NVIDIA CUDA (licencja NVIDIA). Każdy składnik zachowuje własną licencję.

## Licencja
Kod Anonimizatora: [GNU GPL 3.0](LICENSE). Składniki innych autorów zachowują własne licencje.
