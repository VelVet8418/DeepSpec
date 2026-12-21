# DeepSpec eval dataset conversion checks

This offline source subset covers the interaction between [#100](https://github.com/deepseek-ai/DeepSpec/pull/100) and [#101](https://github.com/deepseek-ai/DeepSpec/pull/101). Extract the archive to a new writable folder. Run from that folder with Python 3.10 or later.

```sh
python -I -B -S -X utf8 reproduce.py
```

The runner verifies its fixed inputs, creates a fresh run directory, and checks four converter versions in separate Python processes. No Git, account, network, third-party package, GPU, model or download is required. The synthetic JSONL files stay in that directory. Remove nothing to rerun. The summary is written to the path printed at the end.

## What should happen

Each variant runs the same five test methods. The runner verifies the exact set of expected failures. A PASS at the end means the differences were reproduced. Each variant also runs ten local scenarios through the converter's main function.

| Source | Tests passed | Stop at a positive row boundary | Clean up unsuccessful output |
| --- | ---: | --- | --- |
| Base | 1/5 | No | No |
| #100 | 3/5 | Yes | No |
| #101 | 3/5 | No | Yes |
| Both | 5/5 | Yes | Yes |

One synthetic user conversation occupies each of six LiveCodeBench-style shards. The local substitute for the download function returns a file path or raises a simulated read error. Parsing, formatting, command-line arguments, writing and validation use the real converter. Two forms of failure affect the second shard. The first has invalid JSON and the second simulates an unavailable shard.

- With a limit of 1, only the first shard is needed. Check whether the converter tries to load shard 2.
- With a limit of 2 or no limit, failure is in range. After repair, check whether the same output path can be used again. Each successful output is compared byte for byte with the expected conversation turns in the original order. Another run must refuse to overwrite it.
- With a zero or negative limit, the checks retain the current lazy validation and first read for valid inputs. An invalid split still raises an error before any file lookup.

The output cleanup is best effort. It discards partial rows on ordinary errors. It does not provide atomic publication, recovery after forced termination or a guarantee against a concurrent rename. There is no measurement of model throughput here.

## Provenance

- [Base](https://github.com/deepseek-ai/DeepSpec/tree/005e03b81cec38b7da6399833d609ee89a2587f2)
- [Row limit revision](https://github.com/VelVet8418/DeepSpec/tree/8515eddcdefc31f4dbdbd4cebd9a47266d029b4c)
- [Retry revision](https://github.com/VelVet8418/DeepSpec/tree/c033f0dd0c322166133e2ba84c1816fcb510a232)
- The both directory is a local three-way merge of the above converter files, not an upstream release. It has SHA-256 `8945db7396864eabad1d4fee738a9f50c052d0e5c83b5d94c1c5bcc3b5351872`.
- The two test modules are unmodified copies from the two revisions. LICENSE and NOTICE are retained from DeepSpec. AI assistance was used in preparing the proposed changes and these checks.

## Combining the changes in Git

For these revisions the edits are close enough that a regular context patch for one PR can fail on the other. In a separate checkout with the base blobs present, a three-way merge, cherry-pick, or `git apply --3way --index` gave the same file contents in both orders. Verify the new baseline before applying these observations to any later revision. The included verification command does not modify a checkout or invoke Git.
