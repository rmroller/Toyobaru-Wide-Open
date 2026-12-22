# Stock updates, backups and recovery

The US A14 package supplies component images and the release manifest. The evidence supports inspecting an official release and recognizing it on virtual media. A complete backup or restore of an installed physical head unit remains unverified.

| Artifact or event | What the project observed |
|---|---|
| Official USB release | The v14 archive has six files. The largest update package exceeds the FAT32 single-file limit. The Toyota service bulletin describes the supported media preparation. |
| Diagnostic export | Physical Linux and QNX logs and retained crashes were captured to USB. This export contains selected records. |
| PDM backup | Factory APIs handle named, typed persistent records. |
| Updater mirror | Component finish markers occur during internal redundancy operations. Later steps can still fail. |
| Virtual update media | The paired A14 kit mounted read-only volumes, read the stock manifest and observed different assembly handling with a simulated receiver model. Update eligibility and installation remained unconfirmed. |

A byte-exact device backup claim would require acquisition coverage, device geometry and validation of the resulting image. Restore requires separate evidence. [Release catalog](../../../reference/firmware/catalog/README.md) · [Service bulletin](../../../reference/firmware/bulletins/Toyota-TSB-0110-24-Rev1.pdf) · [Paired A14 experiments](../../../emulation/paired-a14/source-kit/README.md)
