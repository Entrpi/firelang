# Fire in GitHub Linguist — private draft

Keep this repository private. The editor grammar alone does not register Fire on GitHub.

## Before submitting

- **Usage is unverified.** For a multi-file extension, [Linguist requires](https://github.com/github-linguist/linguist/blob/main/CONTRIBUTING.md#language-extension-and-filename-usage-requirements) at least **2,000 public files indexed in the last year**, excluding forks. The PR template asks for hundreds of repositories. Check [GitHub Code Search](https://github.com/search?type=code&q=NOT+is%3Afork+path%3A*.fire), narrow with Fire syntax if needed, and inspect random hits across unrelated owners and repositories. Unrelated `.fire` formats don't count; maintainers may exclude dominant owners.
- **Publication and licensing need approval.** Obtain permission to publish the grammar separately from this repository under a [permitted grammar license](https://github.com/github-linguist/linguist/blob/main/vendor/licenses/config.yml). Confirm rights, license and required notices for each sample before contributing it publicly to Linguist. Do not assume private code is MIT-licensed.

## Sample candidates

- `examples/tools/core/awk.fire`: checked Fire field projection and reduction with recursive parsing, preconditions, atomic state updates, and overflow checks. Prefer this over tutorial snippets.
- `examples/buffer_contracts.fire`: refinement types, ownership, parallel mapping and postconditions in one short image-processing routine.
- `bench/bounce.fire`: recursive simulation and proofs. Use only after reviewing the adaptation and preserving the upstream notice in `bench/bounce.md`.

Keep `examples/ring.fire` for local highlighting checks; it doubles as the README tutorial.

## Eventual public PR

1. Recheck [Adding a language](https://github.com/github-linguist/linguist/blob/main/CONTRIBUTING.md#adding-a-language). In a separate Linguist checkout, run `script/bootstrap` and add this entry alphabetically to `lib/linguist/languages.yml`. `tm_scope` must match `scopeName` in `editor/syntaxes/fire.tmLanguage.json`.

   ```yaml
   Fire:
     type: programming
     extensions:
     - ".fire"
     tm_scope: source.fire
     ace_mode: text
   ```

2. Run `script/add-grammar <approved-public-grammar-repo-URL>`. Put approved, non-tutorial samples small enough for full diff display in `samples/Fire/`. If another language also claims `.fire`, provide at least two `.fire` samples per language and consider a disambiguation heuristic.
3. Generate `language_id` with `script/update-ids`. Add detection coverage in `test/test_blob.rb`. Run `bundle exec rake test` and `bundle exec script/cross-validation --test`.
4. Complete the [new-language PR template](https://github.com/github-linguist/linguist/blob/main/.github/PULL_REQUEST_TEMPLATE.md) with usage search links, public grammar URL, each sample's license and public source where available. If proposing an optional color, include its rationale. Never link private sources.
