# Klipper Verified Homing

Experimental standalone host-side Klipper extra for bidirectional sensorless homing and configured-travel validation. **No runtime implementation exists. Do not install on a printer.**

The goal is to home toward the configured endpoint, search the opposite endpoint, compare trigger-to-trigger commanded displacement with configured travel, and accept a coordinate reference only if validation passes. This is not closed-loop position sensing.

- [Requirements](docs/REQUIREMENTS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Safety](docs/SAFETY.md)
- [Test plan](docs/TEST_PLAN.md)
- [Compatibility](docs/COMPATIBILITY.md)
- [Codex workflow](docs/CODEX.md)
- [EpicWolf documentation](docs/EPICWOLF.md)
- [Development status](.wolf/STATUS.md)
- [Licensing and provenance](docs/LICENSING.md)

Development begins on the development branch; hardware tests require owner approval. Klipper and Moonraker forks are references, not deployment requirements.
