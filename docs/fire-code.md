# Fire Code

[Fire](../README.md) · [Fire language and native compiler](language.md) · [Compiler tools and benchmarks](tools.md)

`./firec code` extends [Microsoft FreeHand’s model-facing loop](https://github.com/microsoft/FreeHand/tree/a5e3ebefb17393649549ff855551e4fd74bccadc#the-idea) with named tools, parallel advisers and a JSONL interface. The model picks the strategy and ends a task by replying without tool calls. [Fire](../harness/agent.fire) owns the conversation loop. The [executor](../harness/execution.fire) runs interactive, headless, JSONL and adviser requests through the same provider boundary. Providers propose work; Fire checks the batch, enforces budgets and asks for approval locally. The launcher builds the agent and [file operations](../harness/workspace.fire) with the self-hosted Fire compiler and Apple linker. This native kit targets Apple Silicon macOS and uses system APIs, [system libcurl](../runtime/http.c), `/usr/bin/timeout` and static cJSON (`brew install cjson` to build).

```sh
./firec code --demo        # no key or network; scripted model, real commands
./firec code --demo-tools  # five utilities and Fire navigation; no model or shell tool
./firec code --help
```

The offline demo checks an intentionally broken proof, replaces the earlier exchange with a short summary, then runs [N-queens](../examples/queens.fire). The solver packs occupied columns into a natural number, proves that popping reverses a push, and searches the board by backtracking. Eight queens have 92 solutions, four have 2.

`--demo-tools` uses six fixed **named operations**. `ffd` finds `ring.fire`, `fgrep` locates its requirement, `fdu` measures logical bytes, `fjq` selects `ring`, `fawk` sums a column to 42 and `fnav` locates `next` and its callers. See [examples/tools](../examples/tools/README.md) for standalone usage and limits.

## Choose a profile

```sh
./fire                       # no arguments opens Fire Code (also ./firec); set FIRE_MODEL first
./firec code                 # Normal by default; the packaged command is fire-code
./firec code normal          # full tool kit, starts in Build
./firec code normal --plan   # reads, navigation and checklist only
./firec code base            # direct answers and a single Bash tool
export FIRE_CODE_PROFILE=base  # optional shell default; 'normal' overrides it per run
```

Both profiles use the same provider, budget and approval logic. Choose the profile before other options (`--base` and `--normal` are also accepted). `/tools` lists what's enabled. Normal has 12 tools in Build and 9 in Plan. `/plan` removes shell, edits and writes at dispatch; `/build` restores them with approval. `--plan` and `--build` select Normal even if your shell default is Base; combining either with explicit Base is an error. Base does not build the navigation utilities or let `/build` silently expand the tool set. It is not a sandbox. `-c` uses a separate saved history for Base; Normal retains existing sessions.

Interactive file operations require a `y` for each operation. The same operations work locally **without a model**:

```sh
./firec code tool fnav '{"path":"harness","action":"callpath","query":"agentLoop procWait"}'
./firec code tool fgrep '{"path":"examples/ring.fire","pattern":"requires"}'
./firec code --local <<'END'
/policy baseline
/tool fnav {"path":"harness","action":"context","query":"Tools"}
/policy climb
/tool fnav {"path":"harness","action":"context","query":"Tools"}
/policy reset
/quit
END
```

`fnav` indexes Fire declarations and references locally per query, without a daemon, external index or repository cache. Normal and standalone `fnav` start with **policy 85**, with no training at startup. `context` finds substrings regardless of case and gives extra weight to prefixes and suffixes with matching case. `/policy` shows the active setting, `/policy baseline` selects the original 65, and `/policy reset` restores 85. `./firec code climb` runs a standalone experiment from 65; `/policy climb` applies its validated winner to the current session. Nothing modifies executable memory or persists automatically.

The [Fire hill climber](../examples/tools/nav/climb.fire) varies four two-bit weights: name, prefix, suffix and exact match. It scores the same top-eight retrieval used by `context`. Each unique declaration is a target for its exact name and, when longer than five bytes, its first and last five bytes. Ambiguous fragments count. Each of at most eight rounds tries all legal single-weight ±1 changes and requires a strict gain in first-place hits. Only the selected candidate faces the separate `bootstrap/` compiler corpus; it too must improve. On a fixed snapshot of 249 harness declarations, training went **538 → 559 → 569 of 703** (policies 65 → 81 → 85), and the compiler holdout went **632 → 640 of 706**. Counts change as the sources change. This measures identifier retrieval, not coding success or latency. The build proves the score is bounded by 12, not the correctness of the indexer.

```sh
./firec code package dist/fire-code    # new destination, built from the source checkout
(cd dist/fire-code && shasum -a 256 -c SHA256SUMS)
dist/fire-code/fire-code --demo-tools
dist/fire-code/firec check examples/ring.fire
```

The local, ad-hoc-signed macOS kit includes `firec`, its Z3 library, the native agent, all six tools, example inputs and the training/holdout sources. The native navigation, ranking and offline demo need neither Python nor a model login. Building programs still needs Apple developer tools (and GMP for `nat`). Optional portable compiler, tuning, preview-lab and provider routes retain their normal dependencies. The manifest checks integrity, not publisher identity.

## Direct providers, HTTP/2 and WebSockets

`./firec code --providers` prints the [registry](../harness/routes.fire) offline. A direct route needs **no Graff installation**. Set the named key in your environment and pass the provider's model ID. For example:

```sh
./firec code --provider openai --model gpt-4.1 --http2 -p 'What is an invariant?'
./firec code normal --provider openai --model gpt-4.1 --ws
./firec code base --provider openai-chat --model gpt-4.1 --stream
./firec code --provider anthropic --model "$FIRE_MODEL" --build
```

| Provider ID | Request format | Key at the built-in endpoint |
|---|---|---|
| `openai` (`openai-responses` alias) / `openai-chat` | Responses / Chat Completions | `OPENAI_API_KEY` |
| `anthropic` | Messages | `ANTHROPIC_API_KEY` |
| `google` | Interactions | `GEMINI_API_KEY` |
| `xai` / `xai-chat` | Responses / Chat Completions | `XAI_API_KEY` |
| `codegraff` | Messages for Claude, Responses for GPT-5.6+ and `grok-4.6`, otherwise Chat | `CODEGRAFF_API_KEY` |
| `minimax` | Messages (bearer) | `MINIMAX_API_KEY` |
| `kimi` / `kimi-messages` | Chat Completions / Messages | `KIMI_API_KEY` |
| `deepseek` | Chat Completions | `DEEPSEEK_API_KEY` |
| `openrouter` | Chat Completions | `OPENROUTER_API_KEY` |
| `gateway` | Vercel AI Gateway, Chat Completions | `AI_GATEWAY_API_KEY` |
| `compatible` | Chat Completions at `FIRE_API_URL` | `FIRE_API_KEY` if required |

`FIRE_API_URL` is the **full** endpoint, not a base URL. It overrides a direct route's destination, not its format. Only `FIRE_API_KEY` is read for a different destination; unset `FIRE_API_URL` to use built-in endpoints. Prompts, retained messages and tool results go to that destination. Never put keys in URLs. Without `--provider` or `--model`, an ordinary `FIRE_MODEL` still selects the gateway or your configured Chat Completions endpoint.

Direct HTTPS uses system libcurl to negotiate HTTP/2 via ALPN with HTTP/1.1 fallback. `--http1.1` pins the client to HTTP/1.1. Plain HTTP is loopback only and defaults to HTTP/1.1; use `--http2` for an h2c server that accepts HTTP/2 directly. No redirect following or application-level resends. `/meter` and JSONL report the actual response protocol. The session reuses connections until you switch routes or exit. Direct `--swarm N` requests can multiplex on one HTTP/2 connection when the server permits it. Advisers are non-streaming and have no tools.

`--stream` requests server-sent events on direct routes. Public text appears as it arrives (`delta` events with `--json`); the final `turn` contains the complete answer. Do not append it to the deltas. Only a complete response may propose tools. A truncated stream can leave partial text on screen but cannot dispatch that batch. A provider that returns ordinary JSON instead is decoded normally. The [adapters](../harness/wire.fire) follow [CodeGraff's provider formats](https://github.com/justrach/codegraff/blob/c83c9f462288b415bd680ba10cdecc24604ad644/src/provider.zig) for text and function tools, not hosted tools or multimodal input. Use `openai-chat` or `xai-chat` for the previous Chat Completions behavior. Responses uses `store: false`; Messages caps output at 4,096 tokens. Use a model supporting the selected format.

`--ws` (alias `--websocket`) opts into [OpenAI Responses WebSocket mode](https://developers.openai.com/api/docs/guides/websocket-mode/) for `openai` or `openai-responses` in either profile. Use it instead of an HTTP version flag. Fire streams one response at a time and reuses the socket for follow-ups and tool results. It sends `previous_response_id` and just the new input items when settings and prior history match exactly. Otherwise it sends the full bounded input. Resetting or restarting never resumes a connection. An unsupported upgrade (404, 405, 426 or 501) falls back to HTTP streaming. An immediate `previous_response_not_found` permits one full request within the call budget. Interrupted generations are not replayed. Advisers still use HTTP.

**Prompt caching is separate from transport.** Both profiles send a `prompt_cache_key` by default on direct OpenAI Responses and Chat Completions requests. Like [CodeGraff](https://github.com/justrach/codegraff/blob/c83c9f462288b415bd680ba10cdecc24604ad644/src/cache_affinity.zig), Fire hashes the canonical Git project root locally. Subdirectories and verified linked worktrees share a key across sessions. Outside Git, Fire uses a shared scratch key. Swarm advisers use four separate routing buckets. Set `FIRE_PROMPT_CACHE_KEY` to override the key (1–64 non-secret ASCII letters, digits, `.`, `_`, `-`) or set it to an empty string to omit all Fire cache hints.

For direct OpenAI Responses on GPT-5.6 and later, Fire also requests a 30-minute cache window and marks the end of the stable instructions and tools before conversation history. WebSocket continuations omit the marker; a full resend includes it. Advisers request explicit caching only. `FIRE_OPENAI_CACHE_TTL=12h` requests an experimental longer lifetime for the stable prefix only. Use `FIRE_OPENAI_CACHE_TTL=off` to keep just the routing key if an endpoint rejects these options.

A routing key does not guarantee [cache hits](https://developers.openai.com/api/docs/guides/prompt-caching/): the prompt prefix must match. After several turns, check `/meter` or JSONL `session_cache_read_percent` (cached input tokens divided by all input tokens, rounded down) and `session_uncached_input_tokens`. These fields require complete cache counts and nonzero input. A smaller `last_request_bytes` over WebSockets is not a token discount.

Inside a temporary session, `/providers` lists routes and `/provider ID MODEL` changes routes with fresh history, checklist and meter. `-c` sessions are bound to a provider, model, endpoint and workspace. For compatibility, implicit HTTP routes keep their original slot, separate from explicit `--provider` selections.

## Graff login and model catalog

**Select a [Graff](https://github.com/justrach/codegraff) model** with a recent `graff` CLI on PATH. Fire reads the installed CLI's catalog, not a hard-coded provider list.

```sh
./firec code --models                   # exact provider/model IDs
./firec code --models deepseek          # filter by provider
graff route deepseek/deepseek-chat      # check authentication and billing first
./firec code --model deepseek/deepseek-chat -p 'Explain unsigned overflow.'
./firec code login chatgpt                     # sign in with ChatGPT via Graff if needed
./firec code normal --model chatgpt-new/gpt-6.3-astra
```

Fire delegates ChatGPT sign-in to `graff login chatgpt` and reuses Graff’s saved login. To select Astra for this shell, run `export FIRE_MODEL=chatgpt-new/gpt-6.3-astra`. No API key is needed for this route.

Use `graff login` or `graff key set` to configure other providers. Catalog membership does not guarantee access, valid credentials, or replies in the required JSON format. Run `graff models refresh` and restart Fire to refresh the list. Fire gives the Graff subprocess `HOME` for saved credentials, not arbitrary environment keys. `FIRE_MODEL=graff/provider/model` is equivalent to `--model provider/model`; the original `FIRE_MODEL=chatgpt-new/...` still works. Other `FIRE_MODEL` IDs keep their HTTP meaning.

In a session, `/models [provider]` lists IDs, `/model` shows the current route and `/model provider/model` switches to a Graff route. A switch clears temporary history and the meter **before** the next prompt. Saved sessions cannot switch: restart with `--model provider/model -c` to use that model's own slot. Fire keeps its own agent loop and approvals. Each request sends retained messages on `graff --json` stdin, with Graff tool dispatch disabled, and accepts one JSON answer or tool proposal.

`--model provider/model` without `--provider` still means Graff. `--provider graff` makes that explicit. Graff manages its own transport, so direct HTTP flags do not apply.

To measure prompt reuse, run `python3 bench/code_cache.py dist/fire-code/fire-code --model provider/model` with your packaged binary and Graff model. This makes ten live requests with synthetic inputs and reports cached input tokens separately for follow-ups and for all requests. For a direct provider, pass `--provider anthropic`, `--provider google` or `--provider xai` and use the bare model ID. Add `--swarm 2 --restart --turns 2` to measure two advisers and the coordinator separately, restarting Fire Code between turns (12 requests across two workloads).

To resume an interrupted `-c --swarm 2` turn, resubmit the same prompt with the same settings in the same workspace. In a packaged test against a local mock API, stopping Fire Code after one adviser finished left only two requests on resume: the unfinished adviser and the coordinator. The restored adviser’s `agent_output` reported `reused: true` and zero new tokens. This is a local checkpoint hit, not a provider prompt-cache hit. Requests still in flight at interruption may be repeated.

## Running and resuming Fire Code

```sh
./firec code                               # interactive; type y to approve a command
./firec code -p 'Explain the N-queens problem'  # headless; no file or shell access
```

```sh
# With FIRE_MODEL configured:
./firec code -c                         # start or resume the saved session here
./firec code -c -p 'What did we learn?'  # continue it headlessly
printf 'Explain the difference between check and run.\n' | ./firec code -p -
```

When tools are enabled, Normal defaults to [Code Mode](../harness/codemode.fire). The model can send a short program as the `code` string of one `codemode` call:

```fire
let s := read_file("VERSION");
let n := len(s);
print(n)
```

This returns the byte count, not the file. A later `print(s)` can reuse the same snapshot without another read. Bindings stay in memory and are not restored by `-c`. Run a read-only program without a model using `./fire code --local 'print(line_count(ffd("harness", ".fire")))'` or `/code PROGRAM` in a local session. The six native tools and `read_file` can feed each other or the text helpers. For example, if a single `target.json` under `config` names a symbol in `src`:

```sh
./fire code --local 'let path := trim(ffd("config", "target.json")); emit(fnav("src", "around", trim(fjq(path, ".symbol"))))'
```

`trim` removes surrounding whitespace, including the trailing newline on a path or symbol. The program passes tool output directly, without an exit-status prefix, and stops on failure or truncated tool output. Local programs cannot write files or run shell commands. The individual `./fire code tool NAME JSON` commands still work.

Model and local programs accept up to eight calls in total, including nested calls. Arguments can be JSON strings, decimal digits, bound names or results of other calls. They stop on error without rolling back earlier actions. The usual workspace, approval, Plan and tool-budget rules still apply; `bash` stays a separate tool.

**Offline Code Mode.** Run a snippet with `--eval` or save it as a [script](../examples/codemode/errors.firecode) and run it with `--script`. Add `--stdin` to bind piped text to `input`. Neither command calls a model or gives the script access to workspace tools.

```sh
# Count lines containing “partial def ” in Fire Code's own source.
cat harness/*.fire | ./fire code --eval 'let defs := grep(input, "partial def "); let n := line_count(defs); print(n)' --stdin

# Count error lines and show the first five.
printf 'ok\nerror: A\nerror: B\n' | ./fire code --script examples/codemode/errors.firecode --stdin
```

Both modes share the same [text helpers](../harness/codetext.fire). Nest calls for a single use, as in `print(line_count(grep(input, "error")))`, or bind an intermediate result with `let` to reuse it.

- `grep(text, needle)` keeps each matching line once, including its original line ending. The search is literal, nonempty and single-line.
- `count(text, needle)` counts non-overlapping occurrences of a nonempty string. `line_count(text)` counts lines, including a final line without a newline.
- `lines(text, start, stop)` selects lines and `slice(text, start, stop)` selects bytes. Both start at zero and exclude `stop`. Byte slices cannot split a UTF-8 character.
- `print(value)` adds a newline; `emit(value)` does not.

Offline scripts allow 16 KiB of source, 64 calls, 32 bindings (including `input`) and up to 4 MiB of input text. For full Fire programs, use `./fire run` instead.

Normal's direct Build tools are `bash`, `read_file`, `edit_file`, `write_file`, `todo_write`, `todo_read` and the six native operations above. `/todo` shows the in-memory checklist, cleared on reset, model switch or exit. Interactive file operations require individual approval and are limited to non-hidden, workspace-relative text files up to 16 KiB. An edit replaces one unique span in the last file read and checks for intervening changes; a write creates a new file only. Bash does not have those file restrictions.

Approved commands run in fresh shells in the launch directory. `-p -` reads a multiline task (up to 16 KiB). Final text goes to stdout; activity goes to stderr. In the terminal `/meter` reports requests, tools, last request bytes, reported tokens and elapsed time. Direct provider usage includes prompt and completion tokens when the provider supplies both, even without a total. Cache reads are part of the prompt, never added twice. Missing cache counts display as unknown; totals-only replies still count toward the session total. Tool results also tell the model its current step and requests left. Monetary cost is unknown, not estimated.

`/context` shows the message count, serialized request size and path to the [editable transcript](../harness/context.fire), also available to Bash as `$FIRE_TRANSCRIPT`. It contains a JSON object with an `items` array of messages. The model can prune, shorten or reorder messages itself using an approved command. Keep assistant tool calls and matching results together. Fire reads edits between turns and after each tool batch, preserving the active user request and fresh tool exchange. Invalid edits during a session keep the prior context. The first call of a batch can instead use `remember` to summarize. `/reset` clears context; `/quit` exits.

`/compact` drops earlier history and keeps the latest user turn, including its adviser messages and tool calls with their results. It makes no model call and does not summarize dropped instructions. At the 512 KiB request or checkpoint limit (or 4,096 saved messages), Fire removes old turns and reports the count. With `-c`, Fire drops only the minimum needed to fit, including from the saved transcript. For Graff sessions without `-c`, Fire can drop up to 32 KiB and 256 messages of additional complete turns on overflow so subsequent requests can reuse the same prompt prefix. An oversized active turn is never split: a request that still cannot fit stops locally, and an oversized checkpoint leaves the last saved file in place. These are byte limits, not a provider's token window. Use `/compact` sooner if needed.

By default the transcript is temporary. Use `-c` or `--continue` **from the first invocation** for a saved history. Only one process can use that slot at a time. A separate pending marker covers tool execution through the result checkpoint. On interruption Fire warns before continuing, never automatically replays historical calls, and blocks `--allow-shell` until you resume without it. Check local changes before asking the model to continue; this is not rollback or an exactly-once guarantee. This is terminal-loop compatibility, not a port of FreeHand’s desktop/web UI, snapshots, or provider integrations. Fire retains explicit shell approval and bounded commands.

**There is no shell sandbox.** Only in an isolated, disposable environment, `./firec code --allow-shell -p 'Run the example and explain it'` permits unattended shell execution. See [security limits](../SECURITY.md#fire-code).

## Evolving Fire Code in an offline lab

```sh
./firec code normal --preview tuned    # bundled split, no lab setup (set FIRE_MODEL)
./firec code lab evolve --seed 42       # synthetic logs only; no model or tool calls
# Copy the full Candidate ID from that run, then:
./firec code lab show "$id"             # review the generated .fire and recheck its scores
./firec code --preview "$id"            # opt in for one interactive session (set FIRE_MODEL)
./firec code lab evolve --from "$id"   # use it as a parent, not as trusted code
```

The [lab](../harness/lab/lab.py) needs Apple Silicon macOS, `sandbox-exec`, Node 24, Python 3.9+ and Z3. It evolves only a pure Fire function that divides a **4 KiB** preview between the beginning and end of previously approved shell output. It sees three booleans: did the command fail, and does `error:` occur in the first or last 4 KiB? It cannot see the output itself. The compiler proves the split is bounded, and a fresh isolated Wasm worker evaluates all eight inputs. Syntax and safety checks, scoring and permissions stay outside the search.

The optimizer keeps four parents, mutates branches and crosses trees. To qualify, the finalist must retain every evidence string the parent kept and find additional ones on **both** training and held-out cases. Seed 42 evaluated 38 mutations in five generations. Against `--preview balanced`, it went from 104/128 to 128/128 training markers and 65/80 to 80/80 held-out markers. This measures synthetic evidence retention at equal byte budgets, not coding quality or token savings. Lineage and inactive candidates are in `.fire-build/lab/`.

`--preview tuned` uses the reviewed seed-42 split (`44441174`) without running the lab. On failure it favors the beginning if only that end contains `error:`, balances if both ends do, and otherwise favors the tail. Successes stay balanced. Both presets affect only approved Bash results. For a custom ID the launcher revalidates the policy and uses just eight numbers. No generated code is linked into the native agent. Output over 4 KiB shows an omission marker; output beyond the ordinary 16 KiB capture limit is never available. Omit `--preview` to return to the ordinary capture policy. The lab is isolated; approved Bash commands themselves are **not**. See [security boundaries](../SECURITY.md#offline-evolution-boundary).

## Test the evolving policy on Daytona

From the project root, with local `uv` and `z3`, run:

```sh
uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' \
  python -I -B harness/lab/daytona_check.py
```

Append `--os linux` or `--os windows` to test only one sandbox, or `--local` to exercise the worker transport on this machine without creating a sandbox. For remote runs the [controller](../harness/lab/daytona_check.py) uses `DAYTONA_API_KEY` or asks for hidden terminal input. Use a short-lived key with `write:sandboxes` and `delete:sandboxes`. Never paste keys into a chat, source, command line or logs. [Windows](https://www.daytona.io/docs/en/windows-sandboxes/) requires Tier 3+ and Windows access. Remote use may incur charges.

This runs the **Wasm policy** of each generation on `daytona-small` and `windows-small` in sequence, not the Darwin-specific Fire Code executable. Z3, scoring, mutation and synthetic logs stay local. Only the worker script, generated Wasm batches and (if needed) a checksum-pinned Node runtime go to the private sandboxes. The controller requests blocked outbound traffic, two-minute idle stop, deletion on stop and a six-minute hard expiry. It checks the reported OS and every branch against the local expectation. It requests deletion and waits for destruction in `finally`; check `.fire-build/lab/daytona-*.json` for separate execution and cleanup results. Never promote a candidate based only on a remote reply.

## Parallel advisers and automation

```sh
# Live example: two parallel calls plus one synthesis, with tools disabled.
printf '%s\n' '{"type":"user","text":"Give only the decimal value of (9 XOR 7)."}' | \
  ./firec code --model chatgpt-new/gpt-6.3-astra --swarm 2 \
    --max-model-calls 3 --max-run-tool-calls 0 --json
```

`--swarm N` starts 2–8 independent advisers on the selected model. Each gets the current prompt and a different role, not prior history, files or tools. Fire passes their suggestions to the main agent for synthesis. Each adviser costs one request; leave at least one more for the answer. Set `--max-model-calls` (1–12) and `--max-run-tool-calls` (0–96) before `-c` or `-p`. Limits apply per user input; a tool batch over budget is rejected as a whole.

`--json` reads one user event per line. Stdout carries `agent_output` statuses, `tool_call` proposals (not approval), `context_compacted` counts, `execution_interrupted` warnings and `turn` or `error` results. Results include `provider`, `wire` and, when known, `http_version` for the last direct response. `api_calls` and `tool_calls` are per input; `last_request_bytes` reports serialized bytes. `session_tokens` and `usage_complete` cover this process's session. Graff and HTTP routes expose `session_input_tokens`, `session_cache_read_tokens` and `session_output_tokens` when available. HTTP omits unavailable breakdowns instead of reporting them as zero. File and shell access are denied in JSONL mode. This is a subset of Graff's interface, not protocol parity: no MCP catalog, LSP integration, worktree isolation or autonomous editing workers.

## Compare live token usage

`python3 -B bench/code_tokens.py --model chatgpt-new/gpt-6.3-astra` sends four synthetic tasks through Fire Code and the same four directly to Graff. This uses live inference; check the route first. Both use fresh directories, `--lean`, no tools and one model call, alternating order. The benchmark checks the answers and requires complete usage. Fire sets `--max-run-tool-calls 0 --max-model-calls 1` and uses a compact answer-only prompt plus its transcript and JSON protocol. Direct Graff uses its normal prompt under the same limits. On one run both scored 4/4. Fire used 6,330 input + 36 output = 6,366 total, versus Graff's 7,344 + 20 = 7,364. Fire used 13.6% fewer total tokens, but Graff reported 5,376 cached input tokens versus zero for Fire. That leaves 1,968 uncached input tokens for Graff versus 6,330 for Fire. On a second run before the direct adapters, both again scored 4/4 with the same token totals but **zero** reported cache reads on either side. Median wall time was 2.96 s for Fire via Graff and 2.47 s for direct Graff. This measures short-prompt overhead, not cost, direct HTTP speed or long-session coding quality.

## Compare the offline harness with Zig

Run `python3 -B bench/code.py` on Apple Silicon with Zig 0.17.0. It builds both harnesses before timing, runs two warm-up pairs, then alternates which goes first across six measured pairs. Both must reject the broken proof and produce the exact N-queens counts. The [Zig replay](../bench/code.zig) uses simpler JSON and history than the full Fire demo. Timings include the shell, compiler, linker and search, but **no network or model inference**. This measures the two-command workflow, not raw language speed or agent quality.

On an earlier Apple Silicon run of the Bash-only harness (`python3 -B bench/code.py 10`), Fire Code took 116 ms median and Zig 128 ms. The paired median difference was +1.5 ms for Fire with outliers over three seconds for both: **no clear workflow winner**. The Fire executable shrank from 69,592 to 53,080 bytes; Zig's replay was 461,096 bytes in fast mode and 203,216 with `-O small -fstrip`. These are file sizes, not RAM or complete installations. Fire dynamically links cJSON (89,936 bytes locally); both workflows also invoke the Fire compiler and its dependencies.
