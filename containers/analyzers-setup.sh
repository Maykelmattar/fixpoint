#!/usr/bin/env bash
# Installs Frama-C, provers, MOPSA, the fixpoint plugin and CLI into an Ubuntu 24.04 image.
# libc6-dev-i386 gives MOPSA the 32-bit C headers it needs for x86_32 targets.
# Run by analyzers.def's %post with the repository copied to /opt/fixpoint; also runnable
# in a plain `docker run ubuntu:24.04` to test the recipe without Apptainer.
set -euo pipefail

FRAMAC_VERSION=${FRAMAC_VERSION:-32.1}
OCAML_VERSION=${OCAML_VERSION:-4.14.2}
MOPSA_VERSION=${MOPSA_VERSION:-1.2}

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    opam build-essential m4 pkg-config git curl ca-certificates unzip bubblewrap \
    libgmp-dev zlib1g-dev libexpat1-dev python3 z3 libc6-dev-i386

# unsafe-yes lets opam apt-get the system packages its packages declare (frama-c needs
# graphviz, gtksourceview, ... even without the GUI), rather than listing them here.
export OPAMROOT=/opt/opam OPAMYES=1 OPAMCONFIRMLEVEL=unsafe-yes
opam init --bare --disable-sandboxing
opam switch create fc "$OCAML_VERSION"
eval "$(opam env --switch fc)"
opam install "frama-c.$FRAMAC_VERSION" alt-ergo.2.4.3 "mopsa.$MOPSA_VERSION"
why3 config detect

# The plugin, built against this Frama-C.
cd /opt/fixpoint/frama_c
rm -rf _build
dune build ./fixpoint_facts.cmxs
opam clean -a -c -s --logs

curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
export UV_PYTHON_INSTALL_DIR=/opt/uv-python
cd /opt/fixpoint
uv sync --frozen --no-default-groups
chmod -R a+rX /opt
apt-get clean
rm -rf /var/lib/apt/lists/*
