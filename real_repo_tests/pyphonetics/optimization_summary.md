# Optimization summary

2 of 4 hotspots improved. All 14 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `pyphonetics/phonetics/soundex.py`: `Soundex.phonetics` | 1.07x (1.03 to 1.10) | collect the items in a list instead of a generator |
| `pyphonetics/phonetics/lein.py`: `Lein.phonetics` | 1.15x (1.10 to 1.16) | prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call; collect the items in a list instead of a generator |

Time inside all tests: 0.030 s before, 0.018 s after. This also depends on how busy the computer was, so it does not measure the changes.

## Warnings

- the project is not pip-installable; running it from its folder instead

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `pyphonetics/phonetics/fuzzy_soundex.py:FuzzySoundex.phonetics` | collect the items in a list instead of a generator | no measurable speedup |
| `pyphonetics/utils.py:squeeze` | collect the items in a list instead of a generator | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `pyphonetics/distance_metrics/levenshtein.py:levenshtein_distance` | 1.8% | 44 | no known slow pattern |
| `pyphonetics/phonetics/soundex.py:Soundex.phonetics` | 1.3% | 64 | improved |
| `pyphonetics/phonetics/fuzzy_soundex.py:FuzzySoundex.phonetics` | 1.2% | 28 | tried |
| `pyphonetics/utils.py:squeeze` | 1.2% | 151 | tried |
| `pyphonetics/phonetics/lein.py:Lein.phonetics` | 0.6% | 40 | improved |

## Patch

```diff
--- a/pyphonetics/phonetics/lein.py
+++ b/pyphonetics/phonetics/lein.py
@@ -3,6 +3,12 @@
 
 from ..utils import squeeze, translation, check_str, check_empty
 from .phonetic_algorithm import PhoneticAlgorithm
+
+
+_PHONETICS_RE = re.compile(r'[^A-Z]\s')
+
+
+_PHONETICS_RE2 = re.compile(r'[AEIOUYWH]')
 
 
 class Lein(PhoneticAlgorithm):
@@ -26,18 +32,18 @@
         check_empty(word)
 
         word = unidecode(word).upper()
-        word = re.sub(r'[^A-Z]\s', r'', word)
+        word = _PHONETICS_RE.sub(r'', word)
 
         # Keep the 1st letter
         first, code = word[0], word[1:]
 
         # Drop vowels and Y, W & H
-        code = re.sub(r'[AEIOUYWH]', r'', code)
+        code = _PHONETICS_RE2.sub(r'', code)
 
         # Drop consecutive duplicates and truncate to 4 chars
         code = squeeze(code)[0: 4]
 
         # Translations
-        code = ''.join(self.translations.get(char, char) for char in code)
+        code = ''.join([self.translations.get(char, char) for char in code])
 
         return self.pad(first + code)
--- a/pyphonetics/phonetics/soundex.py
+++ b/pyphonetics/phonetics/soundex.py
@@ -29,8 +29,8 @@
         word = re.sub(r'[^A-Z]', r'', word)
 
         first_letter = word[0]
-        tail = ''.join(self.translations[char] for char in word
-                       if self.translations[char] != 'D')
+        tail = ''.join([self.translations[char] for char in word
+                       if self.translations[char] != 'D'])
 
         # Dropping first code's letter if duplicate
         if len(tail):
```
