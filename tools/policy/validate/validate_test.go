// Package validate checks the generated policy.yml with policy-bot's own
// parser and evaluator (the version pinned in go.mod), then runs the example
// pull requests in scenarios.yml against it.
//
//	cd tools/policy/validate && go test ./...
package validate

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/palantir/policy-bot/policy"
	"github.com/palantir/policy-bot/policy/common"
	"github.com/palantir/policy-bot/pull"
	"github.com/palantir/policy-bot/pull/pulltest"
	"gopkg.in/yaml.v2"
)

var org, ownerProperty string

func readOrg(t *testing.T) (string, string) {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "..", "policies", "_render.yml"))
	if err != nil {
		t.Fatalf("read _render.yml: %v", err)
	}
	var settings struct {
		Org            string `yaml:"org"`
		OwnerProperty  string `yaml:"owner_property"`
	}
	if err := yaml.Unmarshal(raw, &settings); err != nil {
		t.Fatalf("parse _render.yml: %v", err)
	}
	if settings.Org == "" || settings.OwnerProperty == "" {
		t.Fatal("org and owner_property are required in _render.yml")
	}
	return settings.Org, settings.OwnerProperty
}

type scenario struct {
	Name      string              `yaml:"name"`
	Repo      string              `yaml:"repo"`
	Squad     *string             `yaml:"squad"`
	Author    string              `yaml:"author"`
	Files     []string            `yaml:"files"`
	Approvals []string            `yaml:"approvals"`
	Members   map[string][]string `yaml:"members"`
	Expect    string              `yaml:"expect"`
}

// loadPolicy parses policy.yml exactly like the policy-bot server does
// (yaml.v2 strict unmarshal, then policy.ParsePolicy).
func loadPolicy(t *testing.T) common.Evaluator {
	org, ownerProperty = readOrg(t)
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "..", "policy.yml"))
	if err != nil {
		t.Fatalf("read policy.yml: %v", err)
	}
	var config policy.Config
	if err := yaml.UnmarshalStrict(raw, &config); err != nil {
		t.Fatalf("policy.yml is not valid policy-bot syntax: %v", err)
	}
	evaluator, err := policy.ParsePolicy(&config, nil)
	if err != nil {
		t.Fatalf("policy-bot rejected policy.yml: %v", err)
	}
	return evaluator
}

func loadScenarios(t *testing.T) []scenario {
	t.Helper()
	raw, err := os.ReadFile("scenarios.yml")
	if err != nil {
		t.Fatalf("read scenarios.yml: %v", err)
	}
	var scenarios []scenario
	if err := yaml.UnmarshalStrict(raw, &scenarios); err != nil {
		t.Fatalf("parse scenarios.yml: %v", err)
	}
	if len(scenarios) == 0 {
		t.Fatal("scenarios.yml has no scenarios")
	}
	return scenarios
}

func prContext(s scenario) *pulltest.Context {
	now := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	head := "abc123"

	properties := map[string]pull.CustomProperty{}
	if s.Squad != nil {
		properties[ownerProperty] = pull.CustomProperty{String: s.Squad}
	}

	var files []*pull.File
	for _, name := range s.Files {
		files = append(files, &pull.File{Filename: name, Status: pull.FileModified})
	}

	var reviews []*pull.Review
	for i, user := range s.Approvals {
		reviews = append(reviews, &pull.Review{
			ID:        string(rune('a' + i)),
			Author:    user,
			State:     pull.ReviewApproved,
			CreatedAt: now.Add(time.Duration(i+1) * time.Minute),
			SHA:       head,
		})
	}

	memberships := map[string][]string{}
	for user, teams := range s.Members {
		for _, team := range teams {
			memberships[user] = append(memberships[user], org+"/"+team)
		}
	}

	return &pulltest.Context{
		EvaluationTimestampValue:        now.Add(time.Hour),
		OwnerValue:                      org,
		RepoValue:                       s.Repo,
		AuthorValue:                     s.Author,
		HeadSHAValue:                    head,
		ChangedFilesValue:               files,
		CommitsValue:                    []*pull.Commit{{SHA: head, Author: s.Author, Committer: s.Author}},
		ReviewsValue:                    reviews,
		TeamMemberships:                 memberships,
		RepositoryCustomPropertiesValue: properties,
	}
}

func status(result common.Result) string {
	if result.Error != nil {
		return "error"
	}
	switch result.Status {
	case common.StatusApproved:
		return "approved"
	case common.StatusPending:
		return "pending"
	case common.StatusSkipped:
		// The server posts an error status when every rule is skipped.
		return "error"
	default:
		return result.Status.String()
	}
}

func TestPolicyParses(t *testing.T) {
	loadPolicy(t)
}

func TestScenarios(t *testing.T) {
	evaluator := loadPolicy(t)
	for _, s := range loadScenarios(t) {
		t.Run(s.Name, func(t *testing.T) {
			result := evaluator.Evaluate(context.Background(), prContext(s))
			if got := status(result); got != s.Expect {
				t.Errorf("expected %s, got %s (%s; error: %v)", s.Expect, got, result.StatusDescription, result.Error)
			}
		})
	}
}
