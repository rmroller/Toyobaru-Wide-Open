# USB storage, networking and accessories

The same port served several different roles in the investigations. Record the hardware, build and USB mode for each observation.

| Observation | Environment | Result |
|---|---|---|
| Removable PCM WAV volume | US v14 Linux HMI VM | The Songs list populated. Playback controls responded. Removal stopped playback. |
| USB NIC hot-plug | US v14 Linux HMI VM | The guest enumerated the generic NIC. The interface remained down without an IPv4 address. |
| NIC control test | Alpine guest in QEMU | The control established networking with the virtual device. |
| USB disk during diagnostic export | Physical US unit running TG1CMM160-770 | The retained logs identify a mass-storage device. They contain no record of a USB Ethernet link or assigned address. |
| iPod accessory and mass storage | European TG7CMM130-680 unit | The test accessory communicated as an iPod and subsequently presented storage. Third-party installation remains unverified. |

The physical capture does not establish whether an Ethernet adapter was connected during its retained window. The VM observations do not establish a physical SSH session, file transfer or persistent write. [USB networking experiment](../../../emulation/experiments/usb-network/)
