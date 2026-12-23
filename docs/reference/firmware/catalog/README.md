# GR86 release archive catalog

The four US HU A releases share a package layout. The v14 ZIP contains three MSOC packages. One carries the TG1CMM160-980 image used by the Linux bench. The [machine-readable catalog](gr86-hu-a11-a14-catalog.json) retains member sizes, component hashes and manifest records for all four releases. The local copy holds the v14 ZIP.

## 3. Inventory of the 4 ZIPs

| v | ZIP | Bytes | SHA-256 | Internal root | Members | `.pkg` | CSV lines | CSV SHA-256 |
|---|---|---:|---|---|---:|---:|---:|---|
| v11 | `rb_update_2022_GR86_HU_A_11.zip` | 2,140,478,396 | `41704ecb6c53a9db4c62d051a3dd930b063dd9a6af1229d4d4948c3ebda568c6` | `Version11(RC2208)_Tx1CMM13x-x8x` | 5 | 2 | 101 | `0afbf4cf48166bdf17cb11038b21fc6b43eba1cbf3330ccd682d1ab7d5907c14` |
| v12 | `rb_update_2023_GR86_HU_A_12.zip` | 2,177,883,231 | `7cfd16d7af7e872416cc31323b55056126153929c317337ff64acf2b0d34fe5a` | `rb_update_2023_GR86_HU_A_12` | 5 | 2 | 114 | `6c82a307e067cb03d03030bdf240837ae9b3cd84b0ce73d9c0b95e03c059af9d` |
| v13 | `rb_update_2024_GR86_HU_A_13.zip` | 2,141,225,070 | `c7ad97c5cad33b7dffd84ad0d7607a1fa1eddcfd8077665b87148323d5738f15` | `Version13(RC2304)_Tx1CMM15x-x8x` | 5 | 2 | 111 | `5028524d566fac84ee1d9c3ec39eb777e3b9b641101bc37ca04952fd2b9f15ca` |
| v14 | `rb_update_2025_GR86_HU_A_14.zip` | 3,252,581,307 | `bc4ddee1bff7a37d3a8d1c6ce2fb754bb2eea20ad7e15ffc59f5bcf32a3058aa` | `(ZIP root)` | 6 | 3 | 116 | `985bff458ae049b883b4378825cebf8c61c215d73d4958483930983a91d6629e` |

`m=0` = stored (no compression), `m=8` = deflate; per-ZIP details below.

---

## 4. Common structure and manifests

All ZIPs contain the same **AUDIO/02** domain, byte-for-byte identical:

| File | Size | Value |
|---|---:|---|
| `AUDIO/02/HASHLIST.DAT` | 32 B | `0010000100100c0000000000000000004c4f4144494e475f4144502e98261057` (entry `LOADING_ADP.`, CRC `0x98261057`) |
| `AUDIO/02/LOADING_ADP.KWI` | 186,404 B | SHA-256 `fc01945b611a7b09db7872deb4c5f1297f29467a6b7f51cc020704d6afac6aef`; magic@4 `YAMAH`; core `AUDIO`; no `DENSO` magic |

`REPRO_MNG.csv` header (identical in all 4): `ASSY 品番,MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC`. The JSON preserves all 438 full data rows; the relevant `T*` rows are listed below.

**`T*` rows present in all 4 CSVs (21, identical):**

| ASSY 品番 | MSOC | VCPU | CID | AUDIO | RADIO | DTV | SXM | MAP | GRC |
|---|---|---|---|---|---|---|---|---|---|
| 468700370* | T41CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700372* | T41CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700373* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700377* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700379* | T42CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700381* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700382* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 469800105* | T41CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 469800107* | T41CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 469800108* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 469800112* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 469800114* | T42CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 469800116* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 469800117* | T47CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700478* | TG1CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700480* | TG1CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700481* | TG7CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700485* | TG7CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700487* | TG2CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700489* | TG7CMM | NA | NA | 02 | NA | NA | NA | NA | NA |
| 468700490* | TG7CMM | NA | NA | 02 | NA | NA | NA | NA | NA |

