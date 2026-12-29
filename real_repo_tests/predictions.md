# Predictions, written before any run (optimizer at commit 9f24599)

Basis: a static scan of which functions the rules would change, and reading those changes.

| Repo | Size | Functions | Rule matches | Predicted improvements |
|---|---|---|---|---|
| more-itertools | small | 280 | 3 | 0 |
| validator.js | medium | 255 | 2 | 0 |
| networkx | large | 2409 | 45 | 0 or 1 |
| commons-csv (extra) | medium | 304 | 0 | 0 |

- more-itertools: `duplicates_everseen` and `classify_unique` keep a list for items that cannot be
  hashed. The set version must raise TypeError, so tests should reject it. `_sample_counted` gains
  almost nothing from a comprehension.
- validator.js: `isWhitelisted` and `isDate` receive strings, not arrays, so the set is never used.
  Risk: `npm run build` or the old mocha 6 / babel setup may not work on Windows.
- networkx: most matches test `x in G` where G is a graph or dict, which is already fast. `all_node_cuts`
  stores sets, which cannot be hashed: must be rejected. `reduce_C` works on tiny tuples, so a set is
  slower. Best chance: `_min_cycle_basis` or `excluded_colors`. In a suite this large few functions reach 2% of total time.
- commons-csv: nothing to change; checks that a real Maven project builds, tests and profiles.
Sun Dec 27 23:37:03 EST 2026

## Added later, before running these two (optimizer with the fixes so far)

- keon/algorithms (984 functions, 34 matches): 1 to 4 improvements. Most likely `fib_recursive`, then `hosoya`,
  `count_paths_recursive` or `combination`: plain recursion without a cache. Set and `enumerate` changes should be
  rejected as not faster, because the test inputs are tiny. Speedup could be 10x or more for fib, small for the rest.
- sqlparse (222 functions, 3 matches): 0 improvements. The queues hold a few items, so a deque gains nothing.
Mon Dec 28 00:07:29 EST 2026

## Before the final runs (lower time limit, so more functions are tried)

- networkx: up to 10 functions tried instead of 1; still 0 to 2 improvements, because most lookups are in graphs or dicts.
- keon/algorithms: `fib_recursive` and `_lcs` again, perhaps `hosoya` and one or two small ones.
- more-itertools, validator.js, sqlparse, commons-csv: still 0.
Mon Dec 28 00:25:47 EST 2026

## Before the last Python rerun (fixture timing bug fixed)

Same predictions as above; keon 2 functions, networkx 0 to 2, the others 0.
Mon Dec 28 01:16:44 EST 2026

## More Python projects (saved before their first run)

Chosen from 48 scanned projects so that each covers a different topic. Basis: the same scan, and reading some of the matched code.

| Repo | Topic | Functions | Rule matches | Predicted improvements | Reason |
|---|---|---|---|---|---|
| flask | web framework | 422 | 0 | 0 | no known slow pattern |
| django-oscar | online shop website | 2231 | 15 | 0 | the lists are short; time goes to the database |
| httpie | command-line app | 522 | 2 | 0 | tiny lists; time goes to HTTP requests |
| python-constraint | puzzle solver | 157 | 5 | 0 | the values searched are dicts, already fast |
| python-chess | chess game | 1419+ | 2 | 0 | lists of at most 8 items |
| icalendar | calendar files | 956 | 2 | 0 | short lists |
| python-qrcode | QR code images | 520 | 1 | 0 or 1 | `Polynomial.__init__` is called very often, but its loop stops early |
| mesa | simulation | 1370 | 10 | 0 | setup code only, not the simulation steps |
| petl | data tables | 986 | 9 | 0 or 1 | wide tables could gain, but test tables have few columns |
| sumy | text summarizer | 239 | 4 | 0 | the words are already in a frozenset |
| pycipher | encryption | 97 | 1 | 0 | direct looping saves only a few percent |
| mingus | music theory | 626 | 1 | 0 | a chord has few notes |
| pelican | static website generator | 349 | 4 | 0 | short lists; time goes to templates and files |
| automathon | automata theory | 51 | 3 | 0 or 1 | larger automata could gain, but tests use small ones |
Mon Dec 28 10:06:53 EST 2026

## Second round, with three new general rules (saved before these runs)

First round, old rules: 0 improvements in all ten projects that finished (flask, pelican, petl, automathon, constraint,
mingus, pychess, pycipher, qrcode, sumy). `icalendar` was stopped because its tests are slow; `mesa`, `httpie` and
`django-oscar` had not started.

New rules: build a constant table once, join lists without `sum`, remember results of pure functions with simple arguments.
The ideas came from slow functions in pycipher, automathon and python-chess, so these three are NOT an independent test.
mistune, astral and faker were added now because a scan shows they match the new rules often.

