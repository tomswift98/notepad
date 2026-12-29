#!/bin/sh
# Turn a folder with the .deb into a source for apt, by adding three files to it:
#   Packages                  what is in the .deb
#   InRelease                 the checksum of Packages, signed
#   notepad.old.sources       what a computer needs to use the source, with the public key
# On the Releases page, they let apt install Notepad and keep it up to date.
# Usage: APT_SIGNING_KEY="$(cat private-key.asc)" packaging/build_apt_source.sh FOLDER [ADDRESS]
set -eu

ours=$(cd "$(dirname "$0")" && pwd)/notepad.old.sources  # the .deb brings this one along
folder=${1:?give the folder with the .deb}
address=${2:-https://github.com/tomswift98/notepad/releases/latest/download/}
name=notepad.old

if [ -z "${APT_SIGNING_KEY:-}" ]; then
    echo "The secret APT_SIGNING_KEY is missing. Without it, apt would stop updating Notepad." >&2
    echo "Add it in the settings of the repository, then use Re-run failed jobs. The README tells how." >&2
    exit 1
fi

GNUPGHOME=$(mktemp -d)
export GNUPGHOME
trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT
printf '%s\n' "$APT_SIGNING_KEY" | gpg --batch --quiet --import

cd "$folder"
rm -f Packages InRelease $name.sources
dpkg-scanpackages --multiversion . | sed 's|^Filename: \./|Filename: |' > "$GNUPGHOME/Packages"
grep -qx "Package: $name" "$GNUPGHOME/Packages"
mv "$GNUPGHOME/Packages" Packages

# apt asks for confirmation when Origin or Label changes, so leave them as they are
gpg --batch --quiet --clearsign --digest-algo SHA512 --output InRelease <<END
Origin: $name
Label: $name
Architectures: all
Date: $(LC_ALL=C date -u '+%a, %d %b %Y %H:%M:%S UTC')
Description: Notepad, from https://github.com/tomswift98/notepad
SHA256:
 $(sha256sum Packages | cut -d ' ' -f 1) $(wc -c < Packages) Packages
END

{
    echo "# Notepad, from https://github.com/tomswift98/notepad"
    echo "Types: deb"
    echo "URIs: $address"
    echo "Suites: ./"
    echo "Signed-By:"
    # inside this file, every line of the key starts with a space, and an empty one is a dot
    gpg --batch --armor --export-options export-minimal --export | sed 's/^$/./; s/^/ /'
} > $name.sources

# On the Releases page, it has to be the same as in the .deb. Otherwise those who have that one get no more updates.
if [ -z "${2:-}" ]; then
    fingerprint() { gpg --batch --with-colons "$@" | grep -m 1 ^fpr; }
    if [ "$(fingerprint --list-keys)" != "$(sed -n 's/^ //p' "$ours" | sed 's/^\.$//' | fingerprint --show-keys)" ]; then
        echo "APT_SIGNING_KEY is not the key in packaging/$name.sources." >&2
        exit 1
    fi
    cp "$ours" $name.sources
fi