**v14 adds 2 `T*` rows:**

| ASSY 品番 | MSOC | VCPU | CID | AUDIO | RADIO | DTV | SXM | MAP | GRC |
|---|---|---|---|---|---|---|---|---|---|
| 469800197* | TJ1CMM | NA | NA | NA | NA | NA | NA | NA | NA |
| 469800199* | TJ1CMM | NA | NA | NA | NA | NA | NA | NA | NA |

In addition, v14 adds `469800196*`/`469800198*` (`FJ1CMM`) and `469800207*` (`FJ2CMM`). v12/v13 add non-`T*` rows (`469800073*`–`469800088*`, `469800099*`); they are intact in the JSON.

---

## 6. Version, CRC and boot-chain matrix

| v | MSOC | Declared version (all 3 groups) | CRC `QNX_rfs.img` | CRC `Linux_rfs.img` | CRC `hvImage_abl_emmc.img` |
|---|---|---|---|---|---|
| v11 | `T41CMM` | `T41CMM132-180` | `0xbd8b4bf2` | `0x91570066` | `0x9bf58a0d` |
| v11 | `TG1CMM` | `TG1CMM130-680` | `0x248563c1` | `0xae66fcf6` | `0x7fd1e71a` |
| v12 | `T41CMM` | `T41CMM142-280` | `0x9a3aa811` | `0x7b56080c` | `0x708c365e` |
| v12 | `TG1CMM` | `TG1CMM140-780` | `0xb41cbafd` | `0x79f2ecc8` | `0xb925009c` |
| v13 | `T41CMM` | `T41CMM152-380` | `0x106c9bea` | `0xf4fb508c` | `0x18d022a3` |
| v13 | `TG1CMM` | `TG1CMM150-880` | `0xa239f18c` | `0x7e2f5b49` | `0x44ba06c6` |
| v14 | `T41CMM` | `T41CMM162-480` | `0x722cfa82` | `0x01cf9888` | `0x869cc270` |
| v14 | `TG1CMM` | `TG1CMM160-980` | `0xbd781da2` | `0x3caa39db` | `0x51dd57f3` |
| v14 | `TJ1CMM` | `TJ1CMM040-480` | `0x2be0c33b` | `0x9dcafd8f` | `0xe4bed84b` |

| v | MSOC | `bzImage` SHA-256 | `bzImage.sign` SHA-256 | `hvImage_abl_emmc.img` SHA-256 |
|---|---|---|---|---|
| v11 | `T41CMM` | `9c60c2a541ea11b402b9213d525a02841138f83928aa60f797f1c73ef1b0d01f` | `22992c716b7472d1404e7e1d39afb019fe07fdda396b1a536fb4100c294a8182` | `30375cca6115f3751c0daca0949ceb4646c5dd62c7b69689f690525873ac5624` |
| v11 | `TG1CMM` | `9c60c2a541ea11b402b9213d525a02841138f83928aa60f797f1c73ef1b0d01f` | `22992c716b7472d1404e7e1d39afb019fe07fdda396b1a536fb4100c294a8182` | `185d8d3cc0571b3d2347475b79459d3d0a66aabfd5895d1ba89dec9d7c525a42` |
| v12 | `T41CMM` | `b6a8b8bcb2440708280b6c2d61d14637fbd8120982053b87c5c73ee76a5ab8e1` | `7a4b47399dce7db975129c43eab6a8bf7af75918508215f1806a385ed9c8d2d1` | `1e966e03996cc3715bdaf14178f573ed691e945f968a61058366458ba37466bb` |
| v12 | `TG1CMM` | `b6a8b8bcb2440708280b6c2d61d14637fbd8120982053b87c5c73ee76a5ab8e1` | `7a4b47399dce7db975129c43eab6a8bf7af75918508215f1806a385ed9c8d2d1` | `b5c6242b53f923ba207cdc89a0996666bac89c7b7846319400c863d07c708711` |
| v13 | `T41CMM` | `6ecef42f51f5d72c5d6866051a0a093543bc9aa04d2953619c7e50cbe78e61fa` | `9c0e4570d5a12072e194b0be2df0daaab5385edb5ccae5a427038baed8a92bb2` | `82c06546b73e5344f0be859ad21e121ebfd0086907471bdc67a075f179dd1faf` |
| v13 | `TG1CMM` | `6ecef42f51f5d72c5d6866051a0a093543bc9aa04d2953619c7e50cbe78e61fa` | `9c0e4570d5a12072e194b0be2df0daaab5385edb5ccae5a427038baed8a92bb2` | `28e432588c71978e2c76ad340d7448df28bc72f58a84dbcbae4b813c9ce32db5` |
| v14 | `T41CMM` | `6ecef42f51f5d72c5d6866051a0a093543bc9aa04d2953619c7e50cbe78e61fa` | `9c0e4570d5a12072e194b0be2df0daaab5385edb5ccae5a427038baed8a92bb2` | `79e78823cab4c261ea0c29057d76f5ffebf4d4741bceefa9a1e22285d7a3e392` |
| v14 | `TG1CMM` | `6ecef42f51f5d72c5d6866051a0a093543bc9aa04d2953619c7e50cbe78e61fa` | `9c0e4570d5a12072e194b0be2df0daaab5385edb5ccae5a427038baed8a92bb2` | `7e65dcf29a8414e46f47712fca9247f4723df9728d8da85ae6688f8d1068aefb` |
| v14 | `TJ1CMM` | `6ecef42f51f5d72c5d6866051a0a093543bc9aa04d2953619c7e50cbe78e61fa` | `9c0e4570d5a12072e194b0be2df0daaab5385edb5ccae5a427038baed8a92bb2` | `00d49c19f9311088bf8b7a665e85db932bfc8c7ad5865909305a1cf35afbf3f1` |

