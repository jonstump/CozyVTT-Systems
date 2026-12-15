# Repository tasks. Everything here is stdlib Python and git: no install step.
#
#   make validate                         check every package against the format rules
#   make test                             the validator's unit tests (as CI runs them)
#   make tag PACKAGE=prowlers-and-paragons  tag the package's current version for release
#
# Governing: SPEC-0001 REQ "Offline Validation" (a make target runs the
# validator), SPEC-0001 REQ "Versioning and Update Path" (<package-id>-v<version> tags).
# The release steps around `make tag` are in docs/RELEASING.md.

PYTHON ?= python3
PACKAGES := $(wildcard packages/*.json)

.PHONY: validate test tag

validate:
	$(PYTHON) tools/validate.py $(PACKAGES)

test:
	$(PYTHON) -X dev -W error -m unittest discover -s tools -v

# Tags HEAD as <id>-v<version>, read from packages/$(PACKAGE).json. It refuses
# when the file fails validation, when the tree has uncommitted changes (the tag
# must point at the commit carrying the published file), or when the tag already
# exists (a published version is never re-tagged: bump the version instead).
# It only creates the tag locally; push it with `git push origin <tag>`.
tag:
	@test -n "$(PACKAGE)" || { echo "usage: make tag PACKAGE=<package-id>"; exit 2; }
	@test -f "packages/$(PACKAGE).json" || { echo "no such package: packages/$(PACKAGE).json"; exit 2; }
	@$(PYTHON) tools/validate.py -q "packages/$(PACKAGE).json"
	@test -z "$$(git status --porcelain)" || { echo "the working tree has uncommitted changes"; exit 1; }
	@tag="$$($(PYTHON) -c 'import json, sys; p = json.load(open(sys.argv[1], encoding="utf-8")); print(p["id"] + "-v" + p["version"])' "packages/$(PACKAGE).json")"; \
	if git rev-parse -q --verify "refs/tags/$$tag" >/dev/null; then echo "tag $$tag already exists: bump the version"; exit 1; fi; \
	git tag -a "$$tag" -m "$$tag"; \
	echo "created $$tag at $$(git rev-parse --short HEAD); push it with: git push origin $$tag"
