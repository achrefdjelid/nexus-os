# Status of Ashref OS 4.7.5

    ashref-os-4.7.5-amd64.iso    1395224576 bytes
    SHA-256  1073363b1d47470f43b678b240a17bbe21ecd716c93b555bb1619c8e78f7f067

## Tested

In virtual machines only: the image starts to its desktop, the update of 4.7.4 works, and the unit tests pass. The desktop
suite was last run with 4.7.3 and the installer with 4.7.2.

## Not tested

- Any physical computer, and with it real Wi-Fi, Bluetooth, batteries, graphics cards, printers and touch screens.
- VMware, Hyper-V and GNOME Boxes. In VirtualBox start the image with *safe graphics*.
- Installing next to another system, and manual partitioning. "Erase disk" deletes everything on the chosen drive.
- The assistant's online API with a real key.

## Known limits

- With encryption, `/boot` stays unencrypted.
- NVIDIA cards start with the open driver; NVIDIA's own can be added in Settings.
- Programs you run can read your files, unless you limit them in Settings, Privacy.
- Versions 4.3.1 and earlier no longer find updates and need a new installation.
