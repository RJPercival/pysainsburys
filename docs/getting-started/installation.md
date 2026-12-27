# Installation

## Weekly fork

Use Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/RJPercival/pysainsburys.git
cd pysainsburys
uv sync --frozen
```

Applications should pin a reviewed commit from this fork for reproducibility.

## Upstream release

`pip install pysainsburys` installs the upstream distribution from PyPI. It may lack fork changes.
