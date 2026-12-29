"""Time the optimized functions in two copies of a repository, without using the optimizer.

    python real_repo_tests/compare.py PROJECT ORIGINAL_FOLDER OPTIMIZED_FOLDER

PROJECT is faker, keon, networkx, puzpy, pychord, pycipher, pyparsing, pyphonetics, python-chess,
python-qrcode or thealgorithms.
"""
import subprocess
import sys
from pathlib import Path

KEON = """
from importlib import import_module
fib = import_module("algorithms.dynamic_programming.fib").fib_recursive
distance = import_module("algorithms.string.min_distance").min_distance
show("primitive roots of 1009", lambda: import_module("algorithms.math.diffie_hellman_key_exchange")._find_primitive_root(1009))
show("fib_recursive(30)", lambda: fib(30))
show("min_distance (12 letters)", lambda: distance("abAlgocrithmf", "Algorithmmd"))
"""
NETWORKX = """
import sys
sys.modules["scipy.special"] = None  # with SciPy, networkx does not use the improved function
import networkx as nx
show("LFR benchmark, 250 nodes", lambda: sorted(map(sorted, nx.LFR_benchmark_graph(
    250, 3, 1.5, 0.1, average_degree=5, min_community=20, seed=10).edges)))
for n in (100, 300, 1000):
    show(f"random graph, {n} nodes", lambda: sorted(map(sorted, nx.extended_barabasi_albert_graph(n, 3, 0.3, 0.3, seed=7).edges)))
"""
PYCIPHER = """
import warnings
warnings.simplefilter("ignore")
import pycipher
text = "THEQUICKBROWNFOXJUMPSOVERTHELAZYDOG" * 150
show("Enigma, 5,250 letters", lambda: pycipher.Enigma().encipher(text))
show("Caesar, 52,500 letters", lambda: pycipher.Caesar(3).encipher(text * 10))
"""
PUZPY = """
import importlib.metadata
importlib.metadata.version = lambda name: "0"  # the copy is not installed
from pathlib import Path
import puz
files = [p.read_bytes() for p in sorted(Path(sys.argv[1], "testfiles").glob("*.puz"))]
def open_and_save(data):
    try:
        return puz.load(data).tobytes()
    except puz.PuzzleFormatError as error:  # one test file is broken on purpose
        return str(error)
show(f"open and save {len(files)} files", lambda: [open_and_save(f) for f in files])
"""
PYCHORD = """
from pychord import Chord, find_chords_from_notes
roots = "C Db D Eb E F Gb G Ab A Bb B".split()
kinds = ["", "m", "7", "maj7", "m7", "9", "m9", "13", "sus4", "add9", "dim7", "m7-5"]
show("notes of 2,880 chords", lambda: [Chord(r + k).components() for _ in range(20) for r in roots for k in kinds])
show("name 100 chords", lambda: [str(find_chords_from_notes(["A", "C", "E", "G"])) for _ in range(100)])
"""
CHESS = """
import chess.syzygy
show("names of all 6-piece tables", lambda: list(chess.syzygy.tablenames(piece_count=6)))
"""
QRCODE = """
from qrcode.image.pure import _palette
show("3,000 color palettes", lambda: [tuple(_palette((255, 255, 255, 255), (9, 40, 90, i % 200 + 20))) for i in range(3000)])
"""
FAKER = """
from faker import Faker
def many(locale, name):
    fake = Faker(locale)
    fake.seed_instance(1)
    return [getattr(fake, name)() for _ in range(30000)]
show("30,000 barcodes", lambda: many("en_US", "upc_e"))
show("30,000 Dutch license plates", lambda: many("nl_NL", "license_plate"))
"""
PYPARSING = """
import pyparsing
unicode = sys.modules["pyparsing.unicode"]
characters = unicode.unicode_set.__dict__["_chars_for_ranges"].fn
names = "Latin1 LatinA Greek Cyrillic Chinese Japanese Hangul Arabic".split()
show("letters of 8 alphabets x 10", lambda: [characters(getattr(pyparsing.pyparsing_unicode, n)) for _ in range(10) for n in names])
"""
PYPHONETICS = """
import types
sys.modules["unidecode"] = types.SimpleNamespace(unidecode=str)  # only removes accents, and these words have none
from pyphonetics import Lein, Soundex
words = "Rupert Robert Ashcraft Tymczak Pfister Honeyman Washington Jefferson".split() * 5000
show("Soundex, 40,000 words", lambda: [Soundex().phonetics(w) for w in words])
show("Lein, 40,000 words", lambda: [Lein().phonetics(w) for w in words])
"""
THEALGORITHMS = """
from strings.edit_distance import edit_distance
show("edit_distance, 6 letters", lambda: edit_distance("GATTIC", "GALTIC"))
show("edit_distance, 9 letters", lambda: edit_distance("ALGORITHM", "LOGARITHM"))
"""
SETUP = """
import hashlib, sys, time
sys.path.insert(0, sys.argv[1])
def show(name, call):
    start = time.perf_counter()
    result = call()
    seconds = time.perf_counter() - start
    print(name, seconds, hashlib.md5(repr(result).encode()).hexdigest(), sep="\\t")
"""


def measure(code: str, folder: str) -> list[list[str]]:
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", SETUP + code, str(Path(folder).resolve())],
                          capture_output=True, text=True)
    if done.returncode:
        sys.exit(done.stderr)
    return [line.split("\t") for line in done.stdout.splitlines()]


def main() -> None:
    codes = {"keon": KEON, "networkx": NETWORKX, "pycipher": PYCIPHER, "puzpy": PUZPY,
             "thealgorithms": THEALGORITHMS, "pychord": PYCHORD, "python-chess": CHESS, "python-qrcode": QRCODE,
             "faker": FAKER, "pyparsing": PYPARSING, "pyphonetics": PYPHONETICS}
    if len(sys.argv) != 4 or sys.argv[1] not in codes:
        sys.exit(__doc__)
    # Take turns in new processes and keep the best time of each, so a busy moment does not count.
    runs = [[measure(codes[sys.argv[1]], folder) for folder in sys.argv[2:]] for _ in range(7)]
    before, after = ([min(calls, key=lambda call: float(call[1])) for calls in zip(*side)] for side in zip(*runs))
    print(f"{'Call':<28}{'Before':>12}{'After':>12}{'Speedup':>10}  Same result")
    for (name, old, old_hash), (_, new, new_hash) in zip(before, after):
        old, new = float(old), float(new)
        print(f"{name:<28}{old * 1000:>9.2f} ms{new * 1000:>9.2f} ms{old / new:>9.2f}x  {'yes' if old_hash == new_hash else 'NO'}")


if __name__ == "__main__":
    main()
