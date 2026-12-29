# Optimization summary

1 of 1 hotspots improved. All 39 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `pycipher/base.py`: `Cipher.a2i` | 3.38x (3.32 to 3.43) | build the constant `arr` once instead of on every call |

Time inside all tests: 0.056 s before, 0.040 s after. This also depends on how busy the computer was, so it does not measure the changes.

## Warnings

- 2 test(s) did not pass reliably on the original code and are ignored

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `pycipher/base.py:Cipher.a2i` | 12.6% | 7519 | improved |
| `pycipher/enigma.py:Enigma.encipher_char` | 1.7% | 260 | no known slow pattern |
| `pycipher/enigma.py:Enigma.subst` | 1.5% | 3654 | no known slow pattern |
| `pycipher/enigma.py:Enigma.apply_rotor` | 0.8% | 1560 | no known slow pattern |

## Patch

```diff
--- a/pycipher/base.py
+++ b/pycipher/base.py
@@ -5,6 +5,11 @@
 Created: 2012-04-28
 '''
 import re
+
+_ARR = {'A':0,'B':1,'C':2,'D':3,'E':4,'F':5,'G':6,'H':7,'I':8,'J':9,'K':10,
+           'L':11,'M':12,'N':13,'O':14,'P':15,'Q':16,'R':17,'S':18,'T':19,'U':20,
+           'V':21,'W':22,'X':23,'Y':24,'Z':25}
+
 
 class Cipher(object):
     def encipher(self,string):
@@ -15,9 +20,7 @@
         
     def a2i(self,ch):
         ch = ch.upper()
-        arr = {'A':0,'B':1,'C':2,'D':3,'E':4,'F':5,'G':6,'H':7,'I':8,'J':9,'K':10,
-           'L':11,'M':12,'N':13,'O':14,'P':15,'Q':16,'R':17,'S':18,'T':19,'U':20,
-           'V':21,'W':22,'X':23,'Y':24,'Z':25}
+        arr = _ARR
         return arr[ch]
 
     def i2a(self,i):
```
