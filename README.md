# DocCase Markdown check

Catch missing Markdown links, broken image paths and case mismatches on pull requests. A link to `docs/start.md` can open locally even when the actual path is `Docs/Start.md`. DocCase compares each component with the directory entries and suggests the spelling on disk.

## Quick start

Save the following workflow as `.github/workflows/docs.yml`. The runner needs Bash and Python 3.9 or newer. The check runs locally without installing Python packages or requesting write access.

```yaml
name: Check Markdown paths
on: [push, pull_request]
permissions:
  contents: read
jobs:
  links:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: yangeddo-cpu/doccase-action@v1.1.0
        with:
          root: '.'
          bilingual: 'false'
```

## Inputs

| Input | Default | Behavior |
| --- | --- | --- |
| `root` | `.` | Directory to scan. Paths outside this directory are flagged. Use the repository root for links across folders. |
| `bilingual` | `false` | Set to `true` to compare heading levels in paired files such as guide.md and guide.zh-CN.md. Differences are advisory. |

## Reading the result

```text
README.md:1: docs/start.md — case mismatch -> Docs/Start.md
```

The check exits with 0 for a clean scan, 1 for link findings and 2 for input errors. It never edits files. It checks common single-line relative links and images, skips external URLs and does not validate anchors or reference definitions. Symlinks are flagged without following them.

For local repairs, install [DocCase from PyPI](https://pypi.org/project/doccase/), run `doccase .` and review the suggestions before running `doccase . --fix` on a clean working tree.

[Source and issue tracker](https://github.com/yangeddo-cpu/DOCCASE) · [MIT license](LICENSE)
