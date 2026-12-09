package actions

import (
	"context"
	"os"
	"path"
	"testing"
	"time"

	"github.com/antmicro/rdfm/devices/linux-client/app"
	"github.com/antmicro/rdfm/devices/linux-client/conf"
	"github.com/google/uuid"
	"github.com/stretchr/testify/assert"
)

const (
	TestActionTimeout = 5 * time.Second
)

func createTestRdfmContext() *app.RDFM {
	testContext := new(app.RDFM)
	testContext.RdfmConfig = new(conf.RDFMConfig)
	testContext.RdfmActionsConfig = new([]conf.RDFMCommandActionConfiguration)
	testContext.RdfmTelemetryConfig = new(map[string]conf.RDFMLoggerConfiguration)
	return testContext
}

func prepareRunner(queueSize int, resultCallback ActionResultCallback, generatedFileCallback GeneratedFileCallback, datadir string, actions []conf.RDFMCommandActionConfiguration) (*ActionRunner, context.CancelFunc) {
	rdfmContext := createTestRdfmContext()
	rdfmContext.RdfmActionsConfig = &actions
	context, cancel := context.WithCancel(context.Background())
	runner, _ := NewActionRunner(rdfmContext, queueSize, resultCallback, generatedFileCallback, datadir)
	go runner.StartWorker(context)
	return runner, cancel
}

func TestActionRunnerSimpleSetup(t *testing.T) {
	ctx := createTestRdfmContext()
	_, err := NewActionRunner(ctx, 32, func(ActionResult, context.Context) bool {
		return true
	}, func(string, string, []byte, context.Context) bool {
		return true
	}, t.TempDir())
	assert.Nil(t, err)
}

func TestActionRunnerExecuteSimple(t *testing.T) {
	testFilePath := path.Join(t.TempDir(), ".test-action-file")
	actions := []conf.RDFMCommandActionConfiguration{
		{
			Id:          "test_action",
			Name:        "",
			Description: "",
			Command:     []string{"touch", testFilePath},
			Timeout:     float32(TestActionTimeout),
		},
	}
	resultCallback := func(ActionResult, context.Context) bool {
		return true
	}
	generatedFileCallback := func(string, string, []byte, context.Context) bool {
		return true
	}
	runner, _ := prepareRunner(32, resultCallback, generatedFileCallback, t.TempDir(), actions)

	ok := runner.Execute(uuid.NewString(), "test_action")
	assert.True(t, ok)
	time.Sleep(TestActionTimeout)
	// The file should exist if the action was executed successfully.
	_, err := os.Stat(testFilePath)
	assert.Nil(t, err)
	assert.NotErrorIs(t, err, os.ErrNotExist)
}

func TestActionRunnerResultCallback(t *testing.T) {
	actions := []conf.RDFMCommandActionConfiguration{
		{
			Id:          "test_action",
			Name:        "",
			Description: "",
			Command:     []string{"uname"},
			Timeout:     float32(TestActionTimeout),
		},
	}
	ch := make(chan ActionResult)
	resultCallback := func(result ActionResult, ctx context.Context) bool {
		ch <- result
		return true
	}
	generatedFileCallback := func(string, string, []byte, context.Context) bool {
		return true
	}
	runner, _ := prepareRunner(32, resultCallback, generatedFileCallback, t.TempDir(), actions)
	actionId := uuid.NewString()
	ok := runner.Execute(actionId, "test_action")
	assert.True(t, ok)
	timeoutCtx, _ := context.WithTimeout(context.Background(), TestActionTimeout)

	select {
	case result := <-ch:
		{
			assert.Equal(t, result.ExecId, actionId)
			assert.Equal(t, result.StatusCode, 0)
			assert.NotEmpty(t, result.Stdout)
		}
	case <-timeoutCtx.Done():
		{
			assert.Fail(t, "Timeout when waiting for action result")
		}
	}
}

func TestActionRunnerConcurrentActionLimit(t *testing.T) {
	queueSize := 2
	// Must be more than queueSize, specifies the limit of execution attempts
	// that succeeded without hitting the queue limit.
	queueFailUpperBound := 20

	actions := []conf.RDFMCommandActionConfiguration{
		{
			Id:          "test_action",
			Name:        "",
			Description: "",
			Command:     []string{"cat"},
			Timeout:     float32(TestActionTimeout),
		},
	}
	resultCallback := func(ActionResult, context.Context) bool {
		return true
	}
	generatedFileCallback := func(string, string, []byte, context.Context) bool {
		return true
	}
	runner, cancel := prepareRunner(queueSize, resultCallback, generatedFileCallback, t.TempDir(), actions)
	defer cancel()

	for i := 0; i < queueSize; i++ {
		ok := runner.Execute(uuid.NewString(), "test_action")
		assert.True(t, ok)
	}

	var reachedLimitIdx int
	for reachedLimitIdx = 0; reachedLimitIdx < queueFailUpperBound; reachedLimitIdx++ {
		// This should fail as the queue size was reached.
		ok := runner.Execute(uuid.NewString(), "test_action")
		if !ok {
			break
		}
	}
	assert.Less(t, reachedLimitIdx, queueFailUpperBound)

}
