# ASTRA Documentation

Sphinx-based documentation for the ASTRA (Automated System Test Robot Application) framework.

## Building the Documentation

### Prerequisites

- Python 3.10 or newer
- Sphinx 7.0+

### Setup

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Build the HTML documentation:

```bash
make html
```

The output will be in `build/html/index.html`.

### View Documentation

After building:

```bash
# macOS
open build/html/index.html

# Linux
xdg-open build/html/index.html

# Windows
start build/html/index.html
```

### Clean Build

Remove all build artifacts:

```bash
make clean
```

## Documentation Structure

- **overview/** - Introduction, installation, and quick start guides
- **guides/** - User guides for specific features (UART, network, etc.)
- **api/** - API reference for libraries
- **source/** - reStructuredText source files

## Documentation Sections

### Getting Started
- Introduction to ASTRA
- Installation instructions
- Quick start guide

### User Guides
- Creating test suites
- UART communication
- Network testing
- Hardware control
- Test reporting
- Development setup
- Contributing

### API Reference
- UART library
- Network library
- Automation header
- Utilities

## Contributing

To contribute to the documentation:

1. Edit `.rst` files in the `source/` directory
2. Follow reStructuredText syntax
3. Build locally to verify changes
4. Submit a pull request

## License

Copyright (C) 2024 Texas Instruments Incorporated - https://www.ti.com

Refer to LICENSE file for details.
