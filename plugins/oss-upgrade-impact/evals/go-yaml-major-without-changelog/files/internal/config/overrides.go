package config

import (
	"fmt"

	"gopkg.in/yaml.v2"
)

// Overrides は、現場ごとの上書きの設定。形が決まっていないので、型なしで読む。
//
//	site: tokyo-2
//	maintenance: yes
//	limits:
//	  cpu: 80
type Overrides map[string]interface{}

func ParseOverrides(data []byte) (Overrides, error) {
	var o Overrides
	if err := yaml.Unmarshal(data, &o); err != nil {
		return nil, fmt.Errorf("overrides: %w", err)
	}
	return o, nil
}

// Limit は、limits の下の値を返す。なければ ok は false。
func (o Overrides) Limit(name string) (value int, ok bool) {
	limits, ok := o["limits"].(map[interface{}]interface{})
	if !ok {
		return 0, false
	}
	value, ok = limits[name].(int)
	return value, ok
}

// InMaintenance は、maintenance が有効かどうかを返す。書いていなければ false。
func (o Overrides) InMaintenance() bool {
	on, _ := o["maintenance"].(bool)
	return on
}