| Repo | Predicted | Reason |
|---|---|---|
| pycipher | 1 | `Cipher.a2i` builds a 26-entry dict for every letter |
| automathon | 0 or 1 | `flatten_list`: tests use short lists |
| python-chess | 1 or 2 | `normalize_tablename` is called again and again with the same names |
| mingus | 0 to 2 | `int_to_note` builds two lists per call; key lookups repeat |
| mistune | 0 to 2 | small text helpers; repeated only if the test texts repeat |
| astral | 0 to 2 | moon formulas are short, so a cache may not pay |
| faker | 1 to 3 | many tables are built again for every fake value |
| httpie | 0 | network and start-up time dominate |
| django-oscar | 0 | database time dominates |
| flask, pelican, petl, constraint, qrcode, mesa, sumy, icalendar | 0 | few matches in code that takes time |
Mon Dec 28 10:41:53 EST 2026

## Rerun after the setup fixes

Same predictions as in the second round. httpie never started before, so this is its first run.
Mon Dec 28 11:29:41 EST 2026

## Third round: projects picked because the rules match their code (saved before their first run)

Goal: find real projects that do get faster, so this is NOT a random sample. Picked from 36 more scanned projects and earlier scans.

| Repo | Topic | Predicted | Reason |
|---|---|---|---|
| pychord | music chords | 1 or 2 | sharps and flats are worked out again for the same notes |
| rubik (pglass/cube) | Rubik's cube solver | 0 or 1 | `_invert` is called in a double loop, but it is short |
| pygorithm | teaching algorithms | 0 to 2 | constant tables, but tiny tests |
| num2words | numbers to words | 0 to 2 | the matching languages are a small part of the tests |
| humanize | readable numbers | 1 | `scientific` builds a table per call |
| tabulate | text tables | 0 or 1 | small tables per row |
| cron-descriptor | cron schedules to text | 0 | few items |
| chempy | chemistry | 0 or 1 | few substances per reaction |
| utm | map coordinates | 0 | very short functions, a cache does not pay |
| ftfy | repairs broken text | 0 | short text helpers |
| secretpy | encryption | 0 | the "list" is a dict |
| python-barcode | barcodes | 0 | few characters |
| deuces | poker hands | 0 | five cards |
| TheAlgorithms/Python | teaching algorithms | 2 to 5 | plain recursion and constant tables; tested by its doctests |
Mon Dec 28 11:43:50 EST 2026

## Fourth round (saved before the first run of each project; also picked because the rules match)

Third round so far: 0 improvements in 11 projects, although I predicted 1 or 2 for pychord and 1 for humanize.

| Repo | Topic | Predicted | Reason |
|---|---|---|---|
| nashpy | game theory | 0 or 1 | few equilibria per game |
| Axelrod | game theory tournaments | 0 or 1 | queue made from a short text |
| pyformlang | formal languages | 0 | most lookups are in sets already |
| abydos | text similarity | 0 to 2 | seen-lists, but words are short |
| simpleai | AI search | 0 | the lookups are in dicts |
| rubik, python-barcode (rerun after a setup fix) | puzzle, barcodes | 0 or 1, 0 | short lists |
Mon Dec 28 12:39:41 EST 2026

## Fifth round (saved before the first run)

From a GitHub search on 24 topics (286 projects cloned, 46 with tests and rule matches), limited to projects with over 100 stars.

| Repo | Topic | Predicted | Reason |
|---|---|---|---|
| puzpy | crossword files | 1 | checksums and unscrambling repeat the same work |
| spylls | spell checker | 0 | the match searches a text, not a list |
| genxword | crossword maker | 0 | short list |
| Platypus | optimization algorithms | 0 | few weights |
| marcosfede/algorithms | teaching algorithms | 0 to 2 | constant tables and a queue, tiny tests |
| grandalf | graph drawing | 0 | small graphs in the tests |
| PyPokerEngine | poker game engine | 0 or 1 | the deck is searched card by card |
| pycfr | poker AI | 0 or 1 | hands of two to five cards |
| pypoker | poker game | 0 | five cards |
| texasholdem | poker game | 0 | few cards |
| poker | poker hand history | 0 | few players |
| scrapscript | programming language | 0 | very short functions |
| lexrank | text summarizer | 0 or 1 | every character is searched in a list of allowed ones |
| andoma | chess engine | 0 | the match only draws the board |
Mon Dec 28 12:53:55 EST 2026

## Sixth round (saved before the first run; from 14 more search topics)

