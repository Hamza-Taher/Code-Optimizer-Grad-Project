# Optimization summary

No change was kept (0 hotspots tried).


## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `pynmea2/nmea_utils.py:datestamp` | 6.3% | 24 | no known slow pattern |
| `pynmea2/nmea.py:NMEASentence.parse` | 1.7% | 212 | no known slow pattern |
| `pynmea2/nmea.py:NMEASentence.__getattr__` | 0.6% | 700 | no known slow pattern |
| `pynmea2/nmea.py:NMEASentence.checksum` | 0.6% | 245 | not tried |
