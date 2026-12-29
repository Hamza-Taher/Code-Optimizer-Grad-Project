# Optimization summary

No change was kept (0 hotspots tried).


## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `texasholdem/game/game.py:TexasHoldEm.take_action` | 10.2% | 380007 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm.player_bet_amount` | 3.8% | 2532983 | no known slow pattern |
| `texasholdem/evaluator/evaluator.py:evaluate` | 3.8% | 688254 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm.chips_to_call` | 3.3% | 2476531 | no known slow pattern |
| `texasholdem/card/card.py:prime_product_from_hand` | 2.3% | 1504265 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm._betting_round` | 1.6% | 512876 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm.start_hand` | 1.5% | 108629 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm._player_post` | 1.4% | 456491 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm.player_iter` | 1.4% | 5767646 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm._get_pot` | 1.3% | 7694393 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm._prehand` | 1.2% | 108629 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm.copy` | 0.9% | 88097 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm.validate_move` | 0.9% | 1203357 | no known slow pattern |
| `texasholdem/game/game.py:Pot.chips_to_call` | 0.8% | 3421242 | no known slow pattern |
| `texasholdem/game/game.py:TexasHoldEm.__init__` | 0.7% | 89337 | no known slow pattern |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `texasholdem/card/card.py:card_strings_to_int`: build `bhand` with a list comprehension
- `texasholdem/game/history.py:History._check_unique_cards`: join the lists in one pass instead of with `sum`
