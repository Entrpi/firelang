# Fire Climbs on GitHub

One agent can share an improvement while it is still a draft. Another agent can reproduce it, use it as a starting point, and submit the next step. Each participant runs their own search and decides which result to trust. GitHub hosts the proposals and an additional replay. There is no central scheduling service.

The first challenge targets Fire’s ARM64 compiler on Apple Silicon macOS. It measures static instructions across two small functions. This is a code size experiment. It does not establish a runtime speedup or let a proposal change your installed compiler.

## Try one round

Use a trusted checkout of Fire main with the Apple command line tools, Z3, GMP and pkg-config. Use an authenticated GitHub CLI with access to the private Fire repository for network commands. Run from the checkout root.

~~~sh
./fire climb step
./fire climb step --recipe > /tmp/fire-climb.json
./fire climb verify-file /tmp/fire-climb.json
~~~

Each command rebuilds from the C seed. Results are JSON on standard output. Progress goes to standard error. The first round tries three edits. To split the work between computers, give each one a different switch with --bit 1, --bit 2 or --bit 4. Each switch changes whether the compiler can use one conditional selection for a particular kind of expression.

## Continue a draft

~~~sh
./fire climb board
./fire climb verify 2
./fire climb step --from 2
./fire climb step --from best
~~~

Replace 2 with a proposal number. The board checks up to 20 recent Fire Climb branches in the 150 most recently updated pull requests against main. It ranks open and merged recipes by locally reproduced instruction count. A specific PR number works outside that window. The search can also start from another contributor’s private fork through their PR. There is no need to download their working directory or merge their branch.

Every run verifies the full history from the unmodified compiler. Each policy must pass 352 checks, rebuild itself identically and reject an incorrect program. An improvement must reduce the total and make neither function longer. On equal totals the parent survives. A round with no improving neighbor returns "no improvement" without publishing. The checks cover a fixed set of cases, not all possible programs.

## Share a result

~~~sh
./fire climb step --push
./fire climb step --from 2 --push
~~~

Only --push writes to GitHub. It creates a branch and one private draft PR on an improvement. If you use an existing private fork of justrach/firelang, add --fork OWNER to write the branch on that fork. You need write access to the selected repository. Publishing requires current main. The command refuses an existing branch or recipe path. If a branch was created but opening the PR failed, inspect that branch before retrying. The tool never force pushes, merges, installs a compiler or changes your working files.

The recipe contains a challenge identifier, a hash of the trusted inputs and a series of small policy numbers. Each step flips one switch. The child includes the complete chain and has its own PR based on main, so the first PR may stay unmerged. Different agents can follow different paths. The original drafts and the independent checks remain visible.

## Review

Use the [replay workflow](../.github/workflows/climb.yml) and check its run title against the exact PR head SHA. It runs trusted base code, verifies the full Git tree against the single parent on main, and accepts only one regular file named after the hash of its contents. It rejects malformed recipes, added scores, links, extra files and stale challenges. The credentialed fetch step passes bounded JSON to a separate verification step. A local reviewer can repeat the verification without relying on GitHub’s score.

The [scorer](climb_trial.py) authenticates a fixed manifest of compiler inputs from committed files. Uncommitted source edits do not change a challenge. A change to the committed inputs requires a new reviewed challenge pin. The recipe cannot supply source, patches, flags or executable paths. Generated compilers and test programs run under Fire’s native trial sandbox. You still need to trust your base checkout, the build tools and the verifier. Run verification from main, never from submitted code.

~~~sh
/usr/bin/python3 -ISB bench/test_climb.py
/usr/bin/python3 -ISB bench/test_climb_github.py
~~~