**Observed evolution:** `bzImage` v11 `9c60c2a5…`, v12 `b6a8b8bc…`, v13/v14 `6ecef42f…`; `bzImage.sign` v11 `22992c71…`, v12 `7a4b4739…`, v13/v14 `9c0e4570…`.

Byte-identical files across the 9 packages:

| File | Size | SHA-256 |
|---|---:|---|
| `hmvup.sh` | 34 | `686434eb8451254133693868e1677ab1747108d046ca18c96c32098132683214` |
| `mount_qnxrootfs_1.sh` | 110 | `6ac95d4a70455914d4eb2338a4ed15fb9be4f4154a3f8b6316c743a64af921f3` |
| `mount_qnxrootfs_2.sh` | 110 | `4f180e86e356ade3df6cb637ee73729c2e1ceefc474429efd81f6bdf6fd0ad94` |
| `linux.config_1` | 4413 | `bdd0a671d2164200d460ab74389917ccb615bb8962951224878252f45873cbd1` |
| `linux.config_2` | 4413 | `1dc0ff94e8e3ecf8de3586984c81772abfa87f7d789ed8fbd159754dfca634f9` |
| `linux.config_3` | 4413 | `a000fdbccd15d947f0854de2fe2d6411bbda9b6aadf16af8c557a96e60096667` |
| `linux.config_4` | 4413 | `586121945d3ac46e6f785eba2e43db136fc07345a1acd2322c5c407997bee2c3` |
| `linux.config_5` | 4350 | `b92981947f4983707c86cdd00dc918da19c15a9e350dc752d9d64eee6278ade4` |
| `linux.config_6` | 4350 | `d896d58712295cc1421a13822594df7c8b26e88b00dd7c8c2d58231e33581f6a` |
| `linux.config_1.sign` | 256 | `0246ba8f39ebc01446dc9c4c8e2fc4599866f304c8163a35cf5fc65e2c1f36a5` |
| `linux.config_2.sign` | 256 | `966b33c72f4a5d24c6383218b325b248f5d968c64522fc52d8fc89b432feb0a8` |
| `linux.config_3.sign` | 256 | `70656b556be35849083b8c1a16b710fbf6a70f03c232d436c6cf1f9a996fe564` |
| `linux.config_4.sign` | 256 | `e82252218a84000f8099e4ebd9a72e952919afb71b0b3220c4313639a9aabd74` |
| `linux.config_5.sign` | 256 | `620d5a638a53190750466253268ff2d9b58eb040714aeac2ec6c21fc5c33e181` |
| `linux.config_6.sign` | 256 | `934f6105518cb94f4be9a4163444dd8a0ea203cc52654e0a54d005daa47c57f4` |

