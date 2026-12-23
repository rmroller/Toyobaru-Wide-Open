# Emulation

| Bench | Use it for | Entry point |
|---|---|---|
| Linux HMI | Stock Director Home, settings, media, touch controls and isolated radio fixtures | [Linux HMI guide](linux-hmi/README.md) · [Recorded results](../research/emulator-results/linux-hmi/README.md) |
| Paired A14 | Linux center display alongside QNX vehicle services and the native meter integration | [Paired A14 guide](paired-a14/README.md) · [Recorded results](../research/emulator-results/paired-a14/README.md) |
| Experiments | USB NIC hot-plug, wireless CarPlay handoff and simulated service peers | [Experiment index](experiments/README.md) |

## Launch the local copy on Windows

From the repository root, open the Linux HMI with the three-song USB fixture and virtual radios.

```powershell
.\emulation\linux-hmi\Start-Headunit.ps1
```

Double-click **Launch GR86 Emulator with Cluster.lnk** in `emulation/paired-a14` for the paired head unit and meter. The PowerShell launcher also accepts a profile check.

```powershell
.\emulation\paired-a14\Start-HeadunitWithCluster.ps1 -CheckOnly
.\emulation\paired-a14\Start-HeadunitWithCluster.ps1
```

A fresh checkout needs the private inputs described in each bench guide. The Linux overlay in this local copy points to the copied raw image using a relative path.
