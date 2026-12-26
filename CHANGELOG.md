# Changelog

This file lists the changes that a user of the package can see. Each release has one section, `## vMAJOR.MINOR.PATCH`, newest first. A change that lands between releases adds its lines to an `## Unreleased` section at the top.

Versions follow [Semantic Versioning](https://semver.org/). Only a major version breaks the public API, and its section names each such change under `### Breaking changes`.

## v1.0.0

The first tagged release. The changes are relative to version 0.0.1, which had no tag.

### Breaking changes

- `OverwriteMode`, `overwrite_existing_path`, `resolve_overwrite_mode` and `user_confirms_overwrite` are gone. Use `OverwritePolicy`. It has no counterpart of `OverwriteMode.PROMPT`, so a program that asks its user does so itself, and then passes `always` or `never`.
- `publish_staged_file` and `resolve_publication_target` are gone, with the module `publication`. Use `StagedFile`.
- `str()` and `format()` of an `OverwritePolicy` give its value, such as `always`. They gave `OverwritePolicy.ALWAYS`.
- `build_filename` returns names that are valid on Windows, on every OS:
  - Control characters are replaced, as in `replace_os_reserved_chars`.
  - Dots and spaces at the end of the name are dropped, so `etc.` becomes `etc`.
  - The name of a Windows device gets an underscore, so `nul.txt` becomes `nul_.txt`.
- `truncate_filename` drops a dot or a space that a cut leaves at the end of a name.
- The checks of `prepare` report the actual problem instead of a missing path. This covers a path below a regular file, a symlink loop and a directory that the user cannot search.
- `prepare_input_file`, `prepare_output_file` and `OverwritePolicy.resolve` raise `NotAFileError` for a path such as `out/` or `out/..`, which can only name a directory. They used the file `out` for `out/`, and with a new suffix or a number a file such as `out/...txt` for `out/..`.
- `prepare_output_file` rejects a symlink loop, and it prepares the directory of a dangling symlink's target.
- The extra `dev` is gone, so `pip install 'pathlib-extensions[dev]'` no longer installs the development tools. In a checkout, run `uv sync --locked`.
- The license is AGPL-3.0. Version 0.0.1 named none.

### Additions

- Windows is supported and tested. There, `StagedFile` publishes under `NEVER` and `RENAME` with a rename, which never replaces a file on Windows. It needs no hard links, so it also works on FAT.
- `OverwritePolicy.resolve` and `StagedFile` accept a `str` path.
- Type checkers read the annotations of the installed package.
- The package defines `__all__`, so a star import binds only the public names.

### Fixes

- `StagedFile` rejects a path that the OS cannot follow, before the `with` block runs. Examples are a symlink loop, and `missing/../file.txt` without the directory `missing`. Such a path could replace `file.txt`.
- `prepare_output_file` and `StagedFile` reject a dangling symlink to a path such as `out/`, which can only name a directory.
- `StagedFile` does not change the mode of another file that the staged file is a hard link of. If the mode would have to change, it raises `OSError`.
- `prepare_output_file` checks an existing file behind a missing directory and a `..`, as in `missing/../file.txt`.
