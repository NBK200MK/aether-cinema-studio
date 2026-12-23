# Contributing to Aether Cinema Studio

Thank you for considering a contribution. This project is intentionally small, dependency-free, and focused.

## How to Contribute

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-thing`)
3. Make your changes
4. Run the local security & protocol preflight before opening a PR:
   ```bash
   python aether_secret_vault.py --scan
   python install_aether_cinema.py --selftest-only
   ```
5. Ensure the code still runs with **only** the Python standard library (zero `pip` dependencies)
6. Open a Pull Request

## Guidelines

- Keep the **zero-`pip`, stdlib-only** philosophy
- Prefer clarity over cleverness
- New hardware protocols belong in `aether_hardware_bridge.py` and should include packet-shape verification in `install_aether_cinema.py`
- Security-sensitive changes (subtitle parsing, DPAPI vault, LAN/HTTP transport) deserve extra scrutiny
- Update `README.md` and `CHANGELOG.md` if you add a user-facing feature

## Reporting Issues

Use the GitHub Issue Templates (`Bug Report` or `Feature Request`). Include:
- Python version (`python --version`)
- Hardware/protocol(s) you are driving
- Relevant `.srt` snippet (or description of the cue)
- What you expected vs. what happened

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).

