# Optimization summary

No change was kept (5 hotspots tried).


## Warnings

- could not install requirements-dev.txt
- could not install requirements-test.txt
- 91 test(s) did not pass reliably on the original code and are ignored
- 834 test file(s) could not be loaded: abydos/distance/__init__.py, abydos/distance/_aline.py, abydos/distance/_ample.py, abydos/distance/_anderberg.py, abydos/distance/_andres_marzo_delta.py

## Slow functions without an automatic fix

- `abydos/util/_data.py:download_package`
- `abydos/phonetic/_beider_morse.py:BeiderMorse._phonetic`
- `abydos/phonetic/_beider_morse.py:BeiderMorse._apply_final_rules`
- `abydos/phonetic/_phonet.py:Phonet.encode.<locals>._initialize_phonet`
- `abydos/stemmer/_porter2.py:Porter2.stem`
- `abydos/phonetic/_phonet.py:Phonet.encode`
- `abydos/stemmer/_snowball_dutch.py:SnowballDutch.stem`
- `abydos/stemmer/_snowball_german.py:SnowballGerman.stem`
- `abydos/stemmer/_schinke.py:Schinke.stem_dict`
- `abydos/util/_data.py:list_available_packages`
- `abydos/phonetic/_beider_morse.py:BeiderMorse.encode`
- `abydos/stemmer/_lovins.py:Lovins.stem`
