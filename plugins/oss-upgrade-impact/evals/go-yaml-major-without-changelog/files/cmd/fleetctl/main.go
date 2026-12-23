package main

import (
	"fmt"
	"os"

	"example.com/fleetctl/internal/config"
)

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: fleetctl <device.yaml> <overrides.yaml>")
		os.Exit(2)
	}
	deviceData, err := os.ReadFile(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	overrideData, err := os.ReadFile(os.Args[2])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	device, err := config.ParseDevice(deviceData)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	overrides, err := config.ParseOverrides(overrideData)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if overrides.InMaintenance() {
		fmt.Println("skip: in maintenance")
		return
	}
	if cpu, ok := overrides.Limit("cpu"); ok {
		fmt.Println("cpu limit:", cpu)
	}
	fp, err := config.Fingerprint(device)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	fmt.Println(fp)
}