The kernel/config chain is signed (**RSA-2048/SHA256** per the previous format study): without the private key, `bzImage`, `linux.config_N` and their `.sign` cannot be modified. The rootfs, by contrast, are only protected by CRC-32 in `HASHLISTEX.DAT` and can be recomputed offline, but **it has never been observed** that `sign_verify` accepts a modified rootfs on real GR86 hardware.

---

## 7. Per-ZIP detail

### v11 — `rb_update_2022_GR86_HU_A_11.zip`

- SHA-256: `41704ecb6c53a9db4c62d051a3dd930b063dd9a6af1229d4d4948c3ebda568c6`
- Internal root: `Version11(RC2208)_Tx1CMM13x-x8x` · members: 5 · `.pkg`: 2
- CSV: `Version11(RC2208)_Tx1CMM13x-x8x/REPRO_MNG.csv` · 101 lines · SHA-256 `0afbf4cf48166bdf17cb11038b21fc6b43eba1cbf3330ccd682d1ab7d5907c14`

| ZIP member | Uncompressed | Compressed | Method |
|---|---:|---:|---:|
| `Version11(RC2208)_Tx1CMM13x-x8x/AUDIO/02/HASHLIST.DAT` | 32 | 32 | 0 |
| `Version11(RC2208)_Tx1CMM13x-x8x/AUDIO/02/LOADING_ADP.KWI` | 186,404 | 74,477 | 8 |
| `Version11(RC2208)_Tx1CMM13x-x8x/MSOC/T41CMM/ALLUPD-NAVI.pkg` | 4,339,212,418 | 1,070,313,499 | 8 |
| `Version11(RC2208)_Tx1CMM13x-x8x/MSOC/TG1CMM/ALLUPD-NAVI.pkg` | 4,339,212,418 | 1,070,087,549 | 8 |
| `Version11(RC2208)_Tx1CMM13x-x8x/REPRO_MNG.csv` | 4,564 | 505 | 8 |

| `MSOC` | Version | Groups (entries) | CRCs |
|---|---|---|---|
| `T41CMM` | `T41CMM132-180` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |
| `TG1CMM` | `TG1CMM130-680` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |

### v12 — `rb_update_2023_GR86_HU_A_12.zip`

- SHA-256: `7cfd16d7af7e872416cc31323b55056126153929c317337ff64acf2b0d34fe5a`
- Internal root: `rb_update_2023_GR86_HU_A_12` · members: 5 · `.pkg`: 2
- CSV: `rb_update_2023_GR86_HU_A_12/REPRO_MNG.csv` · 114 lines · SHA-256 `6c82a307e067cb03d03030bdf240837ae9b3cd84b0ce73d9c0b95e03c059af9d`

| ZIP member | Uncompressed | Compressed | Method |
|---|---:|---:|---:|
| `rb_update_2023_GR86_HU_A_12/AUDIO/02/HASHLIST.DAT` | 32 | 27 | 8 |
| `rb_update_2023_GR86_HU_A_12/AUDIO/02/LOADING_ADP.KWI` | 186,404 | 75,985 | 8 |
| `rb_update_2023_GR86_HU_A_12/MSOC/T41CMM/ALLUPD-NAVI.pkg` | 4,339,212,418 | 1,088,926,285 | 8 |
| `rb_update_2023_GR86_HU_A_12/MSOC/TG1CMM/ALLUPD-NAVI.pkg` | 4,339,212,418 | 1,088,878,637 | 8 |
| `rb_update_2023_GR86_HU_A_12/REPRO_MNG.csv` | 5,173 | 579 | 8 |

| `MSOC` | Version | Groups (entries) | CRCs |
|---|---|---|---|
| `T41CMM` | `T41CMM142-280` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |
| `TG1CMM` | `TG1CMM140-780` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |

