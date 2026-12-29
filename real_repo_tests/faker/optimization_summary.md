# Optimization summary

4 of 23 hotspots improved. All 2754 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `faker/providers/barcode/en_US/__init__.py`: `Provider._upc_ae` | 1.09x (1.06 to 1.12) | build the constant `weights` once instead of on every call; collect the items in a list instead of a generator |
| `faker/providers/ssn/pt_BR/__init__.py`: `Provider.rg` | 1.04x (1.02 to 1.07) | collect the items in a list instead of a generator |
| `faker/providers/automotive/__init__.py`: `Provider.license_plate` | 1.03x (1.02 to 1.04) | prepare the regular expression once instead of looking it up on every call |
| `faker/providers/automotive/nl_NL/__init__.py`: `Provider.license_plate_car` | 1.06x (1.05 to 1.06) | prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call |

## Warnings

- 17 test(s) are skipped on this machine, so they check nothing

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `faker/providers/barcode/__init__.py:Provider._ean` | build the constant `weights` once instead of on every call; build the constant `weights` once instead of on every call; collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/bank/__init__.py:Provider.iban` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/ssn/ko_KR/__init__.py:checksum` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/utils/checksums.py:luhn_checksum` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/ssn/es_VE/__init__.py:rif_check_digit` | collect the items in a list instead of a generator; remember results of `rif_check_digit`, which depend only on its arguments | no measurable speedup |
| `faker/providers/isbn/isbn.py:ISBN13._check_digit` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/barcode/en_US/__init__.py:Provider.upc_e` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/proxy.py:UniqueProxy._make_hashable` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/isbn/isbn.py:ISBN10._check_digit` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/ssn/ro_RO/__init__.py:ssn_checksum` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/ssn/es_ES/__init__.py:Provider.nuss` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/ssn/ro_RO/__init__.py:Provider.ssn` | build the constant `ssn_table` once instead of on every call | no measurable speedup |
| `faker/providers/bank/__init__.py:Provider.bban` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `faker/providers/ssn/en_GB/__init__.py:Provider.vat_id` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/bank/no_NO/__init__.py:Provider.bban` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/company/pt_BR/__init__.py:Provider.company_id` | collect the items in a list instead of a generator | no measurable speedup |
| `faker/providers/address/en_CA/__init__.py:Provider._postcode_replace` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `faker/providers/profile/__init__.py:Provider.profile` | look up in a set instead of scanning the list `fields` | no measurable speedup |
| `faker/providers/passport/__init__.py:Provider.passport_number` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `faker/providers/__init__.py:BaseProvider.numerify` | 6.7% | 108925 | no known slow pattern |
| `faker/generator.py:Generator.add_provider` | 4.2% | 30925 | no known slow pattern |
| `faker/providers/__init__.py:BaseProvider.random_elements` | 2.5% | 657041 | no known slow pattern |
| `faker/providers/__init__.py:BaseProvider.lexify` | 2.0% | 53473 | no known slow pattern |
| `faker/providers/lorem/__init__.py:Provider.get_words_list` | 1.8% | 303159 | no known slow pattern |
| `faker/proxy.py:Faker.__getattribute__` | 1.8% | 1353288 | no known slow pattern |
| `faker/providers/lorem/__init__.py:Provider.sentence` | 1.7% | 137943 | no known slow pattern |
| `faker/utils/distribution.py:choices_distribution` | 1.2% | 658210 | no known slow pattern |
| `faker/providers/barcode/__init__.py:Provider._ean` | 1.0% | 36044 | tried |
| `faker/generator.py:Generator.parse` | 1.0% | 52397 | no known slow pattern |
| `faker/proxy.py:Faker.__getattr__` | 1.0% | 400649 | no known slow pattern |
| `faker/providers/__init__.py:BaseProvider.random_digit` | 0.9% | 998547 | no known slow pattern |
| `faker/providers/lorem/__init__.py:Provider.text` | 0.8% | 9935 | no known slow pattern |
| `faker/generator.py:Generator.set_formatter` | 0.8% | 987481 | no known slow pattern |
| `faker/providers/color/color.py:RandomColor.get_color_info` | 0.7% | 277383 | no known slow pattern |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `faker/providers/ssn/en_US/__init__.py:Provider.invalid_ssn`: look up in a set instead of scanning the list `itin_group_numbers`
- `scripts/check_test_class_order.py:check_file`: look up in a set instead of scanning the list `underscore_names`; look up in a set instead of scanning the list `test_names`

