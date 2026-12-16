# Debian amd64 libacl1 2.4.0-1. Keep the stable apt sources unchanged.
ADD --checksum=sha256:e9da0e00387e31c1709b70497f1eda91389c962c3940e6d233d4c57f5ea6f635 https://deb.debian.org/debian/pool/main/a/acl/libacl1_2.4.0-1_amd64.deb /tmp/libacl1.deb
RUN set -eu; dpkg -i /tmp/libacl1.deb; rm /tmp/libacl1.deb; \
    test "$(dpkg-query -W -f='${Version}' libacl1)" = 2.4.0-1; \
    apt-get check; python3 -c "import ctypes; ctypes.CDLL('libacl.so.1')"; \
    rm -f /usr/bin/mount /usr/bin/umount /usr/bin/nsenter /usr/bin/unshare; \
    for cmd in mount umount nsenter unshare infocmp dpkg-source systemd-homed; do \
      if command -v "$cmd"; then exit 1; fi; \
    done
