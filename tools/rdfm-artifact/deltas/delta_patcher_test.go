package deltas

import (
	"os"
	"testing"

	"github.com/antmicro/rdfm/tools/rdfm-artifact/delta_engine"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

const (
	testDeltaBaseArtifact   = "../tests/data/delta-base.rdfm"
	testDeltaTargetArtifact = "../tests/data/delta-target.rdfm"
)

func testDeltaPatcher(t *testing.T, deltaAlgoStr string, minSize int64) {
	deltaEngine, err := delta_engine.ParseDeltaEngine(deltaAlgoStr)
	require.Nil(t, err)
	patcher := NewArtifactDelta(testDeltaBaseArtifact, testDeltaTargetArtifact, deltaEngine)
	path, err := patcher.Delta()
	// require: if the delta failed we must not fall through to os.Stat/Size on
	// an empty path, which would panic and mask the real error.
	require.Nil(t, err)
	defer os.Remove(path)

	info, err := os.Stat(path)
	require.Nil(t, err)
	// Ensure the delta file is larger than the minimal size for non-identical files
	assert.Greater(t, info.Size(), minSize)
}

func TestRsyncDeltaPatcher(t *testing.T) {
	testDeltaPatcher(t, "rsync", 11)
}

func TestXdeltaPatcher(t *testing.T) {
	testDeltaPatcher(t, "xdelta", 62)
}
