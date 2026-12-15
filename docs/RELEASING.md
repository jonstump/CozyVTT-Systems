# Releasing a package

How a package in `packages/` goes from a pull request to a published version
that someone can install. The rules come from SPEC-0001 REQ "Versioning and
Update Path" and the design's "Prefixed version tags" decision. They are written
for Prowlers & Paragons, but every package here follows them.

## The rules

- **The id never changes.** `prowlers-and-paragons` stays `prowlers-and-paragons`.
  CozyVTT keeps every character's and creature's values under the package's ids,
  so a new id is a new game system, and nothing carries over.
- **Every published version bumps `version`.** Use semver:
  - patch (`1.0.1`): wording, labels, the quick reference;
  - minor (`1.1.0`): new parts, wider bounds, new options;
  - major (`2.0.0`): anything that moves values off sheets, such as a removed
    part, a changed type, narrowed bounds or a removed option.

  The update preview shows which kind a change is. Read it before you pick.
- **Every published version is tagged `<package-id>-v<version>`**, such as
  `prowlers-and-paragons-v1.0.0`. The tag points at the commit that carries
  that version of the file. CozyVTT's **Restore version** goes back only one
  version, so the tags are how anyone gets back an older file.
- **The update path is tested before publishing.** A first release has no
  update path, so test the install instead (step 2 below).

## Steps

1. **Validate.** Run `make validate`, which must print `ok` for the package,
   and `make test`. CI runs both on every pull request.
2. **Test on a throwaway instance.** Run CozyVTT at the version the package
   targets (today, `COZYVTT_IMAGE_TAG=1.9.0-rc.1`) on a server nobody plays on.
   - **First release:** install the package, then make a campaign, a character
     from each starting sheet and a creature. Press every roll button.
   - **Update:** install the *previous* tagged version first:
     `git show prowlers-and-paragons-v1.0.0:packages/prowlers-and-paragons.json > old.json`.
     Fill in a character and a creature, then **Update** to the new file. Read
     what the preview says is added, changed and moved. Confirm the character
     and the creature still hold their values, then press the roll buttons the
     change touches.
3. **Record the round** in `docs/testing/<package-id>.md`:
   - the CozyVTT version and setup;
   - the characters and creatures made;
   - each roll and its result;
   - for an update, what the preview said moved;
   - findings, and any feedback sent to the CozyVTT author.

   The test notes go in the same pull request as the version bump.
4. **Merge** the pull request into `main`.
5. **Tag** the merge commit. On an up-to-date `main` with a clean tree, run:

   ```bash
   make tag PACKAGE=prowlers-and-paragons
   git push origin prowlers-and-paragons-v1.0.0
   ```

   `make tag` validates the file first. It refuses on a dirty tree, and if the
   tag already exists, because a published version is never re-tagged.
6. **Publish** the file from the tag, not from a working copy. On GitHub, use
   the raw file at the tag, or attach it to a release named after the tag.

## Rolling back

An installed instance can go back one version with **Restore version**. To go
back further, or to reinstall on a fresh instance, take the file from its tag
and install it with **Update**:

```bash
git show prowlers-and-paragons-v<version>:packages/prowlers-and-paragons.json
```
