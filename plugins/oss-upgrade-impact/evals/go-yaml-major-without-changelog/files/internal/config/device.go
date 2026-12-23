package config

import (
	"fmt"

	"gopkg.in/yaml.v2"
)

// Device は、装置1台ぶんの設定。
type Device struct {
	Name    string            `yaml:"name"`
	Address string            `yaml:"address"`
	Enabled bool              `yaml:"enabled"`
	Labels  map[string]string `yaml:"labels"`
}

// ParseDevice は、装置の設定を読む。知らないキーがあれば、打ち間違いとみなしてエラーにする。
func ParseDevice(data []byte) (*Device, error) {
	var d Device
	if err := yaml.UnmarshalStrict(data, &d); err != nil {
		return nil, fmt.Errorf("device config: %w", err)
	}
	return &d, nil
}

// ParseDeviceLenient は、古い形式の設定を読む。知らないキーは無視する。
func ParseDeviceLenient(data []byte) (*Device, error) {
	var d Device
	if err := yaml.Unmarshal(data, &d); err != nil {
		return nil, fmt.Errorf("device config: %w", err)
	}
	return &d, nil
}
