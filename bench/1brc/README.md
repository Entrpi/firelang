# One Billion Row Challenge

[The task](https://github.com/gunnarmorling/1brc): read lines like `Hamburg;12.0`, then print the least, the mean and the largest temperature of each name, sorted by name. `1brc.fire` is ordinary checked Fire: no C helper, no assembly, no `--system`. Its imports are `runtime/os.c` and `runtime/heap.c`.

```sh
./firec build --release bench/1brc/1brc.fire -o 1brc && ./1brc measurements.txt
python3 -B bench/check_1brc.py                        # against an exact Python version; CI runs this
python3 -B bench/1brc/run.py --blood PATH/TO/blood    # against C, Rust and Blood
```

The C, Rust and Blood programs that `run.py` compares with, and the generator of the file, are those of [Blood's repository](https://github.com/anomalyco/blood/tree/main/bench/1brc). They are not copied here.

## How it works

`parRows` gives each segment of the mapped file a table of its own. One thread adds the tables, sorts the names and prints. The loop over the rows works on three places of the file in turn, so that the processor can overlap them, and stays in registers. It compares names up to 31 bytes exactly and without a jump that depends on their length. Longer names, and names with the byte 0xbb, take a slower way.

Limits: at most 12,000 different names, else exit status 2. The challenge has at most 10,000.
