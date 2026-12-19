# Contributing to rvlockstep

Thanks for helping. rvlockstep is small, and its whole value is that a reported divergence can be
trusted, so every change has to come with evidence.

## What a pull request needs

- **What changed and why**, in a few sentences.
- **Test evidence you ran yourself**: the commands and their output. At minimum:
  - `python -m pytest tests` (no simulator needed), and
  - `python examples/mutation_suite.py picorv32 ibex` if you touched the comparator, the RVFI
    monitor, `Lockstep`, the Spike binding or an example. Every mutant must still be caught and
    every clean program must still pass; paste the kill-rate line.
- **A new core, feature or bug fix comes with a test that fails without it**: a unit test, a
  program in `examples/`, or a new mutant in `examples/mutation_suite.py`.
- **Measured, not estimated**: if you state a speed, a size or a pass count, say how you measured
  it (machine, tool versions, number of runs).

## AI-assisted contributions are welcome

Much of rvlockstep itself was written with AI coding agents (see the README). Contributions made
with AI tools are welcome on the same terms as any other:

- you have read and understood every line you submit, and can answer review questions about it;
- the test evidence above was produced by actually running it, not generated;
- say in the PR description which tools you used and for what (e.g. "drafted with an AI agent,
  reviewed and tested by me").

Pull requests without test evidence, or whose evidence doesn't reproduce, will be closed.

## Adding a core

Put it under `examples/<core>/` with a harness, a `Makefile`, `programs/build.sh` and a
`test_lockstep.py` that calls `examples/common/rvls_example.py`. Record the core's commit and
license. If you vendor its RTL, keep its license file and list any local edits (injected bugs
behind `ifdef`s are fine). Add at least one mutant for it to `examples/mutation_suite.py`.

## License

By contributing you agree that your contribution is licensed under the Apache License 2.0.
