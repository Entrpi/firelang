# Tokens per snippet

How many tokens does a model need until a small program is right, in Fire, Rust, Zig, Go and [Blood](https://github.com/anomalyco/blood)? Speed and correctness benchmarks do not show that price, and whoever lets agents write code pays it for every change.

`snippets.py` has twelve everyday programs of 10 to 60 lines (sum the lines, count words, check a configuration file and so on), each with a Python reference and fixed tests. A model gets the text, one tool that builds a program and runs all its tests, and the documentation of the language. It works through the snippets one after the other until each passes.

## Rules, fixed before the first measurement

1. The snippets were written and committed before any model saw them and before the compiler changes that this benchmark is meant to judge. No snippet is changed or dropped for how a language does on it.
2. The number is the **output tokens** that the API reports for the model's messages, thinking included, from the first message to the last. `count.py` reads them from the logs. Nothing is estimated, and code size is not a stand-in for it.
3. A snippet that is given up counts as unsolved, and its tokens stay in the total.
4. The prompt is the same for every language and does not mention that tokens are counted.
5. One model with one language is one run. The three models are called small, medium and large.
6. Fire runs twice more: once **without documentation**, with only the files that `fire ainit` puts into a new project ("day 0"), and again after compiler changes. The other languages are in the training data of the models, Fire is not; that is a real disadvantage and not corrected for.
7. The library, the guide and the help of the compiler were written after the first runs with Fire, so the twelve snippets are the set they were developed on. The number that counts for them is that of a **second set of twelve**, written by a model that saw only `snippets.py`. Its author was asked not to describe it, and nobody who works on Fire opened it before the measurement. The SHA-256 of that file is `e0e764e205c3270c43c1c926e074778c94670873a59f1455fc150fa1a58d72dc`; compiler, library and guide are those of the commit that adds this line.

## Not claimed

One run per model and language, so chance matters: do not read anything into differences under 20%. The authors work on Fire. Rattle compiles Rust, so its number is that of Rust.

## Running it

```sh
python3 bench/tokens/snippets.py --check          # the references on their own tests
python3 bench/tokens/snippets.py                  # the text for the model
python3 bench/tokens/attempt.py NAME SOURCE       # in a run folder with run.json, {"lang": "fire"}
python3 bench/tokens/count.py RUNS LOGS --json report.json
```
