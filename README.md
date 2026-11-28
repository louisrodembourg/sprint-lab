# Sprint Lab

**Biomechanical analysis of sprint starts from a single phone video — benchmarked against elite athletes and the sprint-science literature.**

> 🚧 Phase 0 (tooling & skeleton). See [ROADMAP.md](ROADMAP.md).

Sprint Lab extracts 2D pose from side-view sprint videos, splits each start into phases (set position,
block exit, first steps), computes biomechanical metrics (joint angles, trunk and shin inclination,
contact/flight times, step length and frequency, foot placement relative to the centre of mass) and
compares them to an elite target profile. It returns coaching cues **ranked by importance**, each with the
measured deviation, why it matters (with a literature source), a correction cue, and a **confidence level**.

## Design principles
- **Measured, not guessed** — pose models are benchmarked on hand-annotated sprint frames; event detection is validated against hand-labelled events.
- **Sourced norms** — every target value comes from a cited study (population, n, mean ± SD).
- **Honest uncertainty** — every metric carries a confidence; poor videos are flagged as inconclusive.

## Development
```bash
uv sync
uv run pre-commit install
uv run pytest --cov
```

Architecture decisions: [`docs/adr/`](docs/adr/). Benchmarks: [`docs/benchmarks/`](docs/benchmarks/).

## License
[Apache-2.0](LICENSE)
