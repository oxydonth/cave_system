# The security scan's own images (docs/operations.md, "The security scan"), each pinned by tag and
# digest in this one place, where Dependabot's docker ecosystem reads them and proposes updates
# (.github/dependabot.yml). Never built: .github/workflows/security-scan.yml takes the image of
# the stage it needs from its FROM line, and docs/operations.md gives the command for gitleaks.
FROM anchore/grype:v0.122.1@sha256:661583704a253c0448ed63998b5ea2cd9d5a76ee71eedc4aed439b8ce3e93a1c AS grype
FROM zricethezav/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f AS gitleaks