### v13 — `rb_update_2024_GR86_HU_A_13.zip`

- SHA-256: `c7ad97c5cad33b7dffd84ad0d7607a1fa1eddcfd8077665b87148323d5738f15`
- Internal root: `Version13(RC2304)_Tx1CMM15x-x8x` · members: 5 · `.pkg`: 2
- CSV: `Version13(RC2304)_Tx1CMM15x-x8x/REPRO_MNG.csv` · 111 lines · SHA-256 `5028524d566fac84ee1d9c3ec39eb777e3b9b641101bc37ca04952fd2b9f15ca`

| ZIP member | Uncompressed | Compressed | Method |
|---|---:|---:|---:|
| `Version13(RC2304)_Tx1CMM15x-x8x/AUDIO/02/HASHLIST.DAT` | 32 | 32 | 0 |
| `Version13(RC2304)_Tx1CMM15x-x8x/AUDIO/02/LOADING_ADP.KWI` | 186,404 | 74,477 | 8 |
| `Version13(RC2304)_Tx1CMM15x-x8x/MSOC/T41CMM/ALLUPD-NAVI.pkg` | 4,339,236,930 | 1,070,541,257 | 8 |
| `Version13(RC2304)_Tx1CMM15x-x8x/MSOC/TG1CMM/ALLUPD-NAVI.pkg` | 4,339,236,930 | 1,070,606,429 | 8 |
| `Version13(RC2304)_Tx1CMM15x-x8x/REPRO_MNG.csv` | 5,038 | 541 | 8 |

| `MSOC` | Version | Groups (entries) | CRCs |
|---|---|---|---|
| `T41CMM` | `T41CMM152-380` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |
| `TG1CMM` | `TG1CMM150-880` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |

### v14 — `rb_update_2025_GR86_HU_A_14.zip`

- SHA-256: `bc4ddee1bff7a37d3a8d1c6ce2fb754bb2eea20ad7e15ffc59f5bcf32a3058aa`
- Internal root: `(ZIP root)` · members: 6 · `.pkg`: 3
- CSV: `REPRO_MNG.csv` · 116 lines · SHA-256 `985bff458ae049b883b4378825cebf8c61c215d73d4958483930983a91d6629e`

| ZIP member | Uncompressed | Compressed | Method |
|---|---:|---:|---:|
| `AUDIO/02/HASHLIST.DAT` | 32 | 27 | 8 |
| `AUDIO/02/LOADING_ADP.KWI` | 186,404 | 75,598 | 8 |
| `MSOC/T41CMM/ALLUPD-NAVI.pkg` | 4,339,236,930 | 1,084,173,726 | 8 |
| `MSOC/TG1CMM/ALLUPD-NAVI.pkg` | 4,339,236,930 | 1,084,067,566 | 8 |
| `MSOC/TJ1CMM/ALLUPD-NAVI.pkg` | 4,339,236,930 | 1,084,261,638 | 8 |
| `REPRO_MNG.csv` | 5,253 | 588 | 8 |

| `MSOC` | Version | Groups (entries) | CRCs |
|---|---|---|---|
| `T41CMM` | `T41CMM162-480` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |
| `TG1CMM` | `TG1CMM160-980` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |
| `TJ1CMM` | `TJ1CMM040-480` | NAVIQRFS (2), NAVILRFS (2), NAVIHVOS (19) | 19 OK / 1 SENTINEL / 3 NO_RECORD / 0 MISMATCH |

---

## Independent CRC checks

**[V] 171 OK / 0 MISMATCH**, in **both** analyses (the catalog's 855ac63 run and this
independent scan). The independent pass checked every member of every `ALLUPD-NAVI.pkg`
group (`NAVIHVOS`, `NAVILRFS`, `NAVIQRFS`) against the catalog CRCs across all 9 packages:
no discrepancy was found. The 9 `bzImage` entries with `ffffffff` sentinel CRC and the
27 self-referencing `HASHLISTEX.DAT` exclusions match the catalog's accounting exactly.

**Verdict:** the catalog's CRC layer is trustworthy and can be used as a reference set.
