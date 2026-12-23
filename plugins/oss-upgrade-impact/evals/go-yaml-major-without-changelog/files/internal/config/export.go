package config

import (
	"crypto/sha256"
	"encoding/hex"

	"gopkg.in/yaml.v2"
)

// Export は、装置の設定を配布用の YAML にする。
func Export(d *Device) ([]byte, error) {
	return yaml.Marshal(d)
}

// Fingerprint は、配布用の YAML のハッシュ。
// 装置の側に残っている値と比べて、違うときだけ配り直す。
func Fingerprint(d *Device) (string, error) {
	out, err := Export(d)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(out)
	return hex.EncodeToString(sum[:]), nil
}
