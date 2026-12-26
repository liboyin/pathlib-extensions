# The image of the dev container. devcontainer.json adds the user and the shell with a feature, and the creation hook
# installs the development environment and the agent CLIs. The version matches .python-version.
FROM python:3.15.0-slim-trixie

# The helpers come from docker-build-common, as the build context `build_common` that devcontainer.json pins. They are
# mounted and not copied, so they leave nothing in the image. gh_install.sh needs curl and gpg, which this image lacks.
RUN --mount=type=bind,from=build_common,target=/build-common \
    /build-common/apt_install.sh ca-certificates curl gpg

# The GitHub CLI, which the release procedure uses (README.md, "Make a release"). The helper installs it from GitHub's
# apt repository and checks the fingerprints of the signing keys. The login is not in the image, but on the volume that
# devcontainer.json names in GH_CONFIG_DIR.
RUN --mount=type=bind,from=build_common,target=/build-common \
    /build-common/gh_install.sh && gh --version