## Patch

```diff
--- a/faker/providers/automotive/__init__.py
+++ b/faker/providers/automotive/__init__.py
@@ -37,6 +37,9 @@
     return res
 
 
+_LICENSE_PLATE_RE = re.compile(r"\?")
+
+
 class Provider(BaseProvider):
     """Implement default automotive provider for Faker."""
 
@@ -44,11 +47,7 @@
 
     def license_plate(self) -> str:
         """Generate a license plate."""
-        temp = re.sub(
-            r"\?",
-            lambda x: self.random_element(ascii_uppercase),
-            self.random_element(self.license_formats),
-        )
+        temp = _LICENSE_PLATE_RE.sub(lambda x: self.random_element(ascii_uppercase), self.random_element(self.license_formats))
         return self.numerify(temp)
 
     def vin(self) -> str:
--- a/faker/providers/automotive/nl_NL/__init__.py
+++ b/faker/providers/automotive/nl_NL/__init__.py
@@ -2,6 +2,12 @@
 import string
 
 from .. import Provider as AutomotiveProvider
+
+
+_LICENSE_PLATE_CAR_RE = re.compile(r"\%")
+
+
+_LICENSE_PLATE_CAR_RE2 = re.compile(r"\@")
 
 
 class Provider(AutomotiveProvider):
@@ -56,14 +62,10 @@
     def license_plate_car(self) -> str:
         """Generate a license plate for cars."""
         # Replace % with license_plate_prefix_letters
-        temp = re.sub(
-            r"\%",
-            self.random_element(self.license_plate_prefix_letters),
-            self.random_element(self.license_formats),
-        )
+        temp = _LICENSE_PLATE_CAR_RE.sub(self.random_element(self.license_plate_prefix_letters), self.random_element(self.license_formats))
 
         # Replace @ with license_plate_prefix_letters_format_8
-        temp = re.sub(r"\@", self.random_element(self.license_plate_prefix_letters_format_8), temp)
+        temp = _LICENSE_PLATE_CAR_RE2.sub(self.random_element(self.license_plate_prefix_letters_format_8), temp)
 
         return self.bothify(temp, letters=string.ascii_uppercase)
 
--- a/faker/providers/barcode/en_US/__init__.py
+++ b/faker/providers/barcode/en_US/__init__.py
@@ -5,6 +5,9 @@
 
 from .. import PrefixType
 from .. import Provider as BarcodeProvider
+
+
+_WEIGHTS = [3, 1, 3, 1, 3, 1, 3, 1, 3, 1, 3]
 
 
 class Provider(BarcodeProvider):
@@ -140,11 +143,11 @@
             code = base_[:5] + [0] * 4 + base_[-1:]
 
         code.insert(0, number_system_digit)
-        weights = [3, 1, 3, 1, 3, 1, 3, 1, 3, 1, 3]
-        weighted_sum = sum(x * y for x, y in zip(code, weights))
+        weights = _WEIGHTS
+        weighted_sum = sum([x * y for x, y in zip(code, weights)])
         check_digit = (10 - weighted_sum % 10) % 10
         code.append(check_digit)
-        return "".join(str(x) for x in code)
+        return "".join([str(x) for x in code])
 
     def upc_a(
         self,
--- a/faker/providers/ssn/pt_BR/__init__.py
+++ b/faker/providers/ssn/pt_BR/__init__.py
@@ -64,7 +64,7 @@
         # entirely and forced the eight digits to be distinct, neither of which
         # is a property of a real RG number.
         digits = self.generator.random.choices(range(10), k=8)
-        checksum = sum(i * digits[i - 2] for i in range(2, 10))
+        checksum = sum([i * digits[i - 2] for i in range(2, 10)])
         last_digit = 11 - (checksum % 11)
 
         if last_digit == 10:
```
