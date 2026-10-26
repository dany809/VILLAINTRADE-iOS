# Private archive transfer

These checksum-addressed file parts transport the existing complete release to an authorized GitHub runner. The runner concatenates them in manifest order and verifies the original SHA256 before publishing the unchanged ZIP. Do not treat any individual part as the downloadable ZIP. Application source remains on the main branch.
