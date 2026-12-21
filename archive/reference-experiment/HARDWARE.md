# Historical reference · Hardware inventory

| Component | Observation during the original audit |
|---|---|
| Platform | Omarchy 4.6.1, Linux 7.3.10, desktop active |
| GPU | RTX 5070 Ti, Blackwell, compute capability 12.0, 300 W power limit |
| Graphics memory | 16,303 MiB total and 14,583 MiB free at the first audit |
| GPU software | Driver 620.85.02 reported CUDA 13.5 support. The system compiler was unavailable at the initial check. |
| CPU | Intel Core i5-12600KF, 6 performance and 4 efficiency cores, 16 threads |
| RAM | 31.14 GiB visible to the OS, consistent with 32 GB installed |
| Storage | NVMe, Btrfs |
| Bus | PCIe Gen 5 ×16 maximum reported link |

Initial budgets after reserves were 13,559 MiB of GPU memory, 20,608 MiB of host memory and 1,796 GiB of disk. Memory speed, channels, cooling and power supply details remained unverified.

The first inventory included CPU frequency scaling in the hardware fingerprint. This made the same machine appear to change between snapshots. Removing the volatile field fixed the comparison before scored inference began.
