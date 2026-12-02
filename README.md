# Moldova Currency Converter

A Windows desktop currency converter that uses the National Bank of Moldova's official exchange
rates.

## Requirements

- Python 3.11 or newer
- Tkinter (included with most Windows Python installations)
- Network access to retrieve current rates; saved rates are available as a fallback

The application runtime uses only the Python standard library. Pytest is needed only for
development tests.

## Setup

From the repository root, install the development dependency when you intend to run tests:

```powershell
python -m pip install pytest
```

`requirements-dev.txt` also records pytest for development environments. No separate runtime
package installation is required.

## Run the application

From the repository root:

```powershell
python main.py
```

## Run tests

Run the complete offline test suite from the repository root with:

```powershell
python -m pytest
```

The tests use local XML fixtures and fake rate sources; they do not contact the NBM service.
