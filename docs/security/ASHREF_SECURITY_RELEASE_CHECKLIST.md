# Before a version is published

- [ ] `python3 -m unittest` over `tests/unit`: no failure
- [ ] `tests/vm/security.py` on the finished image: no failure
- [ ] `tests/vm/updates.py`: a changed package, an old index, a wrong key and an unsigned channel are refused
- [ ] An installed system of the version before updates to this one and keeps its settings
- [ ] No new source without `Signed-By`; `apt-get update` on the image warns of nothing
- [ ] No new program with setuid; no new service that listens
- [ ] New methods of `ashrefd` have a polkit action, check their values and have a test
- [ ] The search for secrets in the commit finds nothing (`publish… commit` does it)
- [ ] The channel is signed and verified with the public key that is in the image
- [ ] The image's SHA-256 is in STATUS.md and in the release
- [ ] STATUS.md says what was *not* tested
- [ ] After publishing: channel and image fetched from their public addresses and compared
