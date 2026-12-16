package handler

import (
	"encoding/json"
	v2 "github.com/michelangelo-ai/michelangelo/proto-go/api/v2"
	"testing"
)

func TestStudioRaySpecQuantityDecode(t *testing.T) {
	var spec v2.RayClusterSpec
	if err := json.Unmarshal([]byte(`{"head":{"pod":{"spec":{"containers":[{"name":"ray-head","resources":{"limits":{"cpu":1,"memory":"2Gi"}}}]}}},"workers":[{"minInstances":1,"maxInstances":2,"rayStartParams":{"block":"true","dashboard-host":"0.0.0.0"}}]}`), &spec); err != nil {
		t.Fatal(err)
	}
	if len(spec.Workers) != 1 || spec.Workers[0].MaxInstances != 2 || spec.Head.Pod.Spec.Containers[0].Resources.Limits.Cpu().Value() != 1 {
		t.Fatal("Ray fields lost")
	}
	if json.Unmarshal([]byte(`{"workers":"bad"}`), &spec) == nil {
		t.Fatal("accepted malformed workers")
	}
}