| Repo | Topic | Predicted | Reason |
|---|---|---|---|
| PyCuber | Rubik's cube solver | 1 or 2 | its search keeps the queue and the visited states in lists |
| python-bitcoinlib | Bitcoin library | 1 | `bech32_polymod` builds a list on every call, but it is short |
Mon Dec 28 13:00:36 EST 2026

## Seventh round (saved before the first run; from 25 more search topics; PyCuber result known: 0)

| Repo | Topic | Predicted | Reason |
|---|---|---|---|
| pylev | text distance | 1 | `classic_levenshtein` is plain recursion |
| korean-romanizer | Korean to Latin letters | 1 | a constant table is built for every word |
| arcanevm | Brainfuck virtual machine | 0 | runs once per program |
| pycrcmanip | file checksums | 0 | called rarely |
| keon/algorithms, new rules | teaching algorithms | 2 to 5 | many small pure functions |
Mon Dec 28 13:18:50 EST 2026

## Eighth round (saved before the runs)

After two more setup fixes (UTF-8 files, `pkg_resources`): django-oscar, spylls and ftfy again (0 each, as before), and
microblog, a small Flask website, for the first time: 0, because its four tests take almost no time.
Mon Dec 28 13:43:24 EST 2026

## Microblog again

The first run stopped because one pinned package cannot be installed on this Python version. Same prediction: 0.
Mon Dec 28 13:53:47 EST 2026

## Large-project reruns

networkx, mesa, icalendar, texasholdem, pycipher and puzpy were run again after the large-project
changes. No new predictions were made; the reports compare the results with the predictions above.
`icalendar` and `texasholdem`, stopped by us earlier because they were slow, finished this time.

## Ninth round: new rules (saved before the runs)

Nine new or wider Python rules were designed from the slow functions of the projects above, without AI. So the first
table is not independent evidence. The projects in the second table were not used to design the rules. They were chosen
because their code can be tested and, for most, matches a rule.

| Tested before | Improved before | Predicted now | Reason |
|---|---|---|---|
| keon | 2 | 3 to 4 | `pow(a, i) % n` takes 44% of the time |
| pychord | 0 | 1 to 2 | the same intervals are parsed again and again |
| lexrank | 0 | 1 to 3 | small text functions with generators |
| networkx | 1 | 2 | `_hurwitz_zeta` is called with the same numbers |
| python-qrcode | 0 | 0 to 1 | `interp_color` uses a generator |
| python-chess | 0 | 0 to 1 | a generator in `__contains__` |
| faker | 0 | 0 to 1 | tables of weights are built on every call |
| scrapscript, pyformlang, cron-descriptor, python-bitcoinlib | 0 | 0 to 1 | small parts of the time |

| New project | Topic | Predicted | Reason |
|---|---|---|---|
| stdnum | ID and bank numbers | 1 | `clean` is called for every number |
| textstat | text readability | 0 to 2 | regular expressions on every call |
| pyphonetics | words by sound | 0 to 2 | the same, but very small tests |
| geohash | map locations | 0 to 1 | a table inside a loop |
| hashids | short IDs | 0 to 1 | generators |
| textdistance | text comparison | 0 to 1 | generators |
| usaddress | postal addresses | 0 to 1 | regular expressions on every call |
| pynmea2 | GPS messages | 0 to 1 | one regular expression |
| lark | parsers for languages | 0 to 1 | generators in a large project |
| pymarkdown | Markdown | 0 to 1 | regular expressions on every call |
| bigtree | tree structures | 0 to 1 | generators |
| inflect, convertdate, prettytable | English words, calendars, tables | 0 | few matches |
Mon Dec 28 23:30:03 EST 2026

The runs were restarted before any result, after making the set rule safer. Predictions unchanged.
Tue Dec 29 00:39:16 EST 2026

## Tenth round (saved before the runs)

Result of the ninth round: 0 of the 11 new projects that could be tested improved. The optimizer changed after it: changes
that can give a large gain are tried first, and more test packages are found.

More projects that were not used to design the rules, chosen because a rule matches somewhere in their code and they have
tests. Predicted: 1 to 3 of these 16 improve, because most matches are in functions that take little time.
automata, boltons, jinja, knapsack, pygraph, pyeda, pydatastructs, treelib, wikitextparser, cookiecutter, pyparsing,
textblob, thefuck, prefixspan, bigtree (again), pyphonetics (again).
networkx again: 2.
Tue Dec 29 03:48:24 EST 2026
Correction before the runs: prefixspan has no tests, so anytree takes its place. The folder knapsack holds python-fire.

Result of the tenth round: 2 of the 16 improved (pyparsing, pyphonetics). networkx: 2 functions.
Afterwards pycipher, puzpy and TheAlgorithms/Python were run again with the final version, without new predictions.
