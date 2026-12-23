# Ashref OS: build and test entry points. `make help` lists them.
VERSION := $(shell cat VERSION)
ISO     := out/ashref-os-$(VERSION)-amd64.iso
WORK    := .work

.PHONY: help iso iso-fast packages base toolchain run run-uefi run-gl repo test-security test-updates test test-unit test-desktop test-medium test-install test-install-all test-release clean distclean

help:
	@echo "make iso               build $(ISO) (first run downloads Debian, about 1 GB)"
	@echo "make iso-fast          the same with light compression: bigger image, one minute"
	@echo "make packages          only rebuild the Ashref OS packages into out/packages"
	@echo "make run               start the image in a QEMU window (BIOS);  make run-uefi for UEFI"
	@echo "make run-gl            the same with 3D acceleration: blurred glass, depth and the 3D effects"
	@echo "make repo              write and sign the update repository in out/repo (see docs/RELEASING.md)"
	@echo "make test-unit         unit tests (seconds, no virtual machine)"
	@echo "make test-desktop      boot the image in QEMU and exercise the desktop (about 5 minutes, needs KVM)"
	@echo "make test-medium       the image's other boot entries and fallbacks: safe graphics, no display driver, to memory, medium check"
	@echo "make test-install      install to a virtual disk with Secure Boot and encryption, start it, use recovery"
	@echo "make test-install-all  the same for BIOS, Secure Boot, and encrypted Secure Boot"
	@echo "make test-security     protections tried out: other programs' memory, memory dumps, password guessing (4 minutes)"
	@echo "make test-updates      the update channel end to end with a throw-away key, including forged updates (5 minutes)"
	@echo "make test              test-unit, test-desktop and test-install"
	@echo "make test-release      every suite behind docs/STATUS.md, logs in .work/release-qa (about 55 minutes)"
	@echo "make clean             remove test disks, screenshots and build trees (keeps the downloaded base)"
	@echo "make distclean         remove everything that was generated, including out/"

toolchain: $(WORK)/toolchain/usr/bin/mmdebstrap
$(WORK)/toolchain/usr/bin/mmdebstrap:
	build/00-toolchain.sh

base: $(WORK)/base.tar
$(WORK)/base.tar: build/packages.list | toolchain
	build/01-base.sh

packages:
	build/02-packages.sh

iso: base packages
	build/03-iso.sh

iso-fast: base packages
	FAST=1 build/03-iso.sh

$(WORK)/vm/run.qcow2:
	mkdir -p $(WORK)/vm && qemu-img create -q -f qcow2 $@ 24G

run: $(WORK)/vm/run.qcow2
	qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -cdrom $(ISO) -drive file=$<,if=virtio -device virtio-vga -boot d

run-uefi: $(WORK)/vm/run.qcow2
	qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -bios /usr/share/ovmf/OVMF.fd -cdrom $(ISO) -drive file=$<,if=virtio -device virtio-vga -boot d

run-gl: $(WORK)/vm/run.qcow2
	qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -m 3072 -smp 2 -cdrom $(ISO) -drive file=$<,if=virtio -device virtio-vga-gl -display gtk,gl=on -boot d

repo:
	tools/release.py repo --out out/repo

test-unit:
	python3 -m unittest discover -s tests/unit

test-security:
	tests/vm/security.py

test-updates:
	tests/vm/updates.py

test-desktop:
	tests/vm/desktop.py

test-medium:
	tests/vm/medium.py

test-install:
	tests/vm/install.py all --firmware secureboot --encrypt

test-install-all:
	tests/vm/install.py all --firmware bios
	tests/vm/install.py all --firmware secureboot
	tests/vm/install.py all --firmware secureboot --encrypt

test: test-unit test-desktop test-install

# Everything docs/STATUS.md reports, with a log for each suite in .work/release-qa.
test-release:
	tests/release.sh

clean:
	rm -rf $(WORK)/vm $(WORK)/test-shots $(WORK)/staging $(WORK)/root $(WORK)/iso $(WORK)/tmp

distclean: clean
	rm -rf $(WORK) out
